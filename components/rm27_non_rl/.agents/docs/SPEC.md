# RM27 Non-RL — SPEC

感測控制與封存後評分分開。計畫到期可觸發恢復，不足以證明實際接觸。

## Contact outcome semantics (user clarification, 2026-12-02)

The two green underside contact surfaces indicate the intended contact geometry;
they are not an exclusive whitelist of aircraft parts allowed to touch the target.
Incidental contact by another aircraft part does not, by itself, fail the task.
The user currently specifies **no automatic aircraft-part blacklist**: assess the
intended contact task and subsequent flight outcome. Do not invent a damage,
force/impulse, part-identity or secondary-contact threshold.

Record all physical contacts, their part/surface identities, timing and loads.
Keep intended target/pose/contact-motion requirements and the applicable speed,
rate, spatial, separation and sustained-recovery limits. Part membership is
diagnostic, not an automatic veto on contact or recovery. This clarification is
about aircraft parts touching the target; it does not authorize ignoring ground,
unrelated obstacle collisions, envelope violations or missing stability evidence.
A later or repeated target touch must remain observable and affect no-contact
dwell/hold as applicable, without a permanent failure solely for its occurrence.

This is an accepted requirement for a **new named evaluation profile**, ID
`rm27.contact_outcome.v1`. The historical patch-exclusive native scorer and
its results retain their identities; this text does not silently change its code
or relabel its FAIL records. Sim owns implementation and shared evaluation.
Implementation: Sim `ContactScorer.policy` and the integrated episode consumer
now support this explicit profile; the default remains
`rm27.patch_exclusive.v1`. Full current-flight cap035 baseline/candidate
continuations passed on 2026-12-02 (local development evidence in
`m2_state_conditioned_entry_01/outcome_v1`). This does not qualify canonical
complete mission, vision reacquisition, PX4 execution or hardware.
Existing data may support a separately identified outcome review, but missing
rollout coverage or an unexecuted continuation remains NOT_RUN. Geometry
approximation errors remain a separate model issue even when incidental contact
is no longer an automatic task failure.

The historical acceptance/profile descriptions below must be read with this
clarification; they do not reinstate an exclusive aircraft-part whitelist for
the new task profile. The first physical trial's separately staged deliverable
is unchanged.

## First physical contact trial: staged scope (user clarification, 2026-11-30)

The next integration deliverable is terminal handover from the actual state
provided by Onboard, final approach, deceleration/attitude adjustment and
qualified first contact with the designated underside pad. Onboard owns the
preceding autonomous flight, visual approach and delivery to the plate region;
Non-RL must consume its acquired state rather than repeat that navigation task
or substitute an archived successful start. Entry acceptance is conditioned on
position, velocity, attitude, body rate, target/frame registration, measurement
timing/epoch, predecessor reference and available control/actuator history.
Observed development entry points are not a certified entry region.

For this first physical trial, autonomous separation, uprighting and stable
recovery are not prerequisite acceptance. The user will arrange personnel and
tools for post-contact handling; their equipment and practical arrangement have
not been specified or validated here. Immediate return to manual RC is desired;
report its actual software, SITL and hardware verification separately. Do not
add autonomous post-contact protection or exit as a mandatory first-trial feature.

This staged objective does not change historical scorers or the complete-task
requirements below. Report qualified first contact, subsequent forbidden
contact, clearance, separation, stable hold and complete-task verdict separately;
first-contact success never establishes complete-task success. No hardware
execution, arming, firmware/real-parameter changes or flight is authorized by
this plan clarification. Major shared-interface or authority changes still
require a concrete reviewable proposal; existing G0 noncontact authority does
not permit contact. Prepare reversible software/simulation integration first.

## N1 research scope and acceptance

N1 studies a continuous non-RL Navigation → Handover → Agile Contact →
Separation → Stable Flight task. Guidance actively brings the aircraft toward
a feasible entry region while retaining forward motion; the terminal planner
feeds back required speed, altitude, distance and maneuver time. Neither a fixed
handover coordinate nor a replayed successful trajectory is the navigation policy.
Use delivered aircraft/target estimates, body rates, command-derived actuator
history and their validity to select the handover time and feasible terminal
state/duration. Distinguish navigation-reachable states, model-feasible states
and experimentally demonstrated controller capability; no verified reachable set
or global optimum is claimed.

Early N1 uses the registered green-marker/plate map and synthetic IMU/external
measurements. The marker guides approach; the finite plate and its registered
marker-to-plate transform determine contact geometry. This does not establish
visual tracking, VIO, physical hangar takeoff or real-aircraft capability.

The research milestones have separate acceptance:

- **G0 Scenario Admission:** use the existing shared contracts, schemas and G0
  receiver registrations. An admitted recorded estimate is a data-interface
  result; missing calibrated uncertainty, actuator state or authority history
  stays unavailable. Adjacent samples or shared prefixes remain one source family.
