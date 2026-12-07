#!/usr/bin/env python3
"""
E14-bench — `protocol/paper4/E14bench.md`: the same two fits (J1: Madrid s0 S0-full C1; J2: London s0 S1-nodyn C2; 600 updates,
validation every 100) run first in sequence and then concurrently on the Spark, each in its own process; gain G = T_seq / T_par;
reproducibility = per-step losses, validation MAE values and final parameters identical to the bit between the two phases.
Imports the frozen `e14.py` unchanged (SetupE14, train_e14, gate helpers). Decides nothing about the campaign.

Commands: bench (the trial, once; the report is created with exclusive creation before the first launch, a single deadline of 3 h on a
monotonic clock, every child terminated and awaited on deadline, error or interruption) · job (the worker: runs only when launched by the
active driver, which passes a one-time token in the environment that the report records).
"""
import argparse
import hashlib
import json
import os
import secrets
import struct
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p4b  # noqa: E402
import e14  # noqa: E402

BENCH_MD = e14.ROOT / "protocol" / "paper4" / "E14bench.md"
REPORT = e14.RUNS / "e14_bench.json"
JOBS = {"J1": dict(city="madrid", seed=0, regime="S0", arm="full", config="C1"),
        "J2": dict(city="london", seed=0, regime="S1", arm="nodyn", config="C2")}
UPDATES, CK_EVERY, SEQ_LIMIT_S, TOTAL_LIMIT_S = 600, 100, 90 * 60, 3 * 3600


def _params_sha(net):
    """Full SHA-256 of the state (names and the binary contents of every tensor, in name order)."""
    h = hashlib.sha256()
    for k, t in sorted(net.state_dict().items()):
        h.update(k.encode()); h.update(t.detach().cpu().contiguous().numpy().tobytes())
    return h.hexdigest()


def _series_sha(values):
    """Full SHA-256 of the binary (IEEE 754 double) representation of a series — the comparison of the protocol."""
    return hashlib.sha256(struct.pack(f"<{len(values)}d", *values)).hexdigest()


def _series_ok(values, n):
    import math
    return len(values) == n and all(isinstance(v, float) and math.isfinite(v) for v in values)


