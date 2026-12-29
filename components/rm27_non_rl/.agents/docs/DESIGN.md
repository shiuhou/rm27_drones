# RM27 Non-RL — DESIGN

[FieldRoute](../../../../rm27/experiments/vision_lab/field_route.py) 由主倉組合任務，使用本組 [接觸控制](../../rm27_non_rl/asm2_contact_control.py)。[證據讀取](../../rm27_non_rl/sensor_mission/assets.py) 僅在解析登記資產時需要原始工作樹。

## Terminal integration with Onboard

The first physical-trial staging leaves upstream navigation with Onboard.
Reuse the state-conditioned terminal search and actual-adoption checks rather
than the legacy nominal-start fallback. The integration boundary needs the
current acquired vehicle/plate state, explicit frame/clock/epoch, predecessor
reference and control history; unknown quantities remain unavailable. A passive
conversion or planning diagnostic does not grant execution authority.

The current direct simulation tracker produces RateThrust plus rotor forces.
Onboard's active flight link currently sends local-NED position/yaw targets;
the PX4 component has a separate RateThrust packet adapter. These are separate
implementation/evidence paths until composed and checked with the actual lower
control loop. Preserve the G0 noncontact registration and local-contact isolation.
The first-trial acceptance is defined in SPEC; complete recovery remains a
separate capability with its existing gates.

## Initial moving-reference selection

Initial inverse-arrival candidates must satisfy both existing dynamic feasibility
and successor-reference support before selection. A candidate passing dynamics
but lacking enough time for a subsequent query must not hide a later candidate
that satisfies both. The selected reference still passes the original final
support and scene checks. This fixes initial selection only; rejected terminal
handover still requires a separately validated timely brake or successor.

## Rejected terminal and finite navigation time

A rejected local terminal application schedules a fresh query on the next
control tick. A query without a pending successor does the same when the parent
cannot support the normal next query. Each query keeps the original wall budget;
no checked brake, predicted state or authority is carried into a later query.
When the parent cannot support braking after the next normal query period, a
qualified current-query brake receives the existing 10 ms dispatch reserve even
if terminal tracking appears ready. Actual adoption checks remain mandatory.
A terminal lacking time for a rejection and fresh brake is replaced by this
query's qualified brake when one exists; lack of a qualified brake does not
manufacture an additional terminal admissibility gate. These are finite-domain
and scheduling checks, not a physical guarantee of safe exit.

`green_guidance.contact_feedback.forward_speed_request_m_s` optionally requests
an absolute forward navigation speed within the original moving minimum, approach
cap and flight maximum. Without it, the measured-speed/cap behavior is unchanged.
The original contact diagnostic's SLOW action overrides acceleration for both
full and half correction proposals. Observation, current-distance duration seed,
motor history and all independent generation/adoption checks remain unchanged.

## Shared contact outcome profile

`asm2_integrated.run` consumes Sim's `ContactScorer.policy`; selection is the
explicit configuration key `contact_outcome_profile`. Legacy is the default.
With `rm27.contact_outcome.v1`, raw `secondary_contact` and `contacts.json`
remain diagnostic evidence, while `contact_safety_blocked` and `forbidden`
reflect the chosen policy. All four decisions (first contact, recovery,
continuation safety, final success) use that policy. The new-profile recovery
hold uses native interval extrema, estimate freshness and actual no-contact
dwell; a subsequent target touch restarts hold. Existing numeric gates remain.
No scorer state is sent to FlightRuntime or PostRecoveryContinuation: the
controller still starts motion from its own acquired estimate and readiness.
The summary's `legacy_recovery` key is retained for schema compatibility and
means the first recovery stage under the explicitly recorded profile.

## Scheduled recovery through the existing tracker

`ApproachTracker` accepts `approach_position_gain_per_s2` and
`approach_velocity_gain_per_s`, defaulting to 6 and 4. These are desired-force
feedback gains on the acquired estimate, not estimator confidence or a state
correction. Existing vertical/horizontal force limits and motor/rate checks apply.

The optional `recovery_controller=approach_tracker` uses that same tracker,
reference-rate history and command-derived rotor activation for scheduled,
incremental, clearance-limited recovery. `LocalRecoveryReference` represents the
current selected p/v/a/j and its one-tick Taylor continuation. It is not a global
recovery trajectory or a future-clearance certificate. Recovery explicitly uses
6/4 translation gains, matching the force direction checked by the clearance
selector. Its returned motors are issued directly, with no second allocator or
motor inverse. The default `feedback` executor retains its existing behavior.
The direct option requires scheduled separation, incremental clearance recovery
and motor lead, and refuses impact-event or invalid-estimate branches whose
capability has not been qualified. Reference scheduling is not contact detection.

`scheduled_recovery_retreat_speed_m_s` selects a nonnegative desired retreat
velocity scale, default .30 m/s, within the existing scheduled recovery time
profile. It does not change initial normal release, climb target, timing,
clearance selection, stable-hold or envelope criteria. A smaller target reduces
sustained outgoing displacement; it is not adaptive braking from a certified
remaining-space bound. Event-only recovery retains its existing target. The
legacy `asm2_recoverability.native_forecast` uses the old executor/defaults and
must not qualify this optional controller without adaptation.

## N1 integration boundary

The optional `initial_alignment` command-model path reconstructs body-Z force
from the complete actually issued motor-command log, declared initial hover
activation, mass and first-order motor response. It combines this model with
measured gyro and delivered external velocity for the initial frame registration;
the original measured-accelerometer excitation and residual checks remain hard
requirements. Reconstructed force is explicitly identified separately from IMU
measurements. This is a contact-free, thrust-only model assumption, with no
calibrated covariance or demonstrated wind/model-error tolerance. It does not
use native motor telemetry, a known true attitude or an airborne state reset.
The current straight-flight option first attempts registration at 0.88 s, after
the existing pitch pulse and nominal actuator/measurement settling. Initial
registration is installed once; subsequent M3 propagation remains unchanged.

The optional `gyro_filter_phase_lead` output model takes declared gyro sample
rate and internal/software Butterworth cutoffs. It computes their DC group
delay from the original filter coefficients, then advances published attitude
by `R_core Exp(delay * gyro)` and rate by a causal acquisition-time difference.
It preserves the complementary core's position/velocity, initial registration,
raw acquisition/delivery timestamps, epoch and unavailable covariance. Corrected
channels identify reconstruction and their represented time; they are not fresh
measurements or a trust upgrade. Nanosecond clock semantics, consecutive valid
delivered gyro samples and epoch barriers prevent future/gapped samples from
forming the derivative. This is a low-frequency model approximation: derivative
noise and post-impact discontinuities remain limitations, and no filter delay
is fitted to simulator truth. Its synthetic filter metadata must match the
registered producer configuration.

N1 extends the existing SensorEstimator → FlightRuntime → GreenGuidance /
AutonomousGuidance → polynomial planner → ApproachTracker → recovery path.
It does not introduce another planner, estimator or recovery controller.
Guidance requests are desired motion, not measurements. The planner returns
ACCEPT, a checked ADJUST reference with its constraint deficit, or ABORT;
guidance keeps controlling until an acknowledged reference becomes effective.
An unavailable safe motion remains a failure, not an invented hover command.

