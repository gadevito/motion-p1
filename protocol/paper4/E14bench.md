# E14-bench — one concurrent-execution benchmark on the Spark: two fits in sequence, then the same two fits in parallel

**Pre-registration.** Date 2026-12-07 · commit dac9fae (code `e14.py` 1cccc2eaa955ad09, `mogernn_adapter.py` da5388a9b4f251cf, `e14_bench.py` f2d26e5a108fc3bd; `E14.md` a04f49a13fbdd45e, tag `paper4-E14-20261124`; development phase of E14 complete, 60 cells, campaign suspended) · signed: Gabriele De Vito · internal review: Filomena Ferrucci (design approved 08:50, draft 2 approved 08:53) · launched by Gabriele De Vito (Spark GB10, CUDA, `~/venvs/or3`) · maximum budget of the trial: **3 h of Spark** (expected ≈ 1 h).

Signed version of 2026-12-07 (draft 2 with the signature line filled; draft 1 corrected on the internal review of 08:50: single 3-hour deadline on a monotonic clock with every child terminated and awaited; exclusive creation of the report and a one-time token for the worker; each concurrent fit's end detected independently of the launch order; the reproducibility criterion applied to the letter — counts, finiteness, binary representation, full fingerprints in the report; projection to the campaign cadence), written under the collegial ratification of 2026-12-07 08:41 (De Vito, Palomba, Ferrucci): "authorise the preparation and, after signature, deposit and publication of the tag, the execution of one single benchmark with two concurrent fits on the Spark. The protocol fixes the two jobs to compare, the seeds, the number of updates, the validation cadence, the reproducibility criterion and the maximum budget of the trial. The same two jobs are run first in sequence and then in parallel. The gain is measured by dividing the total time of the sequential pair by the time needed to complete both concurrent jobs, validations included. The outcome, the Spark hours consumed and the verification of the trajectories are recorded before the decision on the campaign. Extensions and final fits remain suspended." The decision on the execution mode and on the overall calendar ceiling belongs to the collegial body, on the basis of this record; this protocol decides nothing about the campaign.

## Context

E14 development (60 cells, tag `paper4-E14-20261124`) completed on 2026-12-07 at 2.55 h per fit of 12 000 updates (measured over 120 fits, sequential). 14 cells trigger the group-extension rule in 8 groups: ≈ 408 h of extensions plus ≈ 255 h of finals ≈ 663 h more, against 650 h authorised in all (≈ 306 h consumed). The memory per fit (6.3 GiB of 128 GB) allows two resident fits; whether they advance at the measured speed is unknown (shared GPU, memory bandwidth, CPU): this benchmark measures it.

## The two jobs (fixed)

- **J1**: Madrid, seed 0, cell type **S0-full**, configuration **C1**, initialisation stream `p4b.K_INIT` (6).
- **J2**: London, seed 0, cell type **S1-nodyn**, configuration **C2**, initialisation stream `p4b.K_INIT` (6).

Two cities, both regimes, both arms, both configurations of the active grid; the real E14 code path (`SetupE14`, `train_e14`, the frozen `e14.py` imported unchanged). Each job: **600 updates**, validation every **100** (7 validation passes including the one at 0), batch 32, everything else as in the campaign. Each job runs in its **own process** in both phases, so that the sequential and the concurrent conditions differ only in whether the second process waits for the first.

## Procedure (`e14_bench.py bench`, once; refuses to run if its report exists)

1. **Sequential phase**: J1 runs to completion, then J2; the wall-clock time of each is recorded (process start to process end, validations included); T_seq = sum of the two.
2. **Concurrent phase**: J1 and J2 are launched at the same instant; the end of each process is detected independently of the launch order (polling, 0.2 s); T_par = time from the launch to the completion of the **later** of the two, validations included; each job's own duration in this phase is recorded as well.
3. **Gain** G = T_seq / T_par, the observed gain on the two jobs of the trial. **Projection to the campaign cadence**, from the measured unit times of each phase (seconds per update net of validations, seconds per validation pass): hours per fit of 12 000 updates with 24 validations (and 24 000 with 48) in the sequential condition, hours per **pair** of such fits in the concurrent condition (the slower job's unit times), and G_cal = 2 × sequential hours per fit / concurrent hours per pair — the figure to use for the campaign decision, more informative than 663/G because the campaign validates every 500 updates. Also recorded: each job's own duration in each phase, the seconds per update net of validations in each phase, the peak device memory per process, the GPU temperature and utilisation sampled every 30 s (`nvidia-smi`, descriptive), the Spark hours consumed by the trial.
4. **Reproducibility criterion**, applied to the letter: for each job, exactly 600 finite per-step training losses and exactly 7 finite validation MAE values in both runs; the binary (IEEE 754 double) representation of each series identical between the sequential and the concurrent run (full SHA-256 of the packed series, computed by the worker and recomputed by the driver); the parameters after 600 updates identical (full SHA-256 of names and tensor contents). The full fingerprints of the six series and of the four states are saved in the report, so the verdict remains verifiable from the JSON alone. If any identity fails, the trial reports *not reproducible* and the concurrent mode cannot be adopted on this evidence.
5. **Budget guard**: if the sequential phase exceeds 90 minutes the concurrent phase is not started and the trial is recorded as stopped (expected ≈ 20 minutes); a **single deadline of 3 h** from the start, on a monotonic clock, is enforced by the driver: on the deadline, on an error or on an interruption every child process still running is terminated and awaited, and the reason of the stop is recorded.

No test node, no checkpoint selection, no real-data result: the validation MAE values serve the reproducibility criterion only.

## Gate

`e14_bench.py bench` refuses to run unless: the nearest `paper4-E14bench-*` tag is reachable from HEAD; `e14_bench.py` and this protocol are identical to that tag; the frozen files of E14 are identical to the E14 tag (`e14.py` gate); the working tree is clean; the signature line of this protocol is filled; the device is CUDA; no other `e14.py` process is running on the machine (the campaign is suspended). The report `paper4/runs/e14_bench.json` is created with **exclusive creation** before the first launch (a second driver cannot pass that point); the worker (`job`) runs only when launched by the active driver, which passes a one-time token in the environment equal to the one the report holds during the trial (removed at the end).

## Output

`paper4/runs/e14_bench.json`: times per job and per phase, T_seq, T_par, G, the projection to the campaign cadence (G_cal), seconds per update and per validation per phase, memory peaks, the reproducibility verdict with the identities per job and the full fingerprints, the `nvidia-smi` samples, hours consumed, environment, tag, time. Committed with `git add -f`; its fingerprint goes into the collegial decision on the campaign.

## Deviations and dated notes

None.
