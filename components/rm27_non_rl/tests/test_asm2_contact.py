"""Focused contracts for the non-RL ASM2 controller and the existing viewer."""
import json

import mujoco
import numpy as np
import pytest


@pytest.mark.parametrize('shape', [(3,), (1,3), (17,3), (2,1,3)])
def test_thrust_frame_cross_optimization_preserves_values_and_inputs(shape, monkeypatch):
    from rm27_non_rl import asm2_contact_control as control
    rng = np.random.default_rng(2718)
    acceleration = rng.uniform(-2., 2., shape)
    jerk = rng.uniform(-3., 3., (1,4,3) if shape == (2,1,3) else shape)
    if shape == (17,3):
        acceleration[0] = jerk[0] = 0.  # Hover and zero angular velocity.
    before = acceleration.copy(), jerk.copy()
    optimized = control._reference_attitude_and_rate(acceleration, jerk)
    with monkeypatch.context() as scope:
        scope.setattr(control, '_cross3', np.cross)
        original = control._reference_attitude_and_rate(acceleration, jerk)
    for actual, expected in zip(optimized, original):
        np.testing.assert_array_equal(actual, expected)
    np.testing.assert_array_equal(acceleration, before[0])
    np.testing.assert_array_equal(jerk, before[1])


def test_cross3_keeps_nonfinite_propagation():
    from rm27_non_rl.asm2_contact_control import _cross3
    a = np.array([[np.nan,1.,2.],[np.inf,0.,-0.],[-0.,0.,1.]])
    with np.errstate(invalid='ignore'):
        np.testing.assert_array_equal(_cross3(a,[1.,0.,0.]),np.cross(a,[1.,0.,0.]))


@pytest.mark.parametrize('offset,velocity,passed', [([0.,-.021,0.],[0.,0.,0.],False),
    ([0.,0.,.01],[0.,0.,0.],False),([0.,-.002,0.],[0.,-.08,0.],False),
    ([0.,-.001,0.],[0.,.01,0.],True),([0.,np.nan,0.],[0.,0.,0.],False)])
def test_observed_tracking_residual_consumes_original_reserve(offset,velocity,passed):
    from types import SimpleNamespace
    from rm27_non_rl.arrival_selection import tracking_margin
    state = VehicleEstimate(np.array(offset),np.array(velocity),np.eye(3),np.zeros(3),1.,'SENSOR_ESTIMATE')
    target = TargetState(np.zeros(3),unit([-.46,0.,.89]),np.zeros((3,3)),1.)
    guide = SimpleNamespace(at=lambda now:(np.zeros(3),np.zeros(3)))
    result = tracking_margin(Observation(state,target),guide,dict(contact_plane_error_m=.005),
        dict(axis_reserve_m=[.004,.004],horizon_s=.04))
    assert result['passed'] is passed
    assert result['axis_available_m']==[.004,.004]


def test_tracking_correction_preserves_moving_splice_and_refuses_no_room():
    from dataclasses import replace
    from types import SimpleNamespace
    from rm27_contact_physics.control import Septic
    from rm27_non_rl.asm2_contact_control import Reference
    from rm27_non_rl.arrival_selection import correction_reference
    zeros=np.zeros(3)
    target=TargetState(np.array([3.,0.,1.]),unit([-.46,0.,.89]),np.zeros((3,3)),1.)
    state=VehicleEstimate(np.array([1.,-.02,1.1]),np.array([.45,0.,0.]),np.eye(3),zeros,1.,'SENSOR_ESTIMATE')
    old=Reference(Septic((state.position,state.velocity,zeros,zeros),
        (state.position+[1.35,0.,0.],state.velocity,zeros,zeros),3.),1.)
    config=dict(plan_blend_s=[.5],green_guidance=dict(guidance_duration_s=1.,minimum_moving_speed_m_s=.12,
        inverse_arrival=dict(contracts=[dict(eligible=True,distance_m=.38,parameters=[.48,.11,-.04,1.03])])))
    tracker=SimpleNamespace(dt=.005)
    correction=correction_reference(Observation(state,target),tracker,config,old)
    np.testing.assert_allclose(correction.at(1.),old.at(1.),atol=1e-12)
    assert correction.at(correction.end)[1][0]>=.12
    assert abs(correction.at(correction.end)[0][1])<1e-10
    assert abs(correction.at(correction.end)[0][2]-1.11)<1e-10
    near=Observation(replace(state,position=np.array([2.5,-.02,1.1])),target)
    assert correction_reference(near,tracker,config,old) is None
    brake=correction_reference(near,tracker,config,old,brake=True)
    np.testing.assert_allclose(brake.at(brake.end)[1],zeros,atol=1e-10)


def test_inverse_arrival_rejects_truth_and_nonfinite_requirements():
    from types import SimpleNamespace
    from rm27_non_rl.arrival_selection import arrival_reference
    observation = SimpleNamespace(vehicle=SimpleNamespace(source='GROUND_TRUTH'))
    with pytest.raises(ValueError, match='SENSOR_STATE_REQUIRED'):
        arrival_reference(observation, None, {}, .4, [.5, .1, -.04, 1.])
    observation.vehicle.source = 'SENSOR_ESTIMATE'
    with pytest.raises(ValueError, match='NONFINITE'):
        arrival_reference(observation, None, {}, .4, [.5, .1, -.04, np.nan])


@pytest.mark.parametrize('source', ['SYNTHETIC_SENSORS','SENSOR_ESTIMATE','SENSOR_ESTIMATED_SYNTHETIC','GROUND_TRUTH'])
def test_independent_screen_runtime_source_contract(source):
    from types import SimpleNamespace
    from rm27_non_rl.terminal_selection import sampled_screen
    observation = SimpleNamespace(vehicle=SimpleNamespace(source=source))
    expected = 'Explicit sensor-derived' if source=='GROUND_TRUTH' else 'Invalid sample interval'
    with pytest.raises(ValueError,match=expected):
        sampled_screen(SimpleNamespace(start=0.,end=1.),observation,None,None,{},None,dt=0.)


@pytest.mark.parametrize('count',[1,63,64,65,129])
@pytest.mark.parametrize('kind',['random','rotating','near_zero'])
def test_minimum_support_matches_every_vertex_matrix(count,kind):
    from rm27_non_rl.terminal_selection import _minimum_support
    rng=np.random.default_rng(2741+count)
    vertices=rng.uniform(-.09,.09,(1025,3))
    vertices=np.vstack((vertices,vertices[:3],np.zeros((1,3))))
    if kind=='random':
        directions=rng.normal(size=(count,3))
        directions/=np.linalg.norm(directions,axis=1)[:,None]
    elif kind=='rotating':
        angles=np.linspace(-np.pi,np.pi,count)
        directions=np.column_stack((np.cos(angles),np.sin(angles),
                                    1e-13*np.sin(3*angles)))
    else:
        directions=rng.uniform(-1e-14,1e-14,(count,3))
        directions[0]=0.
    expected=(directions@vertices.T).min(axis=1)
    np.testing.assert_allclose(_minimum_support(directions,vertices),expected,
                               rtol=0.,atol=1e-12)


@pytest.mark.parametrize('force', [[0.,0.,9.81],[-4.,1.,8.],[1.,0.,0.],[-1.,0.,0.]])
def test_batched_scene_attitude_matches_original_frame(tmp_path,force):
    import time
    from types import SimpleNamespace
    from scipy.spatial.transform import Rotation
    from rm27_contact_physics.control import oriented_frame
    from rm27_sim.simulation.clearance import SceneClearance
    model = mujoco.MjModel.from_xml_string('<mujoco><worldbody><body name="uav"><freejoint name="asm2_free"/><geom name="body" type="sphere" size=".02" mass=".1"/></body></worldbody></mujoco>')
    path = tmp_path/'model.mjb'
    mujoco.mj_saveModel(model,str(path))
    query = SceneClearance(path,[],[])
    ref = SimpleNamespace(start=0.,end=.01,contact_preview=None,
        samples=lambda times:(np.tile([0.,0.,1.],(len(times),1)),np.zeros((len(times),3)),
                              np.tile(np.asarray(force)-[0.,0.,9.81],(len(times),1)),np.zeros((len(times),3))))
    assert query.check(ref,0.,time.perf_counter()+2.,dt=.005)==(True,None)
    actual = Rotation.from_quat(query.data.qpos[3:7],scalar_first=True).as_matrix()
    np.testing.assert_allclose(actual,oriented_frame(force,[1.,0.,0.]),atol=1e-12)


def _clearance_fixture(tmp_path, static, aircraft=None, assets=''):
    from rm27_sim.simulation.clearance import SceneClearance
    aircraft = aircraft or '<geom name="body" type="sphere" size=".02" mass=".1"/>'
    model = mujoco.MjModel.from_xml_string(
        '<mujoco>'+assets+'<worldbody>'+static+
        '<body name="uav"><freejoint name="asm2_free"/>'+aircraft+
        '</body></worldbody></mujoco>')
    path = tmp_path/'clearance.mjb'
    mujoco.mj_saveModel(model,str(path))
    return (SceneClearance(path,['pad'],['plate'],broadphase=False),
            SceneClearance(path,['pad'],['plate'],broadphase=True))


def _clearance_reference(position, *, force=(0.,0.,9.81), preview=None, end=.041):
    from types import SimpleNamespace
    observed=[]
    def samples(times):
        observed.append(np.asarray(times).copy())
        positions = (position(times) if callable(position) else
                     np.tile(position,(len(times),1)))
        return (positions,np.zeros((len(times),3)),
                np.tile(np.asarray(force)-[0.,0.,9.81],(len(times),1)),
                np.zeros((len(times),3)))
    return SimpleNamespace(start=0.,end=end,contact_preview=preview,samples=samples),observed


@pytest.mark.parametrize('height,expected',[(.3,True),(.1,False),(0.,False),(-.3,False)])
@pytest.mark.parametrize('tilt',[0.,30.])
def test_scene_broadphase_plane_is_unbounded_and_keeps_touching(tmp_path,height,expected,tilt):
    import time
    from scipy.spatial.transform import Rotation
    original,fast = _clearance_fixture(tmp_path,
        f'<geom name="floor" type="plane" size="1 1 .1" euler="0 {tilt} 0"/>',
        '<geom name="body" type="box" size=".1 .1 .1" mass=".1"/>')
    normal=Rotation.from_euler('y',tilt,degrees=True).apply([0.,0.,1.])
    reference,_=_clearance_reference(normal*height)
    expected_result=(True,None) if expected else (False,'PREDICTED_BODY_OR_EARLY_CONTACT')
    assert original.check(reference,0.,time.perf_counter()+2.)==expected_result
    assert fast.check(reference,0.,time.perf_counter()+2.)==expected_result
    # MuJoCo's finite sentinel AABB must never bound an infinite plane.
    if tilt==0. and height<0.:
        remote,_=_clearance_reference([1e11,0.,height])
        assert original.check(remote,0.,time.perf_counter()+2.)==expected_result
        assert fast.check(remote,0.,time.perf_counter()+2.)==expected_result


def test_scene_broadphase_checks_every_moving_geometry(tmp_path):
    import time
    original,fast=_clearance_fixture(tmp_path,
        '<geom name="obstacle" type="box" size=".1 .1 .1" pos=".6 0 0"/>',
        '<geom name="body" type="sphere" size=".02" mass=".1"/>'
        '<geom name="outrigger" type="sphere" size=".02" pos=".6 0 0" mass=".01"/>')
    reference,_=_clearance_reference([0.,0.,0.])
    for query in (original,fast):
        assert query.check(reference,0.,time.perf_counter()+2.)==(
            False,'PREDICTED_BODY_OR_EARLY_CONTACT')


@pytest.mark.parametrize('contact_start,now,passed',[(.02,0.,False),(.02,.02,True)])
def test_scene_broadphase_preserves_contact_allowance_window(tmp_path,contact_start,now,passed):
    import time
    original,fast=_clearance_fixture(tmp_path,
        '<geom name="plate" type="box" size="1 1 .1" pos="0 0 -.1"/>',
        '<geom name="pad" type="sphere" size=".1" mass=".1"/>')
    reference,_=_clearance_reference([0.,0.,.09],
        preview=dict(earliest_window_s=contact_start))
    result=(True,None) if passed else (False,'PREDICTED_BODY_OR_EARLY_CONTACT')
    assert original.check(reference,now,time.perf_counter()+2.)==result
    assert fast.check(reference,now,time.perf_counter()+2.)==result


def test_scene_broadphase_rotated_offset_scaled_mesh_enclosure(tmp_path):
    import time
    assets='<asset><mesh name="m" scale="1.2 .8 1.5" vertex=".1 .2 .3 .4 .2 .3 .1 .7 .3 .1 .2 .9 .3 .4 .6"/></asset>'
    original,fast=_clearance_fixture(tmp_path,
        '<geom name="obstacle" type="mesh" mesh="m" pos="2 3 4" euler="10 20 30"/>',
        assets=assets)
    mujoco.mj_kinematics(original.model,original.data)
    gid=original.model.geom('obstacle').id
    mid=original.model.geom_dataid[gid]
    first=original.model.mesh_vertadr[mid]
    vertices=original.model.mesh_vert[first:first+original.model.mesh_vertnum[mid]]
    center=(original.data.geom_xmat[gid].reshape(3,3)@vertices.mean(axis=0)
            +original.data.geom_xpos[gid])
    for position,passed in ((center,False),(center+[2.,0.,0.],True)):
        reference,_=_clearance_reference(position,force=(-4.,1.,8.))
        result=(True,None) if passed else (False,'PREDICTED_BODY_OR_EARLY_CONTACT')
        assert original.check(reference,0.,time.perf_counter()+2.)==result
        assert fast.check(reference,0.,time.perf_counter()+2.)==result


def test_scene_broadphase_preserves_grid_deadline_and_final_data(tmp_path,monkeypatch):
    import time
    original,fast=_clearance_fixture(tmp_path,
        '<geom name="obstacle" type="box" size=".1 .1 .1" pos="5 0 0"/>')
    reference,grids=_clearance_reference(lambda times:np.column_stack(
        (times,np.zeros(len(times)),np.ones(len(times)))))
    collision=mujoco.mj_collision
    calls=[]
    def measured(model,data):
        calls.append(data.qpos.copy())
        return collision(model,data)
    monkeypatch.setattr(mujoco,'mj_collision',measured)
    assert original.check(reference,0.,time.perf_counter()+2.)==(True,None)
    old_calls=len(calls);calls.clear()
    assert fast.check(reference,0.,time.perf_counter()+2.)==(True,None)
    assert len(calls)<old_calls
    np.testing.assert_array_equal(grids[0],np.linspace(0.,.041,4))
    np.testing.assert_array_equal(grids[0],grids[1])
    np.testing.assert_array_equal(original.data.qpos,fast.data.qpos)
    np.testing.assert_array_equal(original.data.geom_xpos,fast.data.geom_xpos)
    assert original.data.ncon==fast.data.ncon==0
    assert fast.check(reference,0.,time.perf_counter()-1.)==(False,'SOLVER_DEADLINE')


def test_scene_broadphase_does_not_skip_later_contact_pose(tmp_path):
    import time
    original,fast=_clearance_fixture(tmp_path,
        '<geom name="floor" type="plane" size="1 1 .1"/>')
    reference,_=_clearance_reference(lambda times:np.column_stack(
        (np.zeros(len(times)),np.zeros(len(times)),np.where(times<.02,1.,.01))))
    for query in (original,fast):
        assert query.check(reference,0.,time.perf_counter()+2.)==(
            False,'PREDICTED_BODY_OR_EARLY_CONTACT')


@pytest.mark.parametrize('extra,options',[
    ('margin=".01"',''),('gap=".01"',''),
    ('','<contact><pair geom1="obstacle" geom2="body"/></contact>'),
    ('','<option><flag override="enable"/></option>')])
