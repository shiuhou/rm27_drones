"""Local preregistered experiment; absent run assets are not a product dependency."""
from dataclasses import replace
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from rm27_contact_physics.control import Septic
from rm27_non_rl import asm2_contact_control as control

PATH = Path(__file__).resolve().parents[1] / '.agents/runs/n1_b_unified_terminal_01/candidate.py'
if not PATH.exists():
    pytest.skip('Local offline experiment source is not bundled', allow_module_level=True)
SPEC = importlib.util.spec_from_file_location('unified_terminal_experiment', PATH)
candidate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(candidate)


def fixture():
    start = tuple(np.array(v, dtype=float) for v in
                  ([0., .02, 1.2], [.4, -.02, -.01], [.1, .02, .1], [.2, .01, -.1]))
    end = tuple(np.array(v, dtype=float) for v in
                ([.48, 0., 1.05], [.12, 0., -.05], [-2., 0., .1], [0., 0., 0.]))
    parent = control.Reference(Septic(start, end, 2.), .5)
    reference = control.Reference(Septic(start, end, 1.56), 1., parent, .5, .04,
                                  blend_delay_s=.005)
    cfg = dict(forward_braking_s=.332028151541377, moving_braking_boundary=True,
               braking_forward_waypoint=[.4, .5, .6, .7],
               braking_vertical_waypoint=[.1, .2, .3, .4])
    return reference, start, end, cfg


def test_same_three_dimensional_curve_and_alignment_tail_without_shape_overrides():
    ref, start, end, cfg = fixture()
    altered = candidate.unified_reference(ref, start, end, [-1., 0., 0.], cfg)
    times = np.linspace(ref.start, ref.end, 1601)
    np.testing.assert_allclose(altered.samples(times), ref.samples(times), atol=3e-8, rtol=3e-8)
    assert altered.previous is ref.previous and altered.blend == ref.blend
    assert altered.blend_delay_s == ref.blend_delay_s and altered.aligned == ref.aligned
    assert altered.vertical_segments is None


def test_projected_knot_has_matching_position_velocity_acceleration_jerk():
    ref, start, end, cfg = fixture()
    altered = candidate.unified_reference(ref, start, end, [-1., 0., 0.], cfg)
    first, second = altered.forward_segments
    np.testing.assert_allclose(first.sample(first.duration), second.sample(0.), atol=2e-8)
    np.testing.assert_allclose(first.sample(first.duration),
                               np.array(ref.trajectory.sample(first.duration))[:, :1], atol=2e-8)


def test_legacy_waypoint_offsets_cannot_silently_modify_unified_curve():
    ref, start, end, cfg = fixture()
    a = candidate.unified_reference(ref, start, end, [-1., 0., 0.], cfg)
    b = candidate.unified_reference(ref, start, end, [-1., 0., 0.],
                                    dict(cfg, braking_forward_waypoint=[-8.]*4,
                                         braking_vertical_waypoint=[9.]*4))
    times = np.array([1., 1.4, 2., 2.6])
    np.testing.assert_array_equal(a.samples(times), b.samples(times))


def test_unified_shape_keeps_original_reacceleration_gate(monkeypatch):
    ref, start, end, cfg = fixture()
    # Accelerating physical-reference boundary: the original planner must
    # reject before touching geometry/motor. Do not disable forward_braking_s.
    end = (np.array([1., 0., 1.2]), np.array([1., 0., 0.]),
           np.zeros(3), np.zeros(3))
    local = dict(cfg, contact_alignment_s=.04, plan_durations_s=[1.6],
                 plan_blend_s=[.5], command_continuous_splice=True)
    obs = SimpleNamespace(vehicle=SimpleNamespace(timestamp=1.),
                          target=SimpleNamespace(normal=np.array([-1., 0., 0.])))
    monkeypatch.setattr(control, 'coordinate_braking', candidate.unified_reference)
    attempts = []
    result = control._plan_profile(obs, local, None, SimpleNamespace(dt=.005),
                                    ref.previous, np.ones(4), diagnostics=attempts,
                                    prepared_boundary=(start, end, np.eye(3)))
    assert result is None and attempts[-1]['rejection'] == 'FORWARD_REACCELERATION'
    assert attempts[-1]['maximum_forward_acceleration_m_s2'] > .01


@pytest.mark.parametrize('braking,moving', [(2., True), (.33, False)])
def test_original_boundary_refusals_remain(braking, moving):
    ref, start, end, cfg = fixture()
    with pytest.raises(ValueError, match='FORWARD_BRAKING_BOUNDARY'):
        candidate.unified_reference(ref, start, end, [-1., 0., 0.],
                                    dict(cfg, forward_braking_s=braking,
                                         moving_braking_boundary=moving))
