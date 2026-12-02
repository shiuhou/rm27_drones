"""Behavioral checks for the isolated, full-blend attitude objective."""
import importlib.util
from pathlib import Path
from dataclasses import replace
from types import SimpleNamespace
import numpy as np
import pytest
from rm27_contact_physics.control import Septic
from rm27_non_rl.asm2_contact_control import Reference

PATH=Path(__file__).resolve().parents[1]/'.agents/runs/n1_b_blended_attitude_01/candidate.py'
if not PATH.exists():pytest.skip('Local experiment absent',allow_module_level=True)
spec=importlib.util.spec_from_file_location('test_blended_objective',PATH)
candidate=importlib.util.module_from_spec(spec);spec.loader.exec_module(candidate)

def fixture():
    start=tuple(np.array(x,float) for x in ([0,0,1],[.3,0,0],[0,0,0],[0,0,0]))
    end=tuple(np.array(x,float) for x in ([.36,0,1],[.3,0,0],[0,0,0],[0,0,0]))
    ref=Reference(Septic(start,end,1.2),0.)
    tracker=SimpleNamespace(inertia=np.array([.001,.002,.003]),mass=.142,inverse_mixer=np.eye(4))
    return ref,start,end,tracker

def test_objective_penalizes_internal_oscillation_with_identical_endpoints():
    ref,start,end,tracker=fixture();t=np.linspace(0,1.2,241)
    family=candidate.prior.knots.KnotFamily(ref,start,end,[-1,0,0],{'forward_braking_s':.3})
    straight=candidate.cost_terms(ref.samples(t),t,tracker)
    bent=candidate.cost_terms(family.make([.2,-.3,.1,0.,.1,0.,0.,0.]).samples(t),t,tracker)
    assert np.all(bent>straight)
    np.testing.assert_allclose(family.make(np.ones(8)*.1).at(1.2),end,atol=1e-8)

def test_cost_observes_blend_cross_terms_not_only_raw_terminal():
    ref,start,end,tracker=fixture();t=np.linspace(0,1.2,241)
    shifted=list(end);shifted[0]=end[0]+[.05,0,0]
    parent=Reference(Septic(start,tuple(shifted),1.2),0.)
    blended=replace(ref,previous=parent,blend=.5,blend_delay_s=.005)
    raw=candidate.cost_terms(ref.samples(t),t,tracker)
    whole=candidate.cost_terms(blended.samples(t),t,tracker)
    assert whole[1]>raw[1]+.01
    assert whole[2]>raw[2]+.01
    # The actual blend is differentiated, not a weighted sum of accelerations.
    at=.2;h=1e-5
    acceleration=(blended.at(at+h)[1]-blended.at(at-h)[1])/(2*h)
    np.testing.assert_allclose(acceleration,blended.at(at)[2],atol=1e-6)

def test_nominal_motor_proxy_includes_gyroscopic_torque():
    ref,_,_,tracker=fixture();t=np.linspace(0,1.2,241)
    p,v,a,j=ref.samples(t);a[:,0]=np.sin(t*3);a[:,1]=.4*np.cos(t*4)
    j[:,0]=3*np.cos(t*3);j[:,1]=-1.6*np.sin(t*4)
    r,w,alpha,rotor=candidate.demand_series((p,v,a,j),t,tracker)
    body_w=np.einsum('nji,nj->ni',r[:-1],w[:-1])
    body_a=np.einsum('nji,nj->ni',r[:-1],alpha)
    expected=tracker.inertia*body_a+np.cross(body_w,tracker.inertia*body_w)
    np.testing.assert_allclose(rotor[:,1:],expected,atol=1e-12)
    assert np.max(abs(np.cross(body_w,tracker.inertia*body_w)))>1e-8

# Direct-splice continuation is the follow-up experiment in the same behavior
# group; the failed cost-only experiment above remains frozen evidence.
DIRECT_PATH=PATH.parent.with_name('n1_b_direct_splice_01')/'candidate.py'
if DIRECT_PATH.exists():
    ds=importlib.util.spec_from_file_location('test_parent_continuation',DIRECT_PATH)
    direct=importlib.util.module_from_spec(ds);ds.loader.exec_module(direct)


def direct_fixture():
    ref,start,end,tracker=fixture()
    parent=Reference(Septic(start,end,2.),0.)
    displaced=list(start);displaced[0]=start[0]+[.01,.02,.01]
    displaced[1]=start[1]+[-.02,.01,0.]
    raw=Reference(Septic(tuple(displaced),end,1.2),0.,previous=parent,blend=.5,blend_delay_s=.005)
    cfg=dict(forward_braking_s=.3)
    family=candidate.prior.knots.KnotFamily(raw,tuple(displaced),end,[-1,0,0],cfg)
    archived=family.make(np.zeros(8))
    base,new_start,new_end,warm=direct.continuation(archived,parent,[-1,0,0],cfg,.005)
    result=direct.prior.knots.KnotFamily(base,new_start,new_end,[-1,0,0],cfg).make(warm)
    return archived,parent,result,new_start,new_end,warm,cfg