| Owner | N1 responsibility |
|---|---|
| Parent integration / `rm27_exchange` | Six shared contract meanings, schemas, model/frame/clock registrations, Snapshot admission, authority protocol and scenario-family identity |
| Navigation / estimation producer | Active mapped-marker approach; acquired/delivered/state times, estimator epoch, quality and raw command history; explicit marker-to-plate registration |
| Non-RL | State-conditioned handover selection, bounded terminal-state/duration search, guidance feedback, reference tracking and existing recovery integration |
| Shared Sim | Canonical plant, actuator/sensor generation, full collision assets, independent contact/evaluation and recorded-state replay |
| RL | Separate consumer and research method; no N1 dependency on remote access, shared trainer, demonstrations or new RL implementation |

The research report's three conceptual interfaces map to the existing six
contracts: Target/State uses State + Geometry; Navigation/Handover uses State +
Control + Feasibility; Physics/Evaluation uses Dynamics + Geometry + Control +
Evaluation + Feasibility. Reuse the parent
[G0 application envelope](../../../../.agents/docs/G0_HANDOVER.md),
[Phase 4 registrations](../../../../.agents/docs/PHASE4_OFFLINE.md) and
[schema bundle](../../../../contracts/v0.1.0/README.md). No parallel contracts,
ROS message definitions or alternate quaternion conventions are introduced.
The registered boundary is NED/FRD, Hamilton `[w,x,y,z]`; native world/FLU
conversion preserves the declared origin, clock and COM registration.

The optional N1-A `NonRLHandoverGate` connects G0 to the actual
FlightRuntime → GreenGuidance → ApproachTracker path. The receiver-owned
`LIVE_SIM_ESTIMATED` registration permits only named `NONCONTACT_DEVELOPMENT_ONLY`
runs. It preserves `trusted=false`, unknown covariance and the separate
`RECORDED_SIM_ESTIMATED` restrictions; neither profile qualifies deployment.
The gate prepares the existing Snapshot/protocol at query time, validates the
current estimate and immutable reference at dispatch, and projects that estimate
through the registered inverse adapter for the same control tick. Subsequent
ticks use the continuous estimator with source/epoch/freshness/reference/lease
guards, without refreshing old Snapshot measurement timestamps.

The existing 30 ms whole-query deadline includes admission/protocol work.
Successful structural schema checks are cached by exact content only; freshness,
authority and reference checks always rerun. A prepared/ACKed reservation can be
cancelled before its effective time. A committed transfer cannot be silently
rolled back. On explicit ABORT, the predecessor can execute an independently
checked existing braking reference while its state inputs and authority remain
valid. This is not a fallback for arbitrary estimator loss or expired ownership.
The present gate handles one non-contact transfer, not multi-stage replacement
or recovery authority. Those paths require their own integration evidence.

Estimator, tracker, rotor history and physical state are preserved throughout.
Motor activation is estimated from the declared initial hover, complete issued
command prefix and existing one-pole motor model; hidden `data.act` is diagnostic
truth, never a substituted estimate. Prefix hashes bind the retained raw commands
without repeatedly serializing the entire history inside the planning deadline.
New runs originate their actual authority leases; historical unknown leases are
not backfilled. A partial Snapshot still cannot certify an exact physical
branching state, and model-supported actuator estimates remain unmeasured and
uncalibrated. The default runtime without this optional gate remains available.

For isolated noncontact navigation diagnostics, the calibrated default runtime
can run without that gate; this does not validate repeated G0 authority transfer.
A fixture may retain normal terminal evaluation while vetoing terminal output,
because switching `allow_terminal` off also requests immediate braking in the
existing guidance. Use strict noncontact scene queries and the existing marker
standoff as an evaluator stop. The fixture must preserve original proposals,
record actual loaded overlay identities separately from automatic live-source
snapshots, and classify any collision, unsupported successor or timeout as a
failure. Such a fixture does not alter the production planner or qualification.

N1-B evaluates a preregistered finite set of reachable handover opportunities
and terminal durations through generation, endpoint, dynamics/motor, full-body
geometry, recovery-margin, freshness and deadline checks. Each stage retains
its own verdict, deficit and provenance. Preserve the existing control/query/
application timing and reference-parent continuity checks. Recovery screening
is a named prediction with declared assumptions, distinct from executed recovery;
bounded offline native forecasts do not belong in every 30 ms planning cycle.
Temporal geometry samples remain `SAMPLED_ONLY`; they do not silently meet D4's
continuous coverage requirement or D2's canonical four-Q qualification.

The experimental opt-in `green_guidance.state_conditioned` path reuses those
components through `state_conditioned.py`. It seeds the original seventh-order
family with the predicted delivered estimate's p/v and the parent reference's
nonzero a/j. A bounded descriptor ranking selects at most nine lead/duration/
surface-offset combinations before actual generation. Fixed-alignment feedback tries
shorter durations at each lead first, so a rejected long seed does not spend
the independent screen/authority budget first. Alignment-selection configurations
retain their existing pre-entry and expanded descriptor order. Full sampled screening,
observed parent residual allowance and original geometry/continuity gates remain.
The planner's algebraic middle-speed descriptor is only a ranking heuristic:
nonpositive speed deficit does not certify the blended acceleration path.

An additional experimental opt-in, `green_guidance.contact_feedback.enabled`,
uses `minco_terminal.py` within the same state-conditioned update. Three leads
and at most three clipped durations form the nine-slot grid; the first existing
surface-offset profile stays fixed. A pure NumPy two-piece minimum-snap linear
construction solves internal derivatives. The current parent continues for one
control tick, then supplies the full p/v/a/j boundary at that dynamic departure.
There is no saved C3 coordinate or fixed 5.575 s entrance. Measured parent
tracking residuals and command-derived motor predictions remain separate inputs
to the original qualification checks; continuity does not imply zero error.

`contact_diagnostics.py` preserves rejected constructed curves long enough to
measure complete-reference contact-point translation/rotation, near alignment
and signed finite-board margins. Curves outside the original entry envelope
can inform this bounded diagnostic only; they remain ineligible for adoption.
`approach_feedback.py` turns supported deficits into bounded speed, height,
lateral and duration requests, without reading the old inverse-arrival table.
Valid board coverage requests no extra centering. Unsupported deficits retain
the current measured request instead of automatically demanding more braking.
The existing `guided_arrival` generator and its original checks still decide
whether any requested moving adjustment can be used. A duration hint enters the
next finite grid only while its epoch, parent identity and expiry remain valid.

This opt-in does not grant contact authority. `NonRLHandoverGate` and the checked
noncontact terminal-prefix/brake package retain their existing scope. Deferred
references serialize both their complete actual motion and parent, explicitly
marking the header polynomial as metadata. Diagnostic passes, request changes,
pending references, actual dispatch and physical adoption are distinct events.
Local sensor-driven contact execution is separate from this noncontact G0
transfer. A pending terminal does not prove physical adoption, safe exit or
complete N1-B acceptance; measured evidence belongs to the unique activity plan.

