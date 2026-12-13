"""Consume one recorded Non-RL reference through PX4, without replaying its motors.

This is a local reference-response adapter. The owning Non-RL decoder and
ApproachTracker remain unchanged; source acquisition time is never rewritten.
The caller owns native-state freshness, lifecycle supervision and flight output.
"""
from copy import deepcopy
from dataclasses import dataclass, replace
import gzip
import hashlib
import io
import json
import math
import subprocess
import sys
from types import ModuleType
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.spatial.transform import Rotation

from runtime_contracts import Status, Timestamp, VehicleState, contract_to_dict, timestamp_age


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CANDIDATE = ROOT / "components/rm27_non_rl/.agents/runs/n1_long_paired_translation_native_01/paired_nominal_hold2"
DEFAULT_REGISTRY = ROOT / "data/shared_aircraft/aircraft.json"
DEFAULT_TRACE_SHA256 = "0e8619ba3f91e9b9b1a71181f457be7186d7f5caad4b413f882d74bf5c3c8682"
CONFIG_SHA256 = "581c7abbd2830189e60f54c23bb0d7ccbb8f86ec0d00f542d7d2d083318eafa1"
IDENTITY_SHA256 = "e624aa37596e3e4ec9c260095b2f98116e85aafeac21d6ed9bea76673053ebf9"
B = np.diag([1., -1., -1.])
RATE_ADAPTER_PROFILE = "asm2_px4_roll_reference_inverse_v1"
RATE_ADAPTER_FIRMWARE_COMMIT = "d6f12ad1c4f70ad3230afd7d86e971421e02fef4"
RATE_ADAPTER_BINARY_SHA256 = "6dd3602f0f57355688f255c9fc0458fc35504f562e0e9bbf2cd4f8db2b76fdf8"


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def rate_adapter_parameters():
    """Exact reviewed parameter subset; never infer expected values from live PX4."""
    integer = dict(CA_AIRFRAME=0, CA_METHOD=2, CA_ROTOR_COUNT=4, CA_R_REV=0,
        MC_BAT_SCALE_EN=0, MC_AIRMODE=0, IMU_GYRO_RATEMAX=250, IMU_GYRO_DNF_EN=0)
    real = dict(MC_ROLLRATE_P=.014, MC_ROLLRATE_I=.02, MC_ROLLRATE_D=.0004,
        MC_ROLLRATE_K=1., MC_ROLLRATE_FF=0., MC_RR_INT_LIM=.3, THR_MDL_FAC=0.,
        IMU_GYRO_CUTOFF=40., IMU_DGYRO_CUTOFF=20., IMU_GYRO_NF0_FRQ=0., IMU_GYRO_NF1_FRQ=0.)
    for i, (x, y, km) in enumerate(((.0275, -.041, -.018), (.0275, .041, .018),
                                    (-.0275, .041, -.018), (-.0275, -.041, .018))):
        real[f"CA_R{i}_SLEW"] = 0.
        for name, value in dict(PX=x, PY=y, PZ=-.0014447266003116965, AX=0., AY=0., AZ=-1., CT=6.5, KM=km).items():
            real[f"CA_ROTOR{i}_{name}"] = value
    return {**{name: dict(type=6, value=value) for name, value in integer.items()},
            **{name: dict(type=9, value=float(np.float32(value))) for name, value in real.items()}}


def _read(path, limit, expected=None):
    path = Path(path)
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"Reference input exceeds its byte limit: {path}")
    digest = hashlib.sha256(raw).hexdigest()
    if expected is not None and digest != expected:
        raise ValueError(f"Reference input SHA256 mismatch: {path}")
    return raw, {"path": str(path.resolve()), "sha256": digest}


