# O9 terminal speed qualification on the O7 prefix

**Date:** 2026-12-06 (Asia/Shanghai)  
**Scope:** private zero-physics, same recorded O7 PX4 estimator/issued-command
prefix.  
**Run root:** `components/rm27_non_rl/.agents/runs/o9_terminal_speed_qualification_01/`

O8 showed that the split scene worker could meet the 30 ms query deadline, but
the O7 terminal reference was rejected by the unchanged speed reserve. O9 tested
the smallest useful terminal-only comparison before changing the parent/entry
planner. Every case used a fresh registration, the same O7 batch and source
identity, the same scene sampling/collision predicates, the same recovery
construction and the same 30 ms deadline. Each registration allowed two queries;
the aggregate was 5 contexts, 10 queries, 10 C3/C4/C5 constructions each, zero
physics, zero native launches and zero nonlinear solver calls.

The saved O7 prefix and source inputs remained unchanged for every case. All
outputs report `COMPLETED_DIAGNOSTIC`, `sources_unchanged=true`,
`inputs_unchanged=true`, no dispatch and authority false. The split worker kept
every query under 30 ms.

| case | terminal change | query wall ms | peak terminal speed | physical/family | other limiting gate |
|---|---|---:|---:|:---:|---|
| `a15_t112` | normal acceleration 1.5 m/s², duration 1.12 s | 28.873 / 27.202 | 0.841512 m/s | FAIL | none; recovery scene and inverse gates pass |
| `a15_t120` | normal acceleration 1.5 m/s², duration 1.20 s | 28.193 / 26.842 | 0.844830 m/s | FAIL | none; recovery scene and inverse gates pass |
| `a05_t115` | normal acceleration 0.5 m/s², duration 1.15 s | 28.279 / 26.247 | 0.837818 m/s | FAIL | full inverse rate and recovery scene fail (`PREDICTED_BODY_OR_EARLY_CONTACT`) |
| `a10_t115` | normal acceleration 1.0 m/s², duration 1.15 s | 29.093 / 26.005 | 0.844097 m/s | FAIL | recovery scene fails (`PREDICTED_BODY_OR_EARLY_CONTACT`) |
| `a15_base_t115` | normal acceleration 1.5 m/s², base depth/speed/slope profile | 26.014 / 26.208 | 0.894716 m/s | FAIL | none; recovery scene and inverse gates pass |

The unchanged physical reserve is `0.85 × 0.95 = 0.8075 m/s`. The two shorter
duration cases did not reach it. Lowering normal acceleration reduced the peak
only slightly and changed the recovery trajectory enough to trigger early
predicted contact or rate rejection. Restoring the source config's existing
terminal profile (`0.5 mm` depth, `0.065 m/s` normal speed and `0.08 m/s` slope
speed) made the speed worse, so the O7 private `3 mm/0.1 m/s/zero-slope`
profile is not the sole cause of the reserve failure.

The comparison rules out a terminal-only shortcut on this state: duration,
normal acceleration and the registered endpoint profile cannot be tuned
independently to meet the existing physical and recovery gates. It does not
prove that a coordinated parent/entry plan is impossible. The next candidate
should reduce the state-conditioned entry/parent forward speed while feeding
the resulting terminal state into the same C3/C4/C5 and recovery screens. No
native proposal is justified until that fresh zero-physics query passes all
preserved gates.
