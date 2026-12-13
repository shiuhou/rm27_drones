"""Synthetic timestamp and frame checks only."""
import pytest

from rm27.experiments.sensor_timeline import verify_tick


def test_sensor_join_respects_delivery_time_and_origin():
    times = dict(vio_exposure_s=.98, visual_update_s=.97, plate_observation_s=.8, attitude_s=.99,
                 flow_s=None, flow_window_start_s=None, mode="VIO_PLATE_FLOW", vio_active=True)
    state = dict(time_s=1., position=[1, 2, 3], velocity=[0, 0, 0], body_rates=[0, 0, 0],
                 attitude=[[1, 0, 0], [0, 1, 0], [0, 0, 1]], informative_times=times)
    vehicle = dict(source=dict(id="sample:sensor-fusion", epoch=0), frame="local_ned", validity="VALID",
                   stamp=dict(clock_domain="px4_boot", clock_epoch="sample", timestamp_ns=10**9,
                              semantic="SENSOR_PROPAGATED_CONTROL_TICK"), angular_velocity_frame="body_frd",
                   position_m=[1, -2, -3], linear_velocity_m_s=[0, 0, 0], angular_velocity_rad_s=[0, 0, 0],
                   orientation_wxyz=[1, 0, 0, 0])
    cmd = dict(time_s=1., feedback=dict(source_time_s=1., original_vehicle=vehicle))
    camera = {980000000: dict(delivered_s=.99, initialized=True, last_visual_update_s=.97),
              800000000: dict(delivered_s=.81, plate_observation=dict(valid=True))}
    assert verify_tick(state, cmd, camera, "sample")["plate_observation_s"] == 200
    with pytest.raises(ValueError, match="source identity"):
        verify_tick(state, cmd, camera, "another")
    with pytest.raises(ValueError, match="position"):
        verify_tick(dict(state, position=vehicle["position_m"]), cmd, camera, "sample")
    camera[980000000]["delivered_s"] = 1.000000001
    with pytest.raises(ValueError, match="delivery"):
        verify_tick(state, cmd, camera, "sample")


def test_two_cycle_link_rejects_splices_reused_events_and_late_observations():
    from copy import deepcopy
    from rm27.experiments.sensor_timeline import verify_cycle_link

    rows = []
    for i in range(10):
        vehicle = dict(source=dict(id="one:sensor-fusion", epoch=0, sequence=i+1, kind="estimator"),
                       stamp=dict(timestamp_ns=i*4_000_000, clock_epoch="one", clock_domain="px4_boot"),
                       validity="VALID")
        rows.append(dict(time_s=i*.004, control_tick=i, run_id="one", released=i == 0, source=vehicle,
                         armed=True, mode="OFFBOARD", owner="SensorPathController", terminal=i == 9,
                         measurements=dict(plate_observation_s=.020)))
    event = dict(integral_valid=True, classification="CONTACT_CONSISTENT_IMU_EVENT")
    rows[2]["event"] = dict(event, first_window_start_s=.004, last_residual_s=.007, closed_s=.008)
    rows[8]["event"] = dict(event, first_window_start_s=.028, last_residual_s=.031, closed_s=.032)
    camera = dict(run_id="one", exposure_s=.020, delivered_s=.024,
                  plate_observation=dict(valid=True, exposure_s=.020))
    first = dict(run_id="one", cycle_id="a", event_id="a1", event_tick=2, hold_end_tick=4)
    second = dict(run_id="one", cycle_id="b", event_id="b1", entry_tick=6, event_tick=8, hold_end_tick=9)
    result = verify_cycle_link(rows, [camera], first, second)
    assert result["physical_outcome"] == "UNKNOWN"
    for modified in (dict(second, run_id="another"), dict(second, event_id="a1"),
                     dict(second, cycle_id="a"), dict(second, event_tick=6)):
        with pytest.raises(ValueError):
            verify_cycle_link(rows, [camera], first, modified)
    for data in ([], [camera, camera], [dict(camera, delivered_s=.025)],
                 [dict(camera, run_id="another")], [dict(camera, run_id=None)]):
        with pytest.raises(ValueError):
            verify_cycle_link(rows, data, first, second)
    for key, value in (("released", True), ("owner", "another"), ("terminal", True),
                       ("time_s", .003), ("armed", False), ("exception", "abort")):
        altered = deepcopy(rows)
        altered[5][key] = value
        with pytest.raises(ValueError):
            verify_cycle_link(altered, [camera], first, second)
    altered = deepcopy(rows)
    altered[6]["source"]["source"]["epoch"] = 1
    with pytest.raises(ValueError):
        verify_cycle_link(altered, [camera], first, second)
    altered = deepcopy(rows)
    altered[8]["event"] = rows[2]["event"]
    with pytest.raises(ValueError):
        verify_cycle_link(altered, [camera], first, second)
    for key, value in (("closed_s", None), ("integral_valid", False), ("closed_s", .035),
                       ("classification", "UNKNOWN")):
        altered = deepcopy(rows)
        altered[8]["event"][key] = value
        with pytest.raises(ValueError):
            verify_cycle_link(altered, [camera], first, second)
    with pytest.raises(ValueError):
        verify_cycle_link(rows[:-1] + [dict(rows[-1], exit_status="FAIL")], [camera], first, second)
    with pytest.raises(ValueError):
        verify_cycle_link(rows[:-1], [camera], first, second)