def _archived_codec(directory, expected):
    """The original runtime archive omitted the codec. Recover its exact Git blob once."""
    supplied = directory / "runtime_sources/reference_codec.py"
    if supplied.exists():
        return supplied
    path = ROOT / ".agents/runs/paired_nominal_hold2" / expected / "reference_codec.py"
    if not path.exists():
        revision = "54a375141dd77180123fb1ea912ea5cec17779f4"
        blob = f"{revision}:components/rm27_non_rl/rm27_non_rl/reference_codec.py"
        result = subprocess.run(["git", "-C", str(ROOT), "cat-file", "blob", blob],
                                capture_output=True, timeout=10)
        if result.returncode or hashlib.sha256(result.stdout).hexdigest() != expected:
            raise ValueError(f"Missing pinned codec {blob}. Supply the original at {supplied}")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as out:
            out.write(result.stdout)
    return path


def _recorded_modules(directory, saved_hashes, sources):
    """Use only verified source bytes, never the active Non-RL package or cached pyc files."""
    prefix = "components/rm27_non_rl/rm27_non_rl/"
    codec = _archived_codec(directory, saved_hashes[prefix + "reference_codec.py"])
    paths = (directory / "runtime_sources/asm2_contact_control.py", codec)
    verified = []
    for path in paths:
        key = prefix + path.name
        raw, sources[key] = _read(path, 2 * 1024**2, saved_hashes[key])
        verified.append((path, raw))

    # The decoder imports .asm2_contact_control. Give each recording a private
    # package during initialization, without changing the process search path.
    name = f"_paired_hold_{id(verified):x}"
    package = ModuleType(name)
    package.__path__ = []
    sys.modules[name] = package
    try:
        for path, raw in verified:
            module = ModuleType(f"{name}.{path.stem}")
            module.__file__, module.__package__ = str(path), name
            sys.modules[module.__name__] = module
            setattr(package, path.stem, module)
            exec(compile(raw, str(path), "exec", dont_inherit=True), module.__dict__)
        return package
    finally:
        for path, _ in verified:
            sys.modules.pop(f"{name}.{path.stem}", None)
        sys.modules.pop(name, None)


@dataclass(frozen=True)
class SavedReference:
    record: dict
    reference: object
    config: dict
    metadata: dict
    receipt: dict
    start_s: float
    end_s: float
    motion_duration_s: float
    hold_duration_s: float
    start_position_saved_m: tuple
    goal_position_saved_m: tuple
    controller: ModuleType

    @property
    def duration_s(self):
        return self.motion_duration_s + self.hold_duration_s

    @property
    def maximum_collective_N(self):
        return 4. * self.metadata["max_rotor_thrust_N"]

    @property
    def rate_limit(self):
        return .95 * self.config["maximum_rate_rad_s"]


