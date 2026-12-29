"""Unit checks without solver steps, field assets, hardware or subprocesses."""
import numpy as np
import pytest

from rm27.experiments.vision_lab.flight_observer import InertialStart, RELEASE_TICK, configure_start
from rm27.experiments.vision_lab.scene import GRAVITY, rotation


def test_chroma_transport_preserves_uv_order_and_gray_has_no_colour_signal():
    from rm27.experiments.vision_lab.startup_check import format_roundtrip
    bars = np.repeat(np.eye(3, dtype=np.uint8)*240, 4, axis=0)
    bgr = np.tile(bars, (4, 1, 1))
    for kind in ("BGR3", "YUYV", "NV12"):
        restored = format_roundtrip(bgr, kind)
        assert not np.shares_memory(restored, bgr)
        np.testing.assert_allclose(restored, bgr, rtol=0, atol=2)
    mono = format_roundtrip(bgr, "GREY")
    assert not np.ptp(mono, axis=2).any()


def test_survey_lens_is_not_inferred_from_a_missing_or_wrong_label():
    import json
    from rm27.experiments.vision_lab.optics import ar0234, description
    from rm27.experiments.vision_lab.tag_eval import recorded_lenses
    c = ar0234()
    assert c.fx == pytest.approx(927.0612238)
    record = json.loads(json.dumps(dict(optics="ar0234", lenses={1920: description(c)})))
    assert recorded_lenses(record) == {1920: c}
    with pytest.raises(ValueError, match="override"):
        recorded_lenses(record, legacy112=True)
    with pytest.raises(ValueError, match="missing lens"):
        recorded_lenses({})
    record["optics"] = "legacy112"
    with pytest.raises(ValueError, match="intrinsics"):
        recorded_lenses(record)
    old = recorded_lenses({}, legacy112=True)
    assert description(old[640])["horizontal_deg"] == pytest.approx(112)
    assert set(old) == {640, 1280}


def test_shared_rectification_preserves_source_and_removes_fifth_term_before_vio(tmp_path):
    from dataclasses import replace
    from types import SimpleNamespace

    from rm27_tracking.pipeline import Frame, FrameStamp
    from rm27.experiments.vision_lab.optics import ar0234, resize_profile
    from rm27.experiments.vision_lab.rectification import Rectifier, RectifiedSource
    from rm27.experiments.vision_lab.replay import profile

    lens = ar0234(1280)
    raw = replace(lens, radtan=(-.09, .018, .001, -.001, .012))
    with pytest.raises(ValueError, match="five-coefficient"):
        profile(SimpleNamespace(camera=resize_profile(raw)), tmp_path)
    assert not (tmp_path/"profile").exists()
    rect = Rectifier(raw)
    assert rect.full == lens
    assert rect.vio.radtan == (0.,)*4
    xyz = [[.8, .3, 1.], [-.8, .25, 1.]]
    np.testing.assert_allclose((rect.full.pixels(xyz)+.5)*[.5, 480/720]-.5, rect.vio.pixels(xyz))
    pixels = np.zeros((720, 1280, 3), np.uint8)
    for u, v in np.rint(raw.pixels(xyz)).astype(int):
        pixels[v-2:v+3, u-2:u+3] = (31, 46, 255)
    original = Frame(9, pixels, 77, "synthetic", "render_time", 110, 3, 200)
    corrected, = RectifiedSource([original], rect)
    assert FrameStamp.from_frame(corrected) == FrameStamp.from_frame(original)
    assert not np.shares_memory(pixels, corrected.image)
    for u, v in np.rint(lens.pixels(xyz)).astype(int):
        np.testing.assert_array_equal(corrected.image[v, u], (31, 46, 255))
    with pytest.raises(ValueError, match="native BGR8"):
        rect.bgr(pixels[:480])
    with pytest.raises(ValueError, match="outside"):
        Rectifier(replace(lens, radtan=(.01, 0., 0., 0., 0.)))
    with pytest.raises(ValueError, match="folded"):
        Rectifier(replace(lens, radtan=(-.42, 0., 0., 0., 0.)))