- **N1-A Continuous Non-contact Handover:** continuous moving guidance,
  registered Snapshot, reference/authority transfer and physically completed
  safe non-contact exit. Preserve aircraft, estimator, controller and motor
  history without reset or runtime truth. Check original command-continuity
  tolerances, freshness, epoch, parent, expiry and timeout behavior. An offline
  handshake or recorded safe flight alone does not qualify the integrated loop.
- **N1-B State-conditioned Planning:** reuse the finite candidate generator,
  seventh-order references, tracking and motor model. Generate, independently
  screen and actually adopt candidates as distinct events. A bounded search
  selects timing, duration and terminal state; adjustments must address a named
  constraint deficit and show its margin change. Solver success and an early
  rejection's cheap timing do not qualify the complete 30 ms planning path.
  For the separately approved N1-B noncontact-prefix experiment, acceptance
  requires actual adoption of a fully screened terminal's safe prefix from two
  distinct continuous physical starts, plus an observed adjustment → reduced
  deficit → adoption chain. A checked brake and ≥1 s hold remain separate exit
  evidence. The complete prefix and brake must be checked before dispatch;
  neither a synthetic positive unit test nor truncated contact execution qualifies.
- **N1-C Native Validation:** requires N1-A/B evidence, declared model/evaluator
  identities and coverage, then explicit authorization and preregistered native
  budget. Execute uninterrupted contact, separation and stable hold using the
  original criteria. Preparing this milestone does not authorize its execution.

The shared [Evaluation contract](../../../../.agents/docs/contracts/EVALUATION.md)
and [D1–D4 decisions](../../../../.agents/docs/contracts/PHASE3D_DECISIONS.md)
retain `Q_complete = Q_contact AND Q_clearance AND Q_separation AND Q_stable`,
with persistent forbidden events and evidence coverage. Existing `joint_success`,
first-contact qualification and sampled geometry remain their original scoped
metrics until a lossless, coverage-complete mapping is validated. Surface/axis
alignment and coverage are optimization goals, not new hard scoring thresholds;
simultaneous front/rear loading is not required. Do not weaken the existing
0.95 m/s speed, 5 mm clearance, 8 cm separation or one-second hold criteria;
apply each at its original configured scope and time window.

Compare frozen fixed-handover capability separately from full navigation trials.
For the latter, all legal navigation attempts enter the denominator; also report
acceptance, success conditional on acceptance, rejection, safe exit and failure.
Split by source family before development/held-out evaluation; exposed cases
remain development evidence. Independent validation and robustness claims
require new, unexposed source families, not more frames from the same flight.

## Existing optional planning requirements


The identified contact-feedback MINCO family may explicitly select
`CONTACT_FEEDBACK_PHYSICAL_GATES`. This reports the original +0.010 m/s² /
0.001 m/s monotonic-forward shape policy separately, while preserving all
original speed, motor, reference-rate, tracking, finite-geometry, contact and
adoption gates. Unknown policies/families fail closed; the legacy family and
its default hard shape policy remain unchanged. Historical failures are not
requalified. Moving-reference support must include the current blend settling,
query cadence, handover lead and complete successor blend; mathematical support
alone never qualifies actual safe exit or contact/recovery.


An optional inverse-arrival planner may generate moving guidance requirements
for speed, altitude, vertical velocity and maneuver duration within registered
bounds. These are desired states, not synthetic observations. Real adoption
must retain sensor-derived state, motor history, reference-parent and epoch
checks, unchanged geometry/contact/dynamics gates and the 30 ms solve deadline.
Keeping a continuous parent reference does not erase observed tracking error.
Qualification requires actual physical contact and uninterrupted recovery;
ideal-reference feasibility, a timely adoption or separation alone is insufficient.

Optional `green_guidance.tracking_feedback` must check measured reference
position/velocity residuals before terminal search and again at actual adoption.
Residuals consuming the existing footprint reserve or normal-plane allowance
defer terminal entry. They do not alter the native scorer and are not calibrated
estimator confidence. Continued moving guidance must retain dynamics, scene,
deadline and splice checks. If adjustment cannot remain moving with verified
clearance, only physically completed braking/hold counts as a safe exit.
Safe exit without contact is not separation or recovery success.

## Research contract

For the distant-start experiment, navigation uses a separately registered
collision-checked corridor. The original terminal/recovery position envelope
becomes active at terminal adoption or contact, whichever occurs first. Terminal
candidates must pass that original envelope before adoption. All native contact
events are recorded throughout navigation as well; navigation contact cannot
qualify as planned first contact. No stage changes the original speed, motor,
attitude, forbidden-contact, separation or stable-hold criteria. A simulated
stop caused by missing plans is a failure, never a safe-exit result.

