"""Bounded rate-probe behavior; synthetic states do not qualify flight response."""
import json
import math
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'onboard/python'))

from first_flight import FlightState, Settings
from first_flight_identity import mission_hash, runner_source_hashes, validate_profile
from first_flight_mavlink import operate
from rate_response_mission import PRESET, RateResponseMission, sha, validate_rate_response_config


@pytest.fixture
def config(tmp_path):
    control = pytest.importorskip('rm27_px4_sitl.control', reason='Requires the native PX4 rate adapter package')
    metadata = tmp_path / 'plant.json'
    metadata.write_text(json.dumps(dict(mass_kg=.142, max_rotor_thrust_N=1.103625)))
    registry = tmp_path / 'aircraft.json'
    registry.write_text(json.dumps(dict(aircraft='ASM2', release='1.0.0', mujoco_proxy='0.1.0',
                                       body_axes='FLU', mass_kg=.142, plant_metadata='plant.json')))
    return dict(preset=PRESET, aircraft_registry=str(registry), aircraft_registry_sha256=sha(registry),
                plant_metadata_sha256=sha(metadata), mass_kg=.142, maximum_collective_N=4.4145,
                px4_control_sha256=sha(control.__file__))


def hovering(config):
    settings = Settings(initial_reference_height_m=.02, min_battery_voltage_v=7., distance_m=0., rate_hz=50.)
    mission = RateResponseMission(settings, config, system=1)
    mission.started, mission.entered, mission.last_tick = 90., 99., 99.98
    mission.phase, mission.stable_since = 'HOLD', 97.
    mission.origin = (0., 0., -.02)
    mission.reference = mission.goal = (0., 0., -1.)
    mission.yaw, mission.epoch = 0., 0
    mission.control_requested = mission.arm_requested = True
    return mission


def state_at(now, *, released=False, tilt=0., velocity=(0., 0., 0.)):
    return FlightState(position=(0., 0., -1.), velocity=velocity, tilt=tilt,
        mode='OFFBOARD', armed=True, landed=False, navigation_valid=True, rc_ok=True,
        prearm_ok=True, system_ok=True, battery_v=8., heartbeat_base_mode=137 if released else 153,
        receipts={name: now for name in ('heartbeat', 'position', 'attitude', 'estimator', 'landed', 'battery', 'rc')})


def start_probe(mission):
    actions = mission.step(state_at(100.), 100.)
    assert mission.phase == 'RATE_HANDOVER' and actions[0]['kind'] == 'position'
    neutral = mission.step(state_at(100.02), 100.02)
    assert neutral[0]['kind'] == 'body_rates' and neutral[0]['packet']['body_roll_rate'] == 0
    mission.step(state_at(100.04), 100.04)
    assert mission.phase == 'RATE_HANDOVER' and mission.pulse_started_monotonic_s is None
    mission.step(state_at(100.06, released=True), 100.06)
    assert mission.phase == 'RATE_RESPONSE'
    return mission.pulse_started_monotonic_s


def test_probe_waits_for_ownership_then_keeps_small_fixed_thrust_packets(config):
    mission = hovering(config)
    start = start_probe(mission)
    packets = []
    for tick in range(1, 131):
        now = start + tick * .02
        packets.extend(a['packet'] for a in mission.step(state_at(now, released=True), now)
                       if a['kind'] == 'body_rates')
    assert mission.phase == 'SETTLE'
    assert {p['body_roll_rate'] for p in packets} == {-.1, 0., .1}
    transitions = [p['body_roll_rate'] for i,p in enumerate(packets)
                   if i == 0 or p['body_roll_rate'] != packets[i-1]['body_roll_rate']]
    assert transitions == [0., .1, -.1, .1, 0.]
    for packet in packets:
        assert (packet['type_mask'], packet['time_boot_ms']) == (128, 0)
        assert (packet['body_pitch_rate'], packet['body_yaw_rate']) == (0., 0.)
        assert packet['thrust'] == pytest.approx(.142 * 9.81 / 4.4145)
    assert mission.pulse_finished_monotonic_s - start == pytest.approx(2.6)
    assert mission.summary()['response_assessment'].startswith('NOT_RUN_BY_CONTROLLER')