def rate_adapter_model_identity(candidate):
    """The fixed roll-only model declared as data to the independent fixture."""
    if (not isinstance(candidate, SavedReference) or
            candidate.receipt["trace"]["sha256"] != DEFAULT_TRACE_SHA256 or
            candidate.receipt["plant_metadata"]["sha256"] != "f4a5c52e8c06de893d3dc99b5544ba4408f03eed812bee52b595ee52db860b08"):
        raise ValueError("Roll reference adapter requires the pinned ASM2 candidate and metadata")
    metadata = candidate.metadata
    if (metadata["mass_kg"], metadata["motor_time_constant_s"], metadata["max_rotor_thrust_N"],
            metadata["inertia_body_kg_m2"][0][0]) != (.142, .04, 1.103625, .00011150257838327968):
        raise ValueError("Roll reference adapter model coefficients changed")
    parameters = rate_adapter_parameters()
    p = {name: item["value"] for name, item in parameters.items()}
    effectiveness = np.array([[-p[f"CA_ROTOR{i}_PY"], p[f"CA_ROTOR{i}_PX"],
                               p[f"CA_ROTOR{i}_KM"], -1.] for i in range(4)]).T
    effectiveness *= np.array([p[f"CA_ROTOR{i}_CT"] for i in range(4)])
    mixer = np.linalg.inv(effectiveness)
    scale = max(np.sqrt(np.sum(mixer[:, axis] ** 2) / 2.) for axis in (0, 1))
    physical_roll = np.asarray(metadata["mixer_collective_and_body_torque_per_rotor_N"])[1]
    b = float(physical_roll @ (mixer[:, 0] / scale) * metadata["max_rotor_thrust_N"]
              / metadata["inertia_body_kg_m2"][0][0])
    P, I, D = [p[f"MC_ROLLRATE_{key}"] * p["MC_ROLLRATE_K"] for key in ("P", "I", "D")]
    s = np.poly1d([1., 0.])
    wg, wd = 2 * np.pi * p["IMU_GYRO_CUTOFF"], 2 * np.pi * p["IMU_DGYRO_CUTOFF"]
    Dg, Dd, pi = np.poly1d([1., np.sqrt(2) * wg, wg ** 2]), np.poly1d([1., wd]), np.poly1d([P, I])
    numerator = b * pi * Dg * Dd
    denominator = s ** 2 * (.04 * s + 1) * Dg * Dd + b * wg ** 2 * (pi * Dd + D * s ** 2 * wd)
    return dict(profile=RATE_ADAPTER_PROFILE, firmware_commit=RATE_ADAPTER_FIRMWARE_COMMIT,
        binary_sha256=RATE_ADAPTER_BINARY_SHA256, parameters=parameters,
        control_rate_hz=50., physics_dt_s=.001, reference_grid_dt_s=.001, Q_tau_s=.02,
        translation_gains=[2., 2.], attitude_gain=7., axes="SAVED_WORLD_ROLL_ONLY",
        metadata=dict(sha256=candidate.receipt["plant_metadata"]["sha256"],
            registry_sha256=candidate.receipt["aircraft_registry"]["sha256"],
            mass_kg=metadata["mass_kg"], motor_time_constant_s=metadata["motor_time_constant_s"],
            max_rotor_thrust_N=metadata["max_rotor_thrust_N"],
            inertia_body_kg_m2=deepcopy(metadata["inertia_body_kg_m2"])),
        rate_model=dict(numerator=numerator.c.tolist(), denominator=denominator.c.tolist(),
                        roll_acceleration_gain=b, allocator="PX4_NORMALIZED_COMMON_ROLL_PITCH_SEQUENTIAL_DESATURATION"),
        reference_sha256=candidate.receipt["reference_sha256"],
        source_sha256={name: item["sha256"] for name, item in candidate.receipt["sources"].items()},
        scope="SITL_REFERENCE_ONLY; provisional inertia/motor model; no arbitrary-axis or hardware qualification")


@dataclass(frozen=True)
class PreparedRateAdapter:
    profile: str
    model_sha256: str
    reference_sha256: str
    identity_json: str
    time_s: tuple
    world_roll_rate_rad_s: tuple
    table_sha256: str

    def at(self, elapsed_s):
        if (type(elapsed_s) not in (int, float) or not math.isfinite(elapsed_s)
                or not 0 <= elapsed_s <= self.time_s[-1]):
            raise ValueError("Reference feedforward time is outside its prepared support")
        return float(np.interp(elapsed_s, self.time_s, self.world_roll_rate_rad_s))

    def receipt(self):
        return dict(profile=self.profile, model_sha256=self.model_sha256,
            model_identity=json.loads(self.identity_json), table_sha256=self.table_sha256,
            samples=len(self.time_s), duration_s=self.time_s[-1],
            peak_prefiltered_rate_rad_s=max(abs(value) for value in self.world_roll_rate_rad_s),
            construction="EXACT_SAVED_ACCELERATION_JERK_1MS_FOH_THEN_RUNTIME_INTERPOLATION; NO_REFERENCE_TIME_SHIFT")