For the contact-feedback opt-in, opportunities are constructed once per query.
The local sensor-driven contact path gives terminal qualification the remaining
work time inside the original 30 ms whole-query deadline, with 1 ms reserved
for final bookkeeping/dispatch. When the parent lacks full successor support,
one original brake is checked first using that query's predicted state and
command-derived activation. A qualified terminal retains priority. The checked
brake is query-local and may be selected through the final bookkeeping window;
no new dynamics/geometry work starts there. Failed or unavailable braking is
reported explicitly and is never an extra terminal-eligibility gate or safe-exit
claim. A supported reference domain is not future clearance certification.
The noncontact-prefix path retains its separate 24 ms terminal allocation and
remaining package/admission budget. Both paths reject whole queries exceeding
30 ms and recheck live parent, epoch, validity, motor history, expiry and original
qualification at application. At most two moving proposals and one brake remain.
For local contact only, if the parent lacks successor support, a query-local
brake qualifies and nonempty historical opportunity tracking margins are all
explicitly false, terminal work ends at 20 ms to retain 10 ms for adjustment and
dispatch. Unknown or passing margins retain the original 29 ms allocation.
These historical margins schedule work; they do not prove new terminals infeasible.

The optional `green_guidance.contact_feedback.alignment_candidates_s` contains
one or two distinct finite positive alignment times. Only after entering the
original terminal box, the finite search orders shortest normalized duration
first, preferred alignment across leads, then the alternate alignment. Pre-entry
ordering and the nine-candidate bound remain. Displaced descriptors are unsearched,
not proven infeasible. The selected alignment follows each candidate through
all original producer/dense/tracking/motor/scene/continuity checks, its
`LocalContactPlan`, live application and online replanning. The whole-query
30 ms veto remains active.
One 5 ms diagnostic may inform requests, but cannot replace the unchanged 1 ms
independent screen or scene/continuity/authority checks. Additional descriptors
outside the entry box are explicitly rejected after one diagnostic. The first
fully qualified feedback descriptor ends that search; legacy ranking still
considers all qualified candidates. No cache bypasses dynamic validity checks.
Moving requests reserve both the current complete blend and the next legal
query/lead/successor blend; actual dynamics and geometry still decide eligibility.

The local-contact `FlightRuntime` online path also uses this same finite family
after initial terminal adoption, before the existing commitment window. Explicit
candidate factories own their requested duration and Direct C3 timing; legacy
remaining-time expansion and weighted blending apply only to the legacy factory.
Terminal-parent opportunities require an explicit local-contact replan request;
they cannot reuse navigation's precomputed opportunities to bypass live scope or
commitment validation. Selection and actual application both check commitment.
The pending local plan retains its parameters and uses the original guidance
application path to recheck timestamps, parent, epoch, expiry, motor history,
dense qualification, scene and continuity. Fixed execution remains available
for the recorded comparisons. Scheduled release follows the currently adopted
preview, never the replaced reference's clock.

Terminal replacements now cap each descriptor by the adopted reference's
remaining time at its proposed application, within the original duration bounds.
Insufficient remaining duration rejects generation; it does not extend the
reference or clip upward to manufacture support. Producer qualification,
selection and actual application reject any reference-end extension. Initial
handover still selects its timing independently; this is a continuation policy,
not a new physical deadline or recovery-reserve guarantee.

The producer contact preview is a sampled crossing. Its adjacent transition
interval is at most the existing control sample; disjointly later intervals are
rejected. Overlapping intervals are ambiguous, and successive overlaps do not
prove exact contact-time invariance, continuous clearance or physical progress.
Only the reference end is strictly nonincreasing. The original episode/recovery/
hold criteria remain. Query records distinguish old/new end and sampled preview,
planned/actual adoption and expiry, including rejected queries' known metadata.
Software qualification cannot certify actual capture or full-cycle recovery.

An analytic PD tracking-error forecast or frozen current force mismatch is a
diagnostic, not calibrated prediction confidence. It cannot silently become a
contact-depth offset. The desired penetrating endpoint is also not a measured
post-impact state: preview-trimmed scene PASS does not certify the post-contact
tail. Outgoing planning must account for sensor-valid state and the unknown
contact reaction, rather than resetting velocity or assuming an instantaneous
free-flight stop within the pad-to-hull geometric lead.

The further experimental opt-in `contact_feedback.moving_splice=
'DIRECT_PARENT_C3'` applies only with contact feedback and state-conditioned
guidance enabled. `arrival_selection.guided_arrival` retains an exact one-tick
parent prefix, then starts the same guidance piece construction from the
parent's full p/v/a/j. Requested endpoint, absolute end and transverse-settling
clock stay unchanged. The observed tracking residual remains with the tracker;
removing weighted-blend cross terms does not predict its disappearance. The
legacy/default and braking references retain their original construction.
Original support-horizon and geometry checks still apply; a longer lifetime can
consume unavailable forward space and must not be mistaken for safe guidance.
The existing two-piece guidance's executable final lateral velocity may differ
from the raw request; this opt-in deliberately preserves that behavior.

The original `adjustment_feasible` and `reference_demand` checkers accept an
optional `diagnostic` sink without changing qualification or control law. It
reports the first short-circuit gate, sampled numerical margin and first
violating sample/interval; downstream checks remain NOT_RUN. A rejected
reference's nominal motor demand is not measured physical saturation.
Long sensor-source forecasts retain acquisition/delivery/represented timestamps
and require new real observations before runtime adoption; passing a numerical
checker with inherited sensor provenance alone does not grant freshness/trust.

`reference_codec.py` restores the executable parent/motion of DeferredReference
and decodes NoncontactPrefix before its inherited header tag. It validates stored
end/departure clocks and preserves missing ancestry as a rejection; planning input
replay no longer imports a historical run decoder.

For the legacy default, when `forward_braking_s` is enabled, the `FORWARD_REACCELERATION`
precheck rejects any sampled forward acceleration above +0.010 m/s² or speed
regain above 0.001 m/s over the entire reference, including the parent splice.
These are historical trajectory-shape restrictions introduced to avoid a second
forward surge; no aircraft physical-acceleration or contact-safety derivation
has been established for those numbers. An early rejection leaves subsequent
speed, motor and contact-geometry checks unevaluated. Independent diagnostics
may report those checks without changing the original decision. Reference
separation into navigation and terminal modules does not require a physical
stop; p/v continuity alone also does not remove a speed dip or rebound.

Purposeful staged motion and reacceleration are permitted. The number of motion
phases, visual smoothness and global speed monotonicity are not independent
mission-success requirements. Moving handover, command/reference continuity,
original contact and safety criteria, separation and stable hold remain required.
Legacy monotonic-profile checks retain their original default behavior.
The explicit `green_guidance.contact_feedback.forward_policy` value
`CONTACT_FEEDBACK_PHYSICAL_GATES` is supported only with enabled contact feedback
and the generated reference's exact MINCO generator/construction identity.
`planning_policy.py` applies the same scope in producer and independent checker;
legacy metrics/failure remain recorded while physical/contact gates stay hard.
The MINCO linear constructor and numerical feedback do not use the old inverse
arrival shape residual; legacy inverse callers retain it. No global threshold is
raised and historical failures are not requalified.

