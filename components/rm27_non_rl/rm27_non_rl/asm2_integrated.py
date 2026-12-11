"""Continuous native contact experiment with sensor-only runtime inputs."""
from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import gzip
import heapq
import json
from pathlib import Path
import shutil
import time

import mujoco
from .geometry import _compiled_contact_geometry
import numpy as np
from scipy.spatial.transform import Rotation

from rm27_contact_physics.model import TargetState, VehicleEstimate
from rm27_contact_physics.control import Septic
from rm27_contact_physics.teacher_interface import RateThrust
from rm27_sim.simulation import asm2 as native
from rm27_sim.simulation import clearance as scene_clearance
from rm27_sim.experiments import asm2_sensor_recording as sensor_recording
from .asm2_contact_control import ApproachTracker, LocalRecoveryReference, Observation, Reference, feedback, nominal_start, plan_reference, scheduled_recovery_reference, leveling_clearance, clearance_limited_recovery
from .asm2_estimation_integrity import CapabilitySupervisor, ImpactEvent, Source, StateSample
from .asm2_recovery_initialization import EventAwareRecovery, RecoveryInitializationError
from .asm2_sensor_estimator import PairedTranslationConfig, SensorEstimator, SensorEstimatorConfig, time_ns
from rm27_sim.experiments.asm2_sensor_recording import SensorRecorder
from .asm2_guidance import AutonomousGuidance, PendingPlan, SceneClearance, continuous
from .paths import ROOT


def _stable_window_evidence(trace, since, end, native_dt):
    """Raw endpoint coverage of the legacy stable window, without re-scoring."""
    if since is None:
        return None
    start_ns, end_ns = time_ns(since), time_ns(end)
    intervals = [row['native_interval'] for row in trace
                 if time_ns(row['native_interval']['start_s']) >= start_ns
                 and time_ns(row['native_interval']['end_s']) <= end_ns]
    cursor, count, complete = start_ns, 0, True
    for interval in intervals:
        complete &= time_ns(interval['start_s']) == cursor
        cursor = time_ns(interval['end_s'])
        count += interval['completed_steps']
    complete &= cursor == end_ns and count * time_ns(native_dt) == end_ns-start_ns
    return dict(start_s=since, end_s=end, completed_steps=count, complete=bool(complete),
        finite=bool(intervals) and all(r['finite'] for r in intervals),
        speed_max_m_s=max((r['speed_max_m_s'] for r in intervals), default=None),
        tilt_max_deg=max((r['tilt_max_deg'] for r in intervals), default=None),
        rate_max_rad_s=max((r['rate_max_rad_s'] for r in intervals), default=None),
        height_min_m=min((r['height_min_m'] for r in intervals), default=None),
        held_estimate_valid_through_end={name: bool(intervals) and all(
            r['held_estimate_valid_through_end'][name] for r in intervals)
            for name in ('attitude', 'body_rate', 'position', 'velocity')},
        scope='START_AND_EVERY_COMPLETED_NATIVE_ENDPOINT; NOT_CONTINUOUS_EXTREMA_OR_NEW_SCORER')


class _RecoveryCompletion:
    """Freeze the first legacy completion, independently of later execution."""
    def __init__(self):
        self.end = self.since = self.recovered = None

    def latch(self, since, end, recovered):
        if self.end is None:
            self.since, self.end, self.recovered = since, end, bool(recovered)


def _extended_joint_success(qualified_contact, recovered, continuation_success, failure,
                            forbidden, secondary):
    return bool(qualified_contact and recovered and continuation_success and failure is None
                and not forbidden and not secondary)


def reference_record(reference, *, include_history=False):
    """Record actual reference composition, including deferred C3 motion.

    Ordinary records keep the existing adoption-log format. A deferred wrapper
    needs its complete parent/motion package: its header interpolant alone is
    not the curve that the controller executes.
    """
    from .minco_terminal import DeferredReference
    from .reference_codec import _ExecutionDomainReference

    if isinstance(reference, _ExecutionDomainReference):
        raise ValueError('EXECUTION_DOMAIN_VIEW_IS_NOT_A_LIVE_REFERENCE')

    if hasattr(reference, 'terminal_reference'):
        record = reference_record(reference.terminal_reference, include_history=include_history)
        # The nested terminal is authoritative. Do not repeat its complete
        # deferred motion/ancestry in this envelope's otherwise identical header.
        record.pop('deferred_reference', None)
        record.pop('previous', None)
        record.update(end_s=reference.end, preview=None,
            noncontact_prefix=dict(terminal=reference_record(reference.terminal_reference,
                                                            include_history=include_history),
                # The package already carries this terminal parent. Preserve
                # its start reference instead of embedding another owned tree.
                brake=reference_record(reference.brake_reference),
                terminal_parameters=reference.terminal_parameters))
        return record
    record = dict(start_s=reference.start, end_s=reference.end,
                polynomial_coefficients=reference.trajectory.c.tolist(),
                polynomial_duration_s=reference.trajectory.duration,
                aligned_s=reference.aligned, blend_s=reference.blend, blend_delay_s=reference.blend_delay_s,
                previous_start_s=None if reference.previous is None else reference.previous.start,
                forward_segments=None if reference.forward_segments is None else
                    [dict(duration_s=s.duration, coefficients=s.c.tolist()) for s in reference.forward_segments],
                forward_axis=None if reference.forward_axis is None else reference.forward_axis.tolist(),
                vertical_segments=None if reference.vertical_segments is None else
                    [dict(duration_s=s.duration, coefficients=s.c.tolist()) for s in reference.vertical_segments],
                preview=reference.contact_preview)
    if isinstance(reference, DeferredReference):
        record.update(reference_type='DEFERRED_REFERENCE',
            polynomial_role='HEADER_INTERPOLANT_NOT_EXECUTED',
            deferred_reference=dict(departure_s=reference.departure,
                parent=None if reference.previous is None else
                    reference_record(reference.previous, include_history=True),
                motion=reference_record(reference.motion, include_history=True),
                construction_receipt=reference.construction_receipt))
    elif include_history and reference.previous is not None:
        record['previous'] = reference_record(reference.previous, include_history=True)
    return record


def gate_samples(estimate, normal, target_position, config):
    now = estimate['time_s']
    samples = []
    world = estimate.get('world_alignment_observed', False)
    for name, field, frame in (
        ('attitude', 'rotation_body_to_local', 'body_FLU_to_world'),
        ('body_rate', 'angular_velocity_body_rad_s', 'body_FLU'),
        ('position', 'position_m', 'world'), ('velocity', 'velocity_m_s', 'world'),
    ):
        channel = estimate['channels'][name]
        if channel['acquisition_s'] is None:
            continue
        acquired = time_ns(channel['acquisition_s'])/1e9
        delivered = time_ns(channel['delivery_s'])/1e9
        samples.append(StateSample(name, estimate[field], acquired, delivered, now,
            estimate['epoch_id'], frame, Source.SYNTHETIC,
            .05 if name in ('position', 'velocity') else .01,
            valid=channel['valid'] and (world or name == 'body_rate'), propagated=now != acquired))
    rotation = np.asarray(estimate['rotation_body_to_local'])
    velocity = np.asarray(estimate['velocity_m_s'])
    valid = all(channel['valid'] for channel in estimate['channels'].values()) and world
    derived = [
        ('surface_normal', normal, 'world'),
        ('position_target', target_position, 'world'),
        ('attitude_stable', rotation[2, 2] >= np.cos(np.deg2rad(config['recovery_tilt_deg'])), 'predicate'),
        ('velocity_stable', np.linalg.norm(velocity) <= config['recovery_speed_m_s'], 'predicate'),
        ('vertical_clearance', (np.asarray(estimate['position_m'])-target_position) @ normal > .08, 'predicate'),
        ('vertical_velocity', velocity[2], 'world_up'),
    ]
    for name, value, frame in derived:
        samples.append(StateSample(name, value, now, now, now, estimate['epoch_id'], frame,
                                   Source.SYNTHETIC, .01, valid=valid))
    return samples