def test_scene_broadphase_uncertain_collision_settings_keep_exact_path(
        tmp_path,monkeypatch,extra,options):
    import time
    from rm27_sim.simulation import clearance
    # Source query construction currently removes source margins. Exercise the
    # fallback against a complete, already-compiled query model instead of
    # changing a model after its static bounds have been cached.
    monkeypatch.setattr(clearance,'_query_model',lambda source,names,*context:(source,{}))
    original,fast=_clearance_fixture(tmp_path,
        f'<geom name="obstacle" type="box" size=".1 .1 .1" pos="5 0 0" {extra}/>',
        assets=options)
    reference,_=_clearance_reference([0.,0.,1.])
    collision=mujoco.mj_collision
    calls=[]
    def measured(model,data):
        calls.append(data.qpos.copy())
        return collision(model,data)
    monkeypatch.setattr(mujoco,'mj_collision',measured)
    assert original.check(reference,0.,time.perf_counter()+2.)==(True,None)
    old_calls=len(calls);calls.clear()
    assert fast.check(reference,0.,time.perf_counter()+2.)==(True,None)
    assert len(calls)==old_calls==4


def test_inverse_guidance_has_nonzero_terminal_velocity_and_state_conditioned_time():
    from dataclasses import replace
    from types import SimpleNamespace
    from rm27_non_rl.arrival_selection import guided_arrival
    target = TargetState(np.array([3., 0., 1.]), unit([-.46, 0., .89]), np.zeros((3,3)), 0.)
    state = VehicleEstimate(np.array([.5, 0., 1.1]), np.array([.45, 0., 0.]),
                            np.eye(3), np.zeros(3), .76, 'SENSOR_ESTIMATE')
    tracker = SimpleNamespace(expected_activation=np.ones(4)*.25, mass=1./9.81)
    cfg = {'green_guidance': {'guidance_duration_s': 1., 'inverse_arrival': {
        'guidance_duration_bounds_s':[.5, 8.],
        'contracts':[dict(eligible=True,distance_m=.44,parameters=[.48,.11,-.04,1.03])]}}}
    first = guided_arrival(Observation(state, target), tracker, cfg)[0]
    second = guided_arrival(Observation(replace(state, position=state.position+[.3,0.,0.]), target), tracker, cfg)[0]
    assert first[1].end > second[1].end
    np.testing.assert_allclose(first[1].at(first[1].end)[1], [.48,0.,-.04], atol=1e-10)
    np.testing.assert_allclose(first[1].at(first[1].start)[:2], (state.position,state.velocity),atol=1e-10)


def test_green_guidance_moves_into_region_without_zero_speed():
    from types import SimpleNamespace
    from rm27_non_rl.green_guidance import approach_reference
    obs, _, _, _, _, _ = handover_fixture()
    tracker = SimpleNamespace(expected_activation=np.ones(4)*9.81/4, mass=1., dt=.005)
    config = dict(green_guidance=dict(guidance_duration_s=1.,approach_speed_m_s=.24,
        minimum_moving_speed_m_s=.12), guidance=dict(region_bounds_m=[[.5,-.1,-.1],[.9,.1,.1]]),
        plan_blend_s=[.5])
    moving = approach_reference(obs,tracker,config,[1.,0.,1.2])
    slow = approach_reference(obs,tracker,config,[1.,0.,1.2],kind='SLOW')
    stop = approach_reference(obs,tracker,config,[1.,0.,1.2],kind='BRAKE')
    assert moving.at(moving.end)[1][0] == pytest.approx(.24)
    assert 0. < slow.at(slow.end)[1][0] < moving.at(moving.end)[1][0]
    np.testing.assert_allclose(stop.at(stop.end)[1],np.zeros(3),atol=1e-12)
    np.testing.assert_allclose(moving.at(moving.start)[:2],(obs.vehicle.position,obs.vehicle.velocity),atol=1e-12)


def test_green_guidance_depends_on_lamp_and_current_state():
    from types import SimpleNamespace
    from dataclasses import replace
    from rm27_non_rl.green_guidance import approach_reference, straight_rates
    obs, _, _, _, _, _ = handover_fixture()
    tracker=SimpleNamespace(expected_activation=np.ones(4)*9.81/4,mass=1.,dt=.005)
    config=dict(green_guidance=dict(guidance_duration_s=1.,approach_speed_m_s=.24,minimum_moving_speed_m_s=.12),
        guidance=dict(region_bounds_m=[[.5,-.1,-.1],[.9,.1,.1]]),plan_blend_s=[.5])
    first=approach_reference(obs,tracker,config,[1.,0.,1.2])
    shifted=approach_reference(replace(obs,vehicle=replace(obs.vehicle,position=obs.vehicle.position+[.01,0.,0.])),
        tracker,config,[1.,.1,1.2])
    assert not np.allclose(first.at(first.end)[0],shifted.at(shifted.end)[0])
    assert shifted.at(shifted.end)[1][1] > 0.
    for t in np.linspace(0.,1.,30):
        assert straight_rates(t)[0] == 0. and straight_rates(t)[2] == 0.


def test_actual_runtime_sensor_source_is_accepted_without_truth():
    from dataclasses import replace
    from rm27_non_rl.state_handover import opportunities
    obs,estimate,guide,tracker,config,spec=handover_fixture()
    obs=replace(obs,vehicle=replace(obs.vehicle,source='SENSOR_ESTIMATED_SYNTHETIC'))
    assert len(opportunities(obs,estimate,guide,tracker,np.ones(4),config,spec)) == 3


def test_distant_navigation_keeps_terminal_constraints_and_moving_reference():
    from types import SimpleNamespace
    from dataclasses import replace
    from rm27_non_rl.green_guidance import GreenGuidance, approach_reference
    from rm27_non_rl.asm2_guidance import adjustment_feasible
    obs, _, _, _, _, _ = handover_fixture()
    obs=replace(obs,vehicle=replace(obs.vehicle,position=np.array([-1.5,0.,1.]),
                                   velocity=np.array([.4,0.,0.])))
    cfg=dict(flight_box_relative_m=[[-.57,-.4,-.26],[.25,.4,.32]],
        navigation=dict(corridor_relative_m=[[-2.8,-.4,-.26],[.25,.4,.32]]),
        green_guidance=dict(guidance_duration_s=1.,approach_speed_m_s=.45,minimum_moving_speed_m_s=.12),
        guidance=dict(region_bounds_m=[[.18,-.015,-.21],[.26,.015,-.13]]),
        plan_blend_s=[.5],maximum_speed_m_s=.95,maximum_tilt_deg=46.)
    tracker=SimpleNamespace(expected_activation=np.ones(4)*9.81/4,mass=1.,dt=.005,
                            reference_demand=lambda *args:{'finite':True})
    g=GreenGuidance(cfg,None,[1.,0.,1.2])
    ref=approach_reference(obs,tracker,cfg,[1.,0.,1.2])
    assert ref.at(ref.end)[1][0] > 0.
    assert adjustment_feasible(obs,ref,tracker,g.adjustment_config,tracker.expected_activation)
    assert not adjustment_feasible(obs,ref,tracker,cfg,tracker.expected_activation)
    assert cfg['flight_box_relative_m'][0][0] == -.57
    assert g.adjustment_config['maximum_speed_m_s'] == cfg['maximum_speed_m_s']


@pytest.mark.parametrize('feasible', [True, False])
def test_guidance_prediction_mismatch_requires_actual_state_certification(monkeypatch, feasible):
    from types import SimpleNamespace
    from dataclasses import replace
    from rm27_non_rl import green_guidance as green
    from rm27_non_rl.asm2_guidance import PendingPlan
    obs,estimate,guide,tracker,config,spec=handover_fixture()
    config['green_guidance']=dict(prediction_position_limit_m=.003,prediction_velocity_limit_m_s=.022)
    g=green.GreenGuidance(config,SimpleNamespace(check=lambda *a,**kw:(True,None)),[1.,0.,1.2])
    g.current,g.started,g.next_query,g.kind=guide,1.,10.,'MOVING'
    g.prediction=replace(obs.vehicle,velocity=obs.vehicle.velocity+[.08,0.,0.])
    g.pending=PendingPlan(guide,'BRAKE',1,0,3,.94,.93,.94,1.005)
    calls=[]
    def certify(observed,*args):
        calls.append(observed.vehicle)
        return feasible
    monkeypatch.setattr(green,'adjustment_feasible',certify)
    monkeypatch.setattr(green,'continuous',lambda *a:True)
    g.update(obs,estimate,tracker,None)
    assert calls == [obs.vehicle]
    assert g.events[-1]['prediction_deviation']
    assert g.events[-1]['status'] == ('APPLIED' if feasible else 'REJECTED')
    assert g.events[-1]['actual_state_revalidation'] == feasible


def test_safe_exit_finishes_existing_brake_without_restarting_clock():
    from dataclasses import replace
    from rm27_non_rl.green_guidance import GreenGuidance
    obs,estimate,guide,tracker,config,spec=handover_fixture()
    g=GreenGuidance(config,None,[1.,0.,1.2])
    g.current,g.started,g.kind,g.next_query=guide,1.,'BRAKE',0.
    original,phase=g.update(obs,estimate,tracker,None)
    assert original is guide and phase=='GUIDANCE_BRAKE' and not g.events
    after=replace(obs,vehicle=replace(obs.vehicle,timestamp=guide.end+.005))
    original,phase=g.update(after,estimate,tracker,None)
    assert original is guide and phase=='GUIDANCE_EXIT'


class _HandoverGateSpy:
    def __init__(self, *, prepare_reason=None, authorize_reason=None, guard_reason=None,
                 on_prepare=None):
        self.prepare_reason, self.authorize_reason = prepare_reason, authorize_reason
        self.guard_reason, self.on_prepare = guard_reason, on_prepare
        self.prepared, self.authorized, self.guarded, self.cancelled = [], [], [], []

    def prepare(self, pending, current, estimate, tracker, held):
        self.prepared.append((pending, current, estimate, tracker, held.copy()))
        if self.on_prepare is not None:
            self.on_prepare()
        return self.prepare_reason

    def authorize(self, pending, current, estimate, tracker):
        self.authorized.append((pending, current, estimate, tracker))
        return self.authorize_reason

    def guard(self, current, identity, estimate, now):
        self.guarded.append((current, identity, estimate, now))
        if self.guard_reason is not None:
            raise RuntimeError(self.guard_reason)

    def cancel(self, reason, now):
        self.cancelled.append((reason, now))


def _gated_navigation(gate):
    from types import SimpleNamespace
    from rm27_non_rl.green_guidance import GreenGuidance
    obs, estimate, guide, _, _, settings = handover_fixture()
    config = json.loads(DEFAULT_CONFIG.read_text())
    config.update(flight_box_relative_m=[[-2., -2., -2.], [2., 2., 2.]],
        guidance=dict(region_bounds_m=[[.5, -.1, -.1], [.9, .1, .1]]),
        green_guidance=dict(allow_terminal=False, search=settings, guidance_duration_s=1.,
            approach_speed_m_s=.24, minimum_moving_speed_m_s=.12, decision_horizon_s=3.,
            braking_distance_m=.22, prediction_position_limit_m=.003,
            prediction_velocity_limit_m_s=.022))
    tracker = ApproachTracker(dict(mass_kg=.142, max_rotor_thrust_N=1.104,
        inertia_body_kg_m2=np.eye(3)*.0001,
        mixer_collective_and_body_torque_per_rotor_N=motor_mixer(.046, .013),
        rate_gain_per_s=17., motor_time_constant_s=.04, hover_motor_thrust_N=[.348255]*4), config)
    guidance = GreenGuidance(config, SimpleNamespace(check=lambda *a, **kw: (True, None)),
                             [1., 0., 1.2], handover_gate=gate)
    guidance.current, guidance.started, guidance.kind = guide, 1., 'MOVING'
    return guidance, obs, estimate, tracker


def test_flight_runtime_injects_gate_only_into_supported_guidance():
    from rm27_non_rl.asm2_integrated import FlightRuntime
    gate = _HandoverGateSpy()
    guidance, _, _, _ = _gated_navigation(gate)
    metadata = dict(mass_kg=.142, max_rotor_thrust_N=1.104,
        inertia_body_kg_m2=np.eye(3)*.0001,
        mixer_collective_and_body_torque_per_rotor_N=motor_mixer(.046, .013),
        rate_gain_per_s=17., motor_time_constant_s=.04, hover_motor_thrust_N=[.348255]*4)
    mapping = dict(armor_normal=[-1., 0., 0.], armor_surface_center_m=[1., 0., 1.],
                   marker_center_m=[1., 0., 1.2])
    runtime = FlightRuntime(metadata, mapping, guidance.config, handover_gate=gate)
    assert runtime.guidance.handover_gate is gate
    np.testing.assert_array_equal(runtime.tracker.expected_activation, [.348255]*4)
    default_runtime = FlightRuntime(metadata, mapping, guidance.config)
    assert default_runtime.guidance.handover_gate is None
    with pytest.raises(ValueError, match='HANDOVER_GATE_REQUIRES_GREEN_GUIDANCE'):
        FlightRuntime(metadata, mapping, dict(guidance.config, green_guidance=None), handover_gate=gate)


def test_handover_gate_prepares_and_authorizes_existing_noncontact_brake():
    from copy import deepcopy
    from dataclasses import replace
    gate = _HandoverGateSpy()
    guidance, obs, estimate, tracker = _gated_navigation(gate)
    old = guidance.current
    activation, rate = tracker.expected_activation.copy(), tracker.reference_rate.copy()
    returned, phase = guidance.update(obs, estimate, tracker, None)
    assert returned is old and phase == 'GUIDANCE_MOVING'
    assert guidance.pending is not None and guidance.pending.kind == 'BRAKE'
    assert gate.prepared[0][0] is guidance.pending and gate.prepared[0][1] is old
    np.testing.assert_array_equal(tracker.expected_activation, activation)
    np.testing.assert_array_equal(tracker.reference_rate, rate)
    pending = guidance.pending
    next_estimate = deepcopy(estimate)
    for channel in next_estimate['channels'].values():
        channel['represented_s'] = pending.reference.start
    at_application = replace(obs, vehicle=guidance.prediction)
    returned, phase = guidance.update(at_application, next_estimate, tracker, None)
    assert returned is pending.reference and phase == 'GUIDANCE_BRAKE'
    assert guidance.identity == pending.identity and guidance.pending is None
    assert gate.authorized == [(pending, old, next_estimate, tracker)]
    assert gate.guarded[-1][:2] == (pending.reference, pending.identity)
    assert guidance.events[-1]['status'] == 'APPLIED'
    np.testing.assert_allclose(old.at(pending.reference.start), returned.at(pending.reference.start),
                               atol=1e-8, rtol=0)
    np.testing.assert_array_equal(tracker.expected_activation, activation)
    np.testing.assert_array_equal(tracker.reference_rate, rate)


@pytest.mark.parametrize('deadline', [False, True])
def test_handover_gate_rejection_and_overhead_cannot_reserve_a_late_plan(monkeypatch, deadline):
    from rm27_non_rl import green_guidance as green
    clock = [0.]
    monkeypatch.setattr(green.time, 'perf_counter', lambda: clock[0])
    def overrun():
        clock[0] = .031
    reason = 'SOLVER_DEADLINE' if deadline else 'SOURCE_NOT_ADMITTED'
    gate = _HandoverGateSpy(prepare_reason=None if deadline else reason,
                            on_prepare=overrun if deadline else None)
    guidance, obs, estimate, tracker = _gated_navigation(gate)
    old = guidance.current
    returned, phase = guidance.update(obs, estimate, tracker, None)
    assert returned is old and phase == 'GUIDANCE_MOVING'
    assert guidance.pending is None and guidance.identity == 0
    assert gate.cancelled == [(reason, obs.vehicle.timestamp)]
    assert not gate.authorized and gate.guarded[-1][0] is old
    assert guidance.events[-1]['status'] == 'REJECTED'
    assert guidance.events[-1]['reason'] == reason
    if deadline:
        assert guidance.events[-1]['solve_wall_s'] > guidance.config['plan_wall_deadline_s']


@pytest.mark.parametrize('epoch_changed', [False, True])
def test_handover_application_keeps_predecessor_on_gate_or_epoch_rejection(epoch_changed):
    from copy import deepcopy
    from dataclasses import replace
    gate = _HandoverGateSpy(authorize_reason='AUTHORITY_NOT_ACKNOWLEDGED')
    guidance, obs, estimate, tracker = _gated_navigation(gate)
    old = guidance.current
    guidance.update(obs, estimate, tracker, None)
    pending = guidance.pending
    next_estimate = deepcopy(estimate)
    if epoch_changed:
        next_estimate['epoch_id'] += 1
    returned, phase = guidance.update(replace(obs, vehicle=guidance.prediction),
                                      next_estimate, tracker, None)
    reason = 'ESTIMATOR_EPOCH_CHANGED' if epoch_changed else 'AUTHORITY_NOT_ACKNOWLEDGED'
    assert returned is old and phase == 'GUIDANCE_MOVING'
    assert guidance.pending is None and guidance.identity == 0
    assert gate.cancelled == [(reason, pending.reference.start)]
    assert bool(gate.authorized) is not epoch_changed
    assert gate.guarded[-1][0] is old
    assert guidance.events[-1]['reason'] == reason and guidance.events[-1]['status'] == 'REJECTED'