Thresholds must identify whether they constrain mission acceptance, the current
controller implementation, the actuator model, a planning reserve or a preferred
trajectory shape. In particular, the current 96.9 rad/s² reference-acceleration
screen is rate_gain × reference_rate_limit, also used by the controller's
reference-rate slew limiter; it is not an identified aircraft angular-acceleration
maximum. The shared thrust cap and motor lag are hard in the selected simulation
model but explicitly provisional for hardware. Near-window rejection is distinct
from the native loaded-contact scorer at the actual contact interval. See the
[limit-scope review](../../docs/notes/planning_limit_scope.md) for the current
values, implementation sites and proposed scope decisions. The review changes
no executable thresholds or acceptance outcomes.

The unmodified base three-dimensional Septic can be represented by two
longitudinal pieces sampled from that same polynomial at the existing knot;
matching p/v/a/j there adds no independent shape variables. This equivalence is
useful for isolating the legacy longitudinal/vertical overrides, but does not
make the resulting motion monotonic or dynamically feasible. The isolated
experiment is not a production replacement: matching a later contact window
can coexist with earlier reversal, excessive speed and angular acceleration.
Likewise, a contact preview cannot replace complete finite-scene checks or the
observed tracking-reserve gate. Static poses after the first plane crossing
are hypothetical continuations, not integrated post-impact states.

An offline constrained-knot experiment uses the existing two-Septic representation
and shared longitudinal/vertical p/v/a/j knot, evaluating its affine constraints
through the actual parent blend. Necessary moving-speed and envelope constraints
plus a minimum-jerk objective do not enforce angular acceleration, contact-point
kinematics or complete geometry. Diagnostic solutions that omit historical shape
rows from optimization must still fail unchanged acceptance when those rows are
violated. This experiment is not a production policy: removing early backward
motion alone neither eliminates speed dip/regain nor qualifies a terminal.

Numeric entry requests carry state time, epoch, parent and expiry. They project
measured forward speed and available duration into the existing entry region;
height/vz values interpolate old inverse requirements only as initial guesses.
Guidance reference endpoints may extend through that region to preserve the
next-query/lead/blend window. This is limited model feedback, not a solved inverse
reachable set: it does not yet solve parent a/j and blend-induced acceleration
constraints. Default configurations do not enable this experimental policy.

`NoncontactPrefix` is an immutable execution package: an exact prefix of a fully
qualified terminal, followed by the existing checked brake and hold. A whole
terminal splice plus one tick must precede the brake; the brake splice must
finish before the original terminal commitment window. Full-package original
local-envelope/dynamics and strict noncontact geometry checks are required.
A batch adapter records all issued commands and uses the existing single
`NonRLHandoverGate` transfer for that package. Navigation replacements retain
predecessor ownership. The gate does not acquire new recovery authority.
Revalidation uses current estimates/motor history; no future recorded suffix is
used after a decision change. The unchanged evaluator still uses its navigation
box while this package is owned by guidance, so physical terminal-box coverage
must additionally be audited before any prefix acceptance claim. No positive
prefix has yet exercised that evaluator path; its timing/coverage remain unqualified.

`GreenGuidance.evaluate_terminal` is the shared finite-search entry used by
runtime and the bounded offline consumer `rm27_exchange.non_rl_planning`.
An optional `fixed_grid` search specification preserves registered lead/duration
values instead of applying inverse-arrival timing overrides or early selection.
Default adaptive behavior remains unchanged. The enclosing query passes one
absolute wall deadline through search; neither candidate count nor admission
work starts another 30 ms allowance. Final bookkeeping must also finish before
that deadline to return an adoptable result.

The opt-in `nominal_duration_policy=EXISTING_INVERSE_SEED` computes a separate
central duration at each opportunity from the existing inverse-arrival
distance/speed seed, then evaluates the same .8/1/1.2 factors. This introduces
no scalar refinement or extra candidates. Inverse duration bounds constrain the
central seed; final factor samples retain the existing fixed-grid gates (the
original .8*T_nom grid already extends below the inverse seed bounds). Nonzero
parent a/j remain unchanged feasibility inputs. Missing inverse requirements
are explicit; non-approaching parents are refused by this opt-in policy, while
the original adaptive path retains its original max(speed,.1) seed semantics.
The option is not enabled in frozen runtime configurations.

For offline entry feedback, the existing `guided_arrival` proposes up to three
desired moving arrivals and uses the original navigation corridor, dynamics,
motor, sampled scene and splice checks. Desired endpoints never replace actual
estimates. Changing guidance invalidates any claim about the recorded suffix.
Reference eligibility in a source profile with tracking feedback disabled does
not establish that observed residuals fit a different profile's footprint
reserve. Full query timing includes final result assembly; caller return-span
timing is recorded separately, with cache-cold distinguished from process startup.

The offline consumer reconstructs only delivered state/reference/issued-command
prefixes, using the existing segmented-reference loader and tracker. History
parsing stops immediately at the exact query row; subsequent rows are not
decoded. Current-row JSON is whitelist-filtered, so raw truth fields are not
returned to the planner. Whole-file hashes are offline provenance only.
History ingestion and static-model setup precede query timing; Snapshot construction,
admission/projection, candidate search and checked guidance alternatives remain
inside the measured query. Integrator APIs are forbidden. Candidate ledgers
separate generation, original precheck, independent sampled screen, scene,
recovery proxy, freshness and deadline. Unexecuted gates remain `NOT_RUN` and
unexposed numerical margins remain unknown. Missing historical authority cannot
be replaced by N1-A's newer leases. The existing non-contact gate does not
authorize terminal/recovery dispatch; offline eligibility is not execution.

Archival applicability diagnostics preserve each source's tracking-feedback
setting. Explanatory apply-time residual checks use current estimated residuals
and the original opportunity predictor; they are not fresh future observations
or additional runtime gates. Parent-domain coverage at application is recorded
separately from reference math, which may extrapolate. Neither a new timestamp
nor a different file hash makes an exposed source family independent.

Finite parent support covers the entire apply delay and blend, including any
still-active blended ancestors. Unsupported opportunities keep their ledger
slots and explicit rejection reasons; polynomial extrapolation is not support.
The same check precedes guidance correction generation, adjustment screening
and command-continuity evaluation. This establishes mathematical support only;
authority, acquisition/delivery freshness and sampled scene coverage remain
separate checks.

With existing tracking feedback enabled, moving navigation begins residual
checking after the unchanged120ms initial motor transition rather than waiting
for an inverse-arrival requirement. Moving corrections use estimated p/v,
finite parent a/j and target arrival requirements; they do not read the parent
at the new correction's endpoint outside its domain. Navigation renewal starts
early enough to reserve one query period, the maximum registered lead and the
complete blend/delay. Rejected renewals obey the same200ms query cadence and
share their absolute30ms deadline with any terminal search in that update;
they do not obtain a second deadline or additional adjustment budget.
Moving arrivals decouple transverse settling from longitudinal travel time.
The existing guidance-duration horizon settles the lateral boundary to center
with zero derivatives; altitude uses two C3 septic segments ending at the
unchanged arrival height and vertical velocity. Exact longitudinal restrictions
preserve the original full-duration polynomial. The existing Reference segment
format and serializer are reused. Screen the entire finite reference at the
original control-grid density, including its tail.