Implement state-conditioned autonomous handover and continuous controlled
underside contact, separation and flight recovery without RL. Handover must
not require one fixed coordinate or fixed activation time. Guidance may brake,
reposition, approach, adopt a feasible terminal plan, or reject an attempt.

The nominal moving-approach task actively guides toward a region relative to
the registered green marker and target plate. It must not use archived flight
points as its runtime guidance policy. Normal approach references retain forward
velocity; stopping belongs to a verified exit. Terminal-search rejection feeds
back into guidance, while a brake already adopted for exit must finish rather
than continuously restarting its stopping clock. Initial straight-flight sensor
alignment remains explicit; registered marker coordinates are not vision.

Handover time, terminal duration and terminal-state choice are planning decisions
conditioned on acquired state and actuator history, not a fixed nominal entry
contract. A fixed-start experiment isolates a mechanism and remains a regression
control; it must not define the only permissible upstream navigation state.
The near-contact inspection window and terminal handover are distinct events.
Contact-feasible, recovery-screened and physically validated full-cycle states
must be labeled separately; unknown post-contact feasibility is not recovery PASS.

The frozen native simulator scorer remains authoritative: qualified first
contact, no forbidden contact, physical separation and at least one second of
stable flight are required for complete success. Front/rear contact regions
need not load simultaneously. Report their geometry and contact sequence
without replacing the original scoring criteria.

## State and timing

Runtime uses acquired/delivered synthetic sensor observations and a registered
static target map. This is not visual/VIO or real sensor evidence. Ground truth
is permitted only for generating measurements and offline evaluation. Preserve
validity, impact epoch, measurement age and state time; unavailable uncertainty
is `null`, not calibrated confidence.

New references must preserve the existing tracker's command continuity and
carry parent reference, estimator generation and acquisition/validity/apply
timestamps. Reject stale, superseded or late results. Retain 5 ms control,
200 ms query period, 30 ms solver deadline and 60 ms application lead. A sampled
geometry check does not establish continuous swept-volume clearance.

Every moving guidance adoption must support both its current splice and the
next legally scheduled query, permitted solve window, registered application
leads and complete successor blend/delay, including active ancestors. Recheck
this at application; do not extrapolate a short reference or postpone the query
to hide a missing successor window. While the current splice remains supported,
evaluate the existing terminal candidates before using a still-valid, checked
brake when no terminal qualifies. A timely qualified terminal retains priority;
brake validation alone is not actual braking or a one-second stable hold.

Coordinated braking must preserve terminal position/velocity/acceleration and
segment derivative continuity while checking height, thrust-aligned attitude,
motor response and original contact constraints together. A monotonic sampled
reference does not prove monotonic actual velocity. Report closed-loop rebound.
Recovery trials must distinguish desired rotation, actual rate response and
geometric clearance. Predictive or estimated separation timing is never labeled
as detected physical contact. Optional actuator compensation retains original
motor limits and records saturation; it grants no change to physical qualification.

## Validation boundaries

Keep successful engineering witnesses and all failed evidence. Archived exposed
cases are diagnostic/regression data, not fresh held-out evidence. Freeze code
before independent evaluation. A rejected candidate, old-reference fallback,
simulation stop or clean no-contact exit is not successful contact/recovery.
Safe exit requires actual contact-free braking and stable hold under native
physics. No automatic hardware, RL, MPC, publication or budget expansion.

Local candidate feasibility on recorded states is distinct from runtime splice
adoption and physical task success. Perturbations around archived estimates are
model sensitivity checks, not a reachable-set or robustness certificate. Report
observed estimator errors against planning assumptions without treating nominal
stress values as calibrated bounds. Failure classification starts at the first
physical qualification violation, not only the later runtime termination code.

Explicitly authorized diagnostic continuation may observe flight after exceeding
the configured speed envelope. The original speed limit remains a qualification
criterion and first violation permanently invalidates complete success, even if
stable flight is subsequently observed. Report diagnostic recovery separately;
retain all other stopping conditions and a finite diagnostic speed/time budget.
The configured 0.95 m/s is an experiment envelope, not a physical speed limit or
a demonstrated boundary of recoverability.


## Approved multidirectional programme (2026-12-09)

Study front-side entries within ±45 degrees of the horizontal outward plate
normal. Initial roll/pitch are within ±5 degrees for this experimental profile,
with yaw initially along travel and then selected by the strategy. The
planner selects braking, attitude transition and finite-region contact from
current estimated vehicle/plate states. Use the registered 27.5-degree plate
and outcome-v1 semantics. Report contact duration and repeat contacts.

The first hardware milestone remains qualified first contact with separately
reviewed post-contact handling. Simulation continues to assess separation and
stable recovery. The 4 cm continuation and 10 mm/2 s hold remain separately
reported historical capabilities. Current aircraft mass and geometry require
a source-identified 160 g model before hardware migration evidence.