def test_parked_start_removes_stationary_bias_and_rejects_activity():
    bias = np.array([.002, .001, -.0007, .01, .014, -.01])
    rest = np.r_[np.zeros(3), GRAVITY]+bias
    state = InertialStart()
    for i in range(RELEASE_TICK+201):
        state.update(i, rest)
    np.testing.assert_allclose(state.bias, bias, atol=1e-11)
    np.testing.assert_allclose(state.v, np.zeros(3), atol=1e-11)
    np.testing.assert_allclose(state.p, np.zeros(3), atol=1e-11)
    moving = InertialStart()
    for i in range(RELEASE_TICK):
        moving.update(i, rest+[(-1)**i*.3, 0., 0., 0., 0., 0.])
    with pytest.raises(ValueError, match="nonstationary"):
        moving.update(RELEASE_TICK, rest)


def test_launch_profile_only_modifies_the_explicit_estimator_copy(tmp_path):
    (tmp_path/"profile").mkdir()
    file = tmp_path/"profile"/"estimator_config.yaml"
    original = 'try_zupt: false\nzupt_only_at_beginning: false\nhistogram_method: "HISTOGRAM"\ninit_imu_thresh: 1.5\n'
    file.write_text(original)
    configure_start(tmp_path, "jerk")
    assert file.read_text() == original
    configure_start(tmp_path, "parked_clahe")
    assert file.read_text() == original.replace("false", "true").replace("HISTOGRAM", "CLAHE")
    with pytest.raises(ValueError):
        configure_start(tmp_path, "parked_clahe")


def test_static_profile_preserves_velocity_check_and_rejects_duplicate_keys(tmp_path):
    from rm27.experiments.vision_lab.flight_observer import stationary_profile

    (tmp_path/"profile").mkdir()
    path = tmp_path/"profile/estimator_config.yaml"
    base = ('try_zupt: false\nzupt_only_at_beginning: false\nhistogram_method: "HISTOGRAM"\n'
            'zupt_chi2_multipler: 0 # upstream spelling\nzupt_max_disparity: 0.5\nzupt_max_velocity: 0.1\n')
    path.write_text(base)
    configure_start(tmp_path, "parked_clahe")
    old = path.read_text()
    assert stationary_profile(old, "original") == old
    path.write_text(base)
    configure_start(tmp_path, "parked_imu_clahe")
    assert path.read_text() == old.replace("multipler: 0", "multipler: 1").replace("disparity: 0.5", "disparity: 0.0")
    for bad in (old+"zupt_max_velocity: 0.4\n", old.replace("multipler", "multiplier")):
        with pytest.raises(ValueError, match="unexpected startup setting"):
            stationary_profile(bad, "inertial")


def test_field_route_smooth_transit_and_board_timestamps():
    pytest.importorskip("rm27_non_rl")
    from rm27.experiments.vision_lab.field_route import CRUISE_GOAL, measured, old_or_missing, transit

    segments = transit(5.5)
    for a, b in zip(segments, segments[1:]):
        assert a.end == pytest.approx(b.start)
        np.testing.assert_allclose(a.at(a.end), b.at(b.start), atol=1e-12)
    p, v, _, _ = segments[-1].at(segments[-1].end)
    np.testing.assert_allclose(p, CRUISE_GOAL)
    np.testing.assert_allclose(v, np.zeros(3), atol=1e-12)
    limits = {"max_observation_age_s": .09}
    assert old_or_missing(1., measured(1., {"anchor": None}), limits)
    a = dict(p=[0., 0., 0.], n=[0., 0., 1.], spread_m=.002, age_ns=50_000_000)
    target = measured(1., {"anchor": a})
    assert not old_or_missing(1., target, limits)
    assert old_or_missing(1.05, target, limits)