A renewal checks one complete braking reference and at most two moving arrivals
inside the same deadline. Every moving path, including initialization, tracking
correction, generic approach and pending application, checks finite support
through the next legal query and the full successor blend. That query is rounded
up to the control grid after the actual query release, application and renewal
readiness; active ancestors are checked from adoption, including the interval
before that future query. All registered application leads remain available.
Leads are measured from query start and already contain the solve window; reject
a solve budget longer than the shortest lead rather than shifting reference
timestamps. This reserves mathematical support, not future control feasibility,
scene coverage or authority.

A checked brake is query-local. Renewal evaluates terminal candidates before
committing a supported moving arrival, then uses the checked brake if neither
qualifies and the original deadline and adoption contracts still hold. A short
moving candidate cannot postpone that decision. Tracking corrections cannot
preempt a due renewal; a rejected correction retains terminal evaluation before
braking within the same deadline. Brake application rechecks its original
feasibility using current estimates and modeled actuator state. It is not a
recursively invariant braking guarantee. Renewal and fallback use the same
numerical query-clock tolerance, distinct from the hard solver wall deadline.
Physical braking/hold and actual terminal readiness remain separate acceptance
requirements; task-specific results belong in the activity plan.

Noncontact prefix handover records store executable ancestry once in their nested terminal. Historical duplicated fields must agree exactly when present; this is not a decoder for every bespoke historical envelope. Prefix adoption parameters contain only the physical and policy settings consumed by its sampled screen, plus the full candidate configuration digest; registered configuration and selected descriptor retain reconstruction inputs. Local contact parameters remain complete. Preparation derives its executable fingerprint from the owned wrapper, while application and runtime guards independently serialize the live reference to detect mutation. Internal schema-cache JSON comes from the finite canonical encoder; external JSON retains strict duplicate/nonfinite rejection. The thrust-frame derivative uses direct cross products of known trailing three-vectors, retaining the same arithmetic and batch broadcasting. These changes reduce repeated computation and payload; they do not cache authority, freshness or geometry decisions, or establish the complete 30 ms path.

Reference batch evaluation reuses each polynomial's monomial table for all
four derivatives. The finite search copies candidate-specific top-level settings
while treating shared nested settings as read-only; query bookkeeping hashes the
unchanged parent once inside the same deadline. These reuse computations, not
reference coefficients, gates or sampling coverage. An explicitly single-thread
OpenBLAS process launch has separate measured cost evidence; no global thread
policy is imposed. Neither faster computation nor an eligible reference permits
late adoption or supplies missing runtime authority.

Within one synchronous handover opportunity, the three duration candidates also
reuse a private duration-independent boundary preparation. It reads the parent
once and computes the terminal endpoint/frame inside the first candidate's timed
work. The prepared values apply only to that unchanged observation, parent,
target and profile; they are discarded before another opportunity or query.
Estimated-state dynamics and motor checks still run for every candidate. This
does not cache freshness, authority, epoch, expiry, geometry or screening results.

The existing Brief Normal Release controller, production detector and scorer
remain the baseline. The research goal of event-driven recovery is distinct
from the current optional reference-scheduled release: log intended release,
observed event, delivered estimate, first command and motor response separately.
Do not relabel a schedule as contact detection or implement a new recovery
algorithm without evidence of a specific limitation. Event-driven recovery
remains separately gated on event observability and state validity.

## Optional inverse arrival requirements

`green_guidance.inverse_arrival` enables a bounded experimental path. The
existing terminal family first supplies three locally qualified arrival
requirements: forward speed, height, vertical speed and maneuver duration.
These offline inverse solutions are guidance requests, not measured states or
proof that the aircraft can reach them. Guidance selects a request using the
delivered estimate and flies a moving septic reference toward that region.
Only its scene-checked executable prefix may run; the prefix must be renewed
before expiry. Failure to renew is an unsuccessful termination, not safe exit.

Near the moving guide's end, `arrival_selection.adaptive_duration` searches a
bounded scalar duration, using the inverse solution as its initial guess.
The optional terminal splice preserves the parent's position, velocity,
acceleration and jerk. The actual estimated state remains the input to tracking,
motor and adoption checks; it is never replaced with the parent reference.
The guide-end opportunity is aligned to the existing 5 ms control tick.
The first fully screened, timely candidate may be selected within the original
30 ms deadline. This is bounded local selection, not global optimization.

Independent plane-distance checks use batched projections of the same vertices.
Shared scene queries batch attitude construction, retaining every native
collision sample and the same geometry. Neither optimization removes gates or
establishes continuous swept-volume clearance. Ideal-reference clearance and
footprint reserve also do not certify clearance of the actual tracking error;
an observed reference-to-aircraft offset must remain visible in validation.
Default configurations and the recovery controller do not use this opt-in path.

The optional `tracking_feedback` path projects delivered estimate-minus-reference
position and velocity into the target's footprint axes. It compares absolute
position residual plus the existing contact-window horizon times absolute
velocity residual with the unchanged reserve. Normal residual uses the original
plane-error allowance. This is a conservative observed-residual screen; it does
not propagate an uncertainty tube or account for every attitude/model error.
Search uses registered eligible reserves, then checks the proposed footprint;
actual adoption repeats the check using the candidate's own reserve.

While error remains, the guide may propose an existing one-second moving septic
correction, retaining the chosen terminal requirement's height/vertical speed
and targeting the plate's lateral center. Available forward distance limits its
speed. The existing half-second blend, one-control-tick delay, dynamics, whole
scene and command continuity checks apply. Residual evaluation runs at the
existing planning period; an active correction is allowed to approach its end
before replacement. An unverified moving correction may fall back to a verified
brake. This experimental path establishes rejection and adjustment behavior, not
proven convergence to contact tolerances. It remains disabled by default.

The opt-in distant-approach experiment uses a registered airborne start in the
hangar direction and an expanded subset of the same source scene. It preserves
the original target-area geometry and aircraft. `navigation.corridor_relative_m`
applies only before terminal reference adoption; the original local flight box
applies after adoption or any contact. The terminal planner and independent
screen always use the original local box. Speed, attitude, contact and recovery
limits do not change between these stages. Scene cache selection is explicit in
the experiment configuration. This is not a physical hangar takeoff or a visual
target-tracking implementation.

The isolated `state_handover` experiment consumes the recorded active guidance,
sensor estimates and command-derived motor state. It evaluates three future
handover opportunities and three terminal durations per opportunity, reusing the
existing polynomial generator and independent contact/scene screens. Prediction
uses guidance increments with the current estimated tracking residual and held
command motor lag; these are uncalibrated assumptions, not observations of the
future. Diagnostic mode cannot adopt a reference. Elapsed time for early
rejection does not qualify the cost of full screening or online adoption.

The original offline adapter remains unpromoted. A separate opt-in
`green_guidance` configuration connects the sampler to FlightRuntime for nominal
moving-approach development. Default guidance and recovery remain unchanged.
This candidate executes its generated guidance in native simulation; recorded
flight points are not its navigation policy. It is not a qualified replacement
for the frozen straight-entry contact witnesses.

