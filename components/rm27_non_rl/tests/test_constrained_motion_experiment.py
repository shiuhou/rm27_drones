"""Numerical behavior of the isolated offline constrained-knot experiment."""
from dataclasses import replace
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from rm27_contact_physics.control import Septic
from rm27_non_rl.asm2_contact_control import Reference

PATH=Path(__file__).resolve().parents[1]/'.agents/runs/n1_b_constrained_motion_01/candidate.py'
if not PATH.exists():pytest.skip('Local experiment source absent',allow_module_level=True)
SPEC=importlib.util.spec_from_file_location('constrained_motion_experiment',PATH)
candidate=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(candidate)


def fixture():
    start=tuple(np.array(x,dtype=float) for x in ([0,0,1],[.3,0,0],[0,0,0],[0,0,0]))
    end=tuple(np.array(x,dtype=float) for x in ([.36,0,1],[.3,0,0],[0,0,0],[0,0,0]))
    ref=Reference(Septic(start,end,1.2),0.)
    cfg=dict(forward_braking_s=.3,maximum_speed_m_s=.95,
             flight_box_relative_m=[[-1,-1,0],[1,1,2]])
    target=SimpleNamespace(position=np.zeros(3))
    return ref,start,end,cfg,target


def test_affine_model_includes_parent_blend_and_actual_derivatives():
    ref,start,end,cfg,_=fixture()
    parent=Reference(Septic(start,end,2.),0.)
    ref=replace(ref,previous=parent,blend=.5,blend_delay_s=.005)
    family=candidate.KnotFamily(ref,start,end,[-1,0,0],cfg)
    times=np.linspace(0,1.2,241);base,basis=family.affine(times)
    x=np.array([.1,-.2,.3,-.4,-.1,.2,-.3,.4])
    np.testing.assert_allclose(family.make(x).samples(times),base+basis@x,atol=2e-8)
    np.testing.assert_allclose(family.make(x).at(0),parent.at(0),atol=1e-12)


def test_knot_and_endpoint_position_velocity_acceleration_jerk_continuity():
    ref,start,end,cfg,_=fixture()
    family=candidate.KnotFamily(ref,start,end,[-1,0,0],cfg)
    out=family.make(np.array([.1,-.2,.3,-.4,-.1,.2,-.3,.4]))
    np.testing.assert_allclose(out.at(0),start,atol=1e-10)
    np.testing.assert_allclose(out.at(1.2),end,atol=2e-8)
    for first,second in (out.forward_segments,out.vertical_segments):
        np.testing.assert_allclose(first.sample(first.duration),second.sample(0),atol=2e-8)


def test_feasible_moving_reference_solves_without_diagnostic_relaxation():
    ref,start,end,cfg,target=fixture()
    out,receipt=candidate.solve(ref,start,end,[-1,0,0],cfg,target)
    assert out is not None
    assert len(receipt['passes'])==1 and receipt['passes'][0]['strict_original_shape_rules']
    p,v,a,j=out.samples(np.linspace(0,1.2,1201))
    np.testing.assert_allclose(v[:,0],.3,atol=2e-5)
    assert np.max(a[:,0])<=.010


def test_fixed_parent_acceleration_is_explicitly_incompatible_not_silent_pass():
    ref,start,end,cfg,target=fixture()
    # A fixed inherited acceleration at the splice cannot be altered by a knot.
    start=(start[0],start[1],np.array([.2,0.,0.]),start[3])
    ref=Reference(Septic(start,end,1.2),0.)
    _,receipt=candidate.solve(ref,start,end,[-1,0,0],cfg,target)
    first=receipt['passes'][0]
    assert first['status']=='FIXED_BOUNDARY_INFEASIBLE'
    assert any(x['constraint']=='FORWARD_ACCELERATION' and x['deficit']>.18
               for x in first['fixed_boundary_conflicts'])
    assert receipt['qualification']=='UNVALIDATED_REFERENCE_REQUIRES_ALL_ORIGINAL_CHECKS'