@pytest.mark.parametrize('kind', ['BRAKE', 'EXIT'])
def test_handover_authority_guard_also_gates_braking_and_hold(kind):
    gate = _HandoverGateSpy(guard_reason='AUTHORITY_EXPIRED')
    guidance, obs, estimate, tracker = _gated_navigation(gate)
    guidance.kind = kind
    with pytest.raises(RuntimeError, match='AUTHORITY_EXPIRED'):
        guidance.update(obs, estimate, tracker, None)
    assert len(gate.guarded) == 1 and not gate.prepared and not gate.authorized


def test_terminal_application_rejects_unsettled_measurement_before_certification(monkeypatch):
    from dataclasses import replace
    from rm27_non_rl import green_guidance as green
    from rm27_non_rl.asm2_guidance import PendingPlan
    obs,estimate,guide,tracker,config,_=handover_fixture()
    obs=replace(obs,target=replace(obs.target,normal=unit([-.46,0.,.89])),
        vehicle=replace(obs.vehicle,position=obs.vehicle.position+[0.,-.021,0.]))
    config.update(contact_plane_error_m=.005,green_guidance=dict(tracking_feedback=True,
        prediction_position_limit_m=.003,prediction_velocity_limit_m_s=.022))
    guide=replace(guide,contact_preview=dict(footprint_reserve=dict(axis_reserve_m=[.004,.004],horizon_s=.04)))
    g=green.GreenGuidance(config,None,[1.,0.,1.2])
    g.current,g.started,g.next_query,g.kind=guide,1.,10.,'MOVING'
    g.prediction=obs.vehicle
    g.pending=PendingPlan(guide,'TERMINAL',1,0,3,.94,.93,.94,1.005)
    def unexpected(*args,**kwargs):
        raise AssertionError('An unsettled terminal must not reach certification or command continuity')
    monkeypatch.setattr(green,'continuous',unexpected)
    returned,phase=g.update(obs,estimate,tracker,None)
    assert returned is guide and phase=='GUIDANCE_MOVING'
    assert not g.terminal and g.pending is None
    assert g.events[-1]['reason']=='TRACKING_NOT_SETTLED'
    assert g.events[-1]['status']=='REJECTED'
    assert not g.events[-1]['prediction_deviation']
    assert g.events[0]['kind']=='APPLICATION_TRACKING' and not g.events[0]['passed']


def test_moving_braking_preserves_nonzero_initial_acceleration_and_jerk():
    from rm27_non_rl.asm2_contact_control import Reference, coordinate_braking
    from rm27_contact_physics.control import Septic
    start=tuple(np.array(v) for v in ([0.,0.,1.],[.3,0.,.01],[-.2,0.,.05],[.1,0.,-.1]))
    end=tuple(np.array(v) for v in ([.25,0.,1.],[.08,0.,-.03],[-.1,0.,.05],[0.,0.,0.]))
    original=Reference(Septic(start,end,1.),.8)
    config=dict(forward_braking_s=.3,braking_vertical_waypoint=[0.,0.,0.,0.])
    with pytest.raises(ValueError, match='FORWARD_BRAKING_BOUNDARY'):
        coordinate_braking(original,start,end,np.array([-1.,0.,0.]),config)
    result=coordinate_braking(original,start,end,np.array([-1.,0.,0.]),dict(config,moving_braking_boundary=True))
    np.testing.assert_allclose(result.at(result.start),start,atol=1e-10)
    np.testing.assert_allclose(result.at(result.end),end,atol=1e-9)
    for segments in (result.forward_segments,result.vertical_segments):
        np.testing.assert_allclose(segments[0].sample(segments[0].duration),segments[1].sample(0.),atol=1e-9)


def handover_fixture():
    from types import SimpleNamespace
    from rm27_contact_physics.control import Septic
    from rm27_non_rl.asm2_contact_control import Reference
    state = VehicleEstimate(np.array([.02,0.,1.]), np.array([.3,0.,0.]),
        np.eye(3), np.zeros(3), 1., 'SYNTHETIC_SENSORS')
    target = TargetState(np.array([1.,0.,1.]), np.array([-1.,0.,0.]), np.zeros((3,3)), 1.)
    zeros = np.zeros(3)
    guide = Reference(Septic((np.array([0.,0.,1.]),np.array([.2,0.,0.]),zeros,zeros),
        (np.array([.2,0.,1.]),zeros,zeros,zeros),1.),1.)
    estimate = dict(epoch_id=3, world_alignment_observed=True, covariance=None,
        channels={k:dict(valid=True,acquisition_s=.98,delivery_s=.99,represented_s=1.,epoch_id=3)
                  for k in ('position','velocity','attitude','body_rate')})
    tracker = SimpleNamespace(expected_activation=np.ones(4), activation_at=lambda t,u:np.asarray(u).copy())
    settings = dict(handover_leads_s=[.06,.11,.16],terminal_durations_s=[1.1,1.3,1.5],
        maximum_candidates_per_query=9, diagnostic_wall_limit_s=20.,dense_sample_s=.001,scene_sample_s=.005)
    config = dict(plan_apply_lead_s=.06,plan_period_s=.2,max_observation_age_s=.09,
        plan_wall_deadline_s=.03,plan_blend_s=[.5],control_dt_s=.005)
    return Observation(state,target),estimate,guide,tracker,config,settings


def test_explicit_profile_factory_owns_duration_and_has_no_legacy_weighted_blend(monkeypatch):
    from dataclasses import replace
    from rm27_non_rl import asm2_contact_control as module
    obs,_,parent,tracker,config,_=handover_fixture()
    tracker.dt=.005
    previous=replace(parent,contact_preview=dict(time_s=1.95),aligned=.96)
    zeros=np.zeros(3)
    boundary=(obs.vehicle.position,obs.vehicle.velocity,zeros,zeros)
    monkeypatch.setattr(module,'_profile_boundary',lambda *a:(boundary,boundary,np.eye(3)))
    config.update(contact_alignment_s=.04,plan_durations_s=[.85],plan_blend_s=[.5,.6])
    constructed=[]
    def factory(observed,parameters,geometry,actual_tracker,actual_parent,duration,blend):
        assert observed is obs and actual_tracker is tracker and actual_parent is previous
        constructed.append((duration,blend))
        raise ValueError('CONTROLLED_FACTORY_REJECTION')
    attempts=[]
    assert module._plan_profile(obs,config,object(),tracker,previous,np.ones(4),
        candidate_factory=factory,diagnostics=attempts) is None
    assert constructed==[(.85,0.)]
    assert len(attempts)==1 and attempts[0]['duration_s']==.85 and attempts[0]['blend_s']==0.
    assert attempts[0]['rejection']=='CONTROLLED_FACTORY_REJECTION'
    # The old parent has only40ms before alignment: its .5s weighted blend
    # would fail. The explicit factory instead owns its Direct C3 timing.


def test_legacy_profile_keeps_remaining_duration_offsets_and_configured_blends(monkeypatch):
    from dataclasses import replace
    from rm27_non_rl import asm2_contact_control as module
    obs,_,parent,tracker,config,_=handover_fixture()
    previous=replace(parent,contact_preview=dict(time_s=1.95),aligned=.04)
    tracker.dt=.05
    tracker.reference_demand=lambda *a:None
    zeros=np.zeros(3)
    boundary=(obs.vehicle.position,obs.vehicle.velocity,zeros,zeros)
    monkeypatch.setattr(module,'_profile_boundary',lambda *a:(boundary,boundary,np.eye(3)))
    config.update(contact_alignment_s=.04,plan_durations_s=[.85],plan_blend_s=[.2,.3],
                  maximum_speed_m_s=10.,maximum_tilt_deg=80.)
    attempts=[]
    assert module._plan_profile(obs,config,object(),tracker,previous,np.ones(4),
                                diagnostics=attempts) is None
    expected=[(previous.end-obs.vehicle.timestamp+offset,blend)
              for offset in (0.,.1,.2,.3) for blend in (.2,.3)]
    assert [(row['duration_s'],row['blend_s']) for row in attempts]==expected
    assert all(row['rejection']=='RATE_OR_MOTOR_AUTHORITY' for row in attempts)


def test_handover_predictions_keep_estimated_residual_and_timestamps():
    from rm27_non_rl.state_handover import opportunities
    obs,est,guide,tracker,config,spec=handover_fixture()
    states=opportunities(obs,est,guide,tracker,np.ones(4),config,spec)
    assert len(states)==3 and states[0].observation.vehicle.timestamp==1.06
    predicted=states[0].observation.vehicle
    np.testing.assert_allclose(predicted.position-guide.at(1.06)[0],[.026,0.,0.])
    np.testing.assert_allclose(predicted.velocity-guide.at(1.06)[1],[.1,0.,0.])
    assert states[0].provenance['measurements']['velocity']['acquisition_s']==.98
    assert states[0].provenance['state_valid_at_s']==1. and states[0].provenance['covariance'] is None
    est['channels']['attitude']['acquisition_s']=1.+2e-16
    assert len(opportunities(obs,est,guide,tracker,np.ones(4),config,spec))==3


@pytest.mark.parametrize('fault', ['epoch','delivery','age','missing','truth'])
def test_handover_rejects_invalid_sensor_contract(fault):
    from dataclasses import replace
    from rm27_non_rl.state_handover import opportunities
    obs,est,guide,tracker,config,spec=handover_fixture()
    if fault=='epoch': est['channels']['velocity']['epoch_id']=2
    if fault=='delivery': est['channels']['velocity']['delivery_s']=1.01
    if fault=='age': est['channels']['velocity']['acquisition_s']=.8
    if fault=='missing': del est['channels']['velocity']
    if fault=='truth': obs=replace(obs,vehicle=replace(obs.vehicle,source='GROUND_TRUTH'))
    with pytest.raises(ValueError): opportunities(obs,est,guide,tracker,np.ones(4),config,spec)


def test_handover_deadline_never_evaluates_or_adopts_unchecked_candidate():
    from rm27_non_rl.state_handover import search
    obs,est,guide,tracker,config,spec=handover_fixture()
    ticks=iter([0.]+[1.]*30)
    result,reference=search(obs,est,guide,tracker,np.ones(4),None,None,config,spec,clock=lambda:next(ticks))
    assert reference is None and result['decision']=='CONTINUE_GUIDANCE'
    assert len(result['candidates'])==9 and all(r['status']=='NOT_RUN' for r in result['candidates'])


def test_handover_diagnostic_can_select_later_state_without_adopting(monkeypatch):
    from dataclasses import replace
    from types import SimpleNamespace
    from rm27_non_rl import state_handover as module
    obs,est,guide,tracker,config,spec=handover_fixture()
    def candidate(obs, config, *args, **kwargs):
        if obs.vehicle.timestamp<1.1: return None
        return replace(guide,start=obs.vehicle.timestamp)
    # This test isolates scheduling; its stub never generates a trajectory.
    monkeypatch.setattr(module,'_profile_boundary',lambda *args:object())
    monkeypatch.setattr(module,'_plan_profile',candidate)
    monkeypatch.setattr(module,'sampled_screen',lambda *a,**k:dict(status='SAMPLED_PASS',
        footprint_reserve={'minimum_reserve_m':.01},coast_speed_squared_m2_s2=.01))
    monkeypatch.setattr(module,'continuous',lambda *a:True)
    query=SimpleNamespace(check=lambda *a,**k:(True,None))
    report,ref=module.search(obs,est,guide,tracker,np.ones(4),None,query,config,spec,diagnostic=True)
    assert report['selected']=='h1_T1.1' and ref is None
    assert report['decision']=='CONTINUE_GUIDANCE' and not report['full_recovery_proven']


def test_candidate_f_grid_bound_and_configuration_isolation():
    from copy import deepcopy
    from rm27_non_rl.candidate_f import grid, configuration
    baseline = dict(contact_max_tangent_speed_m_s=.25,
        contact_planning={'slope_speed_m_s':.12}, braking_forward_waypoint=[.003,.01,0.,.06],
        braking_vertical_waypoint=[-.015,-.004,.94,9.],
        release_profiles=[dict(normal_speed_m_s=.075, depth_m=.0005, alignment_s=.04,
            durations_s=[1.05],surface_alignment={'normal_accel_m_s2':.5})])
    before = deepcopy(baseline)
    config = configuration(baseline, (.08,.004,-.02))
    assert baseline == before
    np.testing.assert_allclose(config['braking_forward_waypoint'], [.007,-.01,0.,.06])
    assert config['braking_vertical_waypoint']==baseline['braking_vertical_waypoint']
    assert config['contact_reference_speed_m_s']==.075 and config['contact_alignment_s']==.04
    with pytest.raises(ValueError, match='BUDGET'):
        grid(dict(terminal_tangent_m_s=[.04,.08], midpoint_position_delta_m=[0.,1.],
                  midpoint_velocity_delta_m_s=[0.,1.], maximum_candidates=7))


def test_candidate_f_preserves_endpoint_and_c3_join():
    from types import SimpleNamespace
    from rm27_non_rl.candidate_f import generate
    state=SimpleNamespace(position=np.array([0.,0.,1.]),velocity=np.array([.4,0.,0.]),
                          timestamp=.82,source='SYNTHETIC_SENSORS')
    target=SimpleNamespace(normal=np.array([-.5,0.,.8660254]))
    endpoint=(np.array([.3,0.,1.]),np.array([.08,0.,-.03]),np.array([-.2,0.,-.1]),np.eye(3))
    geometry=SimpleNamespace(terminal=lambda target, config:endpoint)
    config=dict(contact_alignment_s=.04,plan_durations_s=[1.05],forward_braking_s=.332,
                braking_forward_waypoint=[.004,-.02,0.,.06],braking_vertical_waypoint=[-.01,0.,.3,1.])
    ref=generate(SimpleNamespace(vehicle=state,target=target),geometry,config)
    for segments in (ref.forward_segments,ref.vertical_segments):
        np.testing.assert_allclose(segments[0].sample(segments[0].duration),segments[1].sample(0.),atol=1e-9)
    np.testing.assert_allclose(ref.at(ref.end)[:3],endpoint[:3],atol=1e-9)
    np.testing.assert_allclose(ref.at(ref.start)[:2],(state.position,state.velocity),atol=1e-12)

from rm27_contact_physics.model import TargetState, VehicleEstimate, unit
from rm27_contact_physics.control import motor_mixer
from rm27_sim.experiments.asm2_contact import DEFAULT_CONFIG
from rm27_non_rl.asm2_contact_control import (
    ApproachTracker, ContactGeometry, Observation, ObservationSource, nominal_start, plan_reference, recovery_reference,
)
from rm27_sim.replay.viewing import recorded_states


def test_flexible_terminal_changes_only_tangent_boundary_and_keeps_source_config():
    from copy import deepcopy
    from rm27_non_rl.terminal_selection import tangent_config
    config = json.loads(DEFAULT_CONFIG.read_text())
    original = deepcopy(config)
    changed = tangent_config(config, .04)
    assert config == original
    target = TargetState(np.array([1., 2., 3.]), unit([-.46, 0., .89]), np.zeros((3, 3)), 0.)
    geometry = ContactGeometry(np.array([[0., 0., -.02]]), np.zeros((1, 3)), np.array([.045, .05]))
    config['contact_planning']['surface_alignment'] = {'normal_accel_m_s2': .5}
    changed = tangent_config(config, .04)
    p0, v0, a0, frame = geometry.terminal(target, config)
    p1, v1, a1, _ = geometry.terminal(target, changed)
    np.testing.assert_allclose(a0, a1)
    np.testing.assert_allclose((v1-v0)@target.normal, 0., atol=1e-12)
    np.testing.assert_allclose((p1-p0)@target.normal, 0., atol=1e-12)
    np.testing.assert_allclose((v1-v0)@(-frame[:, 0]), .04-config['contact_planning']['slope_speed_m_s'])
    with pytest.raises(ValueError):
        tangent_config(config, np.nan)
    with pytest.raises(ValueError):
        tangent_config(config, config['contact_max_tangent_speed_m_s']+.01)


