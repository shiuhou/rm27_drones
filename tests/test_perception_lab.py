"""Synthetic optical fixtures. No flight, sensor hardware, old recordings or daemon required."""
from dataclasses import asdict
import math

import cv2
import numpy as np
import pytest

from rm27.experiments.vision_lab.scene import Floor, SQUARE, graphic, print_square, rotation
from rm27.experiments.vision_lab.scale import tag_image
from rm27.perception.dock_tags import DockTags
from rm27.perception.downward_flow import DownwardFlow
from rm27.perception.fixed_reference import CameraPose, FixedReference
from rm27.perception.planar_target import Camera, FixedGraphic, Observation, measure_square

CAM = Camera(640, 480, 400., 400., 319.5, 239.5)


def canvas(art=None, center=(320, 240), edge=100):
    img = np.full((480, 640), 100, np.uint8)
    if art is not None:
        print_square(img, art, SQUARE[:, :2]*edge+center)
    return img


def test_noise_filter_changes_proposals_only_and_still_checks_identity():
    aligned = FixedGraphic(graphic(), method="aligned")
    filtered = FixedGraphic(graphic(), method="filtered")
    noise = np.random.default_rng(62733).integers(-12, 13, (480, 640), np.int16)
    for art, status in ((graphic(), "pixel"), (None, "unseen"), (graphic(7), "unseen")):
        dark = cv2.convertScaleAbs(canvas(art, edge=132), alpha=.58)
        frame = cv2.add(dark, noise, dtype=cv2.CV_8U)
        assert aligned.detect(frame).status == "overload"
        saved = frame.copy()
        found = filtered.detect(frame)
        assert found.status == status
        if found.center is not None:
            np.testing.assert_allclose(found.center, [320, 240], atol=1.)
        np.testing.assert_array_equal(frame, saved)


def test_fragment_join_stops_at_real_side_in_both_contour_directions():
    from rm27.perception.graphic_strip import _end

    # 26.30 s, top edge split 84 px from the left corner by rasterization.
    poly = np.array([[590, 1064], [748, 476], [832, 474], [1337, 481], [1592, 1065]])
    for order in (1, -1):
        end, side = _end(poly[::order], 2, -order, order*(poly[3]-poly[2]))
        np.testing.assert_array_equal(end, poly[1])
        np.testing.assert_array_equal(side, poly[0])


@pytest.mark.parametrize("quarter", range(4))
def test_graphic_orientation_and_range(quarter):
    R = rotation(.3, -.14, quarter*math.pi/2)
    p = np.array([.03, .02, .43])
    img = canvas()
    print_square(img, graphic(), CAM.pixels(p+.08*SQUARE@R.T))
    obs = FixedGraphic(graphic(), .08, method="margin").detect(img, CAM)
    assert obs.status == "pose"
    np.testing.assert_allclose(obs.position, p, atol=.006)
    np.testing.assert_allclose(obs.R_cb, R, atol=.05)
    assert obs.normal[2] < 0 and obs.depth_sensitivity_m > 0


def test_graphic_is_not_any_square_or_any_orientation():
    target = FixedGraphic(graphic(), .08, method="aligned")
    img = canvas(graphic(), (120, 240))
    print_square(img, graphic(), SQUARE[:, :2]*120+[420, 260])
    assert target.detect(img, CAM).status == "duplicate"
    assert target.detect(canvas(graphic(2)), CAM).center is None
    assert target.detect(canvas(graphic(), (4, 210)), CAM).center is None
    symmetric = np.maximum(graphic(), np.rot90(graphic(), 2))
    assert FixedGraphic(symmetric).detect(canvas(symmetric), CAM).position is None
    assert FixedGraphic(symmetric).detect(canvas(symmetric), CAM).center is None
    with pytest.raises(ValueError):
        target.detect(img[20:], CAM)


def test_distortion_calibration_and_pixel_only():
    camera = Camera(640, 480, 300., 300., 319.5, 239.5, (-.055, .005, .001, -.001))
    R = rotation(.6, .3, .2)
    p = np.array([.26, -.12, .48])
    corners = camera.pixels(p+.095*SQUARE@R.T)
    obs = measure_square(corners, camera, .095)
    np.testing.assert_allclose(obs.position, p, atol=1e-4)
    np.testing.assert_allclose(obs.center, camera.pixels([p])[0], atol=.002)
    np.testing.assert_allclose(obs.R_cb, R, atol=.001)
    assert measure_square(corners, None, .095).position is None
    assert measure_square(corners, camera, None).R_cb is None
    assert measure_square(SQUARE[:, :2]*8+200, CAM, .08).status == "insufficient_pixels"
    for q in (corners[::-1], corners*float("nan"), np.zeros_like(corners)):
        with pytest.raises(ValueError):
            measure_square(q, camera, .095)