def prepare_rate_adapter(candidate, *, profile, expected_model_sha256, rate_hz=50.):
    """Construct the bounded feedforward before transport/arming, once per mission."""

    if profile != RATE_ADAPTER_PROFILE or type(rate_hz) not in (int, float) or rate_hz != 50.:
        raise ValueError("Reference rate adapter requires its explicit roll-only 50 Hz profile")
    identity = rate_adapter_model_identity(candidate)
    digest = _digest(identity)
    if expected_model_sha256 != digest:
        raise ValueError("Reference rate model identity mismatch")
    times = np.arange(round(candidate.duration_s / .001) + 1) * .001
    if len(times) != 3001 or times[-1] != 3.:
        raise ValueError("Reference rate adapter requires the original 1 s motion plus 2 s hold")
    references = np.asarray([candidate.reference.at(candidate.start_s + time) for time in times])
    angular_velocity = candidate.controller._reference_angular_velocity
    nominal = np.asarray([angular_velocity(a, j) for _, _, a, j in references])
    if (nominal.shape != (3001, 3) or not np.isfinite(nominal).all()
            or np.any(np.abs(nominal[:, 1:]) > 1e-12)):
        raise ValueError("Prepared reference must have finite roll-only nominal angular feedforward")
    model = identity["rate_model"]
    inverse_den = np.polymul(model["numerator"], np.polymul([.02, 1.], [.02, 1.]))
    _, adapted, _ = signal.lsim((model["denominator"], inverse_den), nominal[:, 0], times, interp=True)
    # Keep all the original correction allowance. Do not hide an excessive
    # prefilter output by clipping it or weakening the packet rate limit.
    if (not np.isfinite(adapted).all() or np.max(np.abs(adapted))
            + candidate.config["controller_rate_limit_rad_s"] > candidate.rate_limit):
        raise ValueError("Prepared reference exceeds the original angular-rate envelope")
    table_sha256 = hashlib.sha256(np.asarray([times, adapted], dtype="<f8").T.tobytes()).hexdigest()
    return PreparedRateAdapter(profile, digest, candidate.receipt["reference_sha256"],
        json.dumps(identity, sort_keys=True, separators=(",", ":"), allow_nan=False),
        tuple(float(value) for value in times), tuple(float(value) for value in adapted), table_sha256)