def test_terminal_contact_velocity_includes_body_rotation_in_correct_frame():
    from scipy.spatial.transform import Rotation
    from rm27_non_rl.terminal_selection import contact_velocities
    rotation = Rotation.from_euler('xyz', [.2, -.4, .7]).as_matrix()
    omega = np.array([.1, 2., -.3])
    arm = np.array([[.03, -.02, -.025], [-.03, .02, -.025]])
    velocity = np.array([.04, .03, -.01])
    step = 1e-6
    moved = rotation @ Rotation.from_rotvec(omega*step).as_matrix()
    numerical = velocity + (arm@moved.T-arm@rotation.T)/step
    np.testing.assert_allclose(contact_velocities(velocity, rotation, omega, arm), numerical, atol=1e-7)
    assert np.max(np.linalg.norm(numerical-velocity, axis=1)) > .05


def test_terminal_selection_rejects_truth_and_preserves_rejections(monkeypatch):
    from dataclasses import replace
    from rm27_non_rl import terminal_selection as selection
    state = sample(0., np.zeros(3), np.zeros(3))
    target = TargetState(np.zeros(3), np.array([0., 0., 1.]), np.zeros((3, 3)), 0.)
    config = json.loads(DEFAULT_CONFIG.read_text())
    settings = dict(tangent_speeds_m_s=[.12, .08, .04], maximum_terminal_choices=3,
                    maximum_inherited_profiles_per_choice=2, baseline_tangent_speed_m_s=.12)
    with pytest.raises(ValueError):
        selection.select_terminal(Observation(replace(state, source='MUJOCO_ORACLE'), target),
            None, None, config, settings, np.zeros(4), None)
    def reject(*args, diagnostics, **kwargs):
        diagnostics.append({'rejection': 'KNOWN_INFEASIBLE'})
    monkeypatch.setattr(selection, 'plan_reference', reject)
    result, references = selection.select_terminal(
        Observation(replace(state, source='SYNTHETIC_SENSORS'), target),
        None, None, config, settings, np.zeros(4), None)
    assert not references and result['selected_tangent_speed_m_s'] is None
    assert not result['task_success'] and not result['runtime_adoption']
    assert len(result['candidates']) == 3
    assert all(r['planner_attempts'][0]['rejection']=='KNOWN_INFEASIBLE' for r in result['candidates'])


@pytest.mark.parametrize('with_vertical', [False, True])
def test_piecewise_forward_reference_matches_scalar_sampling_and_join(with_vertical):
    from rm27_contact_physics.control import Septic
    from rm27_non_rl.asm2_contact_control import Reference
    boundary = lambda p, v: tuple(np.asarray([x]) for x in (p, v, 0., 0.))
    first = Septic(boundary(0., .4), boundary(.15, .2), .5)
    second = Septic(boundary(.15, .2), boundary(.2, 0.), .5)
    base = Septic(tuple(np.asarray(value) for value in (
        [0., .2, 1.1], [.1, -.03, .02], [.2, .1, -.04], [.01, -.02, .03])),
        tuple(np.asarray(value) for value in (
        [0., -.1, .95], [.1, -.06, -.02], [.2, -.03, .05], [.04, .01, -.02])), 1.)
    vertical = (Septic(boundary(1.1, .02), boundary(1.04, -.03), .4),
                Septic(boundary(1.04, -.03), boundary(.95, -.02), .6)) if with_vertical else None
    reference = Reference(base, 2., forward_segments=(first, second),
        forward_axis=np.array([1., 0., 0.]), vertical_segments=vertical)
    times = np.unique(np.r_[np.linspace(1.9, 3.1, 241), 2., 2.4, 2.5, 3.])

    def scalar_with_tail(trajectory, elapsed):
        values = np.asarray(trajectory.sample(elapsed))
        tail = max(elapsed-trajectory.duration, 0.)
        if tail:
            values[0] += tail*values[1]+.5*tail**2*values[2]
            values[1] += tail*values[2]
            values[3] = 0.
        return values

    def piecewise(segments, elapsed):
        left, right = segments
        return (np.asarray(left.sample(elapsed)) if elapsed <= left.duration else
                scalar_with_tail(right, elapsed-left.duration)).ravel()

    expected = []
    for when in times:
        elapsed = when-reference.start
        row = scalar_with_tail(base, elapsed)
        row[:, 0] = piecewise((first, second), elapsed)
        if vertical is not None:
            row[:, 2] = piecewise(vertical, elapsed)
        expected.append(row)
    expected = np.asarray(expected).transpose(1, 0, 2)
    values = reference.samples(times)
    # Reference.at delegates to samples for piecewise references. The original
    # scalar Septic evaluator is an independent oracle for all four derivatives.
    np.testing.assert_allclose(values, expected, atol=1e-12, rtol=1e-12)
    np.testing.assert_allclose(reference.forward_values(times), expected[:, :, 0], atol=1e-12, rtol=1e-12)
    np.testing.assert_allclose(first.sample(.5), second.sample(0.), atol=1e-10)
    assert np.max(np.diff(values[1, :, 0])) < 1e-10
    assert np.isfinite(values).all()


def test_leveling_checks_complete_body_rotation_not_elapsed_time():
    from rm27_non_rl.asm2_contact_control import leveling_clearance
    geometry = ContactGeometry(np.array([[0., 0., -.02]]),
        np.array([[-.08, 0., -.02], [.08, 0., -.02]]), np.array([.045, .05]))
    normal = unit([-.46, 0., .89])
    near = sample(100., .025*normal, np.zeros(3))
    far = sample(0., .20*normal, np.zeros(3))
    assert leveling_clearance(near, np.zeros(3), normal, geometry) < .005
    assert leveling_clearance(far, np.zeros(3), normal, geometry) > .005


def test_inward_recovery_keeps_release_without_unused_rotation_queries(monkeypatch):
    from rm27_non_rl import asm2_contact_control as control
    geometry = ContactGeometry(np.array([[0., 0., -.02]]),
        np.array([[-.08, 0., -.02], [.08, 0., -.02]]), np.array([.045, .05]))
    normal = unit([-.46, 0., .89])
    state = sample(.4, .20*normal, -.01*normal)
    def unused(*args, **kwargs):
        raise AssertionError('INWARD_ROTATION_CANNOT_BE_SELECTED')
    monkeypatch.setattr(control, 'leveling_clearance', unused)
    desired, weight, diagnostic = control.clearance_limited_recovery(
        state, np.zeros(3), normal, geometry, .4, state.velocity, .7, .005, .005)
    expected = control.scheduled_recovery_reference(state, normal, .025, state.velocity)
    np.testing.assert_array_equal(desired, expected)
    assert weight == 0. and diagnostic['normal_release_fallback']
    assert diagnostic['estimated_rotation_gap_m'] is None


def test_incremental_recovery_only_adopts_clear_rotation_and_limits_blend_step():
    from rm27_non_rl.asm2_contact_control import clearance_limited_recovery, leveling_clearance, _requested_force
    from rm27_contact_physics.control import oriented_frame
    geometry = ContactGeometry(np.array([[0., 0., -.02]]),
        np.array([[-.08, 0., -.02], [.08, 0., -.02]]), np.array([.045, .05]))
    normal = unit([-.46, 0., .89])
    near = sample(.1, .025*normal, .2*normal)
    far = sample(.1, .20*normal, .2*normal)
    _, weight, diagnostic = clearance_limited_recovery(
        near, np.zeros(3), normal, geometry, .1, near.velocity, 0., .005, .005, 3.)
    assert weight == 0. and diagnostic['normal_release_fallback']
    desired, weight, diagnostic = clearance_limited_recovery(
        far, np.zeros(3), normal, geometry, .1, far.velocity, 0., .005, .005, 3.)
    assert 0. < weight <= .005/.065
    destination = oriented_frame(_requested_force(far, desired), [1., 0., 0.])
    assert leveling_clearance(far, np.zeros(3), normal, geometry, destination) >= .005
    assert diagnostic['admissible_rotation'] and np.isfinite(desired).all()


def test_coordinated_vertical_waypoint_preserves_boundary_and_segment_continuity():
    from rm27_contact_physics.control import Septic
    from rm27_non_rl.asm2_contact_control import Reference, coordinate_braking
    start = (np.array([0., 0., 1.]), np.array([.4, 0., 0.]), np.zeros(3), np.zeros(3))
    end = (np.array([.3, 0., .9]), np.array([.1, 0., -.05]), np.array([-1., 0., -.1]), np.zeros(3))
    base = Reference(Septic(start, end, 1.), .8, aligned=.03)
    config = dict(forward_braking_s=.3, braking_vertical_waypoint=[.003, .02, -.1, .2])
    reference = coordinate_braking(base, start, end, np.array([-1., 0., 0.]), config)
    np.testing.assert_allclose(reference.at(.8), start, atol=1e-10)
    np.testing.assert_allclose(reference.at(1.8), end, atol=1e-9)
    first, second = reference.vertical_segments
    np.testing.assert_allclose(first.sample(first.duration), second.sample(0.), atol=1e-9)
    times = np.linspace(.8, 1.83, 104)
    np.testing.assert_allclose(reference.samples(times),
        np.asarray([reference.at(t) for t in times]).transpose(1, 0, 2), atol=1e-10)
    assert not np.allclose(reference.samples(times)[0, :, 2], base.samples(times)[0, :, 2])


def sample(timestamp, position, velocity, source='MUJOCO_ORACLE'):
    return VehicleEstimate(np.asarray(position), np.asarray(velocity), np.eye(3), np.zeros(3),
                           timestamp, source)


def test_recovery_motor_lead_preserves_hover_and_reports_real_limits():
    from rm27_contact_physics.teacher_interface import RateThrust
    config = json.loads(DEFAULT_CONFIG.read_text())
    tracker = ApproachTracker(dict(mass_kg=.142, max_rotor_thrust_N=1.104,
        inertia_body_kg_m2=np.eye(3)*.0001,
        mixer_collective_and_body_torque_per_rotor_N=motor_mixer(.046, .013),
        rate_gain_per_s=17., motor_time_constant_s=.04, hover_motor_thrust_N=[.348255]*4), config)
    state = sample(0., np.zeros(3), np.zeros(3), 'SYNTHETIC_ESTIMATE')
    motors, clipped = tracker.recovery_motor_command(state, RateThrust(np.zeros(3), .142*9.81))
    np.testing.assert_allclose(motors, [.348255]*4)
    assert not clipped
    before = tracker.expected_activation.copy()
    motors, clipped = tracker.recovery_motor_command(state, RateThrust(np.array([3.2, 0., 0.]), 4.416))
    assert clipped and motors.min() >= 0. and motors.max() <= 1.104
    assert np.linalg.norm(tracker.expected_activation-before) < np.linalg.norm(motors-before)


def test_free_flight_tracking_feedback_is_bounded_and_default_off():
    from rm27_contact_physics.control import Septic
    from rm27_non_rl.asm2_contact_control import ApproachTracker, Reference

    metadata = dict(mass_kg=.142, max_rotor_thrust_N=1.104,
        inertia_body_kg_m2=np.eye(3)*.0001,
        mixer_collective_and_body_torque_per_rotor_N=motor_mixer(.046, .013),
        rate_gain_per_s=17., motor_time_constant_s=.04, hover_motor_thrust_N=[.348255]*4)
    config = json.loads(DEFAULT_CONFIG.read_text())
    start = (np.array([.02, -.01, 1.]), np.zeros(3), np.zeros(3), np.zeros(3))
    reference = Reference(Septic(start, start, .2), 0.)
    state = sample(0., np.zeros(3), np.zeros(3), 'SENSOR_ESTIMATE')

    baseline = ApproachTracker(metadata, config)
    assert baseline.free_flight_tracking_bias(state, reference, 0.) is None
    baseline_command = baseline.command(state, reference, 0.)
    unchanged = ApproachTracker(metadata, config).command(state, reference, 0.)
    for actual, expected in zip(baseline_command[:2], unchanged[:2]):
        if isinstance(actual, np.ndarray):
            np.testing.assert_array_equal(actual, expected)
        elif hasattr(actual, 'body_rates_flu_rad_s'):
            np.testing.assert_array_equal(actual.body_rates_flu_rad_s, expected.body_rates_flu_rad_s)
            assert actual.collective_force_N == expected.collective_force_N
        else:
            assert actual == expected
    assert baseline_command[2] == unchanged[2]

    config['free_flight_tracking_feedback'] = dict(
        gain_per_s3=8., limit_m_s2=.12, max_gap_s=.1)
    candidate = ApproachTracker(metadata, config)
    np.testing.assert_array_equal(candidate.free_flight_tracking_bias(state, reference, 0.),
                                  np.zeros(3))
    bias = candidate.free_flight_tracking_bias(state, reference, .004)
    np.testing.assert_allclose(bias, [.00064, -.00032, 0.], atol=1e-12)
    action, motors, clipped = candidate.command(
        state, reference, .004, force_bias_m_s2=bias)
    rate_delta = np.linalg.norm(action.body_rates_flu_rad_s
                                - baseline_command[0].body_rates_flu_rad_s)
    assert 0. < rate_delta < .01
    assert np.isfinite(motors).all() and np.all((motors >= 0.) & (motors <= 1.104))
    assert not clipped
    for tick in range(2, 1000):
        bias = candidate.free_flight_tracking_bias(
            sample(tick*.004, np.zeros(3), np.zeros(3), 'SENSOR_ESTIMATE'),
            reference, tick*.004)
    assert np.linalg.norm(bias[:2], ord=np.inf) == pytest.approx(.12)
    assert bias[2] == 0.
    with pytest.raises(ValueError, match='FREE_FLIGHT_TRACKING_SOURCE_GAP'):
        candidate.free_flight_tracking_bias(
            sample(4.2, np.zeros(3), np.zeros(3), 'SENSOR_ESTIMATE'),
            reference, 4.2)
    saved_state = dict(candidate.free_flight_feedback_state)
    saved_bias = candidate.free_flight_feedback_bias_m_s2.copy()
    assert candidate.free_flight_feedback_state['time_s'] == saved_state['time_s']
    np.testing.assert_array_equal(candidate.free_flight_feedback_state['error'], saved_state['error'])
    np.testing.assert_array_equal(candidate.free_flight_feedback_bias_m_s2, saved_bias)
    candidate.reset_free_flight_feedback()
    np.testing.assert_array_equal(candidate.free_flight_feedback_bias_m_s2, np.zeros(3))
    assert candidate.free_flight_feedback_state is None


def test_free_flight_feedback_is_cleared_at_integrated_phase_handoffs():
    from types import SimpleNamespace
    from rm27_non_rl.asm2_integrated import FlightRuntime

    calls = []
    runtime = FlightRuntime.__new__(FlightRuntime)
    runtime.phase = 'APPROACH'
    runtime.tracker = SimpleNamespace(reset_free_flight_feedback=lambda: calls.append(runtime.phase))
    for phase in ('SEPARATION', 'ATTITUDE_STABILIZATION', 'VELOCITY_RECOVERY',
                  'POSITION_HOLD', 'POST_RECOVERY_CONTINUATION'):
        runtime._set_phase(phase)
    assert len(calls) == 5
    runtime._set_phase('APPROACH')
    assert len(calls) == 5


def test_estimate_latency_and_target_loss_do_not_restore_truth():
    config = json.loads(DEFAULT_CONFIG.read_text())
    case = next(case for case in config['cases'] if case['id'] == 'synthetic_outage')
    source = ObservationSource(case, config['synthetic'])
    normal = unit([-.46, 0., .89])
    for i in range(67):
        t = i * config['control_dt_s']
        observation = source.update(sample(t, [1., 0., 1.], [0., 0., 0.]), np.zeros(3), normal)
        if t < config['synthetic']['latency_s']:
            assert observation is None
        if .03 <= t < .16:
            assert observation.vehicle.timestamp <= t-config['synthetic']['latency_s']+1e-9
            assert observation.vehicle.source == 'SYNTHETIC_DELAYED'
            assert not np.array_equal(observation.vehicle.position, [1., 0., 1.])
    assert observation.predict(t, config['max_observation_age_s']) is None
    assert observation.predict_vehicle(t, config['max_observation_age_s']).source == 'SYNTHETIC_DELAYED'