class FlightRuntime:
    def __init__(self, metadata, mapping, config, *, method='online', initialize=True, clearance=None,
                 handover_gate=None):
        self.config, self.metadata, self.method = config, metadata, method
        self.recovery_controller = config.get('recovery_controller', 'feedback')
        if self.recovery_controller not in ('feedback', 'approach_tracker'):
            raise ValueError('UNKNOWN_RECOVERY_CONTROLLER')
        self.direct_event_recovery = config.get('direct_event_recovery', False)
        if not isinstance(self.direct_event_recovery, bool) or (
                self.direct_event_recovery and self.recovery_controller != 'approach_tracker'):
            raise ValueError('DIRECT_EVENT_RECOVERY_REQUIRES_APPROACH_TRACKER')
        if self.recovery_controller == 'approach_tracker' and not all(config.get(name) for name in (
                'scheduled_separation', 'incremental_clearance_recovery', 'recovery_motor_lead')):
            raise ValueError('DIRECT_TRACKER_REQUIRES_SCHEDULED_INCREMENTAL_MOTOR_RECOVERY')
        self.continuation = None
        if config.get('post_recovery_continuation') is not None:
            if self.recovery_controller != 'approach_tracker':
                raise ValueError('CONTINUATION_REQUIRES_DIRECT_SCHEDULED_RECOVERY')
            from .continuation import PostRecoveryContinuation
            self.continuation = PostRecoveryContinuation(config)
        self.continuation_clearance = clearance
        self.last_issued_motors = None
        self.scheduled_retreat_speed = config.get('scheduled_recovery_retreat_speed_m_s', .30)
        if not np.isfinite(self.scheduled_retreat_speed) or self.scheduled_retreat_speed < 0.:
            raise ValueError('INVALID_SCHEDULED_RECOVERY_RETREAT_SPEED')
        self.normal = np.asarray(mapping['armor_normal'], dtype=float)
        self.normal /= np.linalg.norm(self.normal)
        self.center = np.asarray(mapping['armor_surface_center_m'])
        observer = (config.get('post_recovery_continuation') or {}).get('translation_observer')
        self.estimator = SensorEstimator(SensorEstimatorConfig(
            external_frame_registration='SENSOR_FLIGHT_ALIGNMENT_REQUIRED',
            paired_translation=None if observer is None else PairedTranslationConfig(**observer)))
        self.supervisor = CapabilitySupervisor()
        self.tracker = ApproachTracker(metadata, config)
        self.tracker.normal_feedback_axis = self.normal.copy()
        self.initialize = initialize
        self.records, self.pending = [], []
        self.alignment = None
        self.event = None
        self.latest_external = None
        self.reference = None
        self.recovery = None
        self.phase = 'ALIGNMENT_FLIGHT'
        self.replans = []
        self.next_plan = 0.
        self.hold_position = None
        self.first_recovery_command = None
        self.first_plan = None
        self.pending_reference = None
        self.handover = None
        self.last_diagnostic = None
        self.scheduled_release_since = None
        self.release_initial_velocity = None
        self.trigger_kind = None
        self.release_effective_s = None
        self.leveling_since = None
        self.recovery_blend_weight = 0.
        self.previous_recovery_acceleration = None
        self.last_scheduled_reference_offsets = None
        self.scheduled_event_splice_checked = False
        self.scheduled_leveling_started = False
        self.guidance = AutonomousGuidance(config, clearance) if config.get("guidance") else None
        if config.get('green_guidance'):
            from .green_guidance import GreenGuidance
            self.guidance = GreenGuidance(config, clearance, mapping['marker_center_m'],
                                          handover_gate=handover_gate)
        elif handover_gate is not None:
            raise ValueError('HANDOVER_GATE_REQUIRES_GREEN_GUIDANCE')
        self.pending_contract = None
        self.startup_gyro_calibration = None
        self.alignment_command_history = []
        self.gyro_filter_phase_lead = None
        if config.get('gyro_filter_phase_lead') is not None:
            from .asm2_sensor_estimator import GyroFilterPhaseLead
            if config.get('initial_alignment') is None:
                raise ValueError('GYRO_PHASE_LEAD_REQUIRES_DECLARED_INITIAL_ALIGNMENT')
            self.gyro_filter_phase_lead = GyroFilterPhaseLead(
                config['gyro_filter_phase_lead'], imu_gap_s=self.estimator.config.imu_gap_s)
        alignment = config.get('initial_alignment')
        if alignment is not None and (
                alignment != dict(force_reference='COMMAND_MOTOR_RESPONSE', not_before_s=.88)
                or not config.get('calibrate_startup_gyro') or not config.get('green_guidance')):
            raise ValueError('UNSUPPORTED_INITIAL_ALIGNMENT_MODEL')
        if config.get('calibrate_startup_gyro') and (not initialize or not config.get('green_guidance')):
            raise ValueError('STARTUP_GYRO_CALIBRATION_REQUIRES_STRAIGHT_FLIGHT_INITIALIZATION')

    def record_issued_motors(self, now, motors):
        """Retain actually issued commands, never native motor telemetry."""
        motors = np.asarray(motors, dtype=float)
        if motors.shape != (4,) or not np.isfinite(motors).all():
            raise ValueError('INVALID_ISSUED_MOTOR_COMMAND')
        self.last_issued_motors = motors.copy()
        if self.config.get('initial_alignment') is None or self.alignment is not None:
            return
        if (motors.shape != (4,) or not np.isfinite(motors).all()
                or np.any(motors < 0.) or np.any(motors > self.tracker.maximum)
                or (self.alignment_command_history
                    and now <= self.alignment_command_history[-1]['time_s'])):
            raise ValueError('INVALID_ISSUED_ALIGNMENT_COMMAND')
        self.alignment_command_history.append(dict(time_s=now, available_s=now,
                                                  command_N=motors.tolist()))

    def guided_command(self, measured, guided, now):
        activation_before = self.tracker.expected_activation.copy()
        tracking_bias = self.tracker.free_flight_tracking_bias(measured, guided, now)
        action, motors, diagnostic = self.tracker.command(
            measured, guided, now,
            **({} if tracking_bias is None else dict(force_bias_m_s2=tracking_bias)))
        if self.config.get('green_guidance') and now < self.guidance.started+.12:
            from .green_guidance import straight_rates
            from rm27_contact_physics.teacher_interface import apply_proxy
            old = RateThrust(straight_rates(now), self.metadata['mass_kg']*9.81)
            old_motors = apply_proxy(old, measured.omega_body, self.tracker.inertia,
                self.tracker.inverse_mixer, self.tracker.rate_gain, self.tracker.maximum)
            u = np.clip((now-self.guidance.started)/.12, 0., 1.)
            weight = u*u*(3.-2.*u)
            action = RateThrust(old.body_rates_flu_rad_s+weight*(action.body_rates_flu_rad_s-old.body_rates_flu_rad_s),
                old.collective_force_N+weight*(action.collective_force_N-old.collective_force_N))
            motors = old_motors+weight*(motors-old_motors)
            self.tracker.expected_activation = (self.tracker.activation_decay*activation_before+
                (1.-self.tracker.activation_decay)*motors)
        return action, motors, diagnostic

    def _set_phase(self, phase):
        """Advance the phase and clear opt-in free-flight feedback at handoff."""
        if phase != self.phase and phase in {
                'MODEL_NORMAL_RELEASE_WAIT_TRANSLATION', 'SCHEDULED_SEPARATION_UNCONFIRMED',
                'SEPARATION', 'ATTITUDE_STABILIZATION', 'VELOCITY_RECOVERY',
                'POSITION_HOLD', 'ATTITUDE_ONLY_TRANSLATION_UNAVAILABLE',
                'POST_RECOVERY_CONTINUATION'}:
            self.tracker.reset_free_flight_feedback()
        self.phase = phase

    def receive(self, packets):
        for packet in packets:
            self.records.append(packet)
            heapq.heappush(self.pending, (time_ns(packet['delivery_s']), len(self.records), packet))

    def update(self, now, geometry):
        now = time_ns(now)/1e9
        calibration_hold = False
        if self.config.get('calibrate_startup_gyro'):
            from .asm2_flight_alignment import STARTUP_GYRO_HOLD_S, startup_gyro_calibration
            calibration_hold = now < STARTUP_GYRO_HOLD_S
            if not calibration_hold and self.startup_gyro_calibration is None:
                self.startup_gyro_calibration = startup_gyro_calibration(
                    self.records, now_s=now, imu_gap_s=self.estimator.config.imu_gap_s)
        bias = (np.asarray(self.startup_gyro_calibration['bias_rad_s'])
                if self.startup_gyro_calibration is not None else None)
        while self.pending and self.pending[0][0] <= time_ns(now):
            _, _, packet = heapq.heappop(self.pending)
            if bias is not None and packet['kind'] == 'gyro':
                packet = dict(packet, value=(np.asarray(packet['value'])-bias).tolist())
            disposition = self.estimator.ingest(packet, now_s=now)
            if disposition['accepted'] and self.gyro_filter_phase_lead is not None:
                self.gyro_filter_phase_lead.observe(packet)
            if not disposition['accepted'] or not packet['valid'] or packet['clipped']:
                continue
            if packet['kind'] == 'external':
                self.latest_external = packet
            elif packet['kind'] == 'impact' and self.event is None:
                self.event = packet
                event = packet['value']
                self.supervisor.impact(ImpactEvent('sensor-contact', event['lower_s'], event['upper_s'],
                    packet['delivery_s'], Source.SYNTHETIC), now=now)
                self.recovery = EventAwareRecovery(self.normal, event_lower_s=event['lower_s'],
                    event_upper_s=event['upper_s'], event_reference_s=event['upper_s'],
                    hold_s=.025, blend_s=.065, translation_max_age_s=.05,
                    event_source='SYNTHETIC_IMU_1G')
                if self.scheduled_release_since is not None:
                    # An accepted event revokes this reference anchor even when
                    # the scheduled executor has already started. Never promote
                    # a pre-event propagated estimate into a post-event sample.
                    self.release_initial_velocity = None
                    self.hold_position = None
                    self.trigger_kind = 'REFERENCE_SCHEDULE_THEN_SYNTHETIC_IMU_EVENT'
        alignment_time = .76 if self.config.get('green_guidance') else 1.2
        alignment_options = {}
        if self.config.get('initial_alignment') is not None:
            # Existing straight pitch pulse ends at .82 s. Wait one nominal
            # motor time constant (.04 s) plus delivered external capture
            # latency (.015 s), rounded to the existing 5 ms tick: .88 s.
            # This is initial registration only, never an airborne reset.
            alignment_time = self.config['initial_alignment']['not_before_s']
            alignment_options = dict(command_history=self.alignment_command_history,
                actuator_model={name:self.metadata[name] for name in (
                    'mass_kg', 'motor_time_constant_s', 'hover_motor_thrust_N')})
        if self.initialize and self.alignment is None and now >= alignment_time and self.event is None:
            self.alignment = self.estimator.initialize_flight_history(
                self.records, now_s=now, gyro_bias_rad_s=bias, **alignment_options)
        estimate = self.estimator.estimate(now)
        if self.gyro_filter_phase_lead is not None:
            estimate = self.gyro_filter_phase_lead.apply(estimate)
        measured = VehicleEstimate(np.asarray(estimate['position_m']), np.asarray(estimate['velocity_m_s']),
            np.asarray(estimate['rotation_body_to_local']), np.asarray(estimate['angular_velocity_body_rad_s']),
            now, 'SENSOR_ESTIMATED_SYNTHETIC')
        decision = self.supervisor.evaluate(now=now, samples=gate_samples(estimate, self.normal, self.center, self.config),
                                            actuator_available=True, simulation_execution=True)
        diagnostic = dict(estimate=estimate, supervisor=asdict(decision), alignment=self.alignment)
        if self.config.get('calibrate_startup_gyro'):
            diagnostic['startup_gyro_calibration'] = self.startup_gyro_calibration
        self.last_diagnostic = diagnostic
        valid_attitude = estimate['channels']['attitude']['valid'] and estimate['world_alignment_observed']
        valid_translation = all(estimate['channels'][name]['valid'] for name in ('position', 'velocity'))
        if not estimate['channels']['body_rate']['valid']:
            raise RuntimeError('BODY_RATE_ESTIMATE_UNAVAILABLE')
        if self.phase == 'ALIGNMENT_FLIGHT' and self.alignment is None:
            if calibration_hold:
                hover = self.metadata['mass_kg']*9.81
                motors = np.full(4, hover/4.)
                if np.any(motors > self.tracker.maximum):
                    raise ValueError('STARTUP_GYRO_HOLD_EXCEEDS_MOTOR_AUTHORITY')
                self.tracker.expected_activation += (1.-self.tracker.activation_decay)*(
                    motors-self.tracker.expected_activation)
                return RateThrust(np.zeros(3), hover), motors, diagnostic
            if now > (.89 if self.config.get('green_guidance') else 1.6):
                raise RuntimeError('SENSOR_ALIGNMENT_UNOBSERVABLE')
            rates = [1.*np.cos(2*np.pi*now/1.2), .12*np.sin(2*np.pi*now/1.2), 0.]
            if self.config.get('green_guidance'):
                from .green_guidance import straight_rates
                rates = straight_rates(now)
            return RateThrust(np.asarray(rates), self.metadata['mass_kg']*9.81), None, diagnostic
        if not valid_attitude:
            raise RuntimeError('ATTITUDE_ESTIMATE_UNAVAILABLE')
        if self.recovery_controller == 'approach_tracker' and self.event is not None:
            if not self.direct_event_recovery:
                raise RuntimeError('DIRECT_TRACKER_EVENT_BRANCH_NOT_QUALIFIED')
            if self.scheduled_release_since is None:
                # A new event-triggered entry, not an already qualified
                # scheduled-reference splice. Preserve tracker/actuator history.
                self.scheduled_release_since = now
                self.release_effective_s = self.event['value']['upper_s']
                self.release_initial_velocity = None
                self.trigger_kind = 'SYNTHETIC_IMU_EVENT_CONFIGURED_DIRECT_RECOVERY'
        release_clock = self.config.get('scheduled_release_reference', 'time_s')
        if release_clock not in ('time_s', 'earliest_window_s'):
            raise ValueError('Unknown reference release clock')
        release_offset = self.config.get('scheduled_release_offset_s', 0.)
        if not np.isfinite(release_offset) or release_offset < 0.:
            raise ValueError('Invalid scheduled release offset')
        if (self.config.get('scheduled_separation', False) and self.reference is not None
                and self.scheduled_release_since is None and self.event is None
                and now >= self.reference.contact_preview[release_clock]+release_offset-
                (float(np.mean(self.metadata['motor_time_constant_s']))
                 if self.config.get('separation_motor_lead', False) else 0.)):
            self.scheduled_release_since = now
            self.release_effective_s = self.reference.contact_preview[release_clock]+release_offset
            self.release_initial_velocity = measured.velocity.copy() if valid_translation else None
            self.trigger_kind = 'REFERENCE_SCHEDULE_NOT_CONTACT_DETECTION'
        if self.scheduled_release_since is not None:
            self.tracker.normal_feedback_active = False
            if self.first_recovery_command is None:
                self.first_recovery_command = now
            elapsed = max(0., now-self.release_effective_s)
            clearance_gate = self.config.get('leveling_clearance_m')
            incremental = self.config.get('incremental_clearance_recovery', False)
            event_initialization = None
            if self.event is not None:
                # Keep the configured scheduled force, motor compensation and
                # geometry executor. The independent event branch uses another
                # release acceleration and cannot simply take precedence.
                release = scheduled_recovery_reference(measured, self.normal, .025,
                    measured.velocity, self.config.get('separation_normal_accel_m_s2', 1.2))
                event_entry = self.trigger_kind == 'SYNTHETIC_IMU_EVENT_CONFIGURED_DIRECT_RECOVERY'
                if not event_entry and not self.scheduled_event_splice_checked:
                    old = self.last_scheduled_reference_offsets
                    if (not incremental or old is None or self.recovery_blend_weight != 0.
                            or self.scheduled_leveling_started or self.leveling_since is not None):
                        raise RuntimeError('POST_IMPACT_SCHEDULED_SPLICE_UNSUPPORTED')
                    transported = (measured.position+old[0], measured.velocity+old[1], old[2], old[3])
                    if not all(np.allclose(a, b, atol=1e-8, rtol=0.)
                               for a, b in zip(transported, release)):
                        raise RuntimeError('POST_IMPACT_SCHEDULED_REFERENCE_DISCONTINUITY')
                    self.scheduled_event_splice_checked = True
                external = self.latest_external
                if valid_translation and external is not None:
                    anchor_state = replace(measured, velocity=np.asarray(external['value']['velocity_m_s']))
                    self.recovery.observe(anchor_state,
                        measurement_time_s=external['acquisition_s'],
                        delivery_time_s=external['delivery_s'], source=external['source'])
                event_initialization = self.recovery.status(now)
                anchor = event_initialization['anchor_velocity_m_s']
                if anchor is None and now >= event_initialization['provisional_deadline_s']-1e-9:
                    raise RuntimeError('POST_IMPACT_TRANSLATION_UNAVAILABLE')
                if anchor is not None:
                    if not valid_translation:
                        raise RuntimeError('POST_IMPACT_TRANSLATION_UNAVAILABLE')
                    self.release_initial_velocity = np.asarray(anchor, dtype=float)
                diagnostic['scheduled_event_initialization'] = dict(event_initialization,
                    reference_implementation='CONFIGURED_SCHEDULED_EXECUTOR_NOT_EVENT_REFERENCE',
                    target_schedule_reference_s=self.release_effective_s,
                    velocity_initialization_elapsed_s=(None if anchor is None else
                        now-event_initialization['anchor_adoption_s']),
                    same_state_reference_splice_passed=None if event_entry else True,
                    entry_kind='NEW_EVENT_INTERRUPTION' if event_entry else 'CHECKED_SCHEDULED_SPLICE')
                if anchor is None:
                    # Explicit bounded model release, with translation feedback
                    # cancelled. This is neither a zero-velocity observation nor
                    # a geometry/exit certificate.
                    desired = release
                    self._set_phase('MODEL_NORMAL_RELEASE_WAIT_TRANSLATION')
                    diagnostic['incremental_leveling'] = dict(blend_weight=0.,
                        admissible_rotation=False, normal_release_fallback=True,
                        source='POST_EVENT_RAW_TRANSLATION_PENDING_NOT_CLEARANCE_PROOF')
            if clearance_gate is not None and not incremental:
                if not valid_translation or geometry is None:
                    raise RuntimeError('LEVELING_CLEARANCE_STATE_UNAVAILABLE')
                gap = leveling_clearance(measured, self.center, self.normal, geometry)
                ready = gap >= clearance_gate and measured.velocity@self.normal >= 0.
                if self.leveling_since is None and ready and elapsed >= .025:
                    self.leveling_since = now
                elapsed = (min(elapsed, .025) if self.leveling_since is None
                           else .025+now-self.leveling_since)
                diagnostic['leveling_gate'] = dict(estimated_rotation_gap_m=gap,
                    required_gap_m=clearance_gate, ready=bool(ready),
                    transition_start_s=self.leveling_since, recovery_reference_elapsed_s=elapsed,
                    source='SYNTHETIC_ESTIMATE_STATIC_GEOMETRY_NOT_CALIBRATED')
            pending_event_anchor = event_initialization is not None and self.release_initial_velocity is None
            if valid_translation and not pending_event_anchor:
                if self.release_initial_velocity is None:
                    self.release_initial_velocity = measured.velocity.copy()
                desired = scheduled_recovery_reference(measured, self.normal, elapsed, self.release_initial_velocity,
                    self.config.get('separation_normal_accel_m_s2', 1.2),
                    retreat_speed_m_s=self.scheduled_retreat_speed)
                if incremental:
                    if geometry is None or clearance_gate is None:
                        raise RuntimeError('LEVELING_CLEARANCE_STATE_UNAVAILABLE')
                    desired, self.recovery_blend_weight, diagnostic['incremental_leveling'] = clearance_limited_recovery(
                        measured, self.center, self.normal, geometry, elapsed, self.release_initial_velocity,
                        self.recovery_blend_weight,
                        (0. if event_initialization is not None
                         and now == event_initialization['anchor_adoption_s'] else self.config['control_dt_s']),
                        clearance_gate, self.config.get('separation_normal_accel_m_s2', 1.2),
                        initialization_elapsed=(None if event_initialization is None else
                            now-event_initialization['anchor_adoption_s']),
                        retreat_speed_m_s=self.scheduled_retreat_speed)
                self._set_phase('SCHEDULED_SEPARATION_UNCONFIRMED' if self.event is None else 'SEPARATION')
                if elapsed >= .09 and (not incremental or self.recovery_blend_weight >= 1.):
                    self._set_phase('ATTITUDE_STABILIZATION')
                    if measured.rotation[2, 2] > np.cos(np.deg2rad(10)):
                        self._set_phase('VELOCITY_RECOVERY')
                if elapsed > 1.2 and np.linalg.norm(measured.velocity) < .15:
                    if self.hold_position is None:
                        self.hold_position = measured.position.copy()
                    if any(mode.value == 'POSITION_HOLD' for mode in decision.recovery_modes):
                        self._set_phase('POSITION_HOLD')
                        desired = (self.hold_position, np.zeros(3), np.zeros(3), np.zeros(3))
            elif not pending_event_anchor:
                self._set_phase('ATTITUDE_ONLY_TRANSLATION_UNAVAILABLE')
                desired = (measured.position, measured.velocity, np.zeros(3), np.zeros(3))
            analytic_continuation = None
            continuation_began = time.perf_counter()
            if self.continuation is not None:
                target = TargetState(self.center, self.normal, np.zeros((3, 3)), now,
                                     source='REGISTERED_STATIC_MAP')
                before = self.continuation.reference
                analytic_continuation = self.continuation.update(
                    Observation(measured, target), estimate, self.phase, self.hold_position,
                    self.tracker, self.last_issued_motors, geometry,
                    getattr(self.guidance, 'strict_clearance', self.continuation_clearance))
                diagnostic['continuation'] = self.continuation.diagnostic
                if analytic_continuation is not None:
                    self._set_phase('POST_RECOVERY_CONTINUATION')
                    desired = analytic_continuation.at(now)
                    if before is not analytic_continuation:
                        diagnostic['continuation_reference'] = reference_record(
                            analytic_continuation, include_history=True)
            diagnostic['recovery_reference'] = dict(position_m=desired[0].tolist(),
                velocity_m_s=desired[1].tolist(), acceleration_m_s2=desired[2].tolist())
            if analytic_continuation is not None:
                self.previous_recovery_acceleration = desired[2].copy()
                diagnostic['recovery_reference_derivative'] = dict(
                    jerk_m_s3=desired[3].tolist(), method='ANALYTIC_BOUNDED_CONTINUATION')
            elif self.config.get('recovery_reference_feedforward', False):
                jerk = (np.zeros(3) if self.previous_recovery_acceleration is None else
                        (desired[2]-self.previous_recovery_acceleration)/self.config['control_dt_s'])
                self.previous_recovery_acceleration = desired[2].copy()
                desired = (*desired[:3], jerk)
                diagnostic['recovery_reference_derivative'] = dict(jerk_m_s3=jerk.tolist(),
                    method='CAUSAL_BACKWARD_DIFFERENCE_REFERENCE_ACCELERATION',
                    feedforward_limit_rad_s=self.config['controller_jerk_feedforward_limit_rad_s'])
            self.last_scheduled_reference_offsets = (
                desired[0]-measured.position, desired[1]-measured.velocity,
                desired[2].copy(), desired[3].copy())
            self.scheduled_leveling_started |= self.recovery_blend_weight > 0.
            if self.recovery_controller == 'approach_tracker':
                provisional = self.direct_event_recovery and pending_event_anchor
                if provisional and not np.isfinite(np.r_[measured.position, measured.velocity]).all():
                    raise RuntimeError('DIRECT_TRACKER_FINITE_CONTEXT_REQUIRED')
                if not provisional and not all(channel['valid'] for channel in estimate['channels'].values()):
                    raise RuntimeError('DIRECT_TRACKER_VALID_ESTIMATE_REQUIRED')
                bias = (self.continuation.feedback_bias(measured)
                        if analytic_continuation is not None else None)
                action, motors, clipped = self.tracker.command(
                    measured, (analytic_continuation if analytic_continuation is not None
                               else LocalRecoveryReference(now, desired)), now,
                    translation_gains=((0., 0.) if provisional else self.continuation.tracking_gains(now)
                                       if analytic_continuation is not None else (6., 4.)),
                    **({} if bias is None else dict(force_bias_m_s2=bias)))
                if analytic_continuation is not None and bias is not None:
                    self.continuation.last_command_clipped = clipped
                diagnostic['direct_recovery_tracker'] = dict(
                    clipped=clipped, reference_rate_limited=self.tracker.rate_limited,
                    translation_feedback='DISABLED_PENDING_POST_EVENT_CAPTURE' if provisional else 'VALID_ESTIMATE',
                    reference_kind=('ANALYTIC_BOUNDED_CONTINUATION' if analytic_continuation is not None
                                    else 'CURRENT_CLEARANCE_SELECTED_LOCAL_TAYLOR_NOT_GLOBAL_PATH'))
                diagnostic['recovery_motor_lead'] = dict(clipped=clipped,
                    model_horizon_s=self.tracker.motor_horizon, source='COMMAND_HISTORY_MODEL')
                if (self.continuation is not None and self.continuation.events
                        and self.continuation.events[-1]['time_s'] == now):
                    wall = time.perf_counter()-continuation_began
                    self.continuation.events[-1]['whole_dispatch_wall_s'] = wall
                    if wall > self.config['plan_wall_deadline_s']:
                        raise RuntimeError('CONTINUATION_DISPATCH_SOLVER_DEADLINE')
                if self.estimator.paired_translation_gain is not None:
                    if (self.continuation.adopted_at is not None
                            and self.estimator.paired_translation_activation_ns is None):
                        if self.continuation.adopted_at != now:
                            raise RuntimeError('PAIRED_TRANSLATION_MISSED_ACTUAL_ADOPTION')
                        self.estimator.activate_paired_translation(now)
                    diagnostic['continuation_translation_observer'] = dict(
                        gain_matrix=self.estimator.paired_translation_gain.tolist(),
                        activation_ns=self.estimator.paired_translation_activation_ns,
                        uncertainty='UNKNOWN_NOT_CALIBRATED',
                        timing='EXTERNAL_ACQUISITION_AT_OR_AFTER_ACTUAL_CONTINUATION_ADOPTION')
                return action, motors, diagnostic
            action, _ = feedback(measured, desired, self.metadata['mass_kg'],
                                  4*self.metadata['max_rotor_thrust_N'], self.config)
            if self.config.get('recovery_motor_lead', False):
                motors, clipped = self.tracker.recovery_motor_command(measured, action)
                diagnostic['recovery_motor_lead'] = dict(clipped=clipped,
                    model_horizon_s=self.tracker.motor_horizon, source='COMMAND_HISTORY_MODEL')
                return action, motors, diagnostic
            return action, None, diagnostic
        if self.event is not None:
            self.trigger_kind = 'SYNTHETIC_IMU_EVENT'
            if self.first_recovery_command is None:
                self.first_recovery_command = now
            if valid_translation and decision.brief_normal_release_eligible:
                external = self.latest_external
                anchor_state = replace(measured, velocity=np.asarray(external['value']['velocity_m_s']))
                self.recovery.observe(anchor_state, measurement_time_s=external['acquisition_s'],
                    delivery_time_s=external['delivery_s'], source=external['source'])
                desired = self.recovery.reference(measured)
                self._set_phase('SEPARATION')
                elapsed = now-self.event['value']['upper_s']
                if elapsed >= .09:
                    self._set_phase('ATTITUDE_STABILIZATION')
                if elapsed >= .09 and measured.rotation[2, 2] > np.cos(np.deg2rad(10)):
                    self._set_phase('VELOCITY_RECOVERY')
                if self.phase == 'VELOCITY_RECOVERY' and np.linalg.norm(measured.velocity) < .15 and elapsed > 1.2:
                    if self.hold_position is None:
                        self.hold_position = measured.position.copy()
                    self._set_phase('POSITION_HOLD')
                    desired = (self.hold_position, np.zeros(3), np.zeros(3), np.zeros(3))
            else:
                if now-self.event['value']['upper_s'] > .05:
                    raise RuntimeError('POST_IMPACT_TRANSLATION_UNAVAILABLE')
                self._set_phase('MODEL_NORMAL_RELEASE_WAIT_TRANSLATION')
                desired = (measured.position, measured.velocity,
                           self.normal*(9.81*self.normal[2]+1.2)-[0., 0., 9.81], np.zeros(3))
            action, _ = feedback(measured, desired, self.metadata['mass_kg'],
                                  4*self.metadata['max_rotor_thrust_N'], self.config)
            return action, None, diagnostic
        if not valid_translation:
            raise RuntimeError('PRE_CONTACT_TRANSLATION_UNAVAILABLE')
        target = TargetState(self.center, self.normal, np.zeros((3, 3)), now, source='REGISTERED_STATIC_MAP')
        observed = Observation(measured, target)
        # Cloned trackers used for live continuity checks carry this same phase.
        self.tracker.normal_feedback_active = self.reference is not None
        if self.guidance is not None and self.reference is None:
            previous_guide = self.guidance.current
            guided, self.phase = self.guidance.update(observed, estimate, self.tracker, geometry)
            current_native = getattr(getattr(self.guidance, 'handover_gate', None), 'current_native', None)
            if current_native is not None:
                if current_native.timestamp != now:
                    raise RuntimeError('N1_SHARED_STATE_TIME_MISMATCH')
                measured = current_native
                diagnostic['n1_shared_state_consumed'] = True
            diagnostic['guidance'] = dict(kind=self.guidance.kind, identity=self.guidance.identity,
                                         event_count=len(self.guidance.events))
            if previous_guide is not guided:
                diagnostic['adopted_reference'] = dict(kind=self.guidance.kind, **reference_record(guided))
            if self.guidance.terminal:
                self.tracker.reset_free_flight_feedback()
                self.reference = guided
                self.tracker.normal_feedback_active = True
                self.first_plan = now
                self.next_plan = now+self.config['plan_period_s']
                diagnostic['adopted_reference'] = dict(kind='AUTONOMOUS_HANDOVER', **reference_record(guided))
            else:
                action, motors, _ = self.guided_command(measured, guided, now)
                self.guidance.last_command = motors.copy()
                return action, motors, diagnostic
        elif self.guidance is None:
            if self.handover is None:
                goal_position, goal_velocity = nominal_start(target, self.config)
                zeros = np.zeros(3)
                self.handover = Reference(Septic((measured.position, measured.velocity, zeros, zeros),
                    (goal_position, goal_velocity, zeros, zeros), 1.5), now)
            if now < self.handover.end:
                self._set_phase('HANDOVER')
                action, motors, _ = self.tracker.command(measured, self.handover, now)
                return action, motors, diagnostic
            if self.reference is None:
                self.reference = plan_reference(observed, self.config, geometry, self.tracker)
                if self.reference is None:
                    raise RuntimeError('INITIAL_REFERENCE_INFEASIBLE')
                self.tracker.normal_feedback_active = True
                self.tracker.reset_free_flight_feedback()
                self.first_plan = now
                diagnostic['adopted_reference'] = dict(kind='INITIAL', **reference_record(self.reference))
                self.next_plan = now+.2
        if self.pending_reference is not None and now+(1e-9 if self.guidance is not None else 0.) >= self.pending_reference.start:
            reason = None
            from .state_conditioned import LocalContactPlan, terminal_progress_reason
            if isinstance(self.pending_contract, LocalContactPlan):
                # Use the same live application path as the initial local
                # handover: dense/model/motor/scene/continuity and all clocks,
                # parent, epoch and expiry are checked again. G0 stays separate.
                if now > self.reference.end-self.config['terminal_commit_s']+1e-9:
                    reason = 'APPLICATION_COMMITMENT_WINDOW'
                    self.guidance.pending = self.guidance.pending_arrival = None
                elif terminal_progress_reason(self.reference, self.pending_reference, self.config['control_dt_s']) is not None:
                    reason = terminal_progress_reason(self.reference, self.pending_reference, self.config['control_dt_s'])
                    self.guidance.pending = self.guidance.pending_arrival = None
                else:
                    guided, _ = self.guidance.update(observed, estimate, self.tracker, geometry)
                    if guided is not self.pending_reference:
                        reason = self.guidance.events[-1].get('reason') or 'APPLICATION_TERMINAL_REVALIDATION'
            elif self.pending_contract is not None:
                reason = self.pending_contract.invalid_reason(now=now,parent=self.reference.start,
                    epoch=estimate['epoch_id'],valid=valid_attitude and valid_translation)
            if reason is None:
                self.tracker.reset_free_flight_feedback()
                self.reference = self.pending_reference
                self.replans[-1].update(status='APPLIED', actual_application_s=now)
                diagnostic['adopted_reference'] = dict(kind='REPLACEMENT', **reference_record(self.reference))
            else:
                self.replans[-1].update(status='REJECTED',reason=reason)
            self.pending_reference = self.pending_contract = None
        if (self.method == 'online' and now >= self.next_plan
                and self.pending_reference is None
                and now >= self.reference.start+self.reference.blend
                and self.reference.end-now > self.config['terminal_commit_s']+.06):
            begun = time.perf_counter()
            apply_time = now+self.config['plan_apply_lead_s']
            attempts = []
            terminal_search = None
            local_parameters = None
            from .state_conditioned import LocalContactPlan, validate_local_contact_execution, search, parameters_for, terminal_progress_reason
            local_contact = (self.guidance is not None and validate_local_contact_execution(
                self.config, handover_gate=getattr(self.guidance, 'handover_gate', None),
                prefix_gate=getattr(self.guidance, 'prefix_gate', None)))
            if local_contact:
                # Reuse the same bounded, sensor/motor-driven family after
                # adoption. Do not silently switch back to legacy braking.
                config = self.config
                held = (self.guidance.last_command if self.guidance.last_command is not None
                        else self.tracker.expected_activation)
                terminal_search, candidate = search(observed, estimate, self.reference,
                    self.tracker, held, geometry, self.guidance.clearance, config,
                    wall_deadline=begun+self.config['plan_wall_deadline_s']-.001,
                    parent_identity=self.guidance.identity, terminal_replan=True)
                if candidate is not None and candidate.start > self.reference.end-self.config['terminal_commit_s']+1e-9:
                    candidate = None
                    terminal_search['application_rejection'] = 'TERMINAL_COMMITMENT_WINDOW'
                if candidate is not None:
                    progress_reason = terminal_progress_reason(self.reference, candidate, self.config['control_dt_s'])
                    if progress_reason is not None:
                        candidate = None
                        terminal_search['application_rejection'] = progress_reason
                if candidate is not None:
                    apply_time = candidate.start
                    selected = terminal_search['selected_parameters']
                    local_parameters = parameters_for(config, selected['center_offset_m'], selected['duration_s'],
                                                      selected.get('alignment_s'),selected.get('knot_position_offsets_m'))
            else:
                predicted = observed.predict(apply_time, self.config['max_observation_age_s']+.06)
                candidate = plan_reference(predicted, self.config, geometry, self.tracker, self.reference,
                                           activation=(self.tracker.activation_at(apply_time-now,self.guidance.last_command)
                            if self.guidance is not None and self.guidance.last_command is not None
                            else self.tracker.expected_activation), diagnostics=attempts)
            rejection = 'NO_FEASIBLE_REFERENCE' if candidate is None else None
            if local_contact and candidate is None:
                rejection = terminal_search.get('reason') or rejection
            if terminal_search is not None and terminal_search.get('application_rejection'):
                rejection = terminal_search['application_rejection']
            if candidate is not None and self.guidance is not None and not local_contact:
                ok, rejection = self.guidance.clearance.check(candidate,apply_time,begun+self.config['plan_wall_deadline_s'])
                if ok and not continuous(self.reference,candidate,apply_time,self.tracker,predicted.vehicle):
                    ok, rejection = False, 'DISCONTINUOUS_SPLICE'
                if not ok:
                    candidate = None
            latency = time.perf_counter()-begun
            accepted = candidate is not None and latency <= self.config['plan_wall_deadline_s']
            self.replans.append(dict(time_s=now, application_s=apply_time, solve_wall_s=latency,
                                     status='PENDING' if accepted else 'REJECTED',
                                     reason=None if accepted else ('SOLVER_DEADLINE' if latency > self.config['plan_wall_deadline_s'] else rejection),
                                     terminal_attempts=attempts,
                                     terminal_search=terminal_search,
                                     preview=None if candidate is None else candidate.contact_preview))
            if local_contact:
                # Record the current query even when no candidate survives.
                # End/preview drift is evidence, not a progress guarantee.
                self.replans[-1].update(epoch=estimate['epoch_id'],
                    parent_reference_s=self.reference.start,
                    acquisition_s=min(c['acquisition_s'] for c in estimate['channels'].values()),
                    state_valid_at_s=now, parent_identity=self.guidance.identity,
                    parent_end_s=self.reference.end,
                    parent_contact_s=self.reference.contact_preview['time_s'],
                    candidate_end_s=None if candidate is None else candidate.end,
                    actual_application_s=None)
            if accepted:
                self.pending_reference = candidate
                if local_contact:
                    self.guidance.serial += 1
                    self.pending_contract = LocalContactPlan(candidate, 'TERMINAL', self.guidance.serial,
                        self.guidance.identity, estimate['epoch_id'], now,
                        min(c['acquisition_s'] for c in estimate['channels'].values()), now,
                        apply_time+self.config['control_dt_s'], terminal_parameters=local_parameters)
                    self.guidance.pending = self.pending_contract
                    self.guidance.pending_arrival = None
                    self.replans[-1].update(epoch=estimate['epoch_id'],
                        parent_reference_s=self.reference.start,
                        acquisition_s=self.pending_contract.acquisition, state_valid_at_s=now,
                        parent_identity=self.guidance.identity,
                        candidate_identity=self.pending_contract.identity,
                        expiry_s=self.pending_contract.expires,
                        generator=terminal_search.get('generator'))
                elif self.guidance is not None:
                    self.pending_contract = PendingPlan(candidate,'TERMINAL',len(self.replans),self.reference.start,
                        estimate['epoch_id'],now,min(c['acquisition_s'] for c in estimate['channels'].values()),
                        now,apply_time+self.config['control_dt_s'])
                    self.replans[-1].update(epoch=estimate['epoch_id'],parent_reference_s=self.reference.start,
                        acquisition_s=self.pending_contract.acquisition,state_valid_at_s=now)
            if local_contact:
                elapsed = time.perf_counter()-begun
                self.replans[-1]['solve_wall_s'] = elapsed
                if elapsed > self.config['plan_wall_deadline_s']:
                    self.pending_reference = self.pending_contract = None
                    self.guidance.pending = self.guidance.pending_arrival = None
                    self.replans[-1].update(status='REJECTED', reason='SOLVER_DEADLINE')
            self.next_plan = now+.2
        if now > self.reference.end+.075:
            raise RuntimeError('CONTACT_EVENT_NOT_OBSERVED')
        self._set_phase('APPROACH')
        action, motors, _ = self.tracker.command(measured, self.reference, now)
        if self.guidance is not None:
            self.guidance.last_command = motors.copy()
        return action, motors, diagnostic


