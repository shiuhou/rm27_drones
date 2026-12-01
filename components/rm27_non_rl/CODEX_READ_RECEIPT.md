# CODEX_READ_RECEIPT — RM27 Non-RL Research-to-Code Handoff v2

This receipt records work actually executed in the local dirty workspace. The “5060” filename is historical; no RL work was performed. The requested abbreviated `sources/Paper_To_Code` resolves to the supplied `sources/RM27_Paper_To_Code_Transfer` directory. No claim is made that every file in a ZIP was read.

## Sources physically opened

|File|SHA-256|Actual read scope / source location|Transfer and exclusion|
|---|---|---|---|
| `/home/shiuhou/rm27_research_inputs/handoff_v2/README_FIRST.md` | `98420758af582aeeaf3aec67d3e5e32ffb58f449c74fb07bb02447c685d71a28` | Full; authorization and superseded Round2 task boundary | Task contract; no automatic native budget |
| `/home/shiuhou/rm27_research_inputs/handoff_v2/CURRENT_DECISION.md` | `905c8799b67cd700c99fd48bfc69a20cc3ed16cea6a2a8fe183e64ecd00c0b88` | Full; D precheck versus native distinction; R8 USER-REPORT only | Do not rerun D or RL |
| `/home/shiuhou/rm27_research_inputs/handoff_v2/CODEX_5060_V2.md` | `96e4f0a5f63a34f0903b3311f97e7a23300c3bcdcc7d20541fa1db0d3dbd23ba` | Full; Non-RL isolated single candidate/offline authorization | Preserve controller and all gates |
| `/home/shiuhou/rm27_research_inputs/handoff_v2/sources/RM27_Paper_To_Code_Transfer/NONRL_FASTPERCH_TRANSFER.md` | `04923dae6f5ef5c59a935e36959c8f97d8fc6c78a892d975265edb14c339700a` | Terminal transform, source mapping, penalties, validator and transfer sections | Use bounded terminal tangent freedom; no GPL optimizer port |
| `/home/shiuhou/rm27_research_inputs/handoff_v2/sources/RM27_Paper_To_Code_Transfer/TRANSFER_DECISION.md` | `3d1f688b6ee80b4665f174e5881e2353cc0bfd70effa0b3473b86141d984492f` | Fast-Perching sections 2–3; RL material contextual only | Independent admission rather than solver success |
| `/home/shiuhou/rm27_research_inputs/handoff_v2/sources/RM27_Independent_Research_Round1/independent_architecture/model_based/MODEL_BASED_REVIEW.md` | `3d6e6efdf66baf7f9f941f514bc1676b85d2f1303cf064143e8bec993802018b` | Full model-based review | Contact-state freedom and tracking/actuator limits; claims require local validation |
| `/home/shiuhou/rm27_research_inputs/handoff_v2/sources/RM27_Independent_Research_Round1/independent_architecture/recovery/RECOVERY_RESEARCH.md` | `02ce3f11349585cc5406bdeaf20ea05dd055e95706a642b1844cbadb9ec8ca23` | Full recovery review | Separate impact clearance, estimator prerequisites and recovery; no imported success claims |
| `/home/shiuhou/rm27_research_inputs/handoff_v2/sources/RM27_ROUND2_REVIEW/RM27_ROUND2_ARCHITECTURE_DECISION.md` | `49fe677c0e9ca1b2fc942a4a4d52509795da491c72accc26c8c4025d0dcc1280` | Architecture/source/recovery sections; old task commands superseded | Responsibility boundaries, not evidence of local task success |
| `/home/shiuhou/rm27_research_inputs/handoff_v2/sources/REPORT.md` | `b695a7f251b37d358379cc9d21c243a0a0d71e6c8b3ca28b52e10223547ae0d9` | Lines 1–30 ONLY; remainder UNREAD in this execution | Overview, not primary evidence |
| `/home/shiuhou/rm27_research_inputs/handoff_v2/sources/RM27_Paper_To_Code_Transfer/evidence/Fast_Perching_evidence/fast_perching/upstream/src/traj_opt/src/traj_opt_perching.cc` | `6040276c79b48b8e4f53ea8762fa0f4e5d8d127ae7db50be88d1d3820bee1b4e` | d4c0a7e66d9fa9939171b01b96fb4a4fb7cb577b: 85–184 forwardTailV/objective; 294–340 generate_traj; 448–492 penalties; 691–780 collision gradient; 833–850 feasibleCheck | Mathematical terminal velocity freedom; reject limited feasibleCheck as safety certificate |
| `/home/shiuhou/rm27_research_inputs/handoff_v2/sources/RM27_Paper_To_Code_Transfer/evidence/Fast_Perching_evidence/fast_perching/upstream/src/traj_opt/include/traj_opt/minco.hpp` | `f10f7b87c7ce2d8394ab60607ff82abff75cecf5a0dcfa864be3ff82fa413a96` | Same commit: 483–520, 582–650 generate, 690–746 snap cost/gradient | Understand endpoint-to-polynomial mapping; reuse RM27 septic, do not port MINCO |
| `/tmp/rm27_handoff_v2_upstream/generate_solver.m` | `f6ddada21ef0234dfed9bba3bdf8efe00af13cb071544c57cc79bfe1658f1d9e` | 05307561a69b58b72ccb35ffb801327bc20d3206: 5–58,107–177 state/dynamics/limits | 17-state p/q/v/omega/rotor thrust; input thrust derivatives, not RM27 first-order lag |
| `/tmp/rm27_handoff_v2_upstream/perch_recovery_planner.cpp` | `12e9730f5f702e763f9774954a9727921ceadf0700f3ca613c3d94708c39e8fc` | Same commit: 350–405 perching-to-recovery integration and state transfer | Preserve full boundary state; no physical impact impulse; do not copy radius reduction/collision-loop issue |
| `/tmp/rm27_handoff_v2_upstream/powerline_README.md` | `b88015f13020426caf8c2d758ae6513a59764e6855c4cca1a6bc9f5496c3429c` | Full official README at same pinned commit | Source provenance and MIT license; solver not compiled or executed here |
| `/tmp/rm27_handoff_v2_upstream/RAL22_Paneque.pdf` | `83c366783d9d6f29501c5140c8d151040921824d14d67cc30111659b2c6a9689` | Original paper abstract, III, V-B, VI setup/limitations (pp.1–3,5–6; web extracted lines 778–858) | Continuous approach/recovery with rotor states; experiments target positioning, not physical impact recovery; optical state tracking |