def load_candidate(candidate_dir=DEFAULT_CANDIDATE, *, expected_trace_sha256=DEFAULT_TRACE_SHA256,
                   aircraft_registry=DEFAULT_REGISTRY):
    """Load the named 8.89 s adoption, preserving its complete reference ancestry."""
    from rm27_contact_physics import control, model, teacher_interface

    if (not isinstance(expected_trace_sha256, str) or len(expected_trace_sha256) != 64
            or any(c not in "0123456789abcdef" for c in expected_trace_sha256)):
        raise ValueError("An explicit trace SHA256 is required")
    directory = Path(candidate_dir)
    raw, trace_receipt = _read(directory / "trace.jsonl.gz", 8 * 1024**2, expected_trace_sha256)
    config_raw, config_receipt = _read(directory / "config.json", 128 * 1024, CONFIG_SHA256)
    identity_raw, identity_receipt = _read(directory / "experiment_identity.json", 256 * 1024, IDENTITY_SHA256)
    config, identity = json.loads(config_raw), json.loads(identity_raw)
    if not identity["unchanged"] or identity["before"] != identity["after"]:
        raise ValueError("Candidate source identity changed during its recorded execution")
    saved_hashes = identity["before"]
    sources = {}
    for module, key in (
        (control, "components/rm27_sim/packages/physics/src/rm27_contact_physics/control.py"),
        (model, "components/rm27_sim/packages/physics/src/rm27_contact_physics/model.py"),
        (teacher_interface, "components/rm27_sim/packages/physics/src/rm27_contact_physics/teacher_interface.py"),
    ):
        _, sources[key] = _read(module.__file__, 2 * 1024**2, saved_hashes[key])
    registry_path = Path(aircraft_registry)
    registry_raw, registry_receipt = _read(registry_path, 64 * 1024,
        saved_hashes["components/rm27_sim/data/shared_aircraft/aircraft.json"])
    registry = json.loads(registry_raw)
    metadata_raw, metadata_receipt = _read(registry_path.parent / registry["plant_metadata"], 128 * 1024,
        saved_hashes["components/rm27_sim/data/shared_aircraft/v1.0.0/models/plant.json"])
    metadata = json.loads(metadata_raw)
    if (registry["aircraft"], registry["release"], registry["mujoco_proxy"], registry["body_axes"],
            registry["mass_kg"], metadata["mass_kg"]) != ("ASM2", "1.0.0", "0.1.0", "FLU", .142, .142):
        raise ValueError("Saved reference requires the recorded ASM2 142 g model")

    record, last_time, decoded_bytes, rows = None, -math.inf, 0, 0
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        while line := stream.readline(256 * 1024 + 1):
            decoded_bytes += len(line)
            rows += 1
            if len(line) > 256 * 1024 or decoded_bytes > 32 * 1024**2 or rows > 10000:
                raise ValueError("Decoded reference trace exceeds its bounded read")
            row = json.loads(line)
            when = row["time_s"]
            if type(when) not in (int, float) or not math.isfinite(when) or when < last_time:
                raise ValueError("Reference trace has an invalid or reversed time")
            last_time = when
            if "continuation_reference" in row:
                if record is not None or abs(when - 8.89) > 1e-10 or row["phase"] != "POST_RECOVERY_CONTINUATION":
                    raise ValueError("Expected exactly the recorded 8.89 s continuation adoption")
                record = row["continuation_reference"]
    if record is None:
        raise ValueError("Recorded continuation reference is missing")
    recorded = _recorded_modules(directory, saved_hashes, sources)
    reference = recorded.reference_codec.reference_from_record(record)
    settings = config["post_recovery_continuation"]
    motion, hold = settings["duration_s"], settings["hold_s"]
    if (motion, hold, settings["displacement_m"]) != (1., 2., .04):
        raise ValueError("Expected the original 1 s / 4 cm command and 2 s hold")
    start = np.asarray(reference.at(reference.start), dtype=float)
    finish = np.asarray(reference.at(reference.start + motion), dtype=float)
    if (abs(reference.start - 8.89) > 1e-10 or start.shape != (4, 3) or finish.shape != (4, 3) or
            not np.isfinite(np.r_[start, finish]).all() or
            not np.allclose(start[1:], 0., rtol=0, atol=1e-9) or
            not np.allclose(finish[1:], 0., rtol=0, atol=1e-9) or
            not math.isclose(float(np.linalg.norm(finish[0] - start[0])), .04, rel_tol=0, abs_tol=1e-10) or
            last_time < reference.start + motion + hold - 1e-10 or reference.end < last_time):
        raise ValueError("Recorded reference does not cover the stationary start, displacement and hold")
    for when in (reference.start + motion + 1., reference.start + motion + hold):
        if not np.allclose(reference.at(when), finish, rtol=0, atol=1e-9):
            raise ValueError("Recorded reference is not constant during its declared hold")
    receipt = dict(trace=trace_receipt, config=config_receipt, identity=identity_receipt, sources=sources,
        aircraft_registry=registry_receipt, plant_metadata=metadata_receipt,
        reference_sha256=hashlib.sha256(json.dumps(record, sort_keys=True, separators=(",", ":"),
            allow_nan=False).encode()).hexdigest(), adoption_s=8.89, observed_end_s=last_time,
        reference_end_s=reference.end, motion_duration_s=motion, hold_duration_s=hold,
        displacement_saved_m=(finish[0] - start[0]).tolist(), mass_kg=metadata["mass_kg"],
        scope="SAVED_REFERENCE_CTBR_RESPONSE_NOT_ORIGINAL_DIRECT_MOTOR_CONTACT_OR_RECOVERY")
    return SavedReference(record, reference, config, metadata, receipt, reference.start, reference.end,
                          motion, hold, tuple(start[0]), tuple(finish[0]), recorded.asm2_contact_control)


