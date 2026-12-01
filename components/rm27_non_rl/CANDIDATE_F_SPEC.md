# Candidate F — fixed-time coupled deceleration and terminal selection

## Falsifiable question

Can two intermediate longitudinal boundary changes make a lower terminal slope velocity feasible, under the original A geometry, normal terminal conditions, timing, controller and gates? This is an isolated offline finite search, not an online optimizer or a new recovery controller.

## Preregistered parameterization

Use A's first (passing) offset profile only, `offset_-0.008`. Keep its 1.0504479484065303 s total duration, 0.04 s aligned tail and 0.332028151541377 s second braking segment. Keep all vertical waypoint parameters, forward waypoint acceleration/jerk, terminal normal speed/depth/acceleration and surface alignment unchanged.

- Terminal tangent: **0.08, 0.04 m/s**.
- Add to the existing forward midpoint position: **−0.012, −0.008, −0.004, 0, +0.004, +0.008, +0.012 m**.
- Add to the existing forward midpoint velocity: **−0.06, −0.04, −0.02, 0, +0.02, +0.04, +0.06 m/s**.
- Cartesian grid: **98 new candidates**, deterministic order as listed. No adaptive additions, optimizer iterations, additional profile search, duration changes or further candidates.

These position and velocity changes alter how displacement and deceleration are distributed between the two existing seventh-order segments. They share exactly the same intermediate p/v/a/j, preserving C3 segment continuity. The centimeter/centimeter-per-second bounds are a bounded local hypothesis, not an inferred feasible region. The automatic intermediate values in `coordinate_braking` still depend on terminal velocity; deltas are added to the original configured waypoint correction, not to a GT state.

## Admission and objective

Generate the raw reference with existing `Septic`, `Reference` and `coordinate_braking`. Call the unchanged original `plan_reference` for admission; preserve its earliest rejection. Independently inspect every raw candidate at ≤1 ms, even when original precheck rejects it. Compare COM and pad-point velocities including rotational velocity; record forward acceleration/reacceleration, speed/rates, thrust/rotor feasibility, finite edges, precontact body ordering, plane clearance and phase continuity.

Use the exact frozen A configuration for limits: +0.01 m/s² forward acceleration, 0.001 m/s sampled reacceleration, original reference speed/tilt margins, motor/rate limits, finite plate geometry and contact limits. Full task speed 0.95 m/s, estimated release clearance 5 mm, 8 cm separation, one-second hold and position limits remain unchanged. A passing surrogate never establishes the latter post-impact conditions.

Only candidates passing original admission, independent sampled checks, initial/terminal boundary preservation and C3 continuity (numerical tolerance 1e−8) proceed to the existing 5 ms full-scene enclosure check. Report plane clearance over the full nominal reference separately from precontact clearance and whole-scene certification. The nominal tail is not a post-impact physical trajectory. Geometry sampling cannot prove continuous swept clearance.

Rank fully passing choices by lower existing 40 ms gravity-coast speed squared, then larger original footprint stress reserve, then smaller normalized position/velocity change. Require a lower coast score than frozen A. A's reference and E's failed results are read-only controls; do not rerun A/E experiments. No contact impulse, friction, estimator transition or closed-loop recovery is predicted by this score.

## Budget, data and stopping

Maximum 98 candidates, 600 s total evaluation wall time, 30 s per candidate; deadlines checked at calculation/query boundaries and overruns classified TIMEOUT, never accepted. Generation and evaluation use one archived synthetic-sensor handover and command-derived motor history, same as E. Preserve estimator timestamp/source and no calibrated confidence claim. No held-out tuning.

All evaluated candidates retain parameters, generated reference, every available measurement, exact original rejection and independent failures. Uncomputed fields are explicitly NOT_RUN or unavailable, never zero. Protect all A/B/C/D/E artifacts and production source hashes before evaluation. Disable native stepping/runtime truth access during evaluation. Native budget **0**. No commits/pushes.

Stop at Offline Go/No-Go. Only a passing, improved choice warrants `CANDIDATE_F_NATIVE_PROPOSAL.md`; that document would request a separately authorized matched physical experiment, not authorize one. If none pass, report which path constraints fail within this finite family; do not claim global physical infeasibility or enlarge the search.
