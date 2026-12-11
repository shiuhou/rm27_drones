import numpy as np
import pytest

from rm27_non_rl.entry_scenarios import entry_matrix
from rm27_non_rl.heading_schedule import HeadingSchedule


def test_entries_use_plate_frame_and_independent_confirmation_speeds():
    mapping = dict(armor_surface_center_m=[2., 3., 1.], armor_normal=[0., -1., 1.])
    cases = entry_matrix(mapping, stand_off_m=.8, height_m=1.2)
    assert len(cases) == 9
    for row in cases:
        radius = np.array(row['position_nwu_m'])[:2]-[2., 3.]
        velocity = np.array(row['velocity_nwu_m_s'])[:2]
        np.testing.assert_allclose(np.linalg.norm(radius), .8)
        np.testing.assert_allclose(velocity, -row['speed_m_s']*radius/.8)
        np.testing.assert_allclose([np.cos(row['yaw_rad']),np.sin(row['yaw_rad'])],
                                   velocity/np.linalg.norm(velocity), atol=1.e-15)
        assert row['orientation_wxyz'][1:3] == [0., 0.]
    held = entry_matrix(mapping, stand_off_m=.8, height_m=1.2, confirmation=True)
    assert set(r['speed_m_s'] for r in cases).isdisjoint(r['speed_m_s'] for r in held)


def test_heading_shortest_path_and_stationary_boundaries():
    schedule = HeadingSchedule(2., 1.5, np.deg2rad(179), np.deg2rad(-179))
    d = schedule.derivatives([1., 2., 3.5, 4.])
    np.testing.assert_allclose(d[1:], 0.)
    np.testing.assert_allclose(d[0, 2]-d[0, 0], np.deg2rad(2.))
    t, step = 2.7, 1.e-5
    center = schedule.heading_series(t)
    plus = schedule.heading_series(t+step)
    minus = schedule.heading_series(t-step)
    for order in range(3):
        np.testing.assert_allclose((plus[order]-minus[order])/(2*step),
                                   (order+1)*center[order+1], atol=1.e-8)
    with pytest.raises(ValueError):
        HeadingSchedule(0., 0., 0., 0.)