@pytest.mark.parametrize('tilt,velocity', [(math.radians(.51), (0.,0.,0.)), (0.,(.031,0.,0.))])
def test_bad_entry_uses_common_abort_land_and_waits_for_disarm(config, tilt, velocity):
    mission = hovering(config)
    mission.step(state_at(100.), 100.)
    actions = mission.step(state_at(100.02, tilt=tilt, velocity=velocity), 100.02)
    assert mission.phase == 'ABORT_LAND' and [a['kind'] for a in actions] == ['land']
    assert mission.neutral_commands == mission.pulse_commands == 0
    landed = state_at(100.04)
    landed.mode = 'LAND'
    mission.step(landed, 100.04)
    assert mission.phase == 'ABORT_LAND'
    landed = state_at(100.06)
    landed.mode, landed.armed, landed.landed = 'LAND', False, True
    mission.step(landed, 100.06)
    assert mission.phase == 'FAILED'


def test_post_handover_entry_recheck_and_existing_tilt_guard_stop_pulses(config):
    mission = hovering(config)
    mission.step(state_at(100.), 100.)
    mission.step(state_at(100.02), 100.02)
    actions = mission.step(state_at(100.04, released=True, velocity=(.04,0.,0.)), 100.04)
    assert actions[0]['kind'] == 'land' and mission.phase == 'ABORT_LAND'
    assert mission.pulse_commands == 0
    mission = hovering(config)
    start = start_probe(mission)
    actions = mission.step(state_at(start+.02, released=True, tilt=math.radians(20.1)), start+.02)
    assert actions[0]['kind'] == 'land' and mission.reason == 'excessive_tilt'


def test_finished_probe_returns_to_shared_settle_and_normal_land(config):
    mission = hovering(config)
    start = start_probe(mission)
    for tick in range(1, 285):
        now = start + tick * .02
        actions = mission.step(state_at(now, released=mission.phase != 'SETTLE'), now)
        if mission.phase == 'LAND':
            break
    assert mission.phase == 'LAND' and [a['kind'] for a in actions] == ['position', 'land']
    assert mission.reason is None
    state = state_at(now+.02)
    state.mode = 'LAND'
    mission.step(state, now+.02)
    state = state_at(now+.04)
    state.mode, state.armed, state.landed = 'LAND', False, True
    mission.step(state, now+.04)
    assert mission.phase == 'COMPLETE'


def test_model_tamper_and_wrong_collective_cannot_claim_original_sources(config):
    mission = hovering(config)
    assert mission.summary()['sources_unchanged']
    wrong = dict(config, maximum_collective_N=5.)
    with pytest.raises(ValueError, match='collective mapping'):
        validate_rate_response_config(wrong)
    metadata = Path(config['aircraft_registry']).with_name('plant.json')
    metadata.write_text(metadata.read_text() + '\n')
    assert not mission.summary()['sources_unchanged']
    with pytest.raises(ValueError, match='identity mismatch'):
        validate_rate_response_config(config)


def test_rate_identity_pins_preset_force_and_rejects_route_conflicts_before_network(config, tmp_path):
    mission = hovering(config)
    settings = mission.config
    profile = dict(profile_id='synthetic-rate-test',
        firmware=dict(flight_sw_version=17891583, flight_custom_version_hex='000000c4d12af1d6', vendor_id=0, product_id=0),
        parameters={'EKF2_GPS_CTRL':dict(type=6,value=0)}, source_sha256=runner_source_hashes(rate_response=True),
        mission_sha256=mission_hash(settings,rate_response=config), timeout_s=5.)
    assert validate_profile(profile,settings,rate_response=config) is profile
    for change in ({'preset':'other'}, {'maximum_collective_N':5.}):
        with pytest.raises(ValueError,match='Mission configuration identity'):
            validate_profile(profile,settings,rate_response=dict(config,**change))
    for other in ('reference','visual'):
        conflicting = dict(execution_enabled=True,rate_response=config,admission=profile,**{other:{}})
        with pytest.raises(ValueError,match='Only one mission route extension'):
            operate(conflicting,settings,execute=True,mission=mission,output=tmp_path/other)
        assert not (tmp_path/other).exists()