@pytest.mark.parametrize("family", ("16h5", "25h9", "36h10", "36h11"))
def test_april_decode_family_id_and_quiet_zone(family):
    # ID 3 exists in all four dictionaries.
    img = canvas(tag_image(3, family))
    detector = DockTags({3: .08, 5: .08}, family=family, camera=CAM, epoch=9, refine=True)
    row = detector.detect(img, epoch=9, stamp_ns=100)
    assert row.decoded == (3,) and row.observations[5].status == "unseen"
    assert row.observations[3].position[2] == pytest.approx(.32, abs=.006)
    assert DockTags({3: None}, family=family).detect(img, epoch=0, stamp_ns=0).observations[3].status == "pixel"
    with pytest.raises(ValueError):
        detector.detect(img, epoch=9, stamp_ns=100)
    with pytest.raises(ValueError):
        detector.detect(img, epoch=10, stamp_ns=101)


def test_dock_unknown_duplicate_and_outside():
    for markers in ({}, {True: .08}, {900: .08}, {27: np.nan}, {27: 0.}):
        with pytest.raises(ValueError):
            DockTags(markers)
    detector = DockTags({27: .08}, camera=CAM, refine=True)
    img = canvas(tag_image(27), (140, 240))
    print_square(img, tag_image(27), SQUARE[:, :2]*100+[450, 240])
    assert detector.detect(img, epoch=0, stamp_ns=1).observations[27].status == "duplicate"
    for t, gray in enumerate([canvas(tag_image(28)), canvas(tag_image(27), (12, 200)), canvas()], 2):
        assert detector.detect(gray, epoch=0, stamp_ns=t).observations[27].center is None


def test_multi_tag_fit_never_labels_hidden_slot_as_seen():
    layout = {27: (-.075, .075), 28: (.075, .075), 29: (-.075, -.075), 30: (.075, -.075)}
    detector = DockTags({i: .08 for i in layout}, camera=CAM, refine=True)
    img = canvas()
    p, R = np.array([0., .023, .55]), rotation(.24, .31, -.43)
    for i in (28, 29, 30):
        xyz = .08*SQUARE + [*layout[i], 0.]
        print_square(img, tag_image(i), CAM.pixels(p+xyz@R.T))
    row = detector.detect(img, epoch=0, stamp_ns=1)
    assert set(row.decoded) == {28, 29, 30}
    assert row.observations[27].status == "unseen"
    joint = detector.localise(row, layout)
    assert joint.status == "pose"
    np.testing.assert_allclose(joint.position, p, atol=.003)
    wrong = detector.localise(row, {**layout, 28: (.075, .14)})
    assert wrong.position is None
    current = detector.detect(canvas(tag_image(27)), epoch=0, stamp_ns=2)
    assert detector.localise(current, layout).status == "insufficient_tags"
    with pytest.raises(ValueError):
        detector.localise(row, layout)


def test_anchor_requires_synced_pose_rejects_outliers_and_expires():
    anchor = FixedReference(2)
    pose = lambda t, x=0.: CameraPose(2, t, np.array([x, 0., 0.]), np.eye(3))
    def see(t, x=0.):
        obs = Observation("pose", position=np.array([-x, 0., .7]), R_cb=np.eye(3), depth_sensitivity_m=.002)
        return anchor.observe(t, pose(t, x), obs)
    assert see(0) == "acquiring"
    assert see(100, .1) == "acquiring"
    assert see(200, .2) == "accepted"
    obs = Observation("pose", position=np.array([1., 0., .3]), R_cb=np.eye(3), depth_sensitivity_m=.002)
    assert anchor.observe(250, pose(250), obs) == "inconsistent"
    view = anchor.predict(pose(500_000_200, .5))
    np.testing.assert_allclose(view.position, [-.5, 0., .7])
    assert view.age_ns == 500_000_000
    assert anchor.predict(pose(500_000_201)).status == "expired"
    assert see(500_000_300) == "acquiring"
    with pytest.raises(ValueError):
        anchor.observe(500_000_400, pose(500_000_399), obs)
    with pytest.raises(ValueError):
        anchor.predict(CameraPose(3, 530_000_000, np.zeros(3), np.eye(3)))