def test_relative_chart_is_causal_and_expires_even_while_integrating():
    from types import SimpleNamespace
    from rm27.experiments.vision_lab.plate_local import PlateLocal
    from rm27.experiments.vision_lab.scene import ORIGIN, STEP

    chart = PlateLocal(dict(epoch=0, R_ic=np.eye(3), p_ic=np.zeros(3)))
    target = SimpleNamespace(position=np.array([1., 0., 1.]))
    zero = np.zeros(3)
    position = np.array([1., 0., 0.])
    e = dict(p=position, v=zero, R=np.eye(3), source="openvins_imu")
    board = dict(status="pose", position=[0., 0., 1.], R_cb=np.eye(3), depth_sensitivity_m=.001)
    stale = dict(usable=False, reasons=["VISUAL_CORRECTION_STALE"])
    for i in range(122):
        # Three full pose measurements, followed by masked frames that
        # cannot keep the local chart alive. VIO fails after the handoff.
        now = ORIGIN+i*STEP
        events = []
        if i in (10, 20, 30, 90):
            row = dict(ts=now-10*STEP, state=dict(bg=zero, ba=zero), board=board)
            events = [dict(native=row, decision=dict(received_ns=now,
                           status="withheld" if i == 90 else "accepted"))]
        packet = SimpleNamespace(index=i, imu=np.r_[zero, GRAVITY])
        raw = (dict(e, p=position+.09) if i >= 31 else e) if i < 60 else None
        output, meta = chart.update(packet, raw, dict(usable=True) if raw else stale,
                                    events, target if i >= 31 else None)
        if i < 30:
            assert output["anchor"] is None
        elif i <= 120:
            np.testing.assert_allclose(output["p"], position, atol=1e-10)
            assert output["anchor"]["age_ns"] == (i-20)*STEP
            if i >= 60:
                assert output["source"] == "graphic_imu"
        else:
            assert output is None and meta["reason"] == "expired_graphic_and_vio"
    packet.index += 2
    with pytest.raises(ValueError, match="gap"):
        chart.update(packet, None, stale, [], target)


def test_early_chart_does_not_latch_the_contact_target():
    pytest.importorskip("rm27_non_rl")
    from types import SimpleNamespace
    from rm27.experiments.vision_lab.field_route import FieldRoute

    owner = SimpleNamespace(target=None, entry_target=object())
    assert FieldRoute.positioning_target(owner, False) is None
    assert FieldRoute.positioning_target(owner, True) is owner.entry_target
    assert owner.target is None
    owner.target = object()
    assert FieldRoute.positioning_target(owner, False) is owner.target
    assert FieldRoute.positioning_target(owner, True) is owner.target


def test_clipped_print_requires_prior_and_cannot_extend_an_imu_fault():
    from types import SimpleNamespace
    from rm27.experiments.vision_lab.plate_local import PlateLocal
    from rm27.experiments.vision_lab.scene import ORIGIN, STEP

    chart = PlateLocal(dict(epoch=1, R_ic=np.eye(3), p_ic=np.zeros(3)), direct_graphic=True)
    target = SimpleNamespace(position=np.array([0., 0., 1.]))
    z = np.zeros(3)
    raw = dict(p=z, v=z, R=np.eye(3), source="openvins_imu")
    board = dict(status="pose", position=[0., 0., 1.], R_cb=np.eye(3), depth_sensitivity_m=.001)
    vio_lost = ["VISUAL_CORRECTION_STALE", "VISUAL_STREAM_STOPPED"]
    for i in range(72):
        now = ORIGIN+i*STEP
        packet = SimpleNamespace(index=i, imu=np.r_[z, GRAVITY])
        live = i <= 41
        events = []
        if i in (10, 20, 30, 40, 60):
            row = dict(ts=now-10*STEP, state=dict(bg=z, ba=z), board=board)
            if i in (10, 60):
                row["strip_status"] = "pose"
            events.append(dict(native=row, decision=dict(received_ns=now,
                               status="accepted" if live else "no_update")))
        reasons = ["VISUAL_CORRECTION_STALE"] if i < 60 else vio_lost
        e, meta = chart.update(packet, raw if live else None, dict(usable=live, reasons=reasons),
                               events, target if i > 40 else None)
        if i == 10:
            assert meta["decision"] == "strip_without_recent_lock" and not chart.anchor.samples
        if i == 60:
            assert meta["independent_graphic"] and e["source"] == "graphic_imu"
            assert e["anchor"]["age_ns"] == 10*STEP
        if i == 71:
            assert e is None and meta["reason"] == "missing_direct_graphic"
    packet.index += 1
    e, meta = chart.update(packet, None, dict(usable=False, reasons=vio_lost+["SENSOR_STREAM_STOPPED"]),
                           [], target)
    assert e is None and meta["reason"] == "invalid_local_motion"