def test_changed_handover_changes_reference_with_continuous_splice():
    config = json.loads(DEFAULT_CONFIG.read_text())
    target = TargetState(np.zeros(3), unit([-.4617, 0., .887]), np.zeros((3, 3)), 0.)
    p, v = nominal_start(target, config)
    initial = Observation(sample(0., p, v), target)
    geometry = ContactGeometry(
        np.array([[-.0275, y, -.01986] for y in (-.04, .04)]),
        np.array([[-.0275, y, -.01981] for y in (-.04, .04)]),
        np.array([.045, .05]),
    )
    tracker = ApproachTracker(dict(
        mass_kg=.142, max_rotor_thrust_N=1.104, inertia_body_kg_m2=np.eye(3)*.0001,
        mixer_collective_and_body_torque_per_rotor_N=motor_mixer(.046, .013), rate_gain_per_s=17.,
        motor_time_constant_s=.04, hover_motor_thrust_N=[.348255]*4,
    ), config)
    old = plan_reference(initial, config, geometry, tracker)
    assert old is not None
    measured_start = Observation(sample(0., initial.vehicle.position+[0., .002, 0.],
                                        initial.vehicle.velocity+[.002, 0., 0.]), target)
    from_estimate = plan_reference(measured_start, {**config, 'initialize_reference_from_estimate': True},
                                   geometry, tracker)
    assert from_estimate is not None
    np.testing.assert_allclose(from_estimate.at(0.)[0], measured_start.vehicle.position)
    np.testing.assert_allclose(from_estimate.at(0.)[1], measured_start.vehicle.velocity)
    t = config['plan_apply_lead_s']
    p, v, _, _ = old.at(t)
    case = next(case for case in config['cases'] if case['id'] == 'changed_handover')
    changed = Observation(sample(t, p + case['position_offset_m'], v + case['velocity_offset_m_s']), target)
    proposed = plan_reference(changed, config, geometry, tracker, old,
                              activation=tracker.activation_at(t, tracker.expected_activation))
    assert proposed is not None
    np.testing.assert_allclose(proposed.at(t+1e-10), old.at(t), atol=1e-5)
    end_blend = t + proposed.blend
    np.testing.assert_allclose(proposed.at(end_blend-1e-10), proposed.at(end_blend+1e-10), atol=1e-5)
    assert np.linalg.norm(proposed.at(t+.25)[0]-old.at(t+.25)[0]) > .01
    times = np.array([t, t+.125, end_blend, proposed.end])
    np.testing.assert_allclose(proposed.samples(times).transpose(1, 0, 2),
                               [proposed.at(when) for when in times], atol=1e-11)
    assert proposed.contact_preview['maximum_window_tangent_m_s'] <= config['contact_max_tangent_speed_m_s']
    # A fresh handover also needs authority to correct its measured body rate.
    from dataclasses import replace
    high_rate = replace(initial, vehicle=replace(initial.vehicle, omega_body=np.array([20., 0., 0.])))
    assert plan_reference(high_rate, {**config, 'check_initial_rate_demand': True}, geometry, tracker) is None


def test_reference_preview_includes_material_point_rotation_and_airframe_order():
    config = json.loads(DEFAULT_CONFIG.read_text())
    target = TargetState(np.zeros(3), np.array([0., 0., 1.]), np.zeros((3, 3)), 0.)
    times = np.array([0., .05])
    rotation = np.broadcast_to(np.eye(3), (2, 3, 3))
    pos = np.array([[0., 0., .024], [0., 0., .019]])
    vel = np.array([[0., 0., -.1], [0., 0., -.1]])
    pad = np.array([[.02, 0., -.02]])
    clean = ContactGeometry(pad, np.zeros((1, 3)), np.array([.045, .05]))
    assert clean.preview(target, np.eye(3), times, pos, vel, rotation, np.zeros((2, 3)), config)
    # Translation passes on its own. Angular velocity adds 0.28 m/s tangent.
    rotating = np.broadcast_to([0., 14., 0.], (2, 3))
    assert clean.preview(target, np.eye(3), times, pos, vel, rotation, rotating, config) is None
    obstructed = ContactGeometry(pad, np.array([[0., 0., -.025]]), clean.halfwidth)
    assert obstructed.preview(target, np.eye(3), times, pos, vel, rotation, np.zeros((2, 3)), config) is None


def test_finite_footprint_reserve_checks_rotation_gravity_and_uncertainty():
    from rm27_non_rl.asm2_recoverability import footprint_reserve
    geometry = ContactGeometry(np.array([[.02, .04, -.02], [-.02, -.04, -.02]]),
                               np.zeros((1, 3)), np.array([.045, .05]))
    target = TargetState(np.zeros(3), np.array([0., 0., 1.]), np.zeros((3, 3)), 0.)
    def check(**options):
        return footprint_reserve(geometry, target, np.eye(3), np.array([0., 0., .02]),
            np.zeros(3), np.eye(3), np.array([0., 0., 2.]),
            dict(horizon_s=.1, attitude_stress_deg=0., position_stress_m=0., **options))
    assert check()['accepted']
    # Pure yaw sweeps the lateral vertex past an edge without COM translation.
    fast = footprint_reserve(geometry, target, np.eye(3), np.array([0., 0., .02]),
        np.zeros(3), np.eye(3), np.array([0., 0., 8.]),
        dict(horizon_s=.1, attitude_stress_deg=0., position_stress_m=0.))
    assert not fast['accepted']
    strict = footprint_reserve(geometry, target, np.eye(3), np.array([0., 0., .02]),
        np.zeros(3), np.eye(3), np.zeros(3),
        dict(horizon_s=0., attitude_stress_deg=7., position_stress_m=.005))
    assert not strict['accepted']
    assert strict['confidence'] == 'ASSUMED_STRESS_NOT_CALIBRATED'


def test_center_offset_changes_contact_location_without_changing_contact_velocity():
    from copy import deepcopy
    config = json.loads(DEFAULT_CONFIG.read_text())
    config['contact_planning']['surface_alignment'] = {}
    geometry = ContactGeometry(np.array([[.02, .04, -.02], [-.02, -.04, -.02]]),
                               np.zeros((1, 3)), np.array([.045, .05]))
    target = TargetState(np.zeros(3), unit([-.46, 0., .89]), np.zeros((3,3)), 0.)
    baseline = geometry.terminal(target, config)
    candidate = deepcopy(config)
    candidate['contact_planning']['surface_alignment']['center_slope_offset_m'] = -.008
    modified = geometry.terminal(target, candidate)
    np.testing.assert_allclose(modified[0]-baseline[0], .008*baseline[3][:,0], atol=1e-12)
    for old, new in zip(baseline[1:], modified[1:]):
        np.testing.assert_array_equal(old, new)


def test_footprint_invalid_assumptions_are_not_silently_accepted():
    import pytest
    from rm27_non_rl.asm2_recoverability import footprint_reserve
    g=ContactGeometry(np.array([[0.,0.,-.02]]),np.zeros((1,3)),np.array([.045,.05]))
    target=TargetState(np.zeros(3),np.array([0.,0.,1.]),np.zeros((3,3)),0.)
    for value in [-.1, float('nan'), float('inf')]:
        with pytest.raises(ValueError,match='Invalid footprint'):
            footprint_reserve(g,target,np.eye(3),np.array([0.,0.,.02]),np.zeros(3),np.eye(3),np.zeros(3),
                dict(horizon_s=value,attitude_stress_deg=0.,position_stress_m=0.))


def test_centered_terminal_reaches_the_surface_with_aligned_thrust():
    from rm27_non_rl.asm2_contact_control import GRAVITY

    config = json.loads(DEFAULT_CONFIG.read_text())
    config['contact_planning']['surface_alignment'] = {'normal_accel_m_s2': .5}
    config['contact_reference_speed_m_s'] = .075
    elapsed = .01
    config['contact_reference_depth_m'] = .075*elapsed - .25*elapsed**2
    target = TargetState(np.array([1., 2., 3.]), unit([-.46, 0., .89]), np.zeros((3, 3)), 0.)
    floor = np.array([[x, y, -.02] for x in (-.03, .03) for y in (-.04, .04)])
    geometry = ContactGeometry(floor, np.zeros((1, 3)), np.array([.045, .05]))
    endpoint, velocity, acceleration, frame = geometry.terminal(target, config)
    at_contact = endpoint - elapsed*velocity + .5*elapsed**2*acceleration
    np.testing.assert_allclose(at_contact-.02*frame[:, 2], target.position, atol=1e-12)
    np.testing.assert_allclose((at_contact+floor@frame.T-target.position)@target.normal, 0., atol=1e-12)
    np.testing.assert_allclose(unit(acceleration+GRAVITY), target.normal, atol=1e-12)
    np.testing.assert_allclose((velocity-elapsed*acceleration)@target.normal, -.075, atol=1e-12)


def test_terminal_settling_duration_preserves_arrival_and_zero_reference_rate():
    from rm27_contact_physics.control import Septic
    from rm27_non_rl.asm2_contact_control import Reference, coordinate_braking, _reference_attitude_and_rate

    config = json.loads(DEFAULT_CONFIG.read_text())
    config['contact_planning']['surface_alignment'] = {'normal_accel_m_s2': .5}
    target = TargetState(np.array([1., 2., 3.]), unit([-.46, 0., .89]), np.zeros((3, 3)), 0.)
    geometry = ContactGeometry(np.array([[x, y, -.02] for x in (-.03, .03) for y in (-.04, .04)]),
        np.zeros((1, 3)), np.array([.045, .05]))
    position, velocity, acceleration, _ = geometry.terminal(target, config)
    start = (position + .4*target.normal, np.array([.4, 0., 0.]), np.zeros(3), np.zeros(3))
    for alignment in (.04, .08):
        end = (position-alignment*velocity+.5*alignment**2*acceleration,
            velocity-alignment*acceleration, acceleration, np.zeros(3))
        base = Reference(Septic(start, end, 1.01), .82, aligned=alignment)
        reference = coordinate_braking(base, start, end, target.normal,
            dict(forward_braking_s=.33, braking_vertical_waypoint=[0., 0., 0., 0.]))
        np.testing.assert_allclose(reference.at(reference.start), start, atol=1e-10)
        np.testing.assert_allclose(reference.at(reference.end),
            (position, velocity, acceleration, np.zeros(3)), atol=1e-9)
        times = np.linspace(reference.end-alignment+.001, reference.end, 17)
        _, _, acc, jerk = reference.samples(times)
        _, rate = _reference_attitude_and_rate(acc, jerk)
        np.testing.assert_allclose(rate, 0., atol=1e-12)
        for segments in (reference.forward_segments, reference.vertical_segments):
            np.testing.assert_allclose(segments[0].sample(segments[0].duration), segments[1].sample(0.), atol=1e-9)


def test_full_surface_window_rejects_an_early_raised_contact_edge():
    from scipy.spatial.transform import Rotation

    config = json.loads(DEFAULT_CONFIG.read_text())
    target = TargetState(np.zeros(3), np.array([0., 0., 1.]), np.zeros((3, 3)), 0.)
    floor = np.array([[x, y, -.02] for x in (-.03, .03) for y in (-.04, .04)])
    geometry = ContactGeometry(floor, np.zeros((1, 3)), np.array([.045, .05]))
    times = np.array([0., .02, .04])
    pos = np.array([[0., 0., .024], [0., 0., .022], [0., 0., .0199]])
    velocity = np.broadcast_to([0., 0., -.1], (3, 3))
    rates = np.zeros((3, 3))
    rotation = Rotation.from_euler('y', [[0.], [.3], [0.]], degrees=True).as_matrix()
    assert geometry.preview(target, np.eye(3), times, pos, velocity, rotation, rates, config)
    config['contact_planning']['surface_alignment'] = {
        'full_surface_lead_s': .025, 'maximum_gap_span_m': .00005,
    }
    assert geometry.preview(target, np.eye(3), times, pos, velocity, rotation, rates, config) is None
    aligned = np.broadcast_to(np.eye(3), (3, 3, 3))
    result = geometry.preview(target, np.eye(3), times, pos, velocity, aligned, rates, config)
    assert result['full_surface_maximum_gap_span_m'] == 0.


def test_release_preview_resolves_shell_clearance_from_contact_arm():
    from types import SimpleNamespace

    geometry = ContactGeometry(
        np.array([[.03, 0., 0.]]), np.array([[-.03, 0., .00005]]), np.array([.045, .05]),
    )
    tracker = SimpleNamespace(mass=.142, inertia=np.full(3, .0001), dt=.005)
    normal = np.array([[0., 0., 1.]])
    rotation = np.eye(3)[None]
    points = np.array([0])
    stopped = np.zeros((1, 3))
    fast = geometry.release_preview(normal, np.array([-.08]), rotation, stopped, points, tracker)
    slow = geometry.release_preview(normal, np.array([-.01]), rotation, stopped, points, tracker)
    np.testing.assert_allclose(fast['minimum_shell_gap_at_touch_m'], .00005, atol=1e-12)
    np.testing.assert_allclose(fast['minimum_shell_gap_coast_m'], -.00035, atol=1e-12)
    assert slow['minimum_shell_gap_coast_m'] > fast['minimum_shell_gap_coast_m']
    # A normal impulse at the forward pad rotates the rear shell inward.
    assert fast['maximum_rate_after_normal_impulse_rad_s'] > 0.
    assert fast['minimum_shell_gap_after_normal_impulse_m'] < slow['minimum_shell_gap_after_normal_impulse_m']
    delayed = geometry.release_preview(normal, np.array([-.08]), rotation, stopped, points, tracker,
                                        horizon_s=.035)
    assert delayed['release_projection_horizon_s'] == .035
    assert delayed['minimum_shell_gap_coast_m'] < fast['minimum_shell_gap_coast_m']


def test_recovery_starts_from_estimated_velocity_and_damps_to_zero():
    estimate = sample(1., [2., 0., 1.], [.17, -.06, .04], 'SYNTHETIC_DELAYED')
    n = unit([-.46, 0., .89])
    _, beginning, *_ = recovery_reference(estimate, n, 0., estimate.velocity)
    _, retreat, *_ = recovery_reference(estimate, n, .5, estimate.velocity)
    _, stop, *_ = recovery_reference(estimate, n, 1.3, estimate.velocity)
    np.testing.assert_array_equal(beginning, estimate.velocity)
    assert retreat @ n > 0
    np.testing.assert_array_equal(stop, np.zeros(3))


def test_thrust_frame_angular_feedforward_matches_rotation_derivative():
    from scipy.spatial.transform import Rotation
    from rm27_non_rl.asm2_contact_control import GRAVITY, _reference_angular_velocity, oriented_frame

    acceleration = np.array([-2.1, 1.7, .5])
    jerk = np.array([6.2, -3.9, 5.4])
    epsilon = 1e-6
    left = oriented_frame(GRAVITY + acceleration - epsilon * jerk, [1., 0., 0.])
    right = oriented_frame(GRAVITY + acceleration + epsilon * jerk, [1., 0., 0.])
    derivative = Rotation.from_matrix(right @ left.T).as_rotvec() / (2. * epsilon)
    np.testing.assert_allclose(_reference_angular_velocity(acceleration, jerk), derivative, atol=1e-9, rtol=0)


def test_full_state_recording_preserves_extra_joint_and_actuator(tmp_path):
    model = mujoco.MjModel.from_xml_string("""
        <mujoco><worldbody>
        <body><joint name="extra" type="slide"/><geom size=".01" mass="1"/></body>
        <body name="uav" pos="0 0 1"><freejoint/><geom size=".01" mass="1"/></body>
        </worldbody><actuator>
        <general joint="extra" dyntype="filter" dynprm=".04"/>
        </actuator></mujoco>
    """)
    original = mujoco.MjData(model)
    original.qpos[0] = .012
    original.qvel[0] = -.017
    original.act[0] = .18
    original.ctrl[0] = .27
    state_type = mujoco.mjtState.mjSTATE_INTEGRATION
    rows = np.empty((2, mujoco.mj_stateSize(model, state_type)))
    for index, row in enumerate(rows):
        original.time = .005 * index
        mujoco.mj_getState(model, original, row, state_type)
    np.savez(tmp_path/'trajectory.npz', integration=rows, phases=['APPROACH', 'RECOVERY'])
    restored = mujoco.MjData(model)
    timeline, phases, restore = recorded_states(tmp_path, model, restored)
    restore(timeline[-1])
    assert phases[-1] == 'RECOVERY'
    np.testing.assert_array_equal(restored.qpos, original.qpos)
    np.testing.assert_array_equal(restored.qvel, original.qvel)
    np.testing.assert_array_equal(restored.act, original.act)
    np.testing.assert_array_equal(restored.ctrl, original.ctrl)
    assert restored.time == original.time