`GreenGuidance` uses the mapped marker for forward direction and the existing
plate-relative region for transverse/height goals. Its current scope is the
nominal positive-X approach, not arbitrary target orientations. The existing
straight pitch pulse provides pre-alignment sensor history; after sensor
alignment the tracker blends into a moving seventh-order reference over 120 ms.
That initial motor-command blend is a model approximation and must be evaluated
in physical trials, not certified from the ideal reference alone.

Default terminal proposals use three lead times and three durations; timing, source
epoch, reference parent and command continuity are checked before adoption.
Prediction deviation triggers fresh certification of the unchanged candidate
against the actual delivered estimate, original dynamics/motor/scene gates and
the application deadline. It neither substitutes truth nor retargets a late
reference. Residual thresholds are revalidation triggers, not calibrated
confidence. Scene sampling is not a continuous swept-volume proof.

The opt-in `moving_braking_boundary` extends the existing longitudinal septic
boundary to actual initial acceleration and jerk. It changes no optimization
variable, contact gate or controller. Default configurations retain the original
zero-derivative restriction and coefficients. A generated polynomial still has
to pass the original forward reacceleration, dynamic, motor and contact checks.
This boundary extension alone establishes no physical contact or recovery.

## State-conditioned handover development direction

Extend the existing AutonomousGuidance / FlightRuntime / polynomial-planner path;
do not introduce a separate fixed-entry planner. At each query, use the current
sensor estimate, target estimate, epoch and command-derived motor state to assess
immediate terminal entry or continued executable guidance. Evaluate a bounded
choice of terminal durations and terminal states, preserve splice continuity,
and reject results exceeding the existing 30 ms deadline. An offline feasible
reference is not an on-time adopted reference.

This is a development contract, not a claim that adaptive handover is qualified.
Recorded flight histories may characterize reachable opportunities but cannot
be concatenated into a fictitious closed-loop mission after a different decision.
The nominal contact/recovery line and variable-handover line share geometry,
physics and gates, while reporting contact and recovery qualification separately.
Recovery screening must identify its model, estimator assumptions and validation
domain; gravity-coast scores or clearance checks alone cannot certify recovery.

The `rm27_non_rl` package owns candidate search, trajectory/reference tracking,
guidance decisions, M3-based state estimation, estimator/recovery capability
supervision, recovery initialization and complete experiment orchestration.

Native trial traces record the actual issued CTBR collective and body-rate
command, alongside motor commands and actuator response. Scheduled recovery
also records the selected position, velocity and acceleration reference before
feedback. These are diagnostic outputs, not additional controller inputs.
Reference blend completion, requested braking and measured thrust opposing
retreat are distinct events; the latter is an offline physical observation.
The original speed and position stop conditions censor subsequent recovery;
failure before braking must not be reported as a measured full speed peak or
proof of global infeasibility.

The `rm27_sim` package owns scene/model composition, native Plant and contact
scoring (`simulation.asm2`), sensor generation, static-scene geometry queries
(`simulation.clearance`) and replay. The shared `rm27_contact_physics` package
remains byte-preserved and independent of parent/RL/Non-RL code. Historical
benchmark controllers in that frozen package are not moved or requalified.

The opt-in `forward_braking_s` candidate uses two joined seventh-order segments.
`braking_forward_waypoint` and `braking_vertical_waypoint` jointly adjust the
intermediate position, velocity, acceleration and jerk in forward and vertical
coordinates. Both endpoints and derivative continuity remain constrained;
the original contact/dynamic acceptance gates remain active. Offline coefficient
development is separate from runtime candidate evaluation.
The per-tick check permits at most 0.001 m/s numerical-scale speed rebound and
0.01 m/s² positive acceleration. This is a sampled check, not a continuous
monotonicity proof. Segment coefficients and the world forward axis are recorded
with the adopted reference, including vertical coefficients. Existing
configurations retain their original path.

The opt-in `leveling_clearance_m` gate postpones the existing smooth leveling
transition until valid estimated translation, outward normal velocity and
complete-body rotation clearance are available. It checks the current pose to
upright at a fixed estimated COM against the registered plane, subtracting an
angular interpolation bound between sampled orientations. This half-space test
is conservative around the finite plate edge but does not certify future moving
COM clearance, other scene geometry or uncalibrated estimation errors. An absent
translation estimate rejects the complete-upright gate rather than substituting truth.
The detector and authoritative scorer remain unchanged.
These are experimental candidates; tests alone do not qualify their flight use.

The opt-in `incremental_clearance_recovery` checks smaller rotations toward the
existing recovery reference instead of waiting for the entire upright arc.
It limits upward reference blending to the original 65 ms transition scale;
downward changes can occur when a fresh estimate invalidates a candidate.
If no candidate passes, the normal-release fallback is explicit and is not a
clearance certificate. Missing translation retains the existing explicitly
labeled attitude-only degraded branch; it cannot claim geometry-gated separation.
`separation_normal_accel_m_s2` changes requested normal
acceleration only; the default remains 1.2 and actuator/safety limits remain fixed.
`recovery_motor_lead` reuses the existing three-control-tick motor inverse and
command-history activation estimate for recovery CTBR; clipping is recorded.
`recovery_reference_feedforward` supplies the causal backward difference of
reference acceleration to the existing bounded angular feedforward. The initial
derivative is unavailable and set to zero explicitly; no sensor state is fabricated.
These options default off and retain the original recovery path for comparisons.

Scheduled separation uses the adopted reference's selected preview clock. A
predicted plane crossing and a 5 mm proximity window are different events;
neither is physical contact detection. Native contacts and IMU event timestamps
are reported independently. A rejected estimate-based crossing prototype remains
archived only; a vertex crossing outside the finite plate cannot trigger release.

Current scheduled recovery can start without a detector event. Ordinary estimate
freshness then does not establish that its underlying external velocity was
acquired after physical contact. If the detector misses, no impact barrier or
estimator epoch change is created; the runtime must not label these propagated
states as verified post-impact observations. A predicted-window reference-anchor
barrier can enforce acquisition ordering without proving physical contact or
changing the estimator epoch. The isolated comparison using this rule has not
qualified a runtime replacement.

An accepted impact after scheduled release now revokes the old velocity
anchor immediately. The existing incremental-clearance executor supports this
transition only while its last issued reference remains exactly the configured
normal release, before any leveling or hold (positive scheduled geometry weight is latched even
if a later geometry fallback returns it to zero). It transports the state-relative p/v
reference to the same current measured state and compares all p/v/a/j at the
original 1e-8 tolerance. Nonincremental, already-leveling and discontinuous seams
fail explicitly; this is not a safe-exit certificate or a general event switch.

In that supported domain, the original configured normal acceleration, motor
compensation, derivative feedforward and geometry checks remain in use. Pending
translation cancels its feedback and retains bounded model normal release;
it does not create zero velocity or a clearance certificate. EventAwareRecovery
supplies acquisition/adoption checks only: its independent reference and internal
blend metadata are not executed. The raw external must be strictly post-event,
delivered and supported by currently valid translation. Its first adoption tick
has zero geometry-blend progress; the original .30 s velocity initialization
starts at actual adoption, independently of the unchanged adopted-reference
retreat-target clock. The original upper-event-time + .05 s deadline is retained.
Subsequent loss of translation fails explicitly. No-event/default helper behavior
is unchanged. This fixes a limited reference/authority defect, not contact
capture, detector misses, release-entry dynamics or physical recovery. Recordings
with no detector event do not benefit from it. The last accepted delivered
external packet can be older than the estimator's represented capture after
reordering; conservative refusal/timeout remains possible, without granting
pre-event anchor authority or guaranteeing maximum observation availability.