def test_flow_mean_speed_gap_and_degenerate_inputs():
    flow = DownwardFlow(Floor.camera, 5)
    src = np.random.default_rng(210).integers(0, 255, (120, 160), np.uint8)
    src = cv2.GaussianBlur(src, (3, 3), .65)
    at = lambda t, frame, z=1.2: flow.observe(5, t*1_000_000, frame, z, Floor.R_id)
    assert at(0, src).status == "warmup"
    vel = at(25, np.roll(src, 2, axis=0))
    np.testing.assert_allclose(vel.velocity_xy, [.8, 0], atol=.025)
    assert at(50, src, 0).status == "range_or_tilt"
    assert at(75, src).status == "warmup"
    assert at(100, np.zeros_like(src)).status == "texture"
    assert at(125, src).status == "warmup"
    assert at(190, src).status == "warmup"
    with pytest.raises(ValueError):
        at(190, src)
    with pytest.raises(ValueError):
        flow.observe(5, 200_000_000, src, 1., np.zeros((3, 3)))


def test_historical_update_and_clipping_cannot_refresh_state():
    from rm27.experiments.vision_lab.estimate import admission, Perception
    rig = dict(flow_camera=asdict(Floor.camera), epoch=0, p_ic=np.zeros(3), R_ic=np.eye(3))
    runtime = Perception(rig)
    state = dict(p=[0.]*3, v=[0.]*3, bg=[0.]*3, ba=[0.]*3, q_wxyz=[1., 0., 0., 0.])
    def row(t):
        return dict(seq=t, ts=t, updated=True, state=state, current_features=3, newest_feature_ns=t,
                    image_usable=True, imu_end_ns=t+5_000_000)
    assert admission(dict(row(10), current_features=0), 5_000_010) == "historical_features"
    assert admission(dict(row(10), newest_feature_ns=9), 5_000_010) == "historical_features"
    assert admission(row(10), 100_000_011) == "late"
    with pytest.raises(ValueError):
        admission(row(10), 10)
    for i in range(12):
        t = i * 5_000_000
        runtime.inertial(t, i, np.array([0., 0., 0., 0., 0., 9.81]), saturated=(i == 7))
        if i == 5:
            runtime.camera(t, row(10_000_000))
            assert runtime.state(t)["usable"]
        if i == 9:
            assert runtime.camera(t, row(30_000_000))["status"] == "predates_imu_fault"
            assert not runtime.state(t)["usable"]
        if i == 11:
            runtime.camera(t, row(50_000_000))
            assert runtime.state(t)["usable"]


def test_ar0234_nominal_angles_and_full_frame_resize_are_consistent():
    from rm27.experiments.vision_lab.optics import ar0234, description, resize_profile

    cam = ar0234()
    scaled = resize_profile(cam)
    assert (cam.width, cam.height) == (1920, 1080)
    assert (scaled.width, scaled.height) == (640, 480)
    for c in (cam, scaled, ar0234(1280), ar0234(640)):
        assert description(c)["horizontal_deg"] == pytest.approx(92.)
        assert description(c)["vertical_deg"] == pytest.approx(60.4404, abs=.0001)
        assert description(c)["diagonal_deg"] == pytest.approx(100., abs=.18)
    rays = np.array([[0., 0., 1.], [.94, -.54, 1.], [-.75, .47, 1.]])
    np.testing.assert_allclose(scaled.pixels(rays), (cam.pixels(rays)+.5)*[1/3, 4/9]-.5)
    assert scaled.fx != scaled.fy


def test_shared_frame_uses_actual_completion_and_rejects_late_board():
    from rm27.experiments.vision_lab.estimate import schedule

    def row(t, duration):
        return dict(ts=t, imu_end_ns=t+5_000_000, available_ns=t+10_000_000, vio_elapsed_ns=5_000_000,
                    tracking_elapsed_ns=duration, board={"status": "pose"})

    rows = [row(0, 80_000_000), row(50_000_000, 101_000_000), row(100_000_000, 8_000_000)]
    issued = list(schedule(rows, 20, "measured"))
    assert [t for t, _ in issued] == [80_000_000, 80_000_000, 110_000_000]
    assert ["board" in r for _, r in issued] == [True, False, True]
    with pytest.raises(ValueError):
        list(schedule([dict(row(0, 0), available_ns=1)], 20, "measured"))


