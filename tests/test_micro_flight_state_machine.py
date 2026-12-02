"""Unit tests for the decoupled micro_flight state machine and safety checks."""

import math
from types import SimpleNamespace

import numpy as np
import pytest

from rm27.autopilot.micro_flight import (
    EKF_READY_MASK,
    FlightMissionConfig,
    FlightStateMachine,
    check_frame_safety,
    compute_position_target,
)


def _telemetry(t=10.0, *, mode="GUIDED", armed=True, ready=True, ekf=EKF_READY_MASK):
    return {
        "mode": mode,
        "armed": armed,
        "ready": ready,
        "ekf_flags": ekf,
        "heartbeat_time": t,
        "local_position": [0.0, 0.0, -0.6],
        "local_velocity": [0.0, 0.0, 0.0],
        "local_time": t,
    }


def test_compute_position_target_integrates_only_return_phases_and_checks_ekf():
    integral = np.zeros(2)
    t_ned, v_cmd, new_int = compute_position_target(
        [0.1, 0.0, 0.6],
        [0.0, 0.0, 0.6],
        [0.0, 0.0, 0.0],
        _telemetry(5.0),
        5.0,
        phase="RETURN",
        position_integral=integral,
        last_setpoint_time=4.5,
    )
    assert new_int[0] > 0.0
    assert np.isfinite(t_ned).all() and np.isfinite(v_cmd).all()

    _, _, hover_int = compute_position_target(
        [0.1, 0.0, 0.6],
        [0.0, 0.0, 0.6],
        [0.0, 0.0, 0.0],
        _telemetry(5.0),
        5.0,
        phase="HOVER",
        position_integral=integral,
        last_setpoint_time=4.5,
    )
    np.testing.assert_array_equal(hover_int, [0.0, 0.0])

    with pytest.raises(RuntimeError, match="Stale LOCAL_POSITION_NED"):
        compute_position_target(
            [0.0, 0.0, 0.6],
            [0.0, 0.0, 0.6],
            [0.0, 0.0, 0.0],
            _telemetry(1.0),
            2.0,
            phase="HOVER",
            position_integral=integral,
            last_setpoint_time=None,
        )

    with pytest.raises(RuntimeError, match="Estimated/true velocity discrepancy"):
        compute_position_target(
            [0.0, 0.0, 0.6],
            [0.0, 0.0, 0.6],
            [0.5, 0.0, 0.0],
            _telemetry(5.0),
            5.0,
            phase="HOVER",
            position_integral=integral,
            last_setpoint_time=None,
        )