class SavedReferenceTracker:
    """Frozen registration, stamped short prediction and prepared roll feedforward."""

    def __init__(self, candidate, *, hover_goal_ned_m, initial_yaw_rad, start_host_s, rate_hz, prepared_adapter):
        hover = np.asarray(hover_goal_ned_m, dtype=float)
        if (not isinstance(candidate, SavedReference) or hover.shape != (3,) or not np.isfinite(hover).all()
                or any(type(v) not in (int, float) or not math.isfinite(v)
                       for v in (initial_yaw_rad, start_host_s, rate_hz))
                or start_host_s < 0 or rate_hz != 50.):
            raise ValueError("Saved-reference registration requires finite hover, yaw, time and 50 Hz")
        if (type(prepared_adapter) is not PreparedRateAdapter or prepared_adapter.profile != RATE_ADAPTER_PROFILE
                or prepared_adapter.reference_sha256 != candidate.receipt["reference_sha256"]):
            raise ValueError("Saved-reference tracker requires its adapter prepared before flight")
        self.candidate, self.start_host_s = candidate, start_host_s
        self.prepared_adapter = prepared_adapter
        self.hover = hover.copy()
        self.C = Rotation.from_euler("z", initial_yaw_rad).as_matrix() @ B
        self.p0 = np.asarray(candidate.start_position_saved_m)
        for array in (self.hover, self.C, self.p0):
            array.setflags(write=False)
        config = deepcopy(candidate.config)
        config["control_dt_s"] = 1. / rate_hz
        self.tracker = candidate.controller.ApproachTracker(deepcopy(candidate.metadata), config)
        self.source_identity = self.last_host_s = self.last_acquisition_ns = None
        self.last_diagnostic = None
        self.receipt = dict(hover_goal_ned_m=self.hover.tolist(), initial_yaw_rad=initial_yaw_rad,
            saved_to_local_ned_rotation=self.C.tolist(), source_start_s=candidate.start_s,
            start_host_s=start_host_s, original_control_dt_s=candidate.config["control_dt_s"],
            control_dt_s=config["control_dt_s"], translation_gains=[2., 2.],
            original_translation_gains=self.tracker.translation_gains.tolist(),
            rate_adapter=prepared_adapter.receipt(),
            motor_feedforward="DISCARDED_PX4_OWNS_RATE_LOOP_AND_ALLOCATION",
            original_continuation_gain_ramp_integral_and_estimator="NOT_REPLAYED")

    def reference_time(self, now_host_s):
        if type(now_host_s) not in (int, float) or not math.isfinite(now_host_s):
            raise ValueError("Reference playback requires a finite host time")
        elapsed = now_host_s - self.start_host_s
        if not math.isfinite(elapsed) or not 0 <= elapsed <= self.candidate.end_s - self.candidate.start_s:
            raise ValueError("Host reference time is outside the saved trajectory support")
        return self.candidate.start_s + elapsed

    def reference_ned(self, now_host_s):
        p, v, a, jerk = self.candidate.reference.at(self.reference_time(now_host_s))
        return (self.hover + self.C @ (p - self.p0), self.C @ v, self.C @ a, self.C @ jerk)

    def estimate(self, vehicle):
        from rm27_contact_physics.model import VehicleEstimate

        if (type(vehicle) is not VehicleState or vehicle.validity is not Status.VALID
                or vehicle.source.kind == "ground_truth" or vehicle.frame != "local_ned"
                or vehicle.angular_velocity_frame != "body_frd" or vehicle.angular_velocity_rad_s is None
                or vehicle.stamp.clock_domain != "px4_boot"):
            raise ValueError("Tracker requires a valid native PX4 NED/body-FRD estimate")
        q = np.asarray(vehicle.orientation_wxyz)
        if not np.isclose(q @ q, 1., rtol=0, atol=2e-6):
            raise ValueError("Tracker requires a unit native quaternion")
        rotation = Rotation.from_quat(q[[1, 2, 3, 0]]).as_matrix()
        return VehicleEstimate(self.p0 + self.C.T @ (np.asarray(vehicle.position_m) - self.hover),
            self.C.T @ np.asarray(vehicle.linear_velocity_m_s), self.C.T @ rotation @ B,
            B @ np.asarray(vehicle.angular_velocity_rad_s), vehicle.stamp.timestamp_ns / 1e9,
            source=vehicle.source.id)

    def command(self, vehicle, now_host_s, *, decision_stamp, native_age_bounds_s):
        from rm27_contact_physics.teacher_interface import RateThrust

        reference_time = self.reference_time(now_host_s)
        state = self.estimate(vehicle)
        identity = (vehicle.source.id, vehicle.source.epoch, vehicle.source.kind,
                    vehicle.stamp.clock_domain, vehicle.stamp.clock_epoch, vehicle.stamp.semantic)
        if self.source_identity is not None and identity != self.source_identity:
            raise ValueError("Reference tracking source or clock epoch changed")
        if ((self.last_host_s is not None and now_host_s <= self.last_host_s) or
                (self.last_acquisition_ns is not None and vehicle.stamp.timestamp_ns < self.last_acquisition_ns)):
            raise ValueError("Reference tracking time reversed or repeated a control tick")
        if (type(decision_stamp) is not Timestamp or decision_stamp.clock_domain != "linux_monotonic"
                or decision_stamp.timestamp_ns != round(now_host_s * 1e9)):
            raise ValueError("Reference prediction requires the original typed host decision time")
        age, minimum, maximum, error = timestamp_age(vehicle.stamp, decision_stamp)
        if (error is not None or maximum > self.candidate.config["max_observation_age_s"]
                or native_age_bounds_s != (minimum, maximum)):
            raise ValueError("Reference prediction requires unchanged valid native time evidence")
        # This is an explicit derived control input. The original VehicleState,
        # native acquisition stamp and first immutable mapping proof stay intact.
        derived = replace(state, position=state.position + age * state.velocity,
            rotation=state.rotation @ Rotation.from_rotvec(age * state.omega_body).as_matrix(),
            timestamp=state.timestamp + age, source="PX4_ODOMETRY_CV_BODY_RATE_DERIVED")
        action, motors, clipped = self.tracker.command(derived, self.candidate.reference, reference_time,
                                                       translation_gains=(2., 2.))
        if self.tracker.rate_limited or np.any(np.abs(self.tracker.reference_rate[1:]) > 1e-12):
            raise ValueError("Reference adapter requires unmodified roll-only nominal feedforward within owner limits")
        adapted_roll = self.prepared_adapter.at(now_host_s - self.start_host_s)
        world_delta = np.array([adapted_roll - self.tracker.reference_rate[0], 0., 0.])
        adapted_body_rate = action.body_rates_flu_rad_s + derived.rotation.T @ world_delta
        if not np.isfinite(adapted_body_rate).all() or np.linalg.norm(adapted_body_rate) > self.candidate.rate_limit:
            raise ValueError("Adapted body rate exceeds the original packet envelope")
        action = RateThrust(adapted_body_rate, action.collective_force_N)
        self.source_identity, self.last_host_s = identity, now_host_s
        self.last_acquisition_ns = vehicle.stamp.timestamp_ns
        self.last_diagnostic = dict(source=contract_to_dict(vehicle.source),
            acquisition_stamp=contract_to_dict(vehicle.stamp), reference_time_s=reference_time,
            elapsed_s=now_host_s-self.start_host_s, reference_ned_m=self.reference_ned(now_host_s)[0].tolist(),
            position_error_saved_m=(self.candidate.reference.at(reference_time)[0]-derived.position).tolist(),
            prediction=dict(method="CONSTANT_VELOCITY_CONSTANT_BODY_RATE", horizon_s=age,
                age_bounds_s=[minimum, maximum], decision_stamp=contract_to_dict(decision_stamp),
                decision_in_px4_clock_nominal_ns=vehicle.stamp.timestamp_ns + round(age * 1e9),
                decision_in_px4_clock_bounds_ns=[vehicle.stamp.timestamp_ns + round(value * 1e9)
                                                  for value in (minimum, maximum)],
                derived_position_saved_m=derived.position.tolist(),
                derived_rotation_body_flu_to_saved=derived.rotation.tolist(),
                source_acquisition_rewritten=False, physical_prediction_error_bound="NOT_IDENTIFIED"),
            nominal_world_rate_rad_s=self.tracker.reference_rate.tolist(),
            adapted_world_roll_rate_rad_s=adapted_roll, feedforward_model_sha256=self.prepared_adapter.model_sha256,
            body_rates_flu_rad_s=action.body_rates_flu_rad_s.tolist(), collective_force_N=action.collective_force_N,
            reference_rate_limited=self.tracker.rate_limited, discarded_motor_command_N=motors.tolist(),
            discarded_motor_command_basis="ORIGINAL_TRACKER_BEFORE_REFERENCE_PREFILTER",
            discarded_motor_command_clipped=bool(clipped), motor_command_applied=False)
        return action