class SpeedEnvelopeObservation:
    def __init__(self, config):
        self.limit = config['maximum_speed_m_s']
        self.diagnostic = config.get('speed_diagnostic')
        self.first_violation = None
        self.peak = 0.
        if self.diagnostic is not None:
            cap = self.diagnostic['hard_stop_m_s']
            if not np.isfinite(cap) or cap <= self.limit:
                raise ValueError('Diagnostic hard stop must exceed the unchanged qualification limit')

    def observe(self, timestamp, velocity):
        speed = float(np.linalg.norm(velocity))
        self.peak = max(self.peak, speed)
        if speed <= self.limit:
            return False
        if self.first_violation is None:
            self.first_violation = dict(time_s=timestamp, speed_m_s=speed,
                                       velocity_m_s=np.asarray(velocity).tolist())
        return self.diagnostic is None or speed > self.diagnostic['hard_stop_m_s']

    def qualify_recovery(self, observed):
        return bool(observed and self.first_violation is None)


def snapshot_runtime_sources(output, *, copy_sources=False):
    output = Path(output)
    source_paths = [Path(__file__), Path(__file__).with_name('asm2_flight_alignment.py'),
                    Path(__file__).with_name('asm2_sensor_estimator.py'),
                    Path(__file__).with_name('asm2_contact_control.py'),
                    Path(__file__).with_name('asm2_recoverability.py'),
                    Path(__file__).with_name('asm2_guidance.py'),
                    Path(__file__).with_name('asm2_estimation_integrity.py'),
                    Path(__file__).with_name('asm2_recovery_initialization.py'),
                    Path(__file__).with_name('m3_estimator.py'),
                    Path(__file__).with_name('geometry.py'),
                    Path(sensor_recording.__file__), Path(native.__file__),
                    Path(scene_clearance.__file__)]
    source_paths += [Path(__file__).with_name(name) for name in
                     ('green_guidance.py', 'state_handover.py', 'terminal_selection.py', 'arrival_selection.py',
                      'continuation.py', 'state_conditioned.py', 'minco_terminal.py',
                      'approach_feedback.py')]
    source_hashes = {str(path): native.digest(path) for path in source_paths}
    if copy_sources:
        source_directory = output / 'runtime_sources'
        source_directory.mkdir(exist_ok=True)
        for path in source_paths:
            shutil.copy2(path, source_directory / path.name)
    return source_hashes