def test_window_flow_requires_contiguous_valid_inputs_and_reports_interval_mean():
    from rm27.perception.flow_window import FlowWindow

    def read(i, z=1.):
        return tracker.observe(0, i*25_000_000, np.roll(im, i, axis=0), z, Floor.R_id)
    tracker = FlowWindow(Floor.camera, 0)
    im = np.random.default_rng(410).integers(0, 240, (120, 160), np.uint8)
    for i in range(4):
        assert read(i).flow.status == "warmup"
    data = read(4)
    assert (data.start_ns, data.end_ns) == (0, 100_000_000)
    np.testing.assert_allclose(data.flow.velocity_xy, [1/3, 0.], atol=.025)
    assert read(6).flow.status == "warmup"
    for i in range(7, 10):
        assert read(i).flow.status == "warmup"
    assert read(10, 1.10).flow.status == "warmup"
    assert read(11, 0).flow.status == "range_or_tilt"
    with pytest.raises(ValueError, match="epoch or time"):
        read(11)


def test_clipped_graphic_pose_requires_the_correct_visible_ink():
    from rm27.perception.graphic_strip import PrintedEdge

    detector = PrintedEdge(graphic(), .080, .010)
    p = np.array([0., .055, .115])
    R = rotation(x=-.8, y=.1)
    corners = CAM.pixels(p+.08*SQUARE@R.T)
    assert max(corners[:, 1]) > CAM.height
    for artwork in (graphic(), graphic(4), np.rot90(graphic()), np.zeros_like(graphic())):
        img = canvas()
        print_square(img, artwork, corners)
        img = cv2.GaussianBlur(img, (3, 3), .75)
        assert FixedGraphic(graphic(), .08, method="aligned").detect(img, CAM).status != "pose"
        observation = detector.detect(img, CAM)
        if np.array_equal(artwork, graphic()):
            assert observation.status == "pose" and len(observation.corners) >= 6
            np.testing.assert_allclose(observation.position, p, atol=.002)
        else:
            assert observation.position is None
    with pytest.raises(ValueError):
        detector.detect(img[:-1], CAM)


def test_board_replay_central_crop_preserves_metric_and_pixel_coordinates():
    from rm27.experiments.vision_lab.board_replay import central_observation

    marker = graphic()
    img = canvas(marker, center=(342, 270))
    detector = FixedGraphic(marker, .08, method="aligned")
    full = detector.detect(img, CAM)
    cropped = central_observation(detector, img, CAM)
    assert full.status == cropped.status == "pose"
    np.testing.assert_allclose(cropped.center, full.center, atol=.01)
    np.testing.assert_allclose(cropped.corners, full.corners, atol=.01)
    np.testing.assert_allclose(cropped.position, full.position, atol=.0001)
    assert central_observation(detector, canvas(marker, center=(90, 150)), CAM).status == "unseen"


def test_clipped_fast_search_rechecks_ink_on_native_pixels():
    from rm27.perception.graphic_strip import PrintedEdge

    detector = PrintedEdge(graphic(), .080, .010)
    p = np.array([0., .055, .115])
    corners = CAM.pixels(p+.08*SQUARE@rotation(x=-.8, y=.1).T)
    for i, art in enumerate((graphic(), graphic(4), np.rot90(graphic()), np.zeros_like(graphic()))):
        img = canvas()
        print_square(img, art, corners)
        obs = detector.detect(cv2.GaussianBlur(img, (3, 3), .75), CAM, coarse_seeds=True)
        if i == 0:
            assert obs.status == "pose"
            np.testing.assert_allclose(obs.position, p, atol=.002)
        else:
            assert obs.position is None


def test_marker_alignment_budget_is_bounded_and_default_unchanged():
    for value in (0, -1, 13, True, 1.5):
        with pytest.raises(ValueError, match="alignment iteration"):
            FixedGraphic(graphic(), method="margin", alignment_steps=value)
    image = canvas(graphic())
    default = FixedGraphic(graphic(), .08, method="aligned").detect(image, CAM)
    explicit = FixedGraphic(graphic(), .08, method="aligned", alignment_steps=12).detect(image, CAM)
    assert default.status == "pose" and explicit.status == "pose"
    np.testing.assert_array_equal(default.corners, explicit.corners)
    np.testing.assert_array_equal(default.position, explicit.position)