def test_release_lead_preserves_force_and_reserves_feedback():
    pytest.importorskip("rm27_non_rl")
    from types import SimpleNamespace
    from rm27.experiments.vision_lab.field_route import level_release_accel, rotation_lead

    n = np.array([-.46, 0., np.sqrt(1.-.46**2)])
    thrust = n*(GRAVITY@n+level_release_accel(n))
    assert thrust[2] == pytest.approx(GRAVITY[2])
    z = np.zeros(3)
    limits = SimpleNamespace(rate_limit=5.7, correction_limit=3.2, motor_horizon=.015)
    request, rate = rotation_lead((z, z, z, z), thrust, z, .005, limits)
    assert 0 < rate[1] <= 2.5 and request[3][0] > 0
    np.testing.assert_array_equal(request[2], z)
    with pytest.raises(ValueError):
        level_release_accel(-n)


def test_impact_lock_ignores_visual_motion_then_requires_consecutive_consistent_exposures():
    from types import SimpleNamespace
    from rm27.experiments.vision_lab.plate_local import PlateLocal
    from rm27.experiments.vision_lab.scene import ORIGIN, STEP

    chart = PlateLocal(dict(epoch=1, R_ic=np.eye(3), p_ic=np.zeros(3)), direct_graphic=True)
    target = SimpleNamespace(position=np.array([0., 0., 1.]), normal=np.array([0., 0., -1.]))
    zero = np.zeros(3)
    raw = dict(p=zero, v=zero, R=np.eye(3), source="openvins_imu")

    def tick(i, *, mask=False, x=None, flip=False):
        packet = SimpleNamespace(index=i, imu=np.r_[zero, GRAVITY])
        now = ORIGIN+i*STEP
        events = []
        if x is not None:
            board = dict(status="pose", position=[x, 0., 1.], depth_sensitivity_m=.001,
                         R_cb=rotation(y=.4) if flip else np.eye(3))
            row = dict(ts=now-10*STEP, state=dict(bg=zero, ba=zero), board=board)
            events.append(dict(native=row, decision=dict(received_ns=now, status="accepted")))
        e = dict(raw, v=np.ones(3), R=rotation(y=.5)) if mask else raw
        return chart.update(packet, e, dict(usable=True), events, target if i > 30 else None,
                            masked=mask)

    for i in range(41):
        tick(i, x=0. if i in (10, 20, 30, 40) else None)
    for i in range(41, 61):
        state, detail = tick(i, mask=True, x=.03 if i == 60 else None)
        assert state["source"] == "locked_imu" and detail["lock"] == "masked"
        assert state["anchor"]["age_ns"] == (i-30)*STEP
        np.testing.assert_allclose(state["v"], zero, atol=1e-12)
        np.testing.assert_allclose(state["R"], np.eye(3), atol=1e-12)
    for i in range(61, 121):
        state, detail = tick(i, x=(.09 if i == 90 else .008) if i % 10 == 0 else None,
                             flip=i == 100)
        if i == 70:
            assert detail["decision"] == "masked_exposure"
        if i in (90, 100):
            assert detail["decision"] == "outside_lock"
        if i < 120:
            assert detail["lock"] == "pending"
            np.testing.assert_allclose(state["p"], zero, atol=1e-12)
        np.testing.assert_array_equal(state["anchor"]["p"], target.position)
    assert detail["lock"] == "confirmed" and state["anchor"]["age_ns"] == 10*STEP
    assert state["p"][0] == pytest.approx(-.008)
    target.position[0] += .1
    with pytest.raises(ValueError, match="reference changed"):
        tick(121)