def test_scorer_reads_real_contact_and_rejects_unregistered_surface():
    from types import SimpleNamespace
    from rm27_sim.experiments.asm2_contact import ContactScorer

    model = mujoco.MjModel.from_xml_string("""
        <mujoco>
          <option timestep=".001" gravity="0 0 0" integrator="implicitfast"/>
          <asset><mesh name="pad" vertex="
             -.01 -.01 -.01   .01 -.01 -.01   -.01 .01 -.01   .01 .01 -.01
             -.01 -.01 .01    .01 -.01 .01    -.01 .01 .01    .01 .01 .01"/></asset>
          <worldbody>
            <geom name="rmuc2027_surface_36293" type="box" pos="0 0 -.01" size=".10 .10 .01"/>
            <body name="uav" pos="0 0 .011">
              <freejoint/>
              <geom name="pad" type="mesh" mesh="pad" mass=".142"/>
            </body>
          </worldbody>
        </mujoco>
    """)
    data = mujoco.MjData(model)
    data.qvel[2] = -.1
    mujoco.mj_forward(model, data)
    assert data.ncon == 0
    config = json.loads(DEFAULT_CONFIG.read_text())
    config['front_plate_backing_indices'] = [36293]
    mapping = dict(armor_surface_center_m=[0., 0., 0.], armor_normal=[0., 0., 1.],
                   slope_axis=[1., 0., 0.], across_axis=[0., 1., 0.],
                   contact_region_halfsize_slope_across_m=[.045, .05], registered_contact_geoms=[])
    plant = SimpleNamespace(model=model, body=model.body('uav').id)
    scorer = ContactScorer(plant, mapping, {'contact_patches': [{'name': 'pad'}]}, config)
    for _ in range(25):
        before = sample(float(data.time), data.qpos[:3].copy(), data.qvel[:3].copy())
        mujoco.mj_step(model, data)
        contacts = scorer.active(data, before)
        if contacts:
            break
    assert contacts and all(not row['rejected'] and row['force_N'] > 0 for row in contacts)
    for row in contacts:
        raw = data.contact[row['solver_contact_index']]
        assert row['solver_geom_ids'] == raw.geom.tolist()
        np.testing.assert_array_equal(row['solver_pair_normal_world'], raw.frame[:3])
        np.testing.assert_array_equal(row['surface_to_aircraft_normal_world'], [0., 0., 1.])
        assert row['signed_distance_m'] == raw.dist
        assert row['solver_interval_start_s'] == before.timestamp
        assert row['solver_interval_end_s'] == data.time
    # Reclassify the same actual solver contact as non-designated aircraft
    # geometry: raw evidence is unchanged by the selected task interpretation.
    from rm27_sim.simulation.asm2 import ContactOutcomePolicy
    scorer.patch_ids.clear()
    incidental = scorer.active(data, before)
    assert all(row['rejected'] == ['WRONG_AIRCRAFT_GEOM'] for row in incidental)
    assert not scorer.policy.qualified(incidental)
    assert scorer.policy.forbidden(incidental)
    outcome = ContactScorer(plant, mapping, {'contact_patches': [{'name': 'pad'}]},
        dict(config, contact_outcome_profile=ContactOutcomePolicy.OUTCOME))
    outcome.patch_ids.clear()
    assert outcome.active(data, before) == incidental
    assert outcome.policy.qualified(incidental)
    assert not outcome.policy.forbidden(incidental)
    for key, value, reason in [('contact_attitude_error_deg', -1., 'ATTITUDE'),
                               ('contact_max_normal_speed_m_s', -1., 'NORMAL_SPEED'),
                               ('contact_max_tangent_speed_m_s', -1., 'TANGENT_SPEED')]:
        outcome.config = dict(config, **{key: value})
        invalid = outcome.active(data, before)
        assert all(reason in row['rejected'] for row in invalid)
        assert not outcome.policy.qualified(invalid)
    outcome.config = config
    outcome.plate_ids.clear()
    assert outcome.policy.forbidden(outcome.active(data, before))
    assert not outcome.policy.qualified(outcome.active(data, before))
    scorer.patch_ids.add(model.geom('pad').id)
    scorer.plate_ids.clear()
    rejected = scorer.active(data, before)
    assert all(row['rejected'] == ['WRONG_SURFACE'] for row in rejected)


def test_guidance_result_rejects_epoch_parent_expiry_and_invalid_state():
    from rm27_non_rl.asm2_guidance import PendingPlan
    pending = PendingPlan(None, 'TERMINAL', 2, 1, 3, .1, .08, .1, .165)
    args = dict(now=.16, parent=1, epoch=3, valid=True)
    assert pending.invalid_reason(**args) is None
    for change, reason in [({'epoch':4},'ESTIMATOR_EPOCH_CHANGED'),
                           ({'parent':2},'PARENT_REFERENCE_CHANGED'),
                           ({'now':.171},'REFERENCE_EXPIRED'),
                           ({'valid':False},'ESTIMATE_UNAVAILABLE')]:
        assert pending.invalid_reason(**(args|change)) == reason


def test_guidance_splice_preserves_tracker_lookahead_and_vector_sampling():
    from rm27_contact_physics.control import Septic
    from rm27_non_rl.asm2_contact_control import Reference
    from rm27_non_rl.asm2_guidance import continuous
    config = json.loads(DEFAULT_CONFIG.read_text())
    z = np.zeros(3)
    old = Reference(Septic((z,z,z,z), (np.array([.2,0,0]),z,z,z),1.),0.)
    t=.2
    new = Reference(Septic(old.at(t),(np.array([.3,.1,0]),z,z,z),1.),t,
                    previous=old,blend=.5,blend_delay_s=.005)
    tracker = ApproachTracker(dict(mass_kg=.142,max_rotor_thrust_N=1.104,
        inertia_body_kg_m2=np.eye(3)*.0001,
        mixer_collective_and_body_torque_per_rotor_N=motor_mixer(.046,.013),rate_gain_per_s=17.,
        motor_time_constant_s=.04,hover_motor_thrust_N=[.348255]*4),config)
    state=sample(t,old.at(t)[0],old.at(t)[1])
    assert continuous(old,new,t,tracker,state)
    times=np.array([t,t+.002,t+.005,t+.006,t+.2,t+.505,t+.6])
    np.testing.assert_allclose(new.samples(times).transpose(1,0,2),[new.at(ti) for ti in times],atol=1e-11)
    np.testing.assert_allclose(old.at(t+.005),new.at(t+.005),atol=1e-11)
    nested_time = .4
    nested = Reference(Septic(new.at(nested_time), (np.array([.25, .05, 0.]), z, z, z), 1.),
                       nested_time, previous=new, blend=.5, blend_delay_s=.005)
    nested_state = sample(nested_time, new.at(nested_time)[0], new.at(nested_time)[1])
    assert continuous(new, nested, nested_time, tracker, nested_state)
    nested_times = np.linspace(nested_time, nested_time+.8, 40)
    np.testing.assert_allclose(nested.samples(nested_times).transpose(1, 0, 2),
                               [nested.at(timestamp) for timestamp in nested_times], atol=1e-10)


def test_adjustment_projects_region_without_unique_handover_point():
    from types import SimpleNamespace
    from rm27_contact_physics.control import Septic
    from rm27_non_rl.asm2_contact_control import Reference
    from rm27_non_rl.asm2_guidance import adjustment
    config={'guidance':{'region_bounds_m':[[.1,-.02,-.2],[.3,.02,.2]]},'plan_blend_s':[.5]}
    z=np.zeros(3);target=TargetState(z,np.array([1.,0,0]),np.zeros((3,3)),0.)
    ends=[]
    for p in [[.15,.01,.05],[.25,-.01,-.05]]:
        obs=Observation(sample(0.,p,z),target)
        old=Reference(Septic((p,z,z,z),(p,z,z,z),1.),0.)
        ref=adjustment(obs,SimpleNamespace(dt=.005),config,old,kind='REPOSITION',duration=1.5)
        np.testing.assert_allclose(ref.at(ref.end)[0],p,atol=1e-12)
        ends.append(ref.at(ref.end)[0])
    assert np.linalg.norm(ends[0]-ends[1]) > .1


def test_scene_query_detects_forbidden_body_using_independent_model(tmp_path):
    import time
    from rm27_contact_physics.control import Septic
    from rm27_non_rl.asm2_contact_control import Reference
    from rm27_non_rl.asm2_guidance import SceneClearance
    model=mujoco.MjModel.from_xml_string('''<mujoco><worldbody>
      <geom name="wall" type="box" size=".05 .5 .5" pos=".5 0 .5"/>
      <body name="uav"><freejoint name="asm2_free"/>
      <geom name="shell" type="sphere" size=".1" mass=".142"/></body>
      </worldbody></mujoco>''')
    path=tmp_path/'model.mjb';mujoco.mj_saveModel(model,str(path))
    check=SceneClearance(path,[],[]);z=np.zeros(3)
    for endpoint,expected in [([.1,0,.5],True),([.5,0,.5],False)]:
        ref=Reference(Septic(([0,0,.5],z,z,z),(endpoint,z,z,z),1.),0.)
        assert check.check(ref,0.,time.perf_counter()+1.)[0] is expected
    assert check.check(ref,0.,time.perf_counter()-1.) == (False,'SOLVER_DEADLINE')


def test_terminal_can_start_after_a_completed_guidance_hold():
    from rm27_contact_physics.control import Septic
    from rm27_non_rl.asm2_contact_control import Reference
    config=json.loads(DEFAULT_CONFIG.read_text())
    config.update(initialize_reference_from_estimate=True,command_continuous_splice=True)
    target=TargetState(np.zeros(3),unit([-.4617,0.,.887]),np.zeros((3,3)),2.)
    p,v=nominal_start(target,config);z=np.zeros(3)
    guide=Reference(Septic((p,z,z,z),(p,z,z,z),1.),0.)
    obs=Observation(sample(2.,p,z),target)
    geometry=ContactGeometry(np.array([[-.0275,y,-.01986] for y in (-.04,.04)]),
        np.array([[-.0275,y,-.01981] for y in (-.04,.04)]),np.array([.045,.05]))
    tracker=ApproachTracker(dict(mass_kg=.142,max_rotor_thrust_N=1.104,
        inertia_body_kg_m2=np.eye(3)*.0001,mixer_collective_and_body_torque_per_rotor_N=motor_mixer(.046,.013),
        rate_gain_per_s=17.,motor_time_constant_s=.04,hover_motor_thrust_N=[.348255]*4),config)
    ref=plan_reference(obs,config,geometry,tracker,previous=guide)
    assert ref is not None
    np.testing.assert_allclose(ref.at(2.),guide.at(2.),atol=1e-12)


def test_scene_query_encloses_mesh_parts_and_preserves_finite_obstacle(tmp_path):
    from scipy.spatial.transform import Rotation
    from rm27_sim.simulation.clearance import SceneClearance
    source = mujoco.MjModel.from_xml_string('''<mujoco><asset>
      <mesh name="part" vertex="-.02 -.02 -.02 .02 -.02 -.02 0 .02 -.02 0 0 .02"/>
      </asset><worldbody><geom name="plate" type="box" size=".03 .03 .01" pos="0 0 .2"/>
      <body name="uav"><freejoint name="asm2_free"/>
      <geom name="left" type="mesh" mesh="part" pos="-.04 0 0"/>
      <geom name="right" type="mesh" mesh="part" pos=".04 0 0"/>
      </body></worldbody></mujoco>''')
    path = tmp_path/'native.mjb'
    mujoco.mj_saveModel(source, str(path))
    checker = SceneClearance(path, [], ['plate'])
    assert checker.enclosure['query_shell']['maximum_outside_m'] < 1e-12
    original = mujoco.MjData(source)
    native_hits = 0
    for height in (.15, .19, .2, .21, .25):
        for roll in (-.3, 0., .3):
            original.qpos[:] = [0., 0., height, *Rotation.from_euler('x', roll).as_quat(scalar_first=True)]
            checker.data.qpos[:] = original.qpos
            for model, data in ((source, original), (checker.model, checker.data)):
                mujoco.mj_kinematics(model, data)
                mujoco.mj_collision(model, data)
            native_collision = any(contact.dist <= 0. for contact in original.contact)
            query_collision = any(contact.dist <= 0. for contact in checker.data.contact)
            native_hits += native_collision
            assert not native_collision or query_collision
    assert native_hits > 0


def test_query_deadline_and_patch_permission_do_not_remove_forbidden_shell(tmp_path):
    import time
    from rm27_contact_physics.control import Septic
    from rm27_non_rl.asm2_contact_control import Reference
    from rm27_sim.simulation.clearance import SceneClearance
    source = mujoco.MjModel.from_xml_string('''<mujoco><worldbody>
      <geom name="plate" type="box" size=".2 .2 .01"/>
      <body name="uav"><freejoint name="asm2_free"/>
      <geom name="patch" type="sphere" size=".01" pos="0 0 -.02"/>
      <geom name="shell" type="sphere" size=".02" pos=".03 0 0"/>
      </body></worldbody></mujoco>''')
    path = tmp_path/'native.mjb'
    mujoco.mj_saveModel(source, str(path))
    checker = SceneClearance(path, ['patch'], ['plate'])
    zeros = np.zeros(3)
    for height, expected in ((.035, True), (.015, False)):
        boundary = ([0., 0., height], zeros, zeros, zeros)
        reference = Reference(Septic(boundary, boundary, .1), 0.,
                              contact_preview={'earliest_window_s': 0.})
        assert checker.check(reference, 0., time.perf_counter()+1.)[0] == expected
        assert checker.check(reference, 0., time.perf_counter()-1.) == (False, 'SOLVER_DEADLINE')


@pytest.mark.parametrize('when,blend,delay,passed,reason', [
    (.99, .1, .005, False, 'PARENT_QUERY_OUTSIDE_DOMAIN'),
    (2.01, .1, .005, False, 'PARENT_QUERY_OUTSIDE_DOMAIN'),
    (1.6, .5, .005, False, 'PARENT_SPLICE_HORIZON_EXPIRED'),
    (1.495, .5, .005, True, None),
    (1.2, .5, .005, True, None),
])
def test_parent_support_checks_finite_blend_domain_without_sampling(when, blend, delay, passed, reason):
    from types import SimpleNamespace
    from rm27_non_rl.asm2_guidance import parent_support

    def forbidden_read(*args):
        raise AssertionError('Parent domain admission must precede reference sampling')

    previous = SimpleNamespace(start=1., end=2., at=forbidden_read, samples=forbidden_read)
    result = parent_support(previous, when, blend, delay)
    assert result['passed'] is passed
    assert result['reason'] == reason
    assert result['required_until_s'] == pytest.approx(when+blend+delay)
    assert result['parent_end_s'] == 2.


def test_continuity_refuses_valid_apply_time_with_expired_parent_blend():
    from types import SimpleNamespace
    from rm27_non_rl.asm2_guidance import continuous

    def forbidden_read(*args):
        raise AssertionError('Unsupported parent blend must be rejected before sampling')

    previous = SimpleNamespace(start=0., end=1., at=forbidden_read)
    proposed = SimpleNamespace(start=.6, previous=previous, blend=.5, blend_delay_s=.005,
                               at=forbidden_read)
    assert not continuous(previous, proposed, .6, object(), object())


def test_adjustment_screen_refuses_expired_parent_before_reference_or_motor_queries():
    from types import SimpleNamespace
    from rm27_non_rl.asm2_guidance import adjustment_feasible

    def forbidden_read(*args):
        raise AssertionError('Unsupported parent must not reach samples or motor demand')

    previous = SimpleNamespace(start=0., end=1., at=forbidden_read)
    proposed = SimpleNamespace(start=.6, end=1.6, previous=previous, blend=.5, blend_delay_s=.005,
                               trajectory=SimpleNamespace(duration=1.), samples=forbidden_read)
    tracker = SimpleNamespace(dt=.005, reference_demand=forbidden_read)
    assert not adjustment_feasible(object(), proposed, tracker, {}, np.zeros(4))