def run(output, *, case, method='online', initialize=True, config_path=None, copy_sources=False):
    run_started = time.perf_counter()
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    source_hashes = snapshot_runtime_sources(output, copy_sources=copy_sources)
    baseline = ROOT/'configs/asm2_integrated.json'
    config = json.loads(Path(config_path or baseline).read_text())
    config.update(initialize_reference_from_estimate=True)
    if config.get('calibrate_startup_gyro') and any(
            np.any(np.asarray(case.get(name, [0., 0., 0.])) != 0.)
            for name in ('attitude_deg', 'body_rate_rad_s', 'velocity_offset_m_s')):
        raise ValueError('STARTUP_GYRO_CALIBRATION_REQUIRES_REST_START')
    speed_observation = SpeedEnvelopeObservation(config)
    model, metadata, mapping, provenance = native.load_scene(config, output,
        Path(config.get('scene_cache', native.ROOT/'artifacts/asm2_contact_recovery/scene_base_01')), False)
    plant = native.Plant(model, metadata, case)
    model.body_mass[plant.body] *= case.get('mass_scale', 1.)
    model.body_inertia[plant.body] *= case.get('mass_scale', 1.)
    model.actuator_dynprm[plant.motors, 0] *= case.get('motor_tau_scale', 1.)
    mujoco.mj_setConst(model, plant.data)
    scorer = native.ContactScorer(plant, mapping, metadata, config)
    start, _ = nominal_start(TargetState(scorer.center, scorer.normal, np.zeros((3, 3)), 0.), config)
    start = start+np.array([0., .2, 0.])
    plant.reset(start+case.get('position_offset_m', np.zeros(3)), np.asarray(case.get('velocity_offset_m_s', np.zeros(3))))
    plant.data.qpos[plant.qadr+3:plant.qadr+7] = Rotation.from_euler('xyz', case.get('attitude_deg', [0., 0., 0.]), degrees=True).as_quat(scalar_first=True)
    plant.data.qvel[plant.dadr+3:plant.dadr+6] = case.get('body_rate_rad_s', [0., 0., 0.])
    mujoco.mj_forward(model, plant.data)
    sensors_config = json.loads((native.ROOT/'configs/asm2_recovery_validation.json').read_text())
    sensors = sensors_config['sensors']
    sensors['imu'] = json.loads((native.ROOT/sensors_config['imu_config']).read_text())
    sensors['translation_latency_s'] = case.get('translation_latency_s', sensors['translation_latency_s'])
    recorder = SensorRecorder(sensors, case['seed'], start_s=0., native_dt_s=model.opt.timestep,
                              held_thrust_N=metadata['mass_kg']*9.81, mass_kg=metadata['mass_kg'])
    clearance = (SceneClearance(output/'scene.mjb',
        [model.geom(g).name for g in scorer.patch_ids], [model.geom(g).name for g in scorer.plate_ids])
        if config.get('guidance') else None)
    runtime = FlightRuntime(metadata, mapping, config, method=method, initialize=initialize, clearance=clearance)
    if runtime.estimator.config.paired_translation is not None:
        runtime.estimator.config.paired_translation.validate_producer(sensors)
    geometry = _compiled_contact_geometry(plant, scorer)
    truth = plant.state()
    recorder.observe(0, truth.position, truth.velocity, truth.rotation, truth.omega_body)
    packet_index = 0
    native_tick = 0
    no_contact_intervals = 0
    started = time.perf_counter()
    trace, contacts, contact_intervals, states, commands = [], [], [], [plant.snapshot()], [np.zeros(4)]
    phases = ['ALIGNMENT_FLIGHT']
    runtime_wall_s = native_wall_s = 0.
    first, forbidden, separation, stable_since = None, None, None, None
    last_contact = None
    legacy = _RecoveryCompletion()
    continuation_stable_since = None
    continuation_success = False
    recovered, secondary, failure = False, False, None
    safe_abort, abort_stable_since = False, None
    envelope_stop = None
    terminal_envelope_active = False
    maximum, minimum = np.asarray(config['flight_box_relative_m'])[1]+scorer.center, np.asarray(config['flight_box_relative_m'])[0]+scorer.center
    for _ in range(round(config['episode_limit_s']/config['control_dt_s'])):
        now = time_ns(plant.data.time)/1e9
        if time.perf_counter()-started > config['episode_wall_limit_s']:
            failure = 'EPISODE_WALL_BUDGET'
            break
        runtime.receive(recorder.packets[packet_index:])
        packet_index = len(recorder.packets)
        try:
            update_started = time.perf_counter()
            action, motors, diagnostic = runtime.update(now, geometry)
            runtime_wall_s += time.perf_counter()-update_started
        except (RuntimeError, RecoveryInitializationError, ValueError) as error:
            failure = str(error)
            break
        if motors is None:
            plant.command(action, np.asarray(diagnostic['estimate']['angular_velocity_body_rad_s']))
            runtime.tracker.expected_activation += (1.-runtime.tracker.activation_decay)*(
                plant.data.ctrl[plant.motors]-runtime.tracker.expected_activation)
        else:
            plant.data.ctrl[plant.motors] = motors
        runtime.record_issued_motors(now, plant.data.ctrl[plant.motors])
        truth = plant.state()
        if config.get('navigation'):
            # An adopted prefix owns its complete checked brake and hold, even
            # though it stays in guidance rather than runtime.reference.
            terminal_envelope_active |= (runtime.reference is not None or first is not None or
                (runtime.guidance is not None and runtime.guidance.kind == 'TERMINAL_PREFIX'))
            box = (config['flight_box_relative_m'] if terminal_envelope_active
                   else config['navigation']['corridor_relative_m'])
            minimum, maximum = np.asarray(box)+scorer.center
            diagnostic['envelope_stage'] = 'TERMINAL' if terminal_envelope_active else 'NAVIGATION'
        trace.append(dict(time_s=now, phase=runtime.phase, **diagnostic,
            issued_ctbr=dict(collective_force_N=action.collective_force_N,
                body_rates_rad_s=action.body_rates_flu_rad_s.tolist()),
            predicted_motor_activation=runtime.tracker.expected_activation.tolist(),
            tracker_reference_rate=runtime.tracker.reference_rate.tolist(),
            truth_offline=dict(position=truth.position.tolist(), velocity=truth.velocity.tolist(),
                rotation=truth.rotation.tolist(), omega=truth.omega_body.tolist()),
            issued_motors=plant.data.ctrl[plant.motors].tolist(), actual_motors=plant.data.act[plant.activation].tolist()))
        if runtime.tracker.normal_feedback_gains is not None:
            trace[-1]['terminal_normal_feedback_active'] = runtime.tracker.normal_feedback_active
        interval = dict(start_s=now, end_s=now, intended_end_s=now+config['control_dt_s'],
            completed_steps=0, finite=True, active_contact=False,
            speed_max_m_s=float(np.linalg.norm(truth.velocity)),
            tilt_max_deg=float(np.rad2deg(np.arccos(np.clip(truth.rotation[2, 2], -1., 1.)))),
            rate_max_rad_s=float(np.linalg.norm(truth.omega_body)), height_min_m=float(truth.position[2]))
        physics_started = time.perf_counter()
        for _ in range(round(config['control_dt_s']/model.opt.timestep)):
            before = plant.state()
            mujoco.mj_step(model, plant.data)
            native_tick += 1
            truth = plant.state()
            recorder.observe(native_tick, truth.position, truth.velocity, truth.rotation, truth.omega_body,
                             before_velocity=before.velocity, before_rotation=before.rotation)
            records = scorer.active(plant.data, before) if plant.data.ncon else []
            no_contact_intervals += not bool(records)
            if records:
                entry = dict(time_s=float(plant.data.time), interval_start_s=before.timestamp, records=records)
                contacts.append(entry)
                interval['active_contact'] = True
                if first is None:
                    first = dict(**entry, qualified=(runtime.phase == 'APPROACH' and
                                 scorer.policy.qualified(records)),
                                 pre_contact_height_m=float(before.position[2]))
                elif last_contact is not None and truth.timestamp-last_contact > .03:
                    secondary = True
                if any('WRONG_AIRCRAFT_GEOM' in record['rejected'] or 'WRONG_SURFACE' in record['rejected'] for record in records):
                    secondary = True
                if scorer.policy.forbidden(records):
                    forbidden = forbidden or entry
                last_contact = truth.timestamp
            speed = float(np.linalg.norm(truth.velocity))
            tilt = float(np.rad2deg(np.arccos(np.clip(truth.rotation[2, 2], -1., 1.))))
            rate = float(np.linalg.norm(truth.omega_body))
            interval['end_s'] = truth.timestamp
            interval['completed_steps'] += 1
            interval['speed_max_m_s'] = max(interval['speed_max_m_s'], speed)
            interval['tilt_max_deg'] = max(interval['tilt_max_deg'], tilt)
            interval['rate_max_rad_s'] = max(interval['rate_max_rad_s'], rate)
            interval['height_min_m'] = min(interval['height_min_m'], float(truth.position[2]))
            finite = bool(np.isfinite(np.r_[plant.data.qpos, plant.data.qvel,
                                           plant.data.act, plant.data.ctrl]).all())
            interval['finite'] &= finite
            # One row per completed native step.  This is the lossless
            # evaluator-side stream; it is never delivered to the controller.
            contact_intervals.append(scorer.interval_stream_row(
                plant.data, before, truth, records, finite=finite,
                compute_target_clearance=bool(records)))
            speed_stop = speed_observation.observe(truth.timestamp, truth.velocity)
            if (not finite
                    or speed_stop or tilt > config['maximum_tilt_deg']
                    or rate > config['maximum_rate_rad_s'] or np.any(truth.position > maximum)
                    or np.any(truth.position < minimum)):
                failure = 'FLIGHT_ENVELOPE'
                envelope_stop = dict(time_s=truth.timestamp, speed_m_s=speed, tilt_deg=tilt,
                    rate_rad_s=rate, position_m=truth.position.tolist(), speed_stop=speed_stop,
                    tilt_stop=tilt > config['maximum_tilt_deg'],
                    rate_stop=rate > config['maximum_rate_rad_s'],
                    position_stop=bool(np.any(truth.position > maximum) or np.any(truth.position < minimum)),
                    finite=finite)
                if first and first['time_s'] == truth.timestamp:
                    first['qualified'] = False
                break
            if any(plant.data.warning[index].number for index in (
                    mujoco.mjtWarning.mjWARN_BADQPOS, mujoco.mjtWarning.mjWARN_BADQVEL,
                    mujoco.mjtWarning.mjWARN_BADQACC, mujoco.mjtWarning.mjWARN_BADCTRL)):
                failure = 'PHYSICS_WARNING'
                break
        native_wall_s += time.perf_counter()-physics_started
        interval['held_estimate_valid_through_end'] = {
            name: channel['valid'] and channel.get('held_context_valid_through_ns') is not None
                  and time_ns(interval['end_s']) <= channel['held_context_valid_through_ns']
            for name, channel in diagnostic['estimate']['channels'].items()}
        trace[-1]['native_interval'] = interval
        states.append(plant.snapshot())
        phases.append(runtime.phase)
        commands.append(np.r_[action.collective_force_N, action.body_rates_flu_rad_s])
        if failure:
            break
        if runtime.phase == 'GUIDANCE_EXIT' and not contacts:
            stable = (tilt <= config['recovery_tilt_deg'] and rate <= config['recovery_rate_rad_s']
                      and speed <= config['recovery_speed_m_s'])
            abort_stable_since = (truth.timestamp if abort_stable_since is None else abort_stable_since) if stable else None
            if abort_stable_since is not None and truth.timestamp-abort_stable_since >= config['recovery_hold_s']:
                safe_abort = True
                break
        if first and legacy.end is None:
            gap = float((truth.position-scorer.center) @ scorer.normal-scorer.pad_height)
            if separation is None and gap >= config['separation_m'] and truth.timestamp-last_contact >= .03:
                separation = truth.timestamp
            stable = (separation is not None and not secondary and tilt <= config['recovery_tilt_deg']
                      and rate <= config['recovery_rate_rad_s'] and speed <= config['recovery_speed_m_s']
                      and truth.position[2] >= first['pre_contact_height_m']-config['recovery_altitude_loss_m'])
            stable_start = truth.timestamp
            if scorer.policy.outcome_based:
                stable = (separation is not None and interval['start_s'] >= separation-1e-9
                    and not scorer.policy.blocks_recovery(forbidden, secondary)
                    and scorer.policy.contact_free_window(interval, last_contact)
                    and gap >= config['separation_m']
                    and interval['finite'] and all(interval['held_estimate_valid_through_end'].values())
                    and interval['tilt_max_deg'] <= config['recovery_tilt_deg']
                    and interval['rate_max_rad_s'] <= config['recovery_rate_rad_s']
                    and interval['speed_max_m_s'] <= config['recovery_speed_m_s']
                    and interval['height_min_m'] >= first['pre_contact_height_m']-config['recovery_altitude_loss_m'])
                stable_start = interval['start_s']
            stable_since = (stable_start if stable_since is None else stable_since) if stable else None
            if stable_since is not None and truth.timestamp-stable_since >= config['recovery_hold_s']:
                recovered = stable_since-first['time_s'] <= config['recovery_deadline_s']
                legacy.latch(stable_since, truth.timestamp, speed_observation.qualify_recovery(recovered))
                if runtime.continuation is None:
                    break
            if stable_since is None and truth.timestamp-first['time_s'] > config['recovery_deadline_s']:
                failure = 'RECOVERY_DEADLINE'
                break
        if runtime.continuation is not None and legacy.end is not None:
            extension = runtime.continuation
            if scorer.policy.blocks_recovery(forbidden, secondary):
                failure = 'CONTINUATION_CONTACT_SAFETY'
                break
            if extension.reference is not None:
                gap = float((truth.position-scorer.center) @ scorer.normal-scorer.pad_height)
                motion_end = extension.reference.start+extension.duration
                stable = ((not scorer.policy.outcome_based or scorer.policy.contact_free_window(interval, last_contact))
                    and interval['start_s'] >= motion_end-1e-9
                    and interval['finite'] and all(interval['held_estimate_valid_through_end'].values())
                    and interval['tilt_max_deg'] <= config['recovery_tilt_deg']
                    and interval['rate_max_rad_s'] <= config['recovery_rate_rad_s']
                    and interval['speed_max_m_s'] <= config['recovery_speed_m_s']
                    and interval['height_min_m'] >= first['pre_contact_height_m']-config['recovery_altitude_loss_m']
                    and gap >= config['separation_m']
                    and np.linalg.norm(truth.position-extension.goal) <= extension.tolerance)
                continuation_stable_since = ((interval['start_s'] if continuation_stable_since is None
                    else continuation_stable_since) if stable else None)
                if (continuation_stable_since is not None
                        and truth.timestamp-continuation_stable_since >= extension.hold-1e-9
                        and extension.completed):
                    continuation_success = bool(legacy.recovered)
                    break
    np.savez_compressed(output/'trajectory.npz', integration=np.asarray(states), commands=np.asarray(commands),
                        phases=np.asarray(phases))
    if case.get('mass_scale', 1.) != 1. or case.get('motor_tau_scale', 1.) != 1.:
        mujoco.mj_saveModel(model, str(output/'model.mjb'))
    else:
        (output/'model.mjb').symlink_to('scene.mjb')
    for name, records in [('trace', trace), ('sensors', recorder.packets)]:
        with gzip.open(output/f'{name}.jsonl.gz', 'wt') as stream:
            for record in records:
                stream.write(json.dumps(record, default=lambda value: value.value)+'\n')
    native.write_json(output/'contacts.json', contacts)
    contact_stream_path = output/'contact_intervals.jsonl.gz'
    with gzip.open(contact_stream_path, 'wt') as stream:
        for row in contact_intervals:
            stream.write(json.dumps(row, allow_nan=False) + '\n')
    observed_recovery = recovered
    recovered = speed_observation.qualify_recovery(recovered)
    diagnostic_stop = failure or ('RECOVERY_OBSERVED' if observed_recovery else
                                 'SAFE_ABORT_OBSERVED' if safe_abort else 'EPISODE_TIMEOUT')
    if speed_observation.first_violation is not None:
        failure = 'FLIGHT_ENVELOPE'
        safe_abort = False
    result = dict(contact_outcome_profile=scorer.policy.profile,
        contact_safety_blocked=scorer.policy.blocks_recovery(forbidden, secondary),
        case=case, method=method, alignment=runtime.alignment, first_contact=first,
        recovery_trigger_kind=runtime.trigger_kind, scheduled_release_since_s=runtime.scheduled_release_since,
        qualified_contact=bool(first and first['qualified']), forbidden=forbidden, secondary_contact=secondary,
        separated=separation is not None, separated_at_s=separation, stable_since_s=stable_since,
        recovered=recovered, joint_success=bool(first and first['qualified'] and recovered
            and (runtime.continuation is None or _extended_joint_success(True, recovered, continuation_success, failure,
                                                        forbidden, scorer.policy.blocks_recovery(forbidden, secondary)))),
        final_contact_preview=None if runtime.reference is None else runtime.reference.contact_preview,
        safe_abort=safe_abort,
        guidance_events=[] if runtime.guidance is None else runtime.guidance.events,
        failure=failure or (None if (continuation_success if runtime.continuation is not None
                                    else recovered or safe_abort) else 'EPISODE_TIMEOUT'), duration_s=float(plant.data.time),
        wall_s=time.perf_counter()-started, event=runtime.event, first_recovery_command_s=runtime.first_recovery_command,
        runtime_update_wall_s=runtime_wall_s, native_sensor_scoring_wall_s=native_wall_s,
        total_wall_s_including_setup=time.perf_counter()-run_started,
        first_plan_s=runtime.first_plan, replans=runtime.replans, source='SYNTHETIC_SENSOR_CLOSED_LOOP',
        confidence='UNCALIBRATED_COMPLEMENTARY_ESTIMATOR', target_source='REGISTERED_STATIC_MAP',
        scene_sha256=provenance['compiled_sha256'],
        completed_interval_coverage=dict(start_s=0.,end_s=float(plant.data.time),
            count=native_tick,no_active_contact_count=no_contact_intervals,
            timestep_s=float(model.opt.timestep),
            complete=abs(native_tick*model.opt.timestep-plant.data.time)<1e-8,
            method='EVERY_COMPLETED_NATIVE_STEP_ACTIVE_COMPRESSIVE_CONTACT_PREDICATE',
            continuous_geometric_margin='NOT_CERTIFIED'),
        contact_interval_stream=dict(
            path='contact_intervals.jsonl.gz', count=len(contact_intervals),
            sha256=native.digest(contact_stream_path),
            start_s=(contact_intervals[0]['interval_start_s'] if contact_intervals else None),
            end_s=(contact_intervals[-1]['interval_end_s'] if contact_intervals else None),
            timestep_s=float(model.opt.timestep),
            complete=bool(contact_intervals) and len(contact_intervals) == native_tick,
            frame_id='RM27_NWU_FLU', clock_id='MUJOCO_NATIVE_LOCKSTEP',
            model_sha256=provenance['compiled_sha256'],
            geometry_sha256=provenance['compiled_sha256'],
            clearance_scope='ALL_REGISTERED_COLLISION_GEOMETRY',
            clearance_metric='CONTINUOUS_NATIVE_COLLISION_PREDICATE',
            collision_filter_profile='MUJOCO_REGISTERED_GEOMS_CONTYPE_CONAFFINITY',
            target_clearance_sampling='ACTIVE_CONTACT_INTERVALS_ONLY',
            forbidden_pair_stream='ALL_REPORTED_AIRCRAFT_CONTACT_PAIRS'),
        stable_window_native_evidence=_stable_window_evidence(
            trace, legacy.since if legacy.end is not None else stable_since,
            legacy.end if legacy.end is not None else float(plant.data.time),
            float(model.opt.timestep)),
        forbidden_events=[entry for entry in contacts if scorer.policy.forbidden(entry['records'])],
        assumptions=dict(initial_preflight_across_offset_m=.2, flight_alignment_at_s=1.2,
                         calibration_rate_peak_rad_s=[1., .12, 0.], calibration_period_s=1.2,
                         handover_duration_s=1.5, covariance=None, runtime_ground_truth=False,
                         synthetic_capability_execution=True, real_sensor_qualification=False))
    if runtime.continuation is not None:
        result['legacy_recovery'] = dict(completed_at_s=legacy.end,
            stable_since_s=legacy.since, recovered=legacy.recovered,
            joint_success=bool(first and first['qualified'] and legacy.recovered))
        result['post_recovery_continuation'] = dict(
            scope='LOCAL_COMMANDED_CONTINUATION_NOT_CANONICAL_Q_COMPLETE_OR_VISUAL_REACQUISITION',
            passed=bool(result['joint_success']), command_completed=runtime.continuation.completed,
            native_stable_since_s=continuation_stable_since,
            native_evidence=_stable_window_evidence(trace, continuation_stable_since,
                float(plant.data.time), float(model.opt.timestep)),
            goal_m=None if runtime.continuation.goal is None else runtime.continuation.goal.tolist(),
            final_error_m=None if runtime.continuation.goal is None else float(
                np.linalg.norm(plant.state().position-runtime.continuation.goal)),
            events=runtime.continuation.events, diagnostic=runtime.continuation.diagnostic)
    if config.get('green_guidance'):
        result['assumptions'] = dict(known_marker_position_m=mapping['marker_center_m'],
            known_target_position_m=mapping['armor_surface_center_m'],
            initial_position_m=(start+case.get('position_offset_m', np.zeros(3))).tolist(),
            flight_alignment_attempt_start_s=.76, lateral_excitation=False,
            alignment_command='existing straight pitch pulse', runtime_ground_truth=False,
            initial_tracking_blend_s=.12, initial_blend_is_model_approximation=True,
            covariance=None, synthetic_capability_execution=True, real_sensor_qualification=False,
            prediction_thresholds='revalidation triggers, not calibrated error bounds')
    if speed_observation.diagnostic is not None:
        result['speed_diagnostic'] = dict(
            qualification_limit_m_s=speed_observation.limit,
            hard_stop_m_s=speed_observation.diagnostic['hard_stop_m_s'],
            first_violation=speed_observation.first_violation,
            peak_native_speed_m_s=speed_observation.peak,
            recovery_observed=observed_recovery, stop_reason=diagnostic_stop,
            envelope_stop=envelope_stop,
            formal_pass=speed_observation.first_violation is None and result['joint_success'])
    native.write_json(output/'summary.json', result)
    native.write_json(output/'config.json', config)
    native.write_json(output/'provenance.json', source_hashes)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--case', type=Path)
    parser.add_argument('--method', choices=['fixed', 'online'], default='online')
    parser.add_argument('--no-initialize', action='store_true')
    parser.add_argument('--config', type=Path)
    parser.add_argument('--copy-sources', action='store_true',
                        help='Copy runtime Python sources into output/runtime_sources')
    args = parser.parse_args()
    case = (json.loads(args.case.read_text()) if args.case else
            json.loads((args.config or ROOT/'configs/asm2_integrated.json').read_text())['cases'][0])
    print(json.dumps(run(args.output, case=case, method=args.method,
                         initialize=not args.no_initialize, config_path=args.config,
                         copy_sources=args.copy_sources), indent=2))


if __name__ == '__main__':
    main()
