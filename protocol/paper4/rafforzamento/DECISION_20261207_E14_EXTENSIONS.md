# Decision note — E14: group extensions and final fits authorised, sequential execution, new calendar ceiling

Date 2026-12-07 · collegial decisions at 08:41 (benchmark authorised) and 09:50 (extensions and finals authorised, option 1) — De Vito, Palomba, Ferrucci, written exchange, no minutes · written by the coordination role · status: block authorisation under P4R rev. 1 (ceiling subject to block authorisations, no automatic transfer); no deviation from the pre-registered rules of E14.md.

## Facts

1. **Development phase complete** (tag `paper4-E14-20261124`, grid C1 + C2): 60 cells, 120 fits, 2026-11-24 → 2026-12-07, ≈ 2.55 h per fit of 12 000 updates measured in the campaign (benchmark estimate 2.8 h). 14 cells do not pass the adequacy rule at 12 000 (minimum at the cap or last improvement > 0.5 %): madrid_s0_full_S1, madrid_s1_nodyn_S1, madrid_s4_full_S1, madrid_s4_nodyn_S1, london_s0_full_S0, london_s1_full_S0, london_s2_full_S1, london_s2_nodyn_S1, melbourne_s1_nodyn_S1, melbourne_s2_nodyn_S1, melbourne_s3_full_S0, melbourne_s3_full_S1, melbourne_s4_full_S0, melbourne_s4_full_S1 (10 of 14 are S1 cells — an observation, not a reading). The pre-registered extension rule (as E13B) extends **by group** (city × cell type), all five seeds to 24 000 updates, grid C1 + C2, reproduction of the 12 000 stretch verified: **8 groups** — madrid full S1, madrid nodyn S1, london full S0, london full S1, london nodyn S1, melbourne full S0, melbourne full S1, melbourne nodyn S1 — 40 cells, 80 fits.
2. **Cost at the measured pace**: extensions ≈ 80 × 5.1 h ≈ 408 h; finals 40 cells at 24 000 (≈ 204 h) + 20 at 12 000 (≈ 51 h) ≈ 255 h; ≈ **663 h** more, sequential. The budget decision of 2026-11-24 (H_cal 650 h) counted 180 fits without extensions.
3. **Concurrent benchmark** (`E14bench.md`, signed 08:55, deposited 08:59, tag `paper4-E14bench-20261207`, report `e14_bench.json` `da2084344926d513`, 0.7 h): two fits run concurrently each take 2.15× the sequential time (0.82 → 1.77 s per update net, 14.6 → 31.8 s per validation pass); G = 0.908, G_cal = 0.900 at the campaign cadence (a concurrent pair 6.11 h against 5.5 h for two sequential fits); trajectories identical to the bit between the two phases (losses, validation MAE, parameters). **Concurrency yields no gain**: the GPU is saturated by one fit. Sequential execution is the only mode.

## Decision (09:50)

Option 1: **the group extensions of the 8 groups and the 60 final fits are authorised, in sequence**, under the pre-registered rules of E14.md (extension to 24 000, reproduction verified, feasibility limit after one extension, finals at the group cap with stream 6, lock, test, analysis). Nothing in the design, the contrasts, U_max or the grid changes.

**Calendar ceiling of E14 on the Spark**, counted from the budget decision of 2026-11-24 19:57, including everything: consumed so far ≈ 310 h (development ≈ 306 h; C0.2 ≈ 1.9 h; sensitivity diagnostic and benchmark ≈ 1.5 h); to come ≈ 663 h (extensions and finals) + test and analysis ≈ 1 h; reserve 20 % of what is to come ≈ 133 h → **ceiling 1 110 h** (≈ 46 days of Spark in all, ≈ 28 more from today). The 663 h are an estimate from measured unit times, not a guarantee; the reserve covers the discrepancy; beyond the ceiling the collegial body is informed before any further fit.

## Procedure

- Extensions launched with `e14.py extend --city C --arm A --regime R` for the 8 groups in sequence (one `nohup` chain), log `paper4/runs/e14_extend.log`; an interruption is resumed by relaunching (`extend` resumes from the usable seeds; a completed group is refused by the gate, harmless).
- Then `adequacy` → `campaign --phase final` → `adequacy` (lock) → commit of the lock → `test` → `analysis` (provisional; the F2 band belongs to the campaign-wide analysis).
- Spark hours are read from the logs and recorded in the closure note of E14 against this ceiling.
