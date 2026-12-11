"""Receiver-owned contact-simulation lease recording for the private PX4 bench.

This module deliberately sits below the shared ``HandoverProtocol``.  It binds
one acquired PX4 estimate to a contact-simulation registry, executes the
protocol checks, and records the phase transitions.  It never emits a motor
command and its ``formal_authority`` flag is always false.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from rm27_exchange.handover import (
    CONTACT_SIM_EXTENSION,
    CONTACT_SIM_MODE,
    CONTACT_SIM_SCOPE,
    HandoverProtocol,
    HandoverRegistry,
    build_snapshot,
    digest,
    encode,
)
from rm27_exchange.offline_contracts import NativeContext, _state_record
from rm27_exchange.validation import validate_record


def _sha(value):
    if isinstance(value, bytes):
        payload = value
    else:
        payload = encode(value).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _identity(identifier, version, value):
    return {"id": identifier, "version": version, "sha256": _sha(value)}


def _finite_vector(value, length=3):
    result = np.asarray(value, dtype=float)
    if result.shape != (length,) or not np.isfinite(result).all():
        raise ValueError("non-finite receiver state channel")
    return result.tolist()


def _quaternion(value):
    q = np.asarray(value, dtype=float)
    if q.shape != (4,) or not np.isfinite(q).all():
        raise ValueError("non-finite receiver quaternion")
    norm = float(np.linalg.norm(q))
    if not math.isfinite(norm) or abs(norm - 1.0) > 1e-6:
        raise ValueError("receiver quaternion is not unit")
    return q.tolist()


def _quaternion_matrix(value):
    """Convert receiver WXYZ telemetry to the matrix expected by the adapter."""
    w, x, y, z = _quaternion(value)
    return Rotation.from_quat([x, y, z, w]).as_matrix().tolist()


def _phase(phase, now_s, *, request_id=None, snapshot_sha256=None,
           reference_sha256=None, authority=None, reason=None):
    value = {
        "phase": phase,
        "time_s": float(now_s),
        "request_id": request_id,
        "snapshot_sha256": snapshot_sha256,
        "reference_sha256": reference_sha256,
        "authority": deepcopy(authority),
    }
    if reason is not None:
        value["reason"] = reason
    return value


class ContactLeaseRecorder:
    """Execute and retain one receiver-owned contact lease transfer.

    The recorder is intentionally explicit about its narrow scope.  It is
    useful for a private native run because the state snapshot and the lease
    phases are produced by the receiver-side checks in the same process.  It
    cannot be used to claim hardware or deployment authority.
    """

    def __init__(self, registry, initial_authority, *, parent_reference_id,
                 snapshot, request, reference, successor, request_id):
        self.registry = HandoverRegistry.from_dict(deepcopy(registry))
        if self.registry.mode != CONTACT_SIM_MODE:
            raise ValueError("contact lease recorder requires contact simulation mode")
        self.initial_authority = deepcopy(initial_authority)
        self.snapshot = deepcopy(snapshot)
        self.request = deepcopy(request)
        self.reference = deepcopy(reference)
        self.successor = deepcopy(successor)
        self.request_id = request_id
        self.protocol = HandoverProtocol(self.registry, self.initial_authority,
                                         parent_reference_id=parent_reference_id)
        self.phases = []
        self.admitted_snapshot = False
        self.committed = False
        self.closed = False

    def execute(self, *, request_time_s, accept_time_s, ack_time_s, commit_time_s):
        result = self.protocol.request(self.request, now_s=request_time_s)
        self.phases.append(_phase(
            "REQUEST", request_time_s, request_id=self.request_id,
            snapshot_sha256=digest(self.snapshot), reference_sha256=digest(self.reference),
            authority=result["authority"]))

        result = self.protocol.decide(self.request_id, "ACCEPT", now_s=accept_time_s)
        self.phases.append(_phase(
            "ACCEPT", accept_time_s, request_id=self.request_id,
            snapshot_sha256=digest(self.snapshot), reference_sha256=digest(self.reference),
            authority=result["authority"]))

        result = self.protocol.acknowledge(
            self.request_id, self.snapshot, self.reference["record"]["reference_id"],
            self.successor, now_s=ack_time_s)
        self.phases.append(_phase(
            "ACK", ack_time_s, request_id=self.request_id,
            snapshot_sha256=digest(self.snapshot), reference_sha256=digest(self.reference),
            authority=result["authority"]))
        self.admitted_snapshot = True

        result = self.protocol.tick(now_s=commit_time_s)
        expected_active = deepcopy(self.successor)
        expected_active["handoff_state"] = "ACTIVE"
        if result["status"] != "ACK" or result["authority"] != expected_active:
            raise ValueError("receiver lease did not commit at its effective time")
        self.committed = True
        self.phases.append(_phase(
            "COMMIT", commit_time_s, request_id=self.request_id,
            snapshot_sha256=digest(self.snapshot), reference_sha256=digest(self.reference),
            authority=result["authority"]))
        return result

    def record_dispatch(self, *, time_s, command_digest, sequence):
        if not self.committed or self.closed:
            raise ValueError("contact lease is not committed for dispatch")
        self.phases.append({
            "phase": "DISPATCH",
            "time_s": float(time_s),
            "request_id": self.request_id,
            "sequence": int(sequence),
            "command_sha256": command_digest,
            "authority": deepcopy(self.protocol.active),
        })

    def close(self, *, time_s, reason):
        if not self.committed or self.closed:
            raise ValueError("contact lease cannot close before commit or twice")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("close reason is required")
        self.closed = True
        self.phases.append(_phase(
            "CLOSE", time_s, request_id=self.request_id,
            snapshot_sha256=digest(self.snapshot), reference_sha256=digest(self.reference),
            authority=self.protocol.active, reason=reason))

    def witness(self, *, run_id, source_run, stream_sha256, outcome):
        status = "PASS" if self.admitted_snapshot and self.committed and self.closed else "BLOCKED"
        return {
            "record_type": "PrivateContactLeaseWitness",
            "witness_version": "0.2.0",
            "status": "PRIVATE_SIMULATION_LEASE_PASS" if status == "PASS" else
                      "PRIVATE_SIMULATION_LEASE_BLOCKED",
            "scope": "CONTACT_RECOVERY_SIMULATION_ONLY",
            "formal_authority": False,
            "run_id": run_id,
            "source_run": source_run,
            "lease": {
                "extension": CONTACT_SIM_EXTENSION,
                "scope": CONTACT_SIM_SCOPE,
                "mode": CONTACT_SIM_MODE,
                "evaluation_profile": "rm27.contact_outcome.v1",
                "trusted": False,
                "truth_for_control": False,
            },
            "snapshot": {
                "snapshot_id": self.snapshot["snapshot_id"],
                "sha256": digest(self.snapshot),
                "state_time_s": self.snapshot["state"]["record"]["state_time_s"],
                "schema": self.snapshot["state"]["schema"],
                "admitted": self.admitted_snapshot,
            },
            "protocol": {
                "request_id": self.request_id,
                "phase_records": deepcopy(self.phases),
                "initial_authority": deepcopy(self.initial_authority),
                "successor_authority": deepcopy(self.successor),
                "request_sha256": digest(self.request),
                "reference_sha256": digest(self.reference),
            },
            "native_stream": {
                "stream_sha256": stream_sha256,
                "outcome_profile": outcome.get("profile"),
                "qualified_contact": outcome.get("qualified_first_contact"),
                "separation_s": outcome.get("separation_s"),
                "recovery_passed": (outcome.get("recovery") or {}).get("passed"),
            },
            "authority": {
                "admitted_snapshot": self.admitted_snapshot,
                "protocol_pass": status == "PASS",
                "formal_authority": False,
                "reason": "private simulation scope; no hardware/shared deployment authority",
            },
        }


def _target_record(identity, target_id, center_ned, normal_ned, geom_ids):
    # Keep registration hashes JSON-stable even when the native caller supplies
    # tuples or NumPy vectors.  The record itself is written with plain lists.
    center_ned = _finite_vector(center_ned)
    normal_ned = _finite_vector(normal_ned)
    target = {
        "target_id": target_id,
        "geometry": identity,
        "armor_surface": {
            "geom_ids": list(geom_ids),
            "reference_shape": _identity("rm27-target-plate", "registered", {
                "center_ned": center_ned, "normal_ned": normal_ned,
            }),
            "surface_center_T_m": [0.0, 0.0, 0.0],
            "region_halfwidth_across_slope_m": [0.045, 0.05],
            "backing_geom_ids": [],
        },
        "target_frame_WT": {
            "parent_frame_id": "RM27_NED_FRD",
            "child_frame_id": "RM27_TARGET_FRAME",
            "translation_parent_m": list(center_ned),
            "rotation_parent_child_wxyz": [1.0, 0.0, 0.0, 0.0],
            "registration": _identity("rm27-target-frame-registration", "registered", {
                "center_ned": center_ned, "normal_ned": normal_ned,
            }),
        },
        "target_axes": ["across", "slope", "normal"],
        "surface_normal_W": list(normal_ned),
        "motion": "STATIC",
        "registration_epoch": 0,
    }
    validate_record("geometry.schema.json#/$defs/TargetGeometry", target)
    return target


def build_receiver_snapshot(*, run_id, family_id, snapshot_id, state_time_s,
                            telemetry, identity, frame, clock, profile,
                            source_artifact, target_record=None, sequence=0):
    """Build an EstimatedState from the received PX4 telemetry dictionary.

    ``telemetry`` is the receiver's already-decoded PX4 view.  No native truth
    fields are accepted by this function and all informative channel times are
    retained explicitly.
    """
    position = _finite_vector(telemetry["local_position"])
    velocity = _finite_vector(telemetry["local_velocity"])
    quaternion = _quaternion(telemetry["quaternion"])
    rates = _finite_vector(telemetry["rates"])
    local_time = float(telemetry["local_time"])
    attitude_time = float(telemetry["attitude_time"])
    if not (math.isfinite(state_time_s) and 0 <= local_time <= state_time_s
            and 0 <= attitude_time <= state_time_s):
        raise ValueError("invalid receiver telemetry timestamps")
    context = NativeContext(
        run_id, snapshot_id, sequence, frame.source_id, clock.source_id, 0,
        "PX4 ODOMETRY/LOCAL_POSITION_NED receiver estimate; contact simulation only",
        "ESTIMATED", source_record_id=f"{run_id}:telemetry:{state_time_s:.6f}")
    values = {
        "position_W_m": position,
        "velocity_W_m_s": velocity,
        # ``_state_record`` accepts a native rotation matrix and performs the
        # registered frame/body conversion before emitting canonical WXYZ.
        "q_WB_wxyz": _quaternion_matrix(quaternion),
        "body_rates_B_rad_s": rates,
    }
    measurements = {
        "position_W_m": (local_time, .2),
        "velocity_W_m_s": (local_time, .2),
        "q_WB_wxyz": (attitude_time, .2),
        "body_rates_B_rad_s": (attitude_time, .2),
    }
    state = _state_record(context, source=profile["roles"]["estimator"]["source"],
                          lineage_kind="ESTIMATED", stamp=state_time_s,
                          values=values, measurements=measurements, frame=frame,
                          clock=clock, now_s=state_time_s, max_age_s=.2,
                          identity=identity)
    for validity in state["validity"].values():
        validity["initialized"] = True
    state["metadata"]["lineage"] = [
        {"input_kind": "ESTIMATED", "source": profile["roles"]["estimator"]["source"]},
        {"input_kind": "SYNTHETIC", "source": profile["roles"]["sensor_generation"]["source"]},
        {"input_kind": "ESTIMATED", "source": profile["roles"]["estimator"]["source"],
         "transform": frame.registration_id},
        {"input_kind": "ESTIMATED", "source": profile["roles"]["estimator"]["source"],
         "transform": clock.registration_id},
    ]
    state["uncertainty"] = None
    state["metadata"]["availability"]["uncertainty"] = {
        "status": "UNKNOWN", "reason": "PX4 private trace has no qualified covariance"
    }
    state["metadata"]["extensions"] = {CONTACT_SIM_EXTENSION: {
        "version": "1", "data": {
            "scope": CONTACT_SIM_SCOPE, "trusted": False,
            "formal_authority": False,
            "evaluation_profile": "rm27.contact_outcome.v1",
            "source": "PX4_RECEIVED_ESTIMATE_NO_GROUND_TRUTH_CONTROL",
        }
    }}
    snapshot = build_snapshot(
        snapshot_id=snapshot_id,
        source={"run_id": run_id, "trajectory_family_id": family_id,
                "input_kind": "SYNTHETIC", "artifact": deepcopy(source_artifact),
                "record_locator": f"telemetry:{state_time_s:.6f}"},
        state={"schema": "state.schema.json#/$defs/EstimatedState", "record": state},
        identity=identity,
        registration={"frame": frame.registration_id, "clock": clock.registration_id},
        control_history={"availability": {"status": "UNKNOWN",
                                           "reason": "Lease boundary has no reconstructed command lease"},
                         "records": []},
        target_geometry=None if target_record is None else {
            "schema": "geometry.schema.json#/$defs/TargetGeometry",
            "record": deepcopy(target_record),
        },
    )
    return snapshot


def build_contact_registry(*, identity, frame, clock, run_id, family_id,
                           source_artifact, estimator_identity, sensor_identity,
                           truth_identity, target_record):
    profile = {
        "registration": _identity("rm27-contact-receiver-registration", "0.2.0", {
            "run_id": run_id, "family_id": family_id, "frame": frame.registration_id,
            "clock": clock.registration_id,
        }),
        "source_run_id": run_id,
        "trajectory_family_id": family_id,
        "source_artifact": deepcopy(source_artifact),
        "roles": {
            "estimator": {"source": "PX4_ESTIMATOR_ODOMETRY_PRIVATE", "identity": estimator_identity},
            "sensor_generation": {"source": "RM27_NATIVE_SENSOR_GENERATION", "identity": sensor_identity},
            "truth": {"source": "MUJOCO_TRUTH_OFFLINE_SCORING_ONLY", "identity": truth_identity},
        },
        "runtime_inputs": [{"role": "sensor_generation", "artifact": sensor_identity}],
        "scope": CONTACT_SIM_SCOPE,
        "trusted": False,
        "evaluation_profile": "rm27.contact_outcome.v1",
    }
    return {
        "identity": deepcopy(identity),
        "frame": {
            "registration_id": frame.registration_id, "source_id": frame.source_id,
            "destination_id": frame.destination_id, "source_clock_id": frame.source_clock_id,
            "epoch": frame.epoch, "source_valid_s": list(frame.source_valid_s),
            "rotation_ned_native": [list(row) for row in frame.rotation_ned_native],
            "translation_ned_m": list(frame.translation_ned_m),
            "source_body": frame.source_body, "body_origin": frame.body_origin,
        },
        "clock": {
            "registration_id": clock.registration_id, "source_id": clock.source_id,
            "destination_id": clock.destination_id, "epoch": clock.epoch,
            "source_valid_s": list(clock.source_valid_s), "scale": clock.scale,
            "offset_s": clock.offset_s, "uncertainty_s": clock.uncertainty_s,
        },
        "epoch": 0, "max_age_s": .2, "mode": CONTACT_SIM_MODE,
        "targets": {target_record["target_id"]: deepcopy(target_record)},
        "contact_simulation": profile,
    }


def make_transfer_records(*, snapshot, registry_dict, state_time_s, target_id,
                          source_owner="rm27_non_rl_navigation",
                          successor_owner="rm27_contact_recovery"):
    identity = registry_dict["identity"]
    frame_id = registry_dict["frame"]["destination_id"]
    clock_id = registry_dict["clock"]["destination_id"]
    run_id = snapshot["source"]["run_id"]
    epoch = registry_dict["epoch"]
    predecessor = {
        "vehicle_id": "asm2-private-sim",
        "owner_id": source_owner, "lease_id": "contact-navigation-lease",
        "generation": 1, "allowed_layer": "REFERENCE_TRAJECTORY",
        "phase": CONTACT_SIM_SCOPE, "lease_expires_at_s": state_time_s + 4.,
        "handoff_state": "ACTIVE",
    }
    successor = {
        "vehicle_id": "asm2-private-sim",
        "owner_id": successor_owner, "lease_id": "contact-recovery-lease",
        "generation": 2, "allowed_layer": "REFERENCE_TRAJECTORY",
        "phase": CONTACT_SIM_SCOPE, "lease_expires_at_s": state_time_s + 4.,
        "handoff_state": "PENDING",
    }
    def metadata(record_id, source, sequence):
        return {
            "contract_id": "rm27.control", "contract_version": "0.1.0-draft",
            "run_id": run_id, "record_id": record_id, "source": source,
            "sequence": sequence, "input_kind": "SYNTHETIC",
            "lineage": [{"input_kind": "SYNTHETIC", "source": "contact-lease-receiver"}],
            "clock_id": clock_id, "frame_id": frame_id, "reset_epoch": epoch,
            "availability": {}, "model": deepcopy(identity["model"]),
            "geometry": deepcopy(identity["geometry"]), "config_hash": identity["config_hash"],
        }
    effective = state_time_s + .05
    auth_record = {
        "record_type": "ControlAuthority", "metadata": metadata("contact-request-authority", source_owner, 1),
        "authority": deepcopy(predecessor),
        "handoff": {"predecessor": deepcopy(predecessor), "successor": deepcopy(successor),
                     "effective_apply_time_s": effective, "acknowledged_successor": False},
    }
    def knot(time_s):
        state = snapshot["state"]["record"]
        return {"time_s": time_s, "position_ref_W_m": deepcopy(state["position_W_m"]),
                "velocity_ref_W_m_s": deepcopy(state["velocity_W_m_s"]),
                "acceleration_ref_W_m_s2": [0., 0., 0.],
                "q_ref_WB_wxyz": deepcopy(state["q_WB_wxyz"]),
                "body_rate_ref_B_rad_s": deepcopy(state["body_rates_B_rad_s"])}
    reference_record = {
        "record_type": "ReferenceTrajectory",
        "metadata": metadata("contact-successor-reference-record", successor_owner, 1),
        "frames": {"world": "NED", "body": "FRD", "quaternion": "HAMILTON_WXYZ"},
        "authority": deepcopy(successor),
        "timing": {"generated_time_s": state_time_s + .01,
                    "apply_time_s": effective, "valid_from_s": state_time_s + .02,
                    "expires_at_s": state_time_s + .5,
                    "source_state_time_s": state_time_s,
                    "measurement_age_s": .02, "sample_period_s": .01,
                    "hold_policy": {"method": "ZERO_ORDER_HOLD",
                                     "late_sample_behavior": "REJECT_IF_EXPIRED",
                                     "missing_sample_behavior": "REJECT"}},
        "source_state_id": snapshot["state"]["record"]["metadata"]["record_id"],
        "target_id": target_id, "reference_id": "contact-successor-reference",
        "parent_id": "contact-parent-reference",
        "tracker": _identity("rm27-contact-lease-tracker", "private", {"run_id": run_id}),
        "knots": [knot(effective), knot(state_time_s + .5)],
        "interpolation": {"method": "LINEAR", "authoritative_fields": ["position_ref_W_m", "q_ref_WB_wxyz"]},
    }
    request = {
        "request_id": f"contact-request-{state_time_s:.6f}",
        "snapshot": deepcopy(snapshot),
        "reference": {"schema": "control.schema.json#/$defs/ReferenceTrajectory",
                       "record": reference_record},
        "authority": {"schema": "control.schema.json#/$defs/ControlAuthority",
                       "record": auth_record},
        "ack_deadline_s": state_time_s + .04,
    }
    return predecessor, successor, request, request["reference"], effective


def write_witness(path, witness):
    Path(path).write_text(json.dumps(witness, indent=2, allow_nan=False) + "\n")