The opt-in `direct_event_recovery` extends the direct ApproachTracker executor
to an impact arriving before scheduled release. It requires
`recovery_controller=approach_tracker`; the default unsupported-event refusal
remains unchanged. This is an explicit event interruption, not a successful
same-state reference splice: its receipt records a null splice verdict and the
actual command transition remains measurable. It retains tracker rate and
motor history, the configured normal acceleration and the acquisition/deadline
rules above. While awaiting the new raw translation capture, translation gains
are zero; valid attitude/rate/world alignment and finite context remain required.
This private Native capability does not grant PX4 contact authority.

Incremental clearance recovery skips rotation queries when estimated normal
velocity is negative: the original selection requires nonnegative velocity,
so no candidate could be selected. The configured release and fallback
diagnostics are identical. Nonnegative velocity retains every original query
and gate; this is a cost reduction, not a change to clearance qualification.

The data path remains SensorRecorder → SensorEstimator → FlightRuntime →
guidance/planner/tracker/recovery commands → native plant. Offline scoring reads
truth independently. The estimator consumes IMU/external packets, never the
plant. Initial state/covariance limitations remain unchanged by relocation.

The optional `speed_diagnostic.hard_stop_m_s` affects experiment termination only.
`SpeedEnvelopeObservation` latches the first native-interval violation of the
unchanged `maximum_speed_m_s`. It prevents formal recovery/success after that
violation while separately reporting subsequent observed stabilization and the
actual diagnostic stop reason. Planner, sensor, controller, physical state and
other envelope checks are unchanged. Without this option the original speed
violation stops the experiment immediately.

Task config and code roots belong here; shared geometry, sensor config and
historical evidence use the simulator root explicitly. The legacy `native`
module in old experiment imports exposes shared primitives and lazily forwards
only task execution. Shared sensors import the native simulator directly.
Legacy estimator and ASM2 module aliases point to canonical objects to preserve
patching/class identity; they contain no second algorithm implementation.

The static-scene query compiles separate convex enclosures of all forbidden
aircraft mesh vertices and all legal patch vertices, preserving every enabled
static environment geometry. It checks 20 ms samples with native collision
queries. Enclosure is conservative at each sampled pose; temporal gaps remain
and are not a swept-volume certificate. Native mission physics and scoring
continue to use the original detailed aircraft geometry.

Reference blending optionally preserves one old control sample for the
tracker's 5 ms lookahead. Guidance projects current state into a target-relative
region and evaluates terminal candidates, rather than resetting toward a
single nominal handover. This development candidate remains unqualified until
the registered physical and held-out tests pass.

Replacement waits for the active blend to finish to limit tracking demand from
overlapping transitions. Short terminal references may have no remaining admissible blend
window; report this as a bounded-search limitation. A kinematically continuous
splice alone does not establish closed-loop rate margin or recoverable contact.
Offline native forecasts now use the same scheduled separation reference
function when that branch is configured. Their exact model feedback can disagree
with sensor-driven outcomes, so they do not grant online acceptance.

Offline geometry distances, sampled collision queries and the native scorer's
active force-bearing contacts are separate measurements. A positive saved-state
distance cannot exclude collision between samples; a tiny negative distance
alone does not replace the scorer's force/constraint activation criteria.
First-contact qualification and later recovery outcomes must be reported
independently, including failures that precede any recovery command.

Optional `terminal_normal_tracking_gains={kp,kv}` changes only the registered
plate-normal component of translational feedback after actual terminal adoption.
The demonstrated operation is bounded ordinary force, plus the projected
normal correction, followed by the same force bounds again. Tangential gains,
reference geometry and actuator limits remain unchanged. The same tracker phase
is copied into live replanning/command-continuity checks; it is disabled before
scheduled recovery, which retains its explicit 6/4 gains. Recorded planning
inputs preserve this phase alongside command-derived activation. Development
uses 36/12 normal and 18/8 tangential gains; local successes do not qualify the
remaining native, canonical-evaluation or held-out gates.

### Native stability observations

Integrated traces retain per-control-interval maxima of speed, tilt and body
rate and minimum height, including the start and every completed native endpoint.
Actual end, intended end, completed-step count and numerical finiteness describe
partial intervals explicitly. Summary evidence covers the legacy stable window
from its first stable control endpoint, with contiguous native-step counts.
These observations do not replace the historical scorer or certify extrema
between native endpoints.

Each estimator channel also reports an inclusive integer-nanosecond
`held_context_valid_through_ns`: current valid gyro channels expire at gyro
acquisition plus IMU gap; translation expires at the earliest gyro, accel or
external deadline. Invalid channels report null. This describes the delivered
context held without new packets, preserves validity/reasons/trust, and never
consumes future measurements. Interval evidence tests that deadline at the
actual end without additional estimator updates. It is freshness evidence,
not calibrated uncertainty or verified post-impact reacquisition.


## Optional bounded post-recovery commands

`post_recovery_continuation` reuses the scheduled direct ApproachTracker at6/4,
with terminal normal feedback disabled. Delivered estimates, their original
validity/epoch/held expiry and registered integer-nanosecond clocks must support
POSITION_HOLD, the original tilt/rate/speed limits and all compiled vertex plane
gaps>=separation_m for1 s. A raw gyro may keep its causal acquired sample clock;
propagated attitude/translation must represent now. No native contact result,
actual actuator state or scorer recovery flag enters readiness.

A bounded septic4 cm horizontal plate-tangent move has1 s motion,1 s hold and
1 s settling support. Proposal and exact-tick adoption both retain dynamics,
5 ms scene, same-history command continuity and the original whole30 ms limit.
The tracker executes the exact analytic reference and jerk. No command interval
may extend beyond checked reference support. The runner freezes the first
legacy recovery endpoint/verdict and continues safety monitoring. Later failures
veto the extended aggregate. New goal-error/separation checks are control
endpoints; kinematic extrema/held validity cover completed native endpoints.
They are not continuous bounds or canonical qualification.

An optional continuation-only `tracking_gains` configuration strengthens position
feedback after adoption. A cubic gain ramp starts at the inherited6/4 policy
with zero slope; proposal, adoption probes and live dispatch use the same
clocked policy. Missing configuration preserves6/4 exactly. This addresses
observed static position error caused by estimated gravity-direction bias; it
does not feed offline bias measurements to runtime. The original nominal
reference/motor screens remain, and do not bound future feedback errors or gain
ramp demand. Actual clipping/envelope/goal-hold evidence remains necessary.
An optional bounded position integral updates only once per actual continuation
dispatch from delivered position error and a causal5 ms trapezoid. Its first
bias is zero; a vector acceleration cap and previous rotor-command clipping
freeze/unwind heuristic bound its state. Duplicate dispatch/time gaps fail.
Epoch/freshness/domain checks precede it. Bias enters before the original force
caps, while analytic reference derivatives and nominal angular feedforward
stay exact. This is not full antiwindup for force/rate caps or a future feedback
stability certificate; absent configuration preserves the original controller.