def test_direct_continuation_corrects_raw_boundary_and_preserves_absolute_knot():
    archived,parent,result,start,end,warm,cfg=direct_fixture()
    raw=replace(result,previous=None)
    np.testing.assert_allclose(raw.at(result.start),parent.at(result.start),atol=1e-10)
    assert not np.allclose(replace(archived,previous=None).at(0),parent.at(0))
    np.testing.assert_allclose(result.at(result.end),archived.at(archived.end),atol=1e-8)
    for name in ('forward_segments','vertical_segments'):
        before=getattr(archived,name)[0];after=getattr(result,name)[0]
        np.testing.assert_allclose(after.sample(after.duration),before.sample(before.duration),atol=1e-8)
    assert result.previous is parent
    assert result.blend==result.blend_delay_s==.005


def test_short_guard_preserves_next_tick_lookahead_and_not_a_long_blend():
    _,parent,result,*_=direct_fixture()
    for at in (0.,.005):
        np.testing.assert_allclose(result.at(at),parent.at(at),atol=1e-12)
    at=.011
    np.testing.assert_allclose(result.at(at),replace(result,previous=None).at(at),atol=1e-12)
    family=direct.prior.knots.KnotFamily(result,*direct_fixture()[3:5],[-1,0,0],direct_fixture()[-1])
    times=direct.constraint_times(result,family,dict(sample_dt_s=.005,end_tail_window_s=.06,end_tail_dense_dt_s=.001))
    for boundary in (.005,.010):
        for offset in (-.00001,0,.00001):
            assert np.any(abs(times-boundary-offset)<1e-10)


def test_direct_splice_real_tracker_command_is_continuous_including_feedforward():
    import json
    from rm27_non_rl import asm2_contact_control as ctrl
    from rm27_contact_physics.model import VehicleEstimate
    _,parent,result,*_=direct_fixture()
    root=PATH.parents[5]
    cfg=json.loads((PATH.parent.with_name('n1_b_terminal_admission_cost_01')/'native/config.json').read_text())
    aircraft=root/'components/rm27_sim'/cfg['aircraft']
    metadata=json.loads((aircraft.parent/json.loads(aircraft.read_text())['plant_metadata']).read_text())
    p,v,a,j=parent.at(0.);rot,rate=ctrl._reference_attitude_and_rate(a,j)
    state=VehicleEstimate(p,v,rot,rot.T@rate,0.,'SYNTHETIC_UNIT_TEST')
    first=ctrl.ApproachTracker(metadata,cfg);second=ctrl.ApproachTracker(metadata,cfg)
    first_action,first_motor,_=first.command(state,parent,0.)
    second_action,second_motor,_=second.command(state,result,0.)
    np.testing.assert_allclose(first_motor,second_motor,atol=1e-12)
    np.testing.assert_allclose(first_action.body_rates_flu_rad_s,second_action.body_rates_flu_rad_s,atol=1e-12)

PREFIX_PATH=DIRECT_PATH.with_name('direct_prefix.py')
if PREFIX_PATH.exists():
    import sys
    ps=importlib.util.spec_from_file_location('test_direct_prefix_reference',PREFIX_PATH)
    prefix_module=importlib.util.module_from_spec(ps);sys.modules[ps.name]=prefix_module;ps.loader.exec_module(prefix_module)


def prefix_fixture():
    archived,parent,_,_,_,_,cfg=direct_fixture()
    family=prefix_module.PrefixFamily(archived,parent,[-1,0,0],cfg,.005)
    return archived,parent,family,family.make(family.initial)


def test_parent_prefix_is_c3_at_departure_and_affine_in_existing_eight_knots():
    archived,parent,family,result=prefix_fixture()
    at=result.motion.start
    np.testing.assert_allclose(result.motion.at(at),parent.at(at),atol=1e-8)
    np.testing.assert_allclose(result.at(result.end),archived.at(archived.end),atol=1e-8)
    times=np.unique(np.r_[np.linspace(0,1.2,241),at,at-1e-5,at+1e-5])
    base,basis=family.affine(times);x=np.array([.1,-.2,.1,0.,-.1,.2,0.,.1])
    np.testing.assert_allclose(base+basis@x,family.make(x).samples(times),atol=2e-8)
    assert result.blend==0.
    for t in (0.,.002,.005):np.testing.assert_allclose(result.at(t),parent.at(t),atol=1e-12)


def test_prefix_serialization_roundtrip_represents_actual_curve():
    _,_,_,result=prefix_fixture()
    import json
    from rm27_exchange.non_rl_navigation import reference_content
    sys.path.insert(0,str(PATH.parent.with_name('asm2_handover')))
    from inverse_results import reference_history
    def restore_reference(item):
        chain=[]
        def visit(ref):
            if ref.get('previous'):visit(ref['previous'])
            chain.append(dict(time_s=ref['start_s'],adopted_reference=ref))
        visit(item)
        return reference_history(chain,item['start_s'])
    record=json.loads(json.dumps(prefix_module.content(result)))
    restored=prefix_module.restore(record,restore_reference)
    times=np.linspace(0,1.2,1201)
    np.testing.assert_allclose(restored.samples(times),result.samples(times),atol=1e-10)
    # Generic serialization alone would lose the prefix; local type is explicit.
    assert record['kind']=='LOCAL_PARENT_PREFIX_C3_REFERENCE'


def test_unprefixed_math_view_does_not_break_passive_evaluator():
    _,_,_,result=prefix_fixture()
    times=np.linspace(0,1.2,241)
    raw=replace(result,previous=None)
    np.testing.assert_allclose(raw.samples(times),result.motion.samples(times),atol=1e-12)