Fast-Perching official pinned raw core was independently downloaded and compared with the bundle: byte-identical, SHA-256 `6040276c79b48b8e4f53ea8762fa0f4e5d8d127ae7db50be88d1d3820bee1b4e`. GPL-3.0 source stays in the research input; no optimizer source or line-by-line translation was copied. Powerline source remains outside RM27 in `/tmp/rm27_handoff_v2_upstream`; official repository `grvcPerception/pa_powerline_perching`, commit `05307561a69b58b72ccb35ffb801327bc20d3206`. Source paths are `solver_generation/generate_solver.m` and `solver_interface/src/perch_recovery_planner.cpp`. Paper URL: https://rpg.ifi.uzh.ch/docs/RAL22_Paneque.pdf . No upstream solver was built or benchmarked during this task.

The method transferred is `v_T = v_platform - v_normal*n + V*eta`, with independently admissible tangent velocity, while required contact geometry and normal speed stay fixed. Upstream also permits thrust/duration freedom; this experiment deliberately does not unlock them. MINCO mapping and sampled soft penalties explain why optimizer success and trajectory admission must be distinct. The inspected collision cost/gradient uses inconsistent normalized-distance/offset factors; no fresh finite-difference reproduction was run here, and this defect is not used to explain RM27 failures.

Powerline V-B passes a continuous integrated terminal state into recovery; its experiments explicitly focus on positioning and return to safety rather than a perching mechanism. It cannot validate RM27 impact impulses, contact friction or secondary collision. Its thrust-rate dynamics are not silently substituted for RM27 motor response.