The optional continuation `translation_observer` declares external period,
position/velocity noise and white acceleration density. The fixed joint p/v
gain is computed once at estimator construction from that engineering model;
the Native runner checks the actual loaded synthetic producer declarations.
It does not use the older task-level `synthetic` block to infer those values.
The existing estimator runs continuously from t0 with the original .5/.35
corrections until successful actual continuation dispatch. After its command
and original deadline check, a one-shot acquisition boundary enables joint
correction of newly acquired external packets. Delayed pre-boundary packets
retain the original gains during replay. Same-epoch external anchors after the
barrier and the declared acquisition period are required; ambiguous activation
or incompatible anchors fail explicitly. No state, history, tracker, channel
clock, covariance or trust is reset. This white-noise model ignores colored
filtering and attitude error, so the original unknown uncertainty stays unknown.
Activation and observer diagnostics follow the existing dispatch timer stamp,
as in the research hook; that stamp does not include this additional work.



## Optional first terminal application lead (development)

`green_guidance.contact_feedback.terminal_first_apply_lead_s` changes the first
opportunity for initial local terminal adoption, including from MOVING parents.
It requires sensor-estimated local contact scope, an aligned control tick and
at least the original query deadline plus one tick; it cannot exceed the
original apply lead. All physical checks and adoption revalidation remain.
Original opportunities still supply MOVING/BRAKE forecasts and apply timing;
continuation and already-terminal replans keep their original leads. Changed
terminal diagnostics can still alter guidance requests through existing entry
feedback, so complete t0 motions require their own evidence. Duplicate forecast
work remains inside the original whole deadline. Native qualification requires separately frozen closed-loop evidence.


## Optional normal-coast coupling and dense scheduling

`normal_coast_selection` evaluates the original first60 ms opportunity with the
shortest validated duration seed and preferred alignment. If its constant-normal
coast deficit is beyond the original negative interior-knot projection, the
whole query uses40 ms initial application and zero position-knot offsets.
Otherwise it reuses the original opportunities. This single query decision also
covers diagnostics; per-candidate shape switching would change early guidance
feedback. Selected knot metadata survives initial adoption and terminal replans;
replans retain the original60 ms lead. No config arrays, state provenance or
original gates are changed. The condition is a proposal heuristic, not a
recoverable-set or safety bound.

A feedback query measures completed dense-stage wall times and avoids starting
another nonpreemptible dense stage when the remaining phase time is below the
maximum already observed in that query. Such candidates are NOT_RUN with
DENSE_SCREEN_BUDGET and cannot enter accepted. First-stage and producer costs
remain unbounded by this heuristic, and the original whole deadline still vetoes
late results. It is not WCET evidence.

## Private execution-domain payload

The N1-A G0 reference extension may carry version 1 of
`EXECUTION_DOMAIN_PROJECTION`, bounded by the wrapper's existing request-time
`valid_from_s`. It removes only Deferred parents strictly before that domain,
using the actual motion start, and retains ordinary blends and executable motion.
The full live source digest, complete live parent, prepared wrapper, authority,
ACK and freshness checks remain authoritative. The decoded object is an
evaluation-only view: it rejects earlier/nonfinite evaluation and cannot be
serialized as a live ownership reference. End extrapolation is preserved.
This private codec does not extend contact authority or change shared schemas.

## Multidirectional entry and physical integration (2026-12-09)

The approved domain is front-side ±45 degrees. Scenario generation uses the
plate's horizontal normal and an orthogonal lateral axis, with initial yaw
along travel. A continuous predecessor must accelerate into each nominated
entry state. Native qualification records the actually acquired crossing
position, speed, roll/pitch and yaw. A configured velocity during supported
startup is insufficient because the existing fixture zeroes velocity before
release.

The development branch uses a C5 continuous position predecessor and a C3
heading schedule. It aligns heading before the existing terminal-query
window. Position, attitude, angular-rate/acceleration/jerk demand and
collision screening must describe the same reference. The old fixed-X
attitude reconstruction rejects ±45-degree heading seams in the initial
screen. The analytic yaw screen explicitly queries yaw-bearing poses.
Its scope is nominal approach feasibility, pending runtime/planner integration
and native evidence.

### Required input mapping for future vision

| Input | Existing owner or representation | Integration requirement |
|---|---|---|
| Vehicle p/v/q/body rate | Onboard VehicleState from PX4 ODOMETRY | Preserve source, epoch, frame and sample timestamp |
| Plate centre, normal and finite boundary | Registered target geometry plus visual pose | Produce metric pose in a registered frame, including normal sign and effective-area bounds |
| Marker-to-plate transform | Target calibration | Green-marker detection becomes usable only with its geometric transform and scale evidence |
| Camera-to-body transform | VIO/Tracking calibration | Include calibration identity and timing, transport both rotation and translation |
| Observation quality | Sensor producer | Carry measured covariance/quality or explicit UNKNOWN; report assumed simulation perturbations |
| Clock relation | Onboard Timestamp/timesync | Check sample age and clock epoch at plan and adoption |
| Parent and actuator history | Existing handover and issued commands | Preserve current reference and command-derived motor uncertainty |
| Control authority | Onboard mission/lease | Validate navigation-to-RateThrust handoff, expiry, failure exit and RC takeover separately |

Visual development uses saved images/messages and declared synthetic target
errors through this same boundary before hardware execution. Frozen-model
tests apply ±3 mm position, ±1 degree normal, 20 ms extra delay and
pre-commitment target loss individually. These are test assumptions. Real
acceptance margins must use measured uncertainty and available physical
reserve. Loss after contact commitment requires a separately validated
short-horizon execution/recovery policy.

### Hardware migration checklist

The checked-in simulator aircraft is 142 g. The user's newer 160 g,
135 × 125 mm vehicle requires a source-identified model from the flight-data
owner. Required items are ready-to-fly mass, COM, full inertia, contact-pad and
airframe geometry, thrust/voltage mapping, motor response, rate-loop settings
and actual firmware identity. Missing entries retain UNKNOWN status.

Current Onboard reference_mission is a saved-reference SITL probe using a
RateThrust adapter. A normal navigation-to-contact handoff on RK3576 still
requires timing, freshness, authority and packet-update validation on the
actual runtime. The root hardware handoff reports a receive-only UART check;
that receipt does not cover contact control or current visual pose delivery.

Before a physical first-contact test, prepare measured state/target inputs,
machine/model identity, offboard/RC takeover evidence and the user's concrete
post-contact handling arrangement. Flight, arming and firmware/parameter
changes require their explicit hardware authorization.

## Onboard consumer 導航

[雙向協作與現有接口](../../../../docs/INTEGRATION.md#onboard-non-rl-cooperation) 列出 Onboard 的 MissionSteps、SavedReferenceTracker、PX4 state adapter 及交接協議。Non-RL 保持算法所有權；板端串口／接管／LAND 由 Onboard 擁有。O13 opt-in 回饋不是 simple_hover 的爬升前饋，兩者控制層級、單位及驗證證據不同，不可按名稱直接互換。