def test_aligned_tail_may_reverse_without_becoming_early_backward_flight():
    ref,start,end,cfg,target=fixture()
    end=(end[0],np.array([.1,0.,0.]),np.array([-4.,0.,0.]),end[3])
    ref=Reference(Septic(start,end,1.2),0.,aligned=.04)
    family=candidate.KnotFamily(ref,start,end,[-1,0,0],cfg)
    times=np.array([0.,1.2,1.24]);base,basis=family.affine(times)
    a,b,labels,floor=candidate.constraint_rows(base,basis,times,family,target,cfg,False)
    assert labels.count('MOVING_APPROACH')==2
    assert base[1,-1,0]<0 and floor==.1


def coordinated_module():
    path=PATH.parent.with_name('n1_b_terminal_coordination_01')/'coordinated.py'
    if not path.exists():pytest.skip('Local coordination experiment absent')
    spec=importlib.util.spec_from_file_location('terminal_coordination',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def coordination_fixture():
    t=np.linspace(0,1,11)
    samples=np.zeros((4,len(t),3));samples[0,:,2]=.103;samples[1,:,0]=.1
    geo=SimpleNamespace(pads=np.array([[-.05,0.,-.1],[.05,0.,-.1]]),
        airframe=np.array([[0.,0.,0.]]),halfwidth=np.array([.2,.2]))
    target=SimpleNamespace(position=np.zeros(3))
    tracker=SimpleNamespace(rate_limit=5.7,rate_gain=17.)
    cfg=dict(maximum_speed_m_s=.95,maximum_tilt_deg=46.,contact_attitude_error_deg=5.,
        contact_max_normal_speed_m_s=.4,contact_max_tangent_speed_m_s=.25,
        contact_planning=dict(contact_lead_clearance_m=.005,surface_alignment=dict(
            full_surface_lead_s=.02,maximum_gap_span_m=.00005)))
    return samples,t,geo,target,np.eye(3),tracker,cfg


def test_contact_point_rotation_not_mistaken_for_com_velocity():
    module=coordinated_module();s,t,g,target,frame,tracker,cfg=coordination_fixture()
    s[3,:,0]=9.81*2.  # upright instantaneous frame, world omega_y=2 rad/s
    k=module.kinematics(s,g,target,frame)
    np.testing.assert_allclose(k['omega'],np.tile([0.,2.,0.],(len(t),1)),atol=1e-12)
    np.testing.assert_allclose(k['velocity'][:,:,0],-.1,atol=1e-12)
    np.testing.assert_allclose(k['velocity'],s[1,:,None,:]+k['rotational'],atol=1e-12)
    np.testing.assert_allclose(k['velocity'][:,:,2],np.tile([.1,-.1],(len(t),1)))


def test_near_constraints_follow_geometry_not_fixed_time_and_keep_fixed_dimension():
    module=coordinated_module();s,t,g,target,frame,tracker,cfg=coordination_fixture()
    s[1,:,0]=.3
    near=module.margins(s,t,g,target,frame,tracker,cfg)
    assert near['tangent'].min()<0
    far=s.copy();far[0,:,2]=.2
    distant=module.margins(far,t,g,target,frame,tracker,cfg)
    assert distant['tangent'].min()>0
    hit=s.copy();hit[0,-1,2]=.099
    crossing=module.margins(hit,t,g,target,frame,tracker,cfg)
    assert near.keys()==distant.keys()==crossing.keys()
    assert sum(map(len,near.values()))==sum(map(len,crossing.values()))
    assert near['crossing'][0]<0 and crossing['crossing'][0]>0


def test_angular_acceleration_constraint_catches_short_attitude_transition():
    module=coordinated_module();s,t,g,target,frame,tracker,cfg=coordination_fixture()
    good=module.margins(s,t,g,target,frame,tracker,cfg)
    assert good['alpha'].min()>0
    s[3,-1,0]=9.81*10.
    bad=module.margins(s,t,g,target,frame,tracker,cfg)
    assert bad['alpha'].min()<0 and bad['rate'].min()<0


def surface_release_module():
    path=PATH.parent.with_name('n1_b_surface_release_01')/'candidate.py'
    if not path.exists():pytest.skip('Local surface/release experiment absent')
    spec=importlib.util.spec_from_file_location('surface_release_experiment',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def test_release_fractional_preview_waits_for_next_actual_control_tick():
    module=surface_release_module()
    cfg=dict(control_dt_s=.005,scheduled_release_reference='time_s',scheduled_release_offset_s=0.)
    preview=dict(time_s=6.6150155763,earliest_window_s=6.54)
    schedule=module.release_schedule(preview,cfg,dict(motor_time_constant_s=[.04]*4))
    assert schedule['command_tick_s']==pytest.approx(6.62)
    assert module.first_control_tick(6.615,.005)==pytest.approx(6.615)
    assert schedule['reference_owned_before_s']==schedule['recovery_owned_from_s']
    assert 'NOT_DETECTED_CONTACT' in schedule['source']


def test_missing_preview_cannot_fabricate_release_and_clock_switch_is_explicit():
    module=surface_release_module()
    cfg=dict(control_dt_s=.005,scheduled_release_reference='earliest_window_s',scheduled_release_offset_s=.003,
        separation_motor_lead=True)
    assert module.release_schedule(None,cfg,{})['status']=='UNAVAILABLE_NO_QUALIFIED_PREVIEW'
    schedule=module.release_schedule(dict(time_s=1.1,earliest_window_s=1.04),cfg,dict(motor_time_constant_s=[.04]*4))
    assert schedule['effective_s']==pytest.approx(1.043)
    assert schedule['command_tick_s']==pytest.approx(1.005)
    with pytest.raises(ValueError):module.release_schedule(dict(time_s=1.),dict(cfg,scheduled_release_offset_s=-.01),{})


def test_axis_center_metric_is_independent_of_bottom_parallelism():
    module=surface_release_module()
    start=tuple(np.asarray(x,float) for x in ([0.,0.,.2],[0.,0.,-.1],[0.,0.,0.],[0.,0.,0.]))
    end=(np.array([0.,0.,0.]),*start[1:]);ref=Reference(Septic(start,end,2.),0.)
    pads=np.array([[-.05,-.05,-.1],[.05,.05,-.1]])
    geo=SimpleNamespace(pads=pads,airframe=np.array([[0.,0.,0.]]),halfwidth=np.array([.2,.2]),
        terminal=lambda *a:(None,None,None,np.eye(3)))
    centered=module.surface_metrics(ref,geo,SimpleNamespace(position=np.zeros(3)),{})
    offset=module.surface_metrics(ref,geo,SimpleNamespace(position=np.array([.01,0.,0.])),{})
    assert centered['axis_offset_m']<1e-10 and offset['axis_offset_m']==pytest.approx(.01)
    assert centered['axis_parallel_error_deg']==offset['axis_parallel_error_deg']==0.
    assert centered['bottom_gap_span_m']==offset['bottom_gap_span_m']==0.
    assert centered['physical_contact']==offset['physical_contact']=='NOT_RUN'


def test_nominal_recovery_switch_uses_original_controller_without_mutating_history():
    import json
    from rm27_contact_physics.model import VehicleEstimate,TargetState
    from rm27_non_rl.asm2_contact_control import ApproachTracker,Observation
    module=surface_release_module();root=PATH.parents[5]
    cfg=json.loads((root/'components/rm27_non_rl/.agents/runs/n1_b_state_feedback_01/dev01/config.json').read_text())
    sim=root/'components/rm27_sim';registry=sim/cfg['aircraft']
    meta=json.loads((registry.parent/json.loads(registry.read_text())['plant_metadata']).read_text())
    tracker=ApproachTracker(meta,cfg);activation=tracker.expected_activation.copy()
    ref,start,end,_,_=fixture()
    state=VehicleEstimate(start[0],start[1],np.eye(3),np.zeros(3),0.,'SENSOR_ESTIMATE')
    normal=np.array([-.5,0.,np.sqrt(.75)])
    target=TargetState(np.array([1.,0.,1.]),normal,np.zeros((3,3)),0.,source='REGISTERED_STATIC_MAP')
    geo=SimpleNamespace(pads=np.array([[0.,0.,-.04]]),airframe=np.array([[.03,0.,0.]]))
    schedule=module.release_schedule(dict(time_s=.1),cfg,meta)
    result=module.nominal_switch_probe(ref,Observation(state,target),tracker,activation,geo,cfg,meta,schedule)
    assert result['status']=='ONE_STEP_MODEL_ONLY'
    assert result['state_source']=='NOMINAL_REFERENCE_MODEL_NOT_SENSOR_STATE'
    assert np.isfinite(result['collective_jump_N'])
    np.testing.assert_array_equal(tracker.expected_activation,activation)
    assert result['separation']==result['stable_hold']=='NOT_RUN'