@pytest.mark.parametrize("shift,accepted", [(.003, True), (.009, False)])
def test_landmark_velocity_supported_only_by_fresh_consecutive_exposures(shift, accepted):
    from types import SimpleNamespace
    from rm27.experiments.vision_lab.plate_local import PlateLocal
    from rm27.experiments.vision_lab.scene import ORIGIN, STEP

    chart = PlateLocal(dict(epoch=0, R_ic=np.eye(3), p_ic=np.zeros(3)),
                       direct_graphic=True, plate_velocity=True)
    target = SimpleNamespace(position=np.array([0., 0., 1.]), normal=np.array([0., 0., -1.]))
    z = np.zeros(3)
    raw = dict(p=z, v=z, R=np.eye(3), source="openvins_imu")
    for i in range(122):
        now = ORIGIN+i*STEP
        packet = SimpleNamespace(index=i, imu=np.r_[z, GRAVITY])
        events = []
        live = i <= 50
        # The missing frame at 80 breaks the first pair. A noisy third
        # measurement must not renew the velocity clock.
        if i in (10, 20, 30, 40, 60, 70, 90, 100, 110):
            x = shift*max(0, (i-90)//10)
            board = dict(status="pose", position=[x, 0., 1.], R_cb=np.eye(3), depth_sensitivity_m=.001)
            row = dict(ts=now-10*STEP, state=dict(bg=z, ba=z), board=board)
            events.append(dict(native=row, decision=dict(received_ns=now,
                               status="accepted" if live else "no_update")))
        state, info = chart.update(packet, raw if live else None, dict(usable=live,
            reasons=[] if live else ["VISUAL_CORRECTION_STALE", "VISUAL_STREAM_STOPPED"]),
            events, target if i > 30 else None, masked=41 <= i <= 49)
        if i < 110:
            assert chart.velocity_stamp is None
        if i == 110:
            assert (info["velocity_update"] == "accepted") == accepted
            assert state["v"][0] == pytest.approx(-.06 if accepted else 0.)
            assert chart.velocity_stamp == (ORIGIN+100*STEP if accepted else None)
        if i == 121:
            assert state is None and info["reason"] == "missing_direct_graphic"


def test_braking_guard_reserves_full_airframe_and_inward_motion():
    from types import SimpleNamespace
    from rm27.experiments.vision_lab.field_route import braking_clearance

    n = np.array([0., 0., 1.])
    s = SimpleNamespace(position=.21*n, velocity=-.00042*n)
    assert braking_clearance(s, np.zeros(3), n, .10, 41.) > .085
    s.velocity = -.30*n
    assert braking_clearance(s, np.zeros(3), n, .10, 41.) < .085
    s.position, s.velocity = .12*n, .2*n
    assert braking_clearance(s, np.zeros(3), n, .10, 41.) < .085


@pytest.mark.parametrize("enabled,phase,offset,elapsed,brake", [
    (True, "RECOVERY", .226, 1.59, True),
    (False, "RECOVERY", .226, 1.59, False),
    (True, "RECOVERY", .11, 1.59, False),
    (True, "RECOVERY", .226, .7, False),
    (True, "RELEASE", .11, .01, False),
])
def test_only_settled_braking_avoids_new_release_on_tiny_inward_velocity(enabled, phase, offset, elapsed, brake):
    """Dev02 at 27.650 s. Avoid a new pitch request without weakening the near-plane guard."""
    from types import SimpleNamespace as Record
    from rm27.experiments.vision_lab.field_route import FieldRoute

    n = rotation(y=np.deg2rad(-27.5))[:, 2]
    z = np.zeros(3)
    state = Record(position=offset*n, velocity=-.00042*n, timestamp=elapsed,
                   rotation=np.eye(3), omega_body=z)
    config = dict(separation_m=.08, recovery_tilt_deg=10., recovery_rate_rad_s=.5236,
                  recovery_speed_m_s=.3, recovery_altitude_loss_m=.3, recovery_deadline_s=2.,
                  recovery_hold_s=1.)
    owner = Record(phase=phase, initial_v=z, target=Record(position=z, normal=n), cfg=config,
                   geometry=Record(pads=np.array([[0., 0., -.02]])), release_t=0., release_lead=False,
                   settled_brake=enabled, blend=1., radius=.0811, accel_bound=41., sample={}, stable_since=None)
    FieldRoute.recover(owner, state)
    guard = owner.sample["clearance_gate"]
    assert bool(guard.get("settled_brake")) == brake
    assert guard["normal_release_fallback"] != brake
    if brake:
        np.testing.assert_array_equal(owner.ref.at(elapsed)[1], z)
        np.testing.assert_array_equal(owner.ref.at(elapsed)[2], z)


def test_board_replay_fault_masks_all_branches_without_rewriting_input():
    from rm27.experiments.vision_lab.board_replay import obscured

    planes = (np.full((3, 4, 3), 128, np.uint8), np.ones((3, 4), np.uint8), None)
    color, gray, absent = obscured(planes)
    assert absent is None and not color.any() and not gray.any()
    assert color.shape == planes[0].shape and gray.shape == planes[1].shape
    assert np.all(planes[0] == 128) and np.all(planes[1] == 1)


def test_t29_impact_isolation_never_feeds_held_images_or_drops_their_imu(monkeypatch):
    import struct
    from types import SimpleNamespace
    from rm27.experiments.vision_lab import board_replay as replay

    monkeypatch.setattr(replay, "clock", lambda: 0)
    monkeypatch.setattr(replay, "snapshot", lambda stamp, j, count, reply: dict(seq=j))
    monkeypatch.setattr(replay.probe, "has_update", lambda row: True)
    sent = []
    worker = SimpleNamespace(last_imu=5171, isolate=True, call=sent.append)
    imu = np.arange(5252*6, dtype=float).reshape(-1, 6)
    planes = (None, np.tile(np.arange(160, dtype=np.uint8), (120, 1)), None)
    for seq in range(518, 525):
        row, _, _ = replay.Vision.vio(worker, seq, planes, imu, 0)
        assert row["skipped"] and row["isolated"] and not row["updated"]
        assert not sent and worker.last_imu == 5171
    replay.Vision.vio(worker, 525, planes, imu, 0)
    assert len(sent) == 1 and worker.last_imu == 5251
    header, _ = sent[0]
    assert struct.unpack_from("<qI", header) == (replay.ORIGIN+5250*replay.STEP, 80)
    for i, record in enumerate(struct.iter_unpack("<q6d", header[12:]), 5172):
        assert record == (replay.ORIGIN+i*replay.STEP, *imu[i])
    worker.last_imu = 5000
    with pytest.raises(BufferError, match="inertial backlog"):
        replay.Vision.vio(worker, 525, planes, imu, 0)
    assert len(sent) == 1


def test_sensor_core_import_does_not_load_replay_drivers_or_physical_scorer():
    import subprocess
    import sys

    subprocess.run([sys.executable, "-B", "-c", """
import sys
from rm27.experiments.vision_lab.runtime import startup, fusion
assert 'mujoco' not in sys.modules
assert not any(name.endswith(('benchmark_rk3576', '.flight_eval', '.native')) for name in sys.modules)
"""], check=True)