**UNREAD / evidence limits:** Fast-Perching original PDF was not reopened in this execution; mathematical claims above were checked against actual official code and the transfer document. REFLEX, ARQ, reachability and other recovery papers were considered through Round1 review only, not their original source this turn. R8 local raw artifacts and `ASM2_R8_USER_REPORT.md` were not audited; R8 figures in CURRENT_DECISION remain USER-REPORT. Round1 REPORT beyond line 30 and unrelated RL transfer work remain UNREAD. No imported paper success rate is an RM27 result.

## Local implementation and original evidence

Parent/Non-RL HEAD `f3048e78f5c413424e252c764a47631b3ad495c4`; shared Sim HEAD `882144079c14e6e46b93e29a035bbe1086536dc1`. Both have inherited local changes; HEAD alone does not identify the evaluated code. `registration.json` records actual dirty source/config bytes. Existing four logging lines in `asm2_integrated.py` and prior test/document edits were preserved; this task did not modify the production controller.

|Local item|SHA-256|
|---|---|
| `rm27_non_rl/terminal_selection.py` | `db4a152a2f4350907ae040d3653253f99eb0989b3e0d9b5a14187e20bed0c816` |
| `configs/asm2_flexible_terminal_offline.json` | `9def0be8a75b54b2e18ddeba3e29256e31e7131c3e9ff6a7e6fcbd223da4a9a7` |
| `tests/test_asm2_contact.py` | `e55504f362f5f995d966f0dc08f52bd5a48033c825f413f3f68c378b04176e02` |
| `.agents/runs/asm2_handover/terminal_selection_v2.py` | `f28ceaad1ee6ca4f280c562519b9a67c5d964be21fdb35ef4877ac92383a607f` |
| `artifacts/asm2_handover/handoff_v2_terminal_e_03/registration.json` | `3856f6bbe0c06027091dc20ca39779db4c20e719cb63da7883531f847e32ee7f` |
| `artifacts/asm2_handover/handoff_v2_terminal_e_03/results.json` | `96aec9557b5d9826a1bdd676f95972ddeb7903f80f9afa3e4d7997b8b3ffbe27` |
| `artifacts/asm2_handover/handoff_v2_terminal_e_03/history_audit.json` | `4932d508a001101b2a3700e5e24f2b3a71f04f07680a7deb7f97064f6893b0eb` |

|Raw evidence inspected|Verified result|Relation to handoff/older review|
|---|---|---|
|`straight_contact_r33_nominal_a` and `_b`: summary, contacts, trace.gz, trajectory.npz; actual commands, estimates, rotor states and integration arrays|Both first touch 1.8426 s, rear legal pad, qualified, no forbidden contact before termination; no qualified separation/hold/recovery. A/B stop 2.0564/2.0676 s on envelope. 379 equal saved physical-prefix states before first different saved state.|Qualified contact is not whole-task success. Native stop can fall between 5 ms trace samples.|
|`r33_clearance_transition_01/screening.json`|12 useful leveling opportunities rejected by unchanged estimated 5 mm gate; no C native run|C closed, not rerun. Model forecast is not physical recovery.|
|`r33_terminal_state_01/decision.json` plus saved preflight records and registration|D 40→80 ms alignment: +0.975248/+0.504069/+0.680768 m/s² versus +0.01; no new native, original 0/4 allocation unconsumed|Confirms CURRENT_DECISION, replaces historical user-report with local raw verification. Precheck failure is not observed physical failure.|
|`handoff_v2_terminal_e_03/history_audit.json`|Read-only consolidated raw-event audit; all 280 protected historical files unchanged|Does not replace or overwrite source experiments.|
|`handoff_v2_terminal_e_03/reference_0.12.json` versus A summary proposal.reference|All 12 fields exactly equal, including full coefficients, forward/vertical segments and preview|Baseline reconstruction is matched, without native rerun.|