def test_state_machine_nominal_dock_round_trip_transitions():
    fsm = FlightStateMachine(
        FlightMissionConfig(
            takeoff_settle_s=0.5,
            pre_route_hover_s=0.5,
            return_settle_s=0.5,
            alignment_hold_s=0.2,
        ),
        expected_params={"EK3_SRC1_POSXY": 6.0},
        origin_nwu=np.zeros(3),
    )
    params = {"EK3_SRC1_POSXY": 6.0}
    zero = np.zeros(3)
    motors = np.zeros(4)

    # 1. Request GUIDED, ARM, then TAKEOFF
    actions = fsm.step(
        15.0,
        local=zero,
        world_pos=zero,
        vel_nwu=zero,
        speed=0.0,
        tilt=0.0,
        contacts=[],
        telemetry=_telemetry(15.0, mode="STABILIZE", armed=False),
        params=params,
        motor_forces=motors,
    )
    assert actions == [("set_mode", "GUIDED")]
    assert fsm.parameters_verified

    actions = fsm.step(
        17.0,
        local=zero,
        world_pos=zero,
        vel_nwu=zero,
        speed=0.0,
        tilt=0.0,
        contacts=[],
        telemetry=_telemetry(17.0, mode="GUIDED", armed=False),
        params=params,
        motor_forces=motors,
    )
    assert actions == [("arm",)]

    actions = fsm.step(
        17.5,
        local=zero,
        world_pos=zero,
        vel_nwu=zero,
        speed=0.0,
        tilt=0.0,
        contacts=[],
        telemetry=_telemetry(17.5, mode="GUIDED", armed=True),
        params=params,
        motor_forces=motors,
    )
    assert actions == [("takeoff", 0.6)]
    assert fsm.phase == "TAKEOFF"

    # 2. Settle into HOVER -> OFFSET -> RETURN -> DESCEND -> ALIGN -> FINAL_DESCEND -> LAND -> POST
    hover_pos = np.array([0.0, 0.0, 0.6])
    fsm.step(20.0, local=hover_pos, world_pos=hover_pos, vel_nwu=zero, speed=0.0, tilt=0.0, contacts=[], telemetry=_telemetry(20.0), params=params, motor_forces=motors)
    fsm.step(20.6, local=hover_pos, world_pos=hover_pos, vel_nwu=zero, speed=0.0, tilt=0.0, contacts=[], telemetry=_telemetry(20.6), params=params, motor_forces=motors)
    assert fsm.phase == "HOVER"

    fsm.step(20.7, local=hover_pos, world_pos=hover_pos, vel_nwu=zero, speed=0.0, tilt=0.0, contacts=[], telemetry=_telemetry(20.7), params=params, motor_forces=motors)
    fsm.step(21.3, local=hover_pos, world_pos=hover_pos, vel_nwu=zero, speed=0.0, tilt=0.0, contacts=[], telemetry=_telemetry(21.3), params=params, motor_forces=motors)
    assert fsm.phase == "OFFSET"

    offset_pos = np.array([0.12, 0.0, 0.6])
    fsm.step(28.0, local=offset_pos, world_pos=offset_pos, vel_nwu=zero, speed=0.0, tilt=0.0, contacts=[], telemetry=_telemetry(28.0), params=params, motor_forces=motors)
    assert fsm.phase == "RETURN"

    fsm.step(32.0, local=hover_pos, world_pos=hover_pos, vel_nwu=zero, speed=0.0, tilt=0.0, contacts=[], telemetry=_telemetry(32.0), params=params, motor_forces=motors)
    assert fsm.phase == "DESCEND"

    rim_pos = np.array([0.0, 0.0, 0.12])
    fsm.step(33.0, local=rim_pos, world_pos=rim_pos, vel_nwu=zero, speed=0.0, tilt=0.0, contacts=[], telemetry=_telemetry(33.0), params=params, motor_forces=motors)
    assert fsm.phase == "ALIGN"

    fsm.step(33.1, local=rim_pos, world_pos=rim_pos, vel_nwu=zero, speed=0.0, tilt=0.0, contacts=[], telemetry=_telemetry(33.1), params=params, motor_forces=motors)
    fsm.step(33.4, local=rim_pos, world_pos=rim_pos, vel_nwu=zero, speed=0.0, tilt=0.0, contacts=[], telemetry=_telemetry(33.4), params=params, motor_forces=motors)
    assert fsm.phase == "FINAL_DESCEND"

    dock_pos = np.array([0.0, 0.0, 0.02])
    contact = [{"geoms": ["drone_1_base", "rm27_dock_collision_bottom"], "force_N": 1.5, "distance_m": 0.0}]
    actions = fsm.step(34.0, local=dock_pos, world_pos=dock_pos, vel_nwu=zero, speed=0.02, tilt=0.0, contacts=contact, telemetry=_telemetry(34.0), params=params, motor_forces=motors)
    assert ("set_mode", "LAND") in actions
    assert fsm.phase == "LAND"

    fsm.step(34.2, local=dock_pos, world_pos=dock_pos, vel_nwu=zero, speed=0.0, tilt=0.0, contacts=contact, telemetry=_telemetry(34.2, mode="LAND", armed=True), params=params, motor_forces=motors)
    fsm.step(34.5, local=dock_pos, world_pos=dock_pos, vel_nwu=zero, speed=0.0, tilt=0.0, contacts=contact, telemetry=_telemetry(34.5, mode="LAND", armed=False), params=params, motor_forces=motors)
    assert fsm.phase == "POST"

    actions = fsm.step(35.6, local=dock_pos, world_pos=dock_pos, vel_nwu=zero, speed=0.0, tilt=0.0, contacts=contact, telemetry=_telemetry(35.6, mode="LAND", armed=False), params=params, motor_forces=motors)
    assert actions == [("complete",)]
    assert fsm.passed is True


def test_check_frame_safety_rejects_unintended_contact_and_envelope():
    plant = SimpleNamespace(
        model=SimpleNamespace(nu=16),
        motors=np.array([0, 1, 2, 3]),
        inactive=[],
        data=SimpleNamespace(
            qpos=np.array([0.0, 0.0, 0.6, 1.0, 0.0, 0.0, 0.0]),
            qvel=np.zeros(6),
            qacc=np.zeros(6),
            ctrl=np.zeros(16),
            actuator_force=np.zeros(16),
        ),
    )
    with pytest.raises(RuntimeError, match="Flight envelope exceeded"):
        check_frame_safety(
            plant,
            1.0,
            np.array([0.0, 0.0, 1.2]),
            0.0,
            math.radians(5),
            [],
            "HOVER",
            _telemetry(1.0),
            route=None,
            physics_deadline=160.0,
        )

    with pytest.raises(RuntimeError, match="Unexpected contact during airborne translation"):
        check_frame_safety(
            plant,
            1.0,
            np.array([0.0, 0.0, 0.6]),
            0.0,
            0.0,
            [{"geoms": ["rm27_dock_collision_bottom"], "force_N": 1.0, "distance_m": 0.0}],
            "OFFSET",
            _telemetry(1.0),
            route=None,
            physics_deadline=160.0,
        )