@pytest.mark.parametrize('brake', [False, True])
def test_tracking_correction_refuses_unsupported_parent_without_extrapolation(brake):
    from types import SimpleNamespace
    from rm27_non_rl.arrival_selection import correction_reference

    def forbidden_read(*args):
        raise AssertionError('Correction cannot read an unsupported parent')

    zeros = np.zeros(3)
    previous = SimpleNamespace(start=0., end=1., at=forbidden_read)
    target = TargetState(np.array([3., 0., 1.]), unit([-.46, 0., .89]), np.zeros((3, 3)), .6)
    state = VehicleEstimate(np.array([1., -.02, 1.1]), np.array([.45, 0., 0.]),
                            np.eye(3), zeros, .6, 'SENSOR_ESTIMATE')
    config = dict(plan_blend_s=[.5], green_guidance=dict(guidance_duration_s=1.,
        minimum_moving_speed_m_s=.12, inverse_arrival=dict(contracts=[dict(eligible=True,
            distance_m=.38, parameters=[.48, .11, -.04, 1.03])])))
    assert correction_reference(Observation(state, target), SimpleNamespace(dt=.005),
                                config, previous, brake=brake) is None


def test_supported_tracking_correction_uses_finite_boundary_and_preserves_start_continuity():
    from types import SimpleNamespace
    from rm27_contact_physics.control import Septic
    from rm27_non_rl.asm2_contact_control import Reference
    from rm27_non_rl.arrival_selection import correction_reference

    zeros = np.zeros(3)
    position, velocity = np.array([1., -.02, 1.1]), np.array([.45, 0., 0.])
    original = Reference(Septic((position, velocity, zeros, zeros),
        (position+.8*velocity, velocity, zeros, zeros), .8), 1.)
    reads = []

    def finite_at(when):
        assert original.start-1e-9 <= when <= original.end+1e-9, 'Parent extrapolation'
        reads.append(when)
        return original.at(when)

    def finite_samples(times):
        times = np.asarray(times)
        assert np.all(times >= original.start-1e-9) and np.all(times <= original.end+1e-9)
        reads.extend(times.tolist())
        return original.samples(times)

    previous = SimpleNamespace(start=original.start, end=original.end,
                               at=finite_at, samples=finite_samples)
    now = 1.1
    boundary = original.at(now)
    state = VehicleEstimate(boundary[0], boundary[1], np.eye(3), zeros, now, 'SENSOR_ESTIMATE')
    target = TargetState(np.array([3., 0., 1.]), unit([-.46, 0., .89]), np.zeros((3, 3)), now)
    config = dict(plan_blend_s=[.5], green_guidance=dict(guidance_duration_s=1.,
        minimum_moving_speed_m_s=.12, inverse_arrival=dict(contracts=[dict(eligible=True,
            distance_m=.38, parameters=[.48, .11, -.04, 1.03])])))
    correction = correction_reference(Observation(state, target), SimpleNamespace(dt=.005),
                                      config, previous)
    assert correction is not None
    assert correction.end > previous.end
    assert correction.start+correction.blend+correction.blend_delay_s < previous.end
    np.testing.assert_allclose(correction.at(now), boundary, atol=1e-12)
    np.testing.assert_allclose(correction.at(now+.005), original.at(now+.005), atol=1e-12)
    times = np.linspace(correction.start, correction.end, 41)
    np.testing.assert_allclose(correction.samples(times).transpose(1, 0, 2),
                               [correction.at(when) for when in times], atol=1e-10)
    endpoint, terminal_velocity = correction.at(correction.end)[:2]
    assert terminal_velocity[0] >= .12
    assert endpoint[1] == pytest.approx(0., abs=1e-10)
    assert endpoint[2] == pytest.approx(1.11, abs=1e-10)
    assert reads and max(reads) <= previous.end+1e-9


def test_navigation_renewal_leaves_query_lead_and_complete_blend_time():
    from rm27_non_rl.green_guidance import GreenGuidance

    _, _, previous, _, config, specification = handover_fixture()
    config['green_guidance'] = dict(search=specification)
    guidance = GreenGuidance(config, None, [1., 0., 1.2])
    guidance.current = previous
    assert guidance.navigation_renewal_time() == pytest.approx(previous.end-(.2+.16+.5+.005))


@pytest.mark.parametrize('parent_end,supported_count', [(1.64, 6), (1.12, 0)])
def test_handover_partial_parent_support_preserves_nine_ledger_slots(monkeypatch, parent_end, supported_count):
    from types import SimpleNamespace
    from rm27_non_rl import state_handover as module

    observation, estimate, original, tracker, config, specification = handover_fixture()
    reads, generated_at = [], []

    def guarded_at(when):
        assert original.start-1e-9 <= when <= parent_end+1e-9, 'Expired parent read'
        reads.append(when)
        return original.at(when)

    previous = SimpleNamespace(start=original.start, end=parent_end, contact_preview=None,
                               at=guarded_at)

    def rejecting_generator(observed, parameters, *args, diagnostics, **kwargs):
        generated_at.append(observed.vehicle.timestamp)
        diagnostics.append(dict(rejection='UNIT_STUB_REJECTION', feasible=False))
        return None

    monkeypatch.setattr(module, '_profile_boundary', lambda *args: object())
    monkeypatch.setattr(module, '_plan_profile', rejecting_generator)
    result, reference = module.search(observation, estimate, previous, tracker, np.ones(4),
        None, None, config, specification, diagnostic=True, clock=lambda: 0.)
    rows = result['candidates']
    assert reference is None and result['decision'] == 'CONTINUE_GUIDANCE'
    assert len(rows) == 9
    assert sum(row['generated'] for row in rows) == supported_count
    assert len(generated_at) == supported_count
    for index, row in enumerate(rows):
        if index < supported_count:
            assert row['reason'] == 'UNIT_STUB_REJECTION'
        else:
            assert row['generated'] is False
            assert row['reason'] in ('PARENT_QUERY_OUTSIDE_DOMAIN', 'PARENT_SPLICE_HORIZON_EXPIRED')
    assert reads and max(reads) <= parent_end+1e-9
    if parent_end == 1.64:
        assert generated_at == pytest.approx([1.06]*3+[1.11]*3)
        assert all(row['reason'] == 'PARENT_SPLICE_HORIZON_EXPIRED' for row in rows[6:])
    else:
        assert all(row['reason'] == 'PARENT_QUERY_OUTSIDE_DOMAIN' for row in rows[6:])


@pytest.mark.parametrize('tracking_feedback', [True, False])
def test_initial_navigation_tracking_activation_does_not_require_inverse_arrival(monkeypatch, tracking_feedback):
    from types import SimpleNamespace
    from rm27_non_rl import green_guidance as module

    observation, estimate, reference, tracker, config, specification = handover_fixture()
    config['green_guidance'] = dict(tracking_feedback=tracking_feedback, search=specification)
    calls = []

    def generate(observed, supplied_tracker, supplied_config, marker):
        calls.append((observed, supplied_tracker))
        return reference

    monkeypatch.setattr(module, 'approach_reference', generate)
    monkeypatch.setattr(module, 'adjustment_feasible', lambda *args: True)
    clearance = SimpleNamespace(check=lambda *args: (True, None))
    guidance = module.GreenGuidance(config, clearance, [1., 0., 1.2])
    returned, phase = guidance.update(observation, estimate, tracker, None)
    assert calls == [(observation, tracker)]
    assert returned is reference and phase == 'GUIDANCE_MOVING'
    assert guidance.arrival_requirement is None
    assert guidance.tracking_started is tracking_feedback


def test_parent_support_rejects_expired_blended_ancestor_before_evaluation():
    from types import SimpleNamespace
    from rm27_non_rl.asm2_guidance import continuous, parent_support

    def forbidden_read(*args):
        raise AssertionError('Expired blended ancestor must never be evaluated')

    ancestor = SimpleNamespace(start=0., end=1., at=forbidden_read, samples=forbidden_read)
    previous = SimpleNamespace(start=.6, end=2., previous=ancestor, blend=.5, blend_delay_s=.005,
                               at=forbidden_read, samples=forbidden_read)
    proposed = SimpleNamespace(start=.9, previous=previous, blend=.3, blend_delay_s=.005,
                               at=forbidden_read)
    result = parent_support(previous, .9, .3, .005)
    assert result['passed'] is False
    assert result['reason'] == 'PARENT_ANCESTOR_SUPPORT_EXPIRED'
    assert result['required_until_s'] == pytest.approx(1.205)
    assert result['parent_end_s'] == 2.
    assert not continuous(previous, proposed, .9, object(), object())
    # Once the inherited blend is finished, this ancestor is no longer sampled.
    assert parent_support(previous, 1.2, .3, .005)['passed'] is True


@pytest.mark.parametrize('next_query_roundoff', [False, True], ids=['exact_due', 'nextafter_due'])
def test_navigation_renewal_shares_terminal_deadline_and_respects_query_cadence(monkeypatch, next_query_roundoff):
    from copy import deepcopy
    from dataclasses import replace
    from types import SimpleNamespace
    from rm27_non_rl import arrival_selection, green_guidance as module

    observation, estimate, previous, tracker, config, specification = handover_fixture()
    now = 1.25
    observation = replace(observation, vehicle=replace(observation.vehicle, timestamp=now),
                          target=replace(observation.target, timestamp=now))
    for channel in estimate['channels'].values():
        channel.update(acquisition_s=now-.02, delivery_s=now-.01, represented_s=now)
    tracker.dt = .005
    config['green_guidance'] = dict(inverse_arrival={'unit_test': True}, search=specification,
        allow_terminal=True, decision_horizon_s=3., braking_distance_m=.22)
    config['flight_box_relative_m'] = [[-2., -2., -2.], [2., 2., 2.]]
    guidance = module.GreenGuidance(config, None, [1., 0., 1.2])
    guidance.current, guidance.started, guidance.kind = previous, 1., 'MOVING'
    guidance.next_query = np.nextafter(now, np.inf) if next_query_roundoff else now
    wall = [10.]
    renewal_calls, adjustment_calls, terminal_calls, brake_calls = [], [], [], []
    monkeypatch.setattr(module.time, 'perf_counter', lambda: wall[0])

    def renewal(observed, supplied_tracker, supplied_config, parent, *, limit):
        renewal_calls.append(observed.vehicle.timestamp)
        assert limit == 2
        return [(0., SimpleNamespace(start=observed.vehicle.timestamp,
                    end=observed.vehicle.timestamp+1.), {'unit_test': index}) for index in range(limit)]

    def reject_adjustment(*args):
        adjustment_calls.append(wall[0])
        wall[0] += .006
        return False

    def terminal(*args, wall_deadline, **kwargs):
        assert len(renewal_calls) == 1 and len(brake_calls) == 1, 'Due renewal must reserve BRAKE before terminal search'
        terminal_calls.append((wall[0], wall_deadline))
        wall[0] = 10.02
        return dict(candidates=[], decision='CONTINUE_GUIDANCE', selected=None), None

    def reserved_brake(observed, *args, kind, **kwargs):
        assert kind == 'BRAKE' and not brake_calls
        brake_calls.append(observed.vehicle.timestamp)
        return SimpleNamespace(start=observed.vehicle.timestamp, end=observed.vehicle.timestamp+1.)

    monkeypatch.setattr(arrival_selection, 'guided_arrival', renewal)
    monkeypatch.setattr(module, 'adjustment_feasible', reject_adjustment)
    monkeypatch.setattr(module, 'approach_reference', reserved_brake)
    monkeypatch.setattr(guidance, 'evaluate_terminal', terminal)
    returned, phase = guidance.update(observation, estimate, tracker, None)
    assert returned is previous and phase == 'GUIDANCE_MOVING' and guidance.pending is None
    assert len(renewal_calls) == 1 and len(adjustment_calls) == 3
    assert len(brake_calls) == 1
    assert len(terminal_calls) == 1
    assert terminal_calls[0][0] == pytest.approx(10.018)
    assert terminal_calls[0][1] == pytest.approx(10.03)
    assert guidance.events[-1]['adjustments'] == []
    assert guidance.events[-1]['solve_wall_s'] == pytest.approx(.02)
    assert guidance.next_query == pytest.approx(now+.2)
    first_event_count = len(guidance.events)

    later = now+.005
    next_estimate = deepcopy(estimate)
    for channel in next_estimate['channels'].values():
        channel.update(acquisition_s=later-.02, delivery_s=later-.01, represented_s=later)
    next_observation = replace(observation, vehicle=replace(observation.vehicle, timestamp=later),
                               target=replace(observation.target, timestamp=later))
    wall[0] = 10.04
    returned, phase = guidance.update(next_observation, next_estimate, tracker, None)
    assert returned is previous and phase == 'GUIDANCE_MOVING'
    assert len(renewal_calls) == 1 and len(adjustment_calls) == 3 and len(terminal_calls) == 1
    assert len(guidance.events) == first_event_count
    assert guidance.next_query == pytest.approx(now+.2)


def test_all_expired_apply_opportunities_reject_before_future_parent_read():
    from types import SimpleNamespace
    from rm27_non_rl.state_handover import opportunities

    obs, estimate, original, tracker, config, specification = handover_fixture()
    calls = []

    def finite_read(when):
        assert when <= 1.01
        calls.append(when)
        return original.at(when)

    parent = SimpleNamespace(start=original.start, end=1.01, previous=None,
                             contact_preview=None, at=finite_read)
    with pytest.raises(ValueError, match='PARENT_QUERY_OUTSIDE_DOMAIN'):
        opportunities(obs, estimate, parent, tracker, np.ones(4), config, specification)
    assert calls == [obs.vehicle.timestamp]


def _long_arrival_fixture():
    from dataclasses import replace
    from rm27_contact_physics.control import Septic
    from rm27_non_rl.asm2_contact_control import Reference

    observation, _, _, tracker, config, _ = handover_fixture()
    state = replace(observation.vehicle, position=np.array([-1., .025, 1.05]),
                    velocity=np.array([.4, .02, -.03]))
    observation = replace(observation, vehicle=state)
    acceleration, jerk = np.array([0., -.15, .09]), np.array([0., -.17, -.04])
    zeros = np.zeros(3)
    parent = Reference(Septic((state.position, state.velocity, acceleration, jerk),
        (state.position+state.velocity, state.velocity, zeros, zeros), 1.), state.timestamp)
    tracker.dt, tracker.mass = .005, 1.
    tracker.expected_activation = np.full(4, 9.81/4)
    config.update(maximum_speed_m_s=.95, maximum_tilt_deg=46.,
                  flight_box_relative_m=[[-5., -5., -5.], [5., 5., 5.]],
                  green_guidance=dict(guidance_duration_s=1., inverse_arrival=dict(
                      guidance_duration_bounds_s=[.5, 8.], contracts=[dict(eligible=True,
                          distance_m=distance, parameters=[.48, .11, -.04, 1.03])
                          for distance in (.38, .44, .50, .56)])))
    return observation, tracker, config, parent


def test_long_arrival_keeps_longitudinal_motion_and_c3_transverse_boundaries():
    from dataclasses import replace
    from rm27_contact_physics.control import Septic
    from rm27_non_rl.arrival_selection import guided_arrival

    observation, tracker, config, parent = _long_arrival_fixture()
    _, reference, requirement = guided_arrival(observation, tracker, config, parent, limit=1)[0]
    unblended = replace(reference, previous=None)
    start = (observation.vehicle.position, observation.vehicle.velocity, *parent.at(reference.start)[2:])
    end = (np.array(requirement['position_m']), np.array(requirement['velocity_m_s']),
           np.zeros(3), np.zeros(3))
    original = Septic(start, end, requirement['guidance_duration_s'])
    assert reference.trajectory.duration == 1.
    assert reference.end-reference.start == pytest.approx(requirement['guidance_duration_s'])
    assert reference.contact_preview is None
    np.testing.assert_allclose(unblended.at(reference.start), start, atol=1e-10)
    np.testing.assert_allclose(unblended.at(reference.end), end, atol=1e-9)
    times = np.linspace(reference.start, reference.end, 401)
    old = np.asarray([original.sample(when-reference.start) for when in times]).transpose(1, 0, 2)
    np.testing.assert_allclose(unblended.samples(times)@reference.forward_axis,
                               old@reference.forward_axis, atol=1e-9, rtol=0.)
    for first, second in (reference.forward_segments, reference.vertical_segments):
        np.testing.assert_allclose(first.sample(first.duration), second.sample(0.), atol=1e-9)
    settled = np.linspace(reference.start+reference.trajectory.duration, reference.end, 51)
    np.testing.assert_allclose(unblended.samples(settled)[:, :, 1], 0., atol=1e-9)
    joins = reference.start+np.array([0., .005, .505, 1.-1e-8, 1., 1.+1e-8])
    times = np.r_[joins, reference.end]
    np.testing.assert_allclose(reference.samples(times).transpose(1, 0, 2),
                               [reference.at(when) for when in times], atol=1e-10)