def job(args):
    """One fit of the protocol in this process; writes the record the driver compares. Runs only for the active driver: the one-time
    token of the environment must equal the token recorded in the report that the driver created."""
    import torch
    token = os.environ.get("E14_BENCH_TOKEN")
    if not token or not REPORT.exists() or json.loads(REPORT.read_text()).get("token") != token:
        raise PermissionError("the worker runs only when launched by the active `bench` driver (token missing or not the report's)")
    j = JOBS[args.job]
    t_start = time.time(); torch.cuda.reset_peak_memory_stats()
    su = e14.SetupE14(j["city"], j["seed"], j["regime"]); e14._require_training_device(su)
    o = e14.train_e14(su, j["arm"], su.A_method, UPDATES, e14.CONFIGS_FULL[j["config"]], p4b.K_INIT, ck_every=CK_EVERY, save_states=False, keep_losses=True)
    torch.cuda.synchronize(); t_end = time.time()
    t = {d["update"]: d["seconds"] for d in o["trajectory"]}; vt = {d["update"]: d["val_seconds"] for d in o["trajectory"]}
    rec = {"job": args.job, **j, "updates": o["updates"], "start": t_start, "end": t_end, "wall_seconds": t_end - t_start, "train_seconds": o["seconds"],
           "seconds_per_update_net": (t[UPDATES] - t[CK_EVERY] - sum(vt[u] for u in range(2 * CK_EVERY, UPDATES + 1, CK_EVERY))) / (UPDATES - CK_EVERY),
           "seconds_per_validation_median": float(sorted(vt.values())[len(vt) // 2]), "losses": o["losses"], "val_mae": [d["val_mae"] for d in o["trajectory"]],
           "losses_sha": _series_sha(o["losses"]), "val_mae_sha": _series_sha([d["val_mae"] for d in o["trajectory"]]), "params_sha": _params_sha(o["net"]),
           "init_seed": o["init_seed"], "hidden_in_batches": o["hidden_in_batches"],
           "memory_peak_bytes": int(torch.cuda.max_memory_allocated()), "pid": os.getpid()}
    Path(args.out).write_text(json.dumps(rec)); return 0


def _gate():
    tag = e14._git("describe", "--tags", "--abbrev=0", "--match", "paper4-E14bench-*").stdout.strip()
    if not tag:
        raise PermissionError("no E14bench tag reachable from HEAD")
    if e14._git("diff", "--quiet", tag, "HEAD", "--", "paper4/code/e14_bench.py", "protocol/paper4/E14bench.md").returncode != 0:
        raise PermissionError(f"e14_bench.py or E14bench.md differ from the tag {tag}")
    e14_tag = e14.frozen_tag()
    if not e14_tag.startswith("paper4-E14-") or not e14.frozen_unchanged(e14_tag):
        raise PermissionError("the frozen files of E14 differ from the E14 tag")
    if not e14.git_clean():
        raise PermissionError("working tree not clean")
    p4b.require_signed(BENCH_MD)
    import torch
    if not torch.cuda.is_available():
        raise PermissionError("CUDA required")
    others = subprocess.run(["pgrep", "-f", r"e14\.py (campaign|dev|final|extend|c0-synth|pre|sensitivity)"], capture_output=True, text=True).stdout.split()
    if others:
        raise PermissionError(f"other E14 processes are running ({others}): the campaign must be suspended during the trial")
    return tag, e14_tag


def _sampler(stop, samples):
    while not stop.is_set():
        r = subprocess.run(["nvidia-smi", "--query-gpu=timestamp,temperature.gpu,utilization.gpu,memory.used", "--format=csv,noheader"], capture_output=True, text=True)
        samples.append(r.stdout.strip()); stop.wait(30)


def _launch(name, out, token):
    env = dict(os.environ, E14_BENCH_TOKEN=token)
    return subprocess.Popen([sys.executable, __file__, "job", "--job", name, "--out", str(out)], stdout=subprocess.DEVNULL, stderr=open(str(out) + ".err", "w"), env=env)


class Deadline(Exception):
    pass


def _wait_all(procs, deadline_mono):
    """Poll the processes until all have ended; record each one's end (monotonic and wall clock) at the first observation of its
    termination, whatever the launch order. Raises Deadline when the single deadline passes while a process is still running."""
    ends = {}
    while len(ends) < len(procs):
        for name, p in procs.items():
            if name not in ends and p.poll() is not None:
                ends[name] = (time.monotonic(), time.time(), p.returncode)
        if len(ends) < len(procs):
            if time.monotonic() > deadline_mono:
                raise Deadline("the 3-hour deadline of the trial passed with a process still running")
            time.sleep(0.2)
    return ends


def _terminate(procs):
    alive = [p for p in procs.values() if p.poll() is None]
    for p in alive:
        p.terminate()
    for p in alive:
        try:
            p.wait(timeout=60)
        except subprocess.TimeoutExpired:
            p.kill(); p.wait()
    return len(alive)


def _check(name, a, b):
    """The reproducibility criterion to the letter: 600 finite losses and 7 finite validation MAE values in both runs, identical binary
    representation of each series (full SHA-256) and identical final parameters (full SHA-256)."""
    r = {"counts_and_finite": _series_ok(a["losses"], UPDATES) and _series_ok(b["losses"], UPDATES) and _series_ok(a["val_mae"], UPDATES // CK_EVERY + 1) and _series_ok(b["val_mae"], UPDATES // CK_EVERY + 1),
         "losses_sha": [a["losses_sha"], b["losses_sha"]], "val_mae_sha": [a["val_mae_sha"], b["val_mae_sha"]], "params_sha": [a["params_sha"], b["params_sha"]]}
    r["losses_identical"] = _series_sha(a["losses"]) == _series_sha(b["losses"]) == a["losses_sha"] == b["losses_sha"]
    r["val_mae_identical"] = _series_sha(a["val_mae"]) == _series_sha(b["val_mae"]) == a["val_mae_sha"] == b["val_mae_sha"]
    r["params_identical"] = a["params_sha"] == b["params_sha"]
    r["pass"] = r["counts_and_finite"] and r["losses_identical"] and r["val_mae_identical"] and r["params_identical"]
    return r


def _projection(seq, par):
    """Projection to the campaign cadence from the measured unit times: one fit = U updates + V validation passes; sequential hours per
    fit from the sequential phase; concurrent hours per PAIR of fits from the concurrent phase (the slower job's unit times, each process
    carrying one fit); effective gain at the campaign cadence G_cal = 2 × seq_hours_per_fit / par_hours_per_pair."""
    out = {}
    for label, U, V in (("12000", 12000, 24), ("24000", 24000, 48)):
        seq_h = {n: (U * seq[n]["seconds_per_update_net"] + V * seq[n]["seconds_per_validation_median"]) / 3600 for n in seq}
        par_h = {n: (U * par[n]["seconds_per_update_net"] + V * par[n]["seconds_per_validation_median"]) / 3600 for n in par}
        s_mean = sum(seq_h.values()) / len(seq_h); p_pair = max(par_h.values())
        out[label] = {"sequential_hours_per_fit": seq_h, "sequential_hours_per_fit_mean": s_mean, "concurrent_hours_per_fit_each": par_h,
                      "concurrent_hours_per_pair": p_pair, "G_cal": 2 * s_mean / p_pair if p_pair > 0 else None}
    return out


def bench(args):
    tag, e14_tag = _gate()
    e14.RUNS.mkdir(parents=True, exist_ok=True); wd = e14.RUNS / "e14_bench_jobs"; wd.mkdir(exist_ok=True)
    token = secrets.token_hex(16)
    out = {"protocol": "E14bench", "tag": tag, "e14_tag": e14_tag, "jobs": JOBS, "updates": UPDATES, "ck_every": CK_EVERY, "status": "started", "token": token,
           "started": datetime.now(timezone.utc).isoformat(), "prereg_sha16": {"E14bench.md": p4b.sha256(BENCH_MD, 16), "E14.md": p4b.sha256(e14.PREREG, 16)},
           "code_sha16": e14.environment()["code_sha16"] | {"e14_bench.py": p4b.sha256(Path(__file__), 16)}, "environment": e14.environment(), "phases": {}, "gpu_samples": [],
           "limits": {"sequential_guard_s": SEQ_LIMIT_S, "total_deadline_s": TOTAL_LIMIT_S}}
    try:
        with open(REPORT, "x") as f:                                     # exclusive creation: a second driver cannot pass this point
            f.write(json.dumps(out, indent=1))
    except FileExistsError:
        raise FileExistsError(f"{REPORT} exists: the trial is recorded once (or another driver holds it)")
    stop = threading.Event(); th = threading.Thread(target=_sampler, args=(stop, out["gpu_samples"]), daemon=True); th.start()
    t0_mono, t0 = time.monotonic(), time.time(); deadline = t0_mono + TOTAL_LIMIT_S; procs = {}
    try:
        seq = {}
        for name in ("J1", "J2"):
            f = wd / f"seq_{name}.json"; t_s = time.monotonic(); procs = {name: _launch(name, f, token)}
            ends = _wait_all(procs, deadline); t_e, _, rc = ends[name]
            if rc != 0 or not f.exists():
                raise RuntimeError(f"sequential {name} failed (exit {rc}); see {f}.err")
            seq[name] = json.loads(f.read_text()) | {"process_wall_seconds": t_e - t_s}
            print(f"sequential {name}: {t_e - t_s:.0f} s, {seq[name]['seconds_per_update_net']:.3f} s/update net, validation {seq[name]['seconds_per_validation_median']:.1f} s, peak {seq[name]['memory_peak_bytes'] / 2 ** 30:.2f} GiB", flush=True)
        T_seq = sum(v["process_wall_seconds"] for v in seq.values())
        out["phases"]["sequential"] = {"T_seq_seconds": T_seq, "jobs": {k: {kk: vv for kk, vv in v.items() if kk not in ("losses", "val_mae")} for k, v in seq.items()}}
        out["status"] = "sequential done"; REPORT.write_text(json.dumps(out, indent=1))
        if T_seq > SEQ_LIMIT_S:
            out["status"] = f"stopped: sequential phase {T_seq:.0f} s exceeds the 90-minute guard; concurrent phase not started"
            return 1
        fs = {name: wd / f"par_{name}.json" for name in ("J1", "J2")}; t_s = time.monotonic()
        procs = {name: _launch(name, fs[name], token) for name in ("J1", "J2")}
        ends = _wait_all(procs, deadline)
        for name, (_, _, rc) in ends.items():
            if rc != 0 or not fs[name].exists():
                raise RuntimeError(f"concurrent {name} failed (exit {rc}); see {fs[name]}.err")
        T_par = max(e[0] for e in ends.values()) - t_s
        par = {name: json.loads(fs[name].read_text()) | {"process_wall_seconds": ends[name][0] - t_s} for name in procs}
        for name in procs:
            print(f"concurrent {name}: {par[name]['process_wall_seconds']:.0f} s (own clock {par[name]['wall_seconds']:.0f} s), {par[name]['seconds_per_update_net']:.3f} s/update net, validation {par[name]['seconds_per_validation_median']:.1f} s, peak {par[name]['memory_peak_bytes'] / 2 ** 30:.2f} GiB", flush=True)
        repro = {name: _check(name, seq[name], par[name]) for name in procs}
        out["phases"]["concurrent"] = {"T_par_seconds": T_par, "jobs": {k: {kk: vv for kk, vv in v.items() if kk not in ("losses", "val_mae")} for k, v in par.items()}}
        out["gain"] = T_seq / T_par; out["reproducibility"] = repro; out["reproducible"] = all(r["pass"] for r in repro.values())
        out["projection_campaign_cadence"] = _projection(seq, par)
        out["status"] = "complete"
        pj = out["projection_campaign_cadence"]["12000"]
        print(f"T_seq {T_seq:.0f} s, T_par {T_par:.0f} s, gain G = {out['gain']:.3f}; reproducible: {out['reproducible']}; at the campaign cadence (12 000 updates, 24 validations): "
              f"{pj['sequential_hours_per_fit_mean']:.2f} h per fit sequential, {pj['concurrent_hours_per_pair']:.2f} h per pair concurrent, G_cal = {pj['G_cal']:.3f}", flush=True)
        return 0
    except Deadline as e:
        out["status"] = f"stopped: {e}"; return 1
    except KeyboardInterrupt:
        out["status"] = "stopped: interrupted"; return 1
    except Exception as e:  # noqa: BLE001
        out["status"] = f"stopped: error: {e}"; return 1
    finally:
        n_killed = _terminate(procs)
        if n_killed:
            out["status"] += f" ({n_killed} child process(es) terminated and awaited)"
        stop.set(); th.join(timeout=5)
        out["spark_hours_consumed"] = (time.monotonic() - t0_mono) / 3600; out["written"] = datetime.now(timezone.utc).isoformat()
        out.pop("token", None)
        REPORT.write_text(json.dumps(out, indent=1)); print("->", REPORT, p4b.sha256(REPORT, 16), out["status"])


def main():
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("bench")
    jb = sp.add_parser("job"); jb.add_argument("--job", required=True, choices=sorted(JOBS)); jb.add_argument("--out", required=True)
    a = ap.parse_args()
    return {"bench": bench, "job": job}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