Runtime inputs are the archived synthetic IMU/external-measurement estimator, timestamp 0.76 s propagated to 0.82 s, registered target geometry, and command-derived motor activation. Recorded truth/actual motors are opened only by the separate historical audit. Native stepping, plant truth reads and integrated runtime are explicitly disabled in the candidate evaluator. Geometry queries do not integrate dynamics. M3 has no calibrated covariance here; source/validity labels do not create confidence or genuine VIO evidence.

## Research decision: exactly one isolated E candidate

- **Confirmed bottleneck:** A/B achieve first contact but breach the original speed envelope before clean recovery. C does not obtain early clearance; D's longer alignment conflicts with existing precontact deceleration. These are separate evidence, not proof that all terminal-state optimization is impossible.
- **Transferred mechanism:** select one bounded terminal tangent velocity in the existing septic/profile planner. Original A=0.12 m/s; preregistered E choices=0.08 and 0.04 m/s. Same two profiles, six maximum profile attempts; no time/thrust/attitude search or coefficient refit.
- **Exact module:** `rm27_non_rl/terminal_selection.py`; offline caller `.agents/runs/asm2_handover/terminal_selection_v2.py`; configuration `configs/asm2_flexible_terminal_offline.json`. No FlightRuntime/controller hook is installed.
- **Independent validation:** finite-difference reference rates, all pad point velocities including rotation, finite edges, first-plane crossing/root and airframe order, nominal motor lag/limits, unchanged speed/position bounds, plus geometry-only full-scene enclosure queries. Independent refers to reference kinematics/geometry checking, not an independently implemented motor controller.
- **Protected:** original controller/estimator/CTBR/motor response, native physics and scorer, 5 mm estimated clearance, 0.95 m/s speed, original position bounds, 8 cm separation and 1 s hold. Full non-smooth impact and post-impact criteria remain UNKNOWN/NOT_RUN. No sampled check is a continuous swept-body proof.
- **Selection rule:** among passing candidates, lower original 40 ms tangent-gravity coast speed squared, then larger footprint stress reserve; require improvement over A passing the same checks. This is a limited screening proxy, not recovered flight. `runtime_adoption=False`, `task_success=False`.
- **Accepted denominators:** one development sensor history, two new terminal choices, two inherited profiles each. Changed choices passed 0/2; A passed 1/1, profile checks passed 1/6. No new independent held-out set; no empirical recovery-rate gain can be computed.
- **Results:** E 0.08/0.04 first-profile acceleration +0.209790/+0.444549 m/s²; both alternative profiles also fail. A passes sampled checking but has only ~0.050 mm precontact hull-plane margin. Final calculation 4.467815 s.
- **GO for isolated implementation:** completed. **NO-GO for Native Validation of this E:** no changed choice survives original admission, no validated proxy gain. This does not establish global physical infeasibility of lower terminal tangent speed.
- **Budget:** zero new authorized native, zero native steps/runs; historical R3.3 remains 2/12. No prior remainder was consumed. No controller change, RL, hardware, commits or pushes.

## Verification and delivery boundaries

Focused tests **37 PASS** (0.77 s), full Non-RL **164 PASS** (4.45 s). Tests cover fixed normal/acceleration conditions under tangent changes, body-to-world rotational contact velocity, sensor-source rejection and explicit no-selection behavior. Full suite includes existing controller/estimator regressions. Shared simulator/M3 was **NOT_RUN this execution**; older results are historical only.

The first software attempt `_01` failed before candidate generation on a list/array type mismatch; `_02` completed but used a coarse crossing endpoint; `_03` corrects that geometric timestamp with root finding. All evidence is preserved. These are recorded implementation repairs with the identical candidate set, not hidden parameter sweeps.

`artifacts/asm2_handover/handoff_v2_terminal_e_03/README.md` contains reproducible commands, evidence limits and the complete **PROPOSED / separately authorized** physical-prefix and event-by-event native comparison protocol. No new contact/recovery GIF exists because no native trajectory was run. Current progress and next decisions live only in active plan §0; this receipt is an immutable execution record, not another task list.