def test_adjustment_screen_samples_complete_segmented_reference_at_control_dt():
    from rm27_non_rl.arrival_selection import guided_arrival
    from rm27_non_rl.asm2_guidance import adjustment_feasible

    observation, tracker, config, parent = _long_arrival_fixture()
    reference = guided_arrival(observation, tracker, config, parent, limit=1)[0][1]
    captured = []
    def demand(times, *args):
        captured.append(times.copy())
        return {'finite': True}
    tracker.reference_demand = demand
    assert adjustment_feasible(observation, reference, tracker, config, tracker.expected_activation)
    assert len(captured) == 1
    times = captured[0]
    assert times[0] == reference.start and times[-1] == reference.end
    assert np.max(np.diff(times)) <= tracker.dt+1e-12
    assert len(times) == int(np.ceil((reference.end-reference.start)/tracker.dt))+1
    assert reference.trajectory.duration < reference.end-reference.start


@pytest.mark.parametrize('limit', [0, 1, 2])
def test_guided_arrival_limits_generation_before_constructing_references(monkeypatch, limit):
    from rm27_non_rl import arrival_selection

    observation, tracker, config, parent = _long_arrival_fixture()
    generated = []
    original = arrival_selection.control.Reference
    def construct(*args, **kwargs):
        reference = original(*args, **kwargs)
        generated.append(reference)
        return reference
    monkeypatch.setattr(arrival_selection.control, 'Reference', construct)
    choices = arrival_selection.guided_arrival(observation, tracker, config, parent, limit=limit)
    assert len(choices) == len(generated) == limit
    assert len({row[2]['distance_m'] for row in choices}) == limit


@pytest.mark.parametrize('terminal_selected,overrun', [(False, False), (True, False), (False, True)])
@pytest.mark.parametrize('moving_rejection', ['dynamics', 'successor_support', 'supported'])
def test_renewal_preserves_terminal_opportunity_before_same_query_brake(monkeypatch, terminal_selected, overrun, moving_rejection):
    from dataclasses import replace
    from rm27_contact_physics.control import Septic
    from rm27_non_rl import arrival_selection, green_guidance as module
    from rm27_non_rl.asm2_guidance import parent_support

    gate = _HandoverGateSpy()
    guidance, observation, estimate, tracker = _gated_navigation(gate)
    now = 1.25
    observation = replace(observation, vehicle=replace(observation.vehicle, timestamp=now),
                          target=replace(observation.target, timestamp=now))
    for channel in estimate['channels'].values():
        channel.update(acquisition_s=now-.02, delivery_s=now-.01, represented_s=now)
    guidance.config['green_guidance'].update(allow_terminal=True, inverse_arrival=dict(
        guidance_duration_bounds_s=[.5, 8.], contracts=[dict(eligible=True,
            distance_m=distance, parameters=[.48, .11, -.04, 1.03]) for distance in (.38, .44, .50)]))
    guidance.config['green_guidance']['tracking_feedback'] = True
    guidance.tracking_started, guidance.next_tracking = True, now
    monkeypatch.setattr(arrival_selection, 'tracking_margin', lambda *args: dict(passed=False))
    def no_tracking_priority(*args):
        raise AssertionError('A due renewal must not be postponed by a tracking correction')
    monkeypatch.setattr(guidance, 'correct_tracking', no_tracking_priority)
    guidance.next_query = now
    wall = [10.]
    monkeypatch.setattr(module.time, 'perf_counter', lambda: wall[0])
    generated, validated, terminal_calls, brakes = [], [], [], []
    original_arrivals, original_approach = arrival_selection.guided_arrival, module.approach_reference
    original_feasible = module.adjustment_feasible
    def arrivals(*args, **kwargs):
        assert kwargs['limit'] == 2
        choices = original_arrivals(*args, **kwargs)
        if moving_rejection == 'successor_support':
            # These moving candidates pass the isolated dynamics seam below,
            # but must be rejected before it for lacking the next-query horizon.
            choices = [(score, replace(ref, trajectory=Septic(ref.at(ref.start),
                ref.at(ref.end), .65), aligned=0., forward_segments=None,
                vertical_segments=None), requirement) for score, ref, requirement in choices]
        generated.extend(row[1] for row in choices)
        return choices
    def approach(*args, kind, **kwargs):
        assert kind == 'BRAKE' and not brakes
        reference = original_approach(*args, kind=kind, **kwargs)
        brakes.append(reference)
        return reference
    def screen(observed, reference, *args):
        validated.append(reference)
        # Exercise the original brake dynamics/motor screen. Moving failures
        # isolate the scheduler; they do not establish physical infeasibility.
        return (original_feasible(observed, reference, *args) if reference is brakes[0]
                else moving_rejection in ('successor_support', 'supported'))
    def terminal(*args, wall_deadline, **kwargs):
        terminal_calls.append(wall_deadline)
        expected = ([brakes[0], *generated] if moving_rejection == 'dynamics' else
                    [brakes[0], generated[0]] if moving_rejection == 'supported' else [brakes[0]])
        assert validated == expected and len(generated) == 2
        if overrun:
            wall[0] = wall_deadline+.001
        return dict(candidates=[], decision='UNIT_SCHEDULER_ONLY'), brakes[0] if terminal_selected else None
    monkeypatch.setattr(arrival_selection, 'guided_arrival', arrivals)
    monkeypatch.setattr(module, 'approach_reference', approach)
    monkeypatch.setattr(module, 'adjustment_feasible', screen)
    monkeypatch.setattr(guidance, 'evaluate_terminal', terminal)
    previous = guidance.current
    returned, phase = guidance.update(observation, estimate, tracker, None)
    assert returned is previous and phase == 'GUIDANCE_MOVING'
    assert terminal_calls == [pytest.approx(10.03)]
    assert len(brakes) == 1 and len(generated) == 2
    assert len(validated) == (3 if moving_rejection == 'dynamics' else
                              2 if moving_rejection == 'supported' else 1)
    if moving_rejection == 'successor_support':
        rejected = [event for event in guidance.events if event.get('kind') == 'INVERSE_GUIDANCE']
        assert len(rejected) == 2
        assert all(event['reason'] == 'MOVING_SUCCESSOR_HORIZON_EXPIRED' for event in rejected)
    assert parent_support(previous, brakes[0].start, brakes[0].blend, brakes[0].blend_delay_s)['passed']
    if overrun:
        assert guidance.pending is None and not gate.prepared
        assert guidance.events[-1]['status'] == 'REJECTED'
        assert guidance.events[-1]['solve_wall_s'] > .03
    else:
        assert guidance.pending is not None
        expected_kind = ('TERMINAL' if terminal_selected else
                         'MOVING' if moving_rejection == 'supported' else 'BRAKE')
        assert guidance.pending.kind == expected_kind
        assert guidance.pending.reference is (generated[0] if expected_kind == 'MOVING' else brakes[0])
        assert len(gate.prepared) == 1
        assert guidance.pending.reference.start+brakes[0].blend+brakes[0].blend_delay_s <= previous.end
        if expected_kind == 'BRAKE':
            np.testing.assert_allclose(brakes[0].at(brakes[0].end)[1], 0., atol=1e-10)
            assert guidance.pending_navigation_valid_until == brakes[0].end
            apply = brakes[0].start
            predicted = guidance.prediction
            observation = replace(observation, vehicle=predicted,
                                  target=replace(observation.target, timestamp=apply))
            for channel in estimate['channels'].values():
                channel.update(acquisition_s=apply-.02, delivery_s=apply-.01, represented_s=apply)
            returned, phase = guidance.update(observation, estimate, tracker, None)
            assert returned is brakes[0] and phase == 'GUIDANCE_BRAKE'
            assert guidance.pending is None and len(gate.authorized) == 1
            assert guidance.events[-1]['status'] == 'APPLIED'


@pytest.mark.parametrize('now,next_query,end,expected_query,passed', [
    (4.345, 4.545, 5.081368970489843, 4.545, False),
    (4.345, 4.545, 5.210, 4.545, True),
    (4.345, 4.545, 5.209, 4.545, False),
    (1.001, 1.201, 1.870, 1.205, True),
    (1.001, 1.201, 1.869, 1.205, False),
    (1.001, 1.201, 4.000, 3.135, True),
])
def test_moving_support_uses_actual_schedule_full_grid_solve_and_blend(now, next_query, end, expected_query, passed):
    from types import SimpleNamespace
    from rm27_non_rl.green_guidance import GreenGuidance

    _, _, _, _, config, settings = handover_fixture()
    config['green_guidance'] = dict(search=settings)
    guidance = GreenGuidance(config, None, [1., 0., 1.2])
    reference = SimpleNamespace(start=now+.06, end=end, previous=None)
    support = guidance.moving_support(reference, now, next_query=next_query)
    assert support['passed'] is passed
    assert support['next_query_s'] == pytest.approx(expected_query)
    assert support['solve_budget_s'] == .03
    assert support['solve_complete_by_s'] == pytest.approx(expected_query+.03)
    assert support['application_s'] == pytest.approx(expected_query+.16)
    assert support['required_until_s'] == pytest.approx(expected_query+.16+.5+.005)
    assert support['margin_s'] == pytest.approx(end-support['required_until_s'])


def test_moving_support_rejects_unschedulable_solve_and_active_ancestor_without_sampling():
    from types import SimpleNamespace
    from rm27_non_rl.green_guidance import GreenGuidance

    _, _, _, _, config, settings = handover_fixture()
    config['green_guidance'] = dict(search=settings)
    guidance = GreenGuidance(config, None, [1., 0., 1.2])
    def forbidden(*args):
        raise AssertionError('Horizon admission must not evaluate a reference')
    ancestor = SimpleNamespace(start=0., end=1., at=forbidden)
    reference = SimpleNamespace(start=.6, end=2., previous=ancestor,
        blend=.5, blend_delay_s=.005, at=forbidden)
    support = guidance.moving_support(reference, .8, next_query=1.)
    assert not support['passed']
    assert support['parent_support']['reason'] == 'PARENT_ANCESTOR_SUPPORT_EXPIRED'
    config['plan_wall_deadline_s'] = .061
    support = guidance.moving_support(SimpleNamespace(start=.6, end=4., previous=None),
                                      .8, next_query=1.)
    assert not support['passed'] and support['reason'] == 'MOVING_SOLVE_WINDOW_EXCEEDS_LEAD'


def test_pending_moving_rechecks_future_support_before_authority_adoption(monkeypatch):
    from rm27_non_rl import green_guidance as module
    from rm27_non_rl.asm2_guidance import PendingPlan

    gate = _HandoverGateSpy()
    guidance, observation, estimate, tracker = _gated_navigation(gate)
    original = guidance.current
    guidance.prediction = observation.vehicle
    guidance.pending = PendingPlan(original, 'MOVING', 1, 0, estimate['epoch_id'],
        .94, .93, .94, 1.005)
    guidance.next_query = 1.4  # Later than the query-time reservation; cannot reuse it.
    monkeypatch.setattr(module, 'continuous', lambda *args: True)
    returned, phase = guidance.update(observation, estimate, tracker, None)
    assert returned is original and phase == 'GUIDANCE_MOVING'
    assert guidance.identity == 0 and not gate.authorized
    assert guidance.events[-1]['status'] == 'REJECTED'
    assert guidance.events[-1]['reason'] == 'MOVING_SUCCESSOR_HORIZON_EXPIRED'


@pytest.mark.parametrize('terminal_selected,overrun', [(False, False), (True, False), (False, True)])
def test_short_tracking_correction_keeps_same_query_terminal_before_brake(monkeypatch, terminal_selected, overrun):
    from dataclasses import replace
    from rm27_contact_physics.control import Septic
    from rm27_non_rl import arrival_selection, green_guidance as module

    gate = _HandoverGateSpy()
    guidance, observation, estimate, tracker = _gated_navigation(gate)
    now = 1.2
    observation = replace(observation, vehicle=replace(observation.vehicle, timestamp=now),
                          target=replace(observation.target, timestamp=now))
    for channel in estimate['channels'].values():
        channel.update(acquisition_s=now-.02, delivery_s=now-.01, represented_s=now)
    guidance.config['green_guidance']['allow_terminal'] = True
    wall = [10.]
    monkeypatch.setattr(module.time, 'perf_counter', lambda: wall[0])
    generated, terminal_calls = [], []
    def correction(observed, supplied_tracker, config, previous, *, brake):
        ref = module.approach_reference(observed, supplied_tracker, config,
            guidance.marker, previous, kind='BRAKE' if brake else 'APPROACH')
        if not brake:
            ref = replace(ref, trajectory=Septic(ref.at(ref.start), ref.at(ref.end), .65))
        generated.append(('BRAKE' if brake else 'MOVING', ref))
        return ref
    def terminal(observed, supplied_estimate, supplied_tracker, geometry, held, *, wall_deadline):
        terminal_calls.append(wall_deadline)
        if overrun:
            wall[0] = wall_deadline+.001
        if terminal_selected:
            from rm27_non_rl.state_handover import opportunities
            predicted = opportunities(observed, supplied_estimate, guidance.current,
                supplied_tracker, held, guidance.config, guidance.config['green_guidance']['search'])[0]
            selected = module.approach_reference(predicted.observation, supplied_tracker,
                guidance.config, guidance.marker, guidance.current, kind='BRAKE')
        else:
            selected = None
        return dict(candidates=[], decision='UNIT_SCHEDULER_ONLY'), selected
    monkeypatch.setattr(arrival_selection, 'correction_reference', correction)
    monkeypatch.setattr(guidance, 'evaluate_terminal', terminal)
    guidance.correct_tracking(observation, estimate, tracker, dict(passed=False))
    assert terminal_calls == [pytest.approx(10.03)]
    assert guidance.events[0]['reason'] == 'MOVING_SUCCESSOR_HORIZON_EXPIRED'
    assert guidance.next_query == pytest.approx(now+.2)
    if overrun:
        assert guidance.pending is None and not gate.prepared
        assert [kind for kind, _ in generated] == ['MOVING']
    else:
        assert guidance.pending is not None
        assert guidance.pending.kind == ('TERMINAL' if terminal_selected else 'BRAKE')
        assert len(gate.prepared) == 1
        assert [kind for kind, _ in generated] == (['MOVING'] if terminal_selected else ['MOVING', 'BRAKE'])


def test_initial_navigation_skips_dynamic_candidate_without_successor_time(monkeypatch):
    from dataclasses import replace
    from types import SimpleNamespace
    from rm27_contact_physics.control import Septic
    from rm27_non_rl import green_guidance as module, arrival_selection
    observation, estimate, reference, tracker, config, search = handover_fixture()
    config['green_guidance'] = dict(inverse_arrival={'contracts': []}, search=search)
    short = replace(reference, trajectory=Septic(reference.at(reference.start),
        reference.at(reference.end), .8))
    viable = replace(reference, trajectory=Septic(reference.at(reference.start),
        reference.at(reference.end), 1.1))
    monkeypatch.setattr(arrival_selection, 'guided_arrival', lambda *a:
        [(0., short, {'id': 'too_short'}), (1., viable, {'id': 'complete_support'})])
    monkeypatch.setattr(module, 'adjustment_feasible', lambda *a: True)
    checked = []
    def scene(ref, *args):
        checked.append(ref)
        return True, None
    guidance = module.GreenGuidance(config, SimpleNamespace(check=scene), [1.,0.,1.2])
    assert not guidance.moving_support(short, 1., next_query=1.2)['passed']
    assert guidance.moving_support(viable, 1., next_query=1.2)['passed']
    selected, phase = guidance.update(observation, estimate, tracker, None)
    assert selected is viable and phase == 'GUIDANCE_MOVING'
    assert guidance.arrival_requirement == {'id': 'complete_support'}
    assert checked == [viable]
