"""State-conditioned boundary, budget, feedback and immutable-prefix contracts."""
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from rm27_contact_physics.control import Septic
from rm27_non_rl.asm2_contact_control import Reference, _profile_boundary
from rm27_non_rl import state_conditioned as sc
from test_asm2_contact import handover_fixture, _long_arrival_fixture


def setup():
    obs,est,parent,tracker,cfg,search=handover_fixture()
    cfg.update(contact_alignment_s=.04,forward_braking_s=.33,braking_forward_waypoint=[0.,.01,0.,0.],
        contact_plane_error_m=.005,contact_planning=dict(surface_alignment=dict(center_slope_offset_m=-.008)),
        release_profiles=[dict(id=f'offset_{x}',surface_alignment=dict(center_slope_offset_m=x)) for x in (-.008,-.006)],
        green_guidance=dict(state_conditioned=True,search=search,
            inverse_arrival=dict(duration_bounds_s=[.85,1.6],contracts=[dict(eligible=True,
                distance_m=x,parameters=[.48,.11,-.04,1.03],independent=dict(footprint_reserve=dict(
                    axis_reserve_m=[.004,.004],horizon_s=.04))) for x in (.38,.44,.5)])))
    est['state_time_s']=1.
    geo=SimpleNamespace(terminal=lambda target,config:(np.array([.9,0.,1.]),
        np.array([.1,0.,0.]),np.array([0.,0.,0.]),np.eye(3)))
    return obs,est,parent,tracker,cfg,geo


def test_actual_boundary_changes_with_estimate_and_keeps_parent_derivatives():
    obs,_,parent,_,cfg,geo=setup()
    original=_profile_boundary(obs,cfg,geo,parent)
    changed=_profile_boundary(replace(obs,vehicle=replace(obs.vehicle,
        position=obs.vehicle.position+[.01,.002,0.],velocity=obs.vehicle.velocity+[.02,0.,0.])),cfg,geo,parent)
    np.testing.assert_allclose(changed[0][0]-original[0][0],[.01,.002,0.])
    np.testing.assert_allclose(changed[0][1]-original[0][1],[.02,0.,0.])
    np.testing.assert_allclose(changed[0][2:],parent.at(obs.vehicle.timestamp)[2:])
    legacy=deepcopy(cfg);legacy['green_guidance']['state_conditioned']=False
    np.testing.assert_allclose(_profile_boundary(obs,legacy,geo,parent)[0][:2],parent.at(1.)[:2])


def test_descriptors_bounded_and_state_changes_duration_and_motor_forecast():
    obs,est,parent,tracker,cfg,geo=setup()
    states,choices,unused=sc.descriptors(obs,est,parent,tracker,np.ones(4),geo,cfg)
    assert 0<len(choices)<=9
    assert all(.85<=c['duration_s']<=1.6 for c in choices)
    assert all(c['center_offset_m'] in (-.008,-.006) for c in choices)
    assert len({c['identity'] for c in choices+unused})==len(choices+unused)
    changed=replace(obs,vehicle=replace(obs.vehicle,velocity=np.array([.7,0.,0.])))
    other,updated,_=sc.descriptors(changed,est,parent,tracker,np.ones(4)*.5,geo,cfg)
    assert choices!=updated
    np.testing.assert_allclose(other[0].activation,np.ones(4)*.5)
    assert not np.array_equal(states[0].observation.vehicle.velocity,other[0].observation.vehicle.velocity)


def test_local_alignment_choices_use_same_state_and_original_total_candidate_bound():
    obs,est,parent,tracker,cfg,geo=setup()
    cfg['green_guidance']['contact_feedback']=dict(enabled=True,
        execution='LOCAL_SENSOR_ESTIMATED_CONTACT',alignment_candidates_s=[.06,.04])
    cfg['flight_box_relative_m']=[[-2.,-2.,-2.],[2.,2.,2.]]
    original_alignment=cfg['contact_alignment_s']
    _,choices,unused=sc.descriptors(obs,est,parent,tracker,np.ones(4),geo,cfg)
    assert len(choices)<=9 and len({c['identity'] for c in choices+unused})==len(choices+unused)
    assert choices[0]['alignment_s']==.06
    alternate=next(c for c in choices if c['alignment_s']==.04)
    preferred=next(c for c in choices if c['alignment_s']==.06 and
        (c['opportunity'],c['duration_s'])==(alternate['opportunity'],alternate['duration_s']))
    assert choices.index(preferred)<choices.index(alternate)
    assert sc.parameters_for(cfg,-.008,1.2,.04)['contact_alignment_s']==.04
    assert cfg['contact_alignment_s']==original_alignment
    low=np.asarray(cfg['flight_box_relative_m'])[0]+obs.target.position
    outside=replace(obs,vehicle=replace(obs.vehicle,position=low-1.))
    _,outside_choices,_=sc.descriptors(outside,est,parent,tracker,np.ones(4),geo,cfg)
    assert all('alignment_s' not in c for c in outside_choices)


@pytest.mark.parametrize('alignments',[[.04,.04],[float('nan')],[False],[],[.02,.04,.06]])
def test_local_alignment_choices_reject_invalid_scope_or_values(alignments):
    obs,est,parent,tracker,cfg,geo=setup()
    cfg['green_guidance']['contact_feedback']=dict(enabled=True,
        execution='LOCAL_SENSOR_ESTIMATED_CONTACT',alignment_candidates_s=alignments)
    with pytest.raises(ValueError,match='INVALID_LOCAL_ALIGNMENT'):
        sc.descriptors(obs,est,parent,tracker,np.ones(4),geo,cfg)
    cfg['green_guidance']['contact_feedback'].update(execution=None,alignment_candidates_s=[.06,.04])
    with pytest.raises(ValueError,match='INVALID_LOCAL_ALIGNMENT'):
        sc.descriptors(obs,est,parent,tracker,np.ones(4),geo,cfg)


@pytest.mark.parametrize('fault',['truth','future','epoch'])
def test_state_conditioned_rejects_unavailable_inputs_before_generating(fault):
    obs,est,parent,tracker,cfg,geo=setup()
    if fault=='truth':obs=replace(obs,vehicle=replace(obs.vehicle,source='MUJOCO_ORACLE'))
    if fault=='future':est['channels']['velocity']['delivery_s']=1.1
    if fault=='epoch':est['channels']['attitude']['epoch_id']=99
    report,ref=sc.search(obs,est,parent,tracker,np.ones(4),geo,None,cfg)
    assert ref is None and report['generated']==0


def test_numeric_entry_feedback_is_current_request_not_observation():
    obs,est,parent,tracker,cfg,geo=setup()
    result=sc.entry_requirement(obs,est,parent,geo,cfg,dict(candidates=[dict(reason='FORWARD_REACCELERATION')]))
    other=sc.entry_requirement(replace(obs,vehicle=replace(obs.vehicle,velocity=np.array([.55,0.,0.]))),
        est,parent,geo,cfg,dict(candidates=[]))
    assert result['desired_not_observed'] and result['physical_reachability']=='NOT_RUN'
    assert result['limiting_reasons']==['FORWARD_REACCELERATION']
    assert result['parameters']!=other['parameters']
    assert result['expires_s']==1.2 and result['epoch']==3
    np.testing.assert_allclose(obs.vehicle.velocity,[.3,0.,0.])


def test_entry_region_is_not_guidance_endpoint_and_tail_has_support():
    from rm27_non_rl.green_guidance import GreenGuidance
    obs,tracker,cfg,parent=_long_arrival_fixture()
    obs=replace(obs,vehicle=replace(obs.vehicle,position=np.array([.25,0.,1.11]),velocity=np.array([.4,0.,0.])))
    cfg['green_guidance']['search']=dict(handover_leads_s=[.06,.11,.16])
    requirement=dict(distance_m=.5,parameters=[.4,.11,-.04,1.2])
    generated=sc.adjustment_choices(obs,tracker,cfg,parent,requirement)
    assert 0<len(generated)<=2
    for _,ref,detail in generated:
        assert detail['reference_endpoint_is_entry_point'] is False
        assert detail['distance_m'] < requirement['distance_m']
        g=GreenGuidance(cfg,None,np.array([1.,0.,1.]))
        g.current=parent;g.next_query=1.2
        assert g.moving_support(ref,1.)['passed']


def test_prefix_matches_terminal_and_serializes_both_parts():
    from rm27_non_rl.asm2_integrated import reference_record
    zero=np.zeros(3);start=(zero,np.array([.3,0.,0.]),zero,zero)
    terminal=Reference(Septic(start,(np.array([.6,0.,0.]),zero,zero,zero),2.),1.)
    switch=1.7
    brake=Reference(Septic(terminal.at(switch),(np.array([.5,0.,0.]),zero,zero,zero),1.),switch,
                    terminal,.5,blend_delay_s=.005)
    package=sc.NoncontactPrefix(terminal.trajectory,terminal.start,terminal_reference=terminal,
                                brake_reference=brake,terminal_parameters={})
    times=np.linspace(1.,switch,31,endpoint=False)
    np.testing.assert_array_equal(package.samples(times),terminal.samples(times))
    np.testing.assert_allclose(package.samples(np.array([switch])),terminal.samples(np.array([switch])),atol=1e-12,rtol=0)
    np.testing.assert_array_equal(package.at(switch),terminal.at(switch))
    np.testing.assert_allclose(package.at(package.end)[1:],0,atol=1e-10)
    record=reference_record(package)
    assert record['preview'] is None and record['end_s']==2.7
    assert record['noncontact_prefix']['terminal']['end_s']==3.
    assert record['noncontact_prefix']['brake']['previous_start_s']==1.


def test_short_terminal_cannot_claim_meaningful_noncontact_adoption():
    terminal=SimpleNamespace(start=1.,blend=.5,blend_delay_s=.005,contact_preview=dict(time_s=2.))
    package,check=sc.prefix_package(terminal,{},None,None,None,None,
        dict(control_dt_s=.005,plan_blend_s=[.5],terminal_commit_s=.28),float('inf'))
    assert package is None and check['reason']=='NO_POST_BLEND_PRECOMMIT_EXIT_WINDOW'


def test_expired_query_never_generates_or_selects(monkeypatch):
    obs,est,parent,tracker,cfg,geo=setup()
    monkeypatch.setattr(sc,'_plan_profile',lambda *a,**k:pytest.fail('generation after deadline'))
    report,ref=sc.search(obs,est,parent,tracker,np.ones(4),geo,None,cfg,
                         clock=lambda:10.,wall_deadline=9.)
    assert ref is None and all(not r['generated'] for r in report['candidates'])


@pytest.mark.parametrize('fault', ['none','deadline','epoch','authority','authorize_deadline'])
@pytest.mark.parametrize('feedback', [False,True])
def test_prefix_dispatch_is_terminal_first_and_keeps_original_gate(monkeypatch,fault,feedback):
    """Dispatcher-only seam; synthetic positive does not certify a flight."""
    from test_asm2_contact import _HandoverGateSpy
    from rm27_non_rl.green_guidance import GreenGuidance
    obs,est,parent,tracker,cfg,geo=setup()
    cfg['green_guidance']['contact_feedback']=dict(enabled=feedback)
    tracker.dt=cfg['control_dt_s']
    wall=[10.]
    monkeypatch.setattr(sc.time,'perf_counter',lambda:wall[0])
    gate=_HandoverGateSpy(authorize_reason='ACK_TIMEOUT' if fault=='authority' else None,
        on_prepare=(lambda:wall.__setitem__(0,10.031)) if fault=='deadline' else None)
    guide=GreenGuidance(cfg,SimpleNamespace(check=lambda *a,**k:(True,None)),obs.target.position)
    guide.strict_clearance=guide.clearance;guide.prefix_gate=gate
    guide.current=parent;guide.kind='MOVING';guide.started=.76;guide.last_command=np.ones(4)
    future=replace(obs,vehicle=replace(obs.vehicle,timestamp=1.06))
    terminal=replace(parent,start=1.06)
    brake=replace(parent,start=1.66)
    prefix=sc.NoncontactPrefix(terminal.trajectory,1.06,previous=parent,blend=.5,blend_delay_s=.005,
        terminal_reference=terminal,brake_reference=brake,terminal_parameters=cfg)
    monkeypatch.setattr(sc,'search',lambda *a,**k:(dict(candidates=[],selected_parameters=dict(
        center_offset_m=-.008,duration_s=1.6)),terminal))
    monkeypatch.setattr(sc,'opportunities',lambda *a:[SimpleNamespace(observation=future,activation=np.ones(4))])
    monkeypatch.setattr(sc,'prefix_package',lambda *a,**k:(prefix,dict(passed=True,reason=None)))
    monkeypatch.setattr(sc,'adjustment_choices',lambda *a:pytest.fail('qualified terminal lost priority'))
    monkeypatch.setattr(sc,'adjustment_feasible',lambda *a:True)
    monkeypatch.setattr(sc,'continuous',lambda *a:True)
    monkeypatch.setattr(sc,'sampled_screen',lambda *a,**k:dict(status='SAMPLED_PASS'))
    monkeypatch.setattr(sc,'tracking_margin',lambda *a,**k:dict(passed=True))
    old_activation=tracker.expected_activation.copy()
    guide.update(obs,est,tracker,geo)
    assert len(gate.prepared)==1
    if fault=='deadline':
        assert guide.pending is None and guide.current is parent
        assert gate.cancelled==[('SOLVER_DEADLINE',1.)]
        return
    assert guide.pending.kind=='TERMINAL_PREFIX'
    if fault=='epoch':est=deepcopy(est);est['epoch_id']+=1
    if fault=='authorize_deadline':
        authorize=gate.authorize
        def slow_authorize(*args):
            reason=authorize(*args)
            wall[0]+=.031
            return reason
        monkeypatch.setattr(gate,'authorize',slow_authorize)
        with pytest.raises(RuntimeError,match='APPLICATION_AUTHORIZATION_DEADLINE'):
            guide.update(future,est,tracker,geo)
        assert len(gate.authorized)==1 and gate.cancelled==[]
        assert guide.current is parent and guide.pending is None
        assert guide.events[-1]['status']=='FAILED_AFTER_AUTHORIZATION'
        np.testing.assert_array_equal(tracker.expected_activation,old_activation)
        return
    returned,phase=guide.update(future,est,tracker,geo)
    if fault in ('epoch','authority'):
        assert returned is parent and phase=='GUIDANCE_MOVING'
        assert guide.events[-1]['reason']==('ESTIMATOR_EPOCH_CHANGED' if fault=='epoch' else 'ACK_TIMEOUT')
        assert len(gate.authorized)==(0 if fault=='epoch' else 1)
    else:
        assert returned is prefix and phase=='TERMINAL_PREFIX'
        assert len(gate.authorized)==1 and guide.handover_gate is gate
        for stamp,expected in [(brake.start,'GUIDANCE_BRAKE'),(prefix.end+.005,'GUIDANCE_EXIT')]:
            returned,phase=guide.update(replace(obs,vehicle=replace(obs.vehicle,timestamp=stamp)),est,tracker,geo)
            assert returned is prefix and phase==expected
        assert len(gate.authorized)==1
    np.testing.assert_array_equal(tracker.expected_activation,old_activation)


@pytest.mark.parametrize('fault,expected',[
    ('disabled_feedback','LOCAL_CONTACT_REQUIRES_CONTACT_FEEDBACK'),
    ('disabled_state_conditioned','LOCAL_CONTACT_REQUIRES_STATE_CONDITIONED'),
    ('handover_gate','LOCAL_CONTACT_FORBIDS_NONCONTACT_AUTHORITY'),
    ('prefix_gate','LOCAL_CONTACT_FORBIDS_NONCONTACT_AUTHORITY'),
    ('unknown_scope','UNKNOWN_CONTACT_EXECUTION_SCOPE'),
])
def test_local_contact_execution_is_explicit_and_conflicts_fail_closed(fault,expected):
    cfg=dict(green_guidance=dict(state_conditioned=True,contact_feedback=dict(
        enabled=True,execution='LOCAL_SENSOR_ESTIMATED_CONTACT')))
    gates={}
    if fault=='disabled_feedback':cfg['green_guidance']['contact_feedback']['enabled']=False
    elif fault=='disabled_state_conditioned':cfg['green_guidance']['state_conditioned']=False
    elif fault in ('handover_gate','prefix_gate'):gates[fault]=object()
    else:cfg['green_guidance']['contact_feedback']['execution']='CONTACT'
    with pytest.raises(ValueError,match=expected):
        sc.validate_local_contact_execution(cfg,**gates)
    assert not sc.validate_local_contact_execution(dict(green_guidance={}))


def _local_contact_dispatch_fixture(monkeypatch):
    """Dispatcher seam only: mocked qualification is not physical evidence."""
    from rm27_non_rl.green_guidance import GreenGuidance
    obs,est,parent,tracker,cfg,geo=setup()
    cfg['green_guidance']['contact_feedback']=dict(
        enabled=True,execution='LOCAL_SENSOR_ESTIMATED_CONTACT')
    tracker.dt=cfg['control_dt_s']
    wall=[10.]
    monkeypatch.setattr(sc.time,'perf_counter',lambda:wall[0])
    calls=dict(screen=[],tracking=[],scene=[],search=[])
    def scene(reference,now,deadline,**kwargs):
        calls['scene'].append((reference,now,deadline))
        return True,None
    guide=GreenGuidance(cfg,SimpleNamespace(check=scene),obs.target.position)
    guide.current=parent;guide.kind='MOVING';guide.started=.76;guide.last_command=np.ones(4)
    guide.strict_clearance=SimpleNamespace(check=lambda *a,**k:pytest.fail(
        'full terminal used strict navigation clearance'))
    future=replace(obs,vehicle=replace(obs.vehicle,timestamp=1.06))
    terminal=replace(parent,start=1.06,previous=parent,
        contact_preview=dict(time_s=1.9,earliest_window_s=1.88))
    def search(*args,**kwargs):
        calls['search'].append((args,kwargs))
        return dict(candidates=[],selected_parameters=dict(
            center_offset_m=-.006,duration_s=1.2)),terminal
    def screen(reference,observation,geometry,actual_tracker,parameters,activation,**kwargs):
        calls['screen'].append((reference,observation,parameters,activation.copy()))
        return dict(status='SAMPLED_PASS',footprint_reserve=dict(minimum_reserve_m=.006))
    def margin(observation,parent,parameters,reserve):
        calls['tracking'].append((observation,parent,parameters,reserve))
        return dict(passed=True)
    monkeypatch.setattr(sc,'search',search)
    monkeypatch.setattr(sc,'opportunities',lambda *a:[SimpleNamespace(
        observation=future,activation=np.ones(4))])
    monkeypatch.setattr(sc,'entry_requirement',lambda *a:dict(query_s=1.,position_m=[0.,0.,1.]))
    monkeypatch.setattr(sc,'prefix_package',lambda *a,**k:pytest.fail('full terminal truncated'))
    monkeypatch.setattr(sc,'adjustment_choices',lambda *a:pytest.fail('qualified terminal lost priority'))
    monkeypatch.setattr(sc,'adjustment_feasible',lambda *a:pytest.fail('terminal used navigation limits'))
    monkeypatch.setattr(sc,'continuous',lambda *a:True)
    monkeypatch.setattr(sc,'sampled_screen',screen)
    monkeypatch.setattr(sc,'tracking_margin',margin)
    return obs,est,parent,tracker,cfg,geo,guide,future,terminal,wall,calls


def _estimate_at(estimate,when):
    current=deepcopy(estimate)
    for channel in current['channels'].values():
        channel['represented_s']=when
    return current


@pytest.mark.parametrize('alignment',[None,.06])
def test_local_terminal_keeps_full_reference_and_revalidates_selected_parameters(monkeypatch,alignment):
    obs,est,parent,tracker,cfg,geo,guide,future,terminal,wall,calls=_local_contact_dispatch_fixture(monkeypatch)
    search=sc.search
    def selected_alignment(*args,**kwargs):
        report,ref=search(*args,**kwargs)
        if alignment is not None:report['selected_parameters']['alignment_s']=alignment
        return report,ref
    monkeypatch.setattr(sc,'search',selected_alignment)
    original_activation=tracker.expected_activation.copy()
    returned,phase=sc.update(guide,obs,est,tracker,geo)
    assert returned is parent and phase=='GUIDANCE_MOVING'
    assert isinstance(guide.pending,sc.LocalContactPlan) and guide.pending.kind=='TERMINAL'
    assert guide.pending.reference is terminal and not guide.terminal
    assert guide.pending.terminal_parameters['plan_durations_s']==[1.2]
    assert guide.pending.terminal_parameters['contact_planning']['surface_alignment']['center_slope_offset_m']==-.006
    expected_alignment=cfg['contact_alignment_s'] if alignment is None else alignment
    assert guide.pending.terminal_parameters['contact_alignment_s']==expected_alignment
    # Later mutable navigation configuration cannot replace the selected pair.
    cfg['contact_planning']['surface_alignment']['center_slope_offset_m']=.5
    cfg['contact_alignment_s']=.5
    tracker.expected_activation=np.array([.4,.3,.2,.1])
    motor_at_application=tracker.expected_activation.copy()
    returned,phase=sc.update(guide,future,_estimate_at(est,1.06),tracker,geo)
    assert returned is terminal and phase=='APPROACH' and guide.terminal
    assert guide.current.previous is parent and guide.current.contact_preview['time_s']==1.9
    assert guide.pending is None and guide.handover_gate is None
    checked=calls['screen'][0]
    assert checked[0] is terminal and checked[1] is future
    assert checked[2]['plan_durations_s']==[1.2]
    assert checked[2]['contact_planning']['surface_alignment']['center_slope_offset_m']==-.006
    assert checked[2]['contact_alignment_s']==expected_alignment
    np.testing.assert_array_equal(checked[3],motor_at_application)
    assert calls['tracking'][0][1] is parent and calls['tracking'][0][2] is checked[2]
    assert calls['scene'][0][0] is terminal
    assert guide.events[-1]['execution_scope']=='LOCAL_SENSOR_ESTIMATED_CONTACT'
    np.testing.assert_array_equal(tracker.expected_activation,motor_at_application)
    assert not np.array_equal(original_activation,motor_at_application)
    # Once accepted, no new navigation query replaces the active terminal.
    returned,phase=sc.update(guide,replace(future,vehicle=replace(future.vehicle,timestamp=1.3)),
        _estimate_at(est,1.3),tracker,geo)
    assert returned is terminal and phase=='APPROACH' and len(calls['search'])==1


@pytest.mark.parametrize('fault,expected',[
    ('epoch','ESTIMATOR_EPOCH_CHANGED'),('parent','PARENT_REFERENCE_CHANGED'),
    ('expiry','REFERENCE_EXPIRED'),('invalid','ESTIMATE_UNAVAILABLE'),
    ('truth','SENSOR_STATE_REQUIRED'),('age','MEASUREMENT_AGE'),
    ('future_delivery','MEASUREMENT_TIME_OR_EPOCH'),
    ('channel_epoch','MEASUREMENT_TIME_OR_EPOCH'),
    ('represented','MEASUREMENT_TIME_OR_EPOCH'),
    ('motor_nonfinite','NONFINITE_STATE'),
    ('dense','APPLICATION_TERMINAL_REVALIDATION'),
    ('tracking','APPLICATION_TERMINAL_REVALIDATION'),
    ('geometry','PREDICTED_BODY_OR_EARLY_CONTACT'),
    ('continuity','APPLICATION_COMMAND_DISCONTINUITY'),
    ('deadline','APPLICATION_DEADLINE'),
])
def test_local_terminal_rejects_current_application_faults(monkeypatch,fault,expected):
    obs,est,parent,tracker,cfg,geo,guide,future,terminal,wall,calls=_local_contact_dispatch_fixture(monkeypatch)
    sc.update(guide,obs,est,tracker,geo)
    current=_estimate_at(est,1.06)
    if fault=='epoch':current['epoch_id']+=1
    elif fault=='parent':guide.identity+=1
    elif fault=='expiry':future=replace(future,vehicle=replace(future.vehicle,timestamp=1.07))
    elif fault=='invalid':current['channels']['velocity']['valid']=False
    elif fault=='truth':future=replace(future,vehicle=replace(future.vehicle,source='MUJOCO_ORACLE'))
    elif fault=='age':current['channels']['velocity']['acquisition_s']=.5
    elif fault=='future_delivery':current['channels']['velocity']['delivery_s']=1.1
    elif fault=='channel_epoch':current['channels']['velocity']['epoch_id']+=1
    elif fault=='represented':current['channels']['velocity']['represented_s']=1.
    elif fault=='motor_nonfinite':tracker.expected_activation[0]=np.nan
    elif fault=='dense':monkeypatch.setattr(sc,'sampled_screen',lambda *a,**k:dict(status='FAIL'))
    elif fault=='tracking':monkeypatch.setattr(sc,'tracking_margin',lambda *a,**k:dict(passed=False))
    elif fault=='geometry':guide.clearance.check=lambda *a,**k:(False,'PREDICTED_BODY_OR_EARLY_CONTACT')
    elif fault=='continuity':monkeypatch.setattr(sc,'continuous',lambda *a:False)
    elif fault=='deadline':
        original=sc.sampled_screen
        def slow(*a,**k):
            value=original(*a,**k);wall[0]+=.031
            return value
        monkeypatch.setattr(sc,'sampled_screen',slow)
    returned,phase=sc.update(guide,future,current,tracker,geo)
    assert returned is parent and phase=='GUIDANCE_MOVING' and not guide.terminal
    assert guide.pending is None and guide.events[-1]['status']=='REJECTED'
    assert guide.events[-1]['reason']==expected
    assert guide.next_query==pytest.approx(future.vehicle.timestamp+tracker.dt)
    assert len(calls['search'])==1  # no second budget spent during application


def test_local_terminal_whole_query_deadline_includes_bookkeeping(monkeypatch):
    obs,est,parent,tracker,cfg,geo,guide,future,terminal,wall,calls=_local_contact_dispatch_fixture(monkeypatch)
    original=guide._dispatch
    def slow_dispatch(*args):
        dispatched=original(*args);wall[0]+=.031
        return dispatched
    guide._dispatch=slow_dispatch
    returned,phase=sc.update(guide,obs,est,tracker,geo)
    assert returned is parent and phase=='GUIDANCE_MOVING'
    assert guide.pending is None and not guide.terminal
    assert guide.events[-1]['reason']=='SOLVER_DEADLINE'
    assert guide.events[-1]['solve_wall_s']>.03


def _polynomial_state(coefficients, when, order=0):
    """Independent physical-seconds evaluator, separate from the generator."""
    from numpy.polynomial import Polynomial
    return np.asarray([Polynomial(axis).deriv(order)(when)
                       for axis in np.asarray(coefficients).T])


def test_numpy_minimum_snap_matches_saved_upstream_coefficients_and_c6():
    """Fixed upstream output only; never call its executable or an optimizer.

    Source: n1_b_contact_aware_minco_01/attempt02/C_selected_upstream.json,
    SHA256 fdef947f6c4b53219f4bdf51b2b45fdf352434d7f5544e4a7288c2042f318959.
    This is a numerical construction check, not trajectory qualification.
    """
    from rm27_non_rl.minco_terminal import minimum_snap_two_piece
    archived = np.asarray([
        [11.141684591202297,-.03628457100513563,1.1898615423432315],
        [.270765860509231,-.0673789085900681,-.05004569817002877],
        [.06850402300932547,.18601747632232868,-.22834504621419166],
        [-.649836642376416,.2694836325974494,-.3066781528876108],
        [-17.96700187714843,.8556572083080288,5.52756505739428],
        [76.18099082083293,-4.63432109094828,-21.456800389846983],
        [-100.09592187286756,5.3989786736749465,31.443966075554545],
        [42.9913032593398,-1.9743935548367209,-15.40202815479879],
        [11.300518149287532,-.005628597473984323,1.098364381358462],
        [.8141481928693072,.06607695068462338,-.17274108206733113],
        [.6615140527747521,-.21686936232374265,.6749794277841039],
        [-6.374009617544573,-.08807561206896015,2.0367630044621863],
        [-8.569190544494308,1.1762175799744388,-3.1921440439790665],
        [31.477838388545628,.20892907932264965,-20.805686231294587],
        [74.3968037993634,-2.61467261888732,-31.069651094853473],
        [-199.28506316764964,-1.9743935548431857,160.22617646718112],
    ]).reshape(2,8,3)
    durations = np.array([.5798273220171493,.26417267798285066])
    head = np.stack([_polynomial_state(archived[0],0.,order) for order in range(4)])
    tail = np.stack([_polynomial_state(archived[1],durations[1],order)
                     for order in range(4)])
    middle = archived[1,0].copy()
    unchanged = (head.copy(),tail.copy(),middle.copy(),durations.copy())
    pieces,receipt = minimum_snap_two_piece(head,tail,middle,durations)
    assert len(pieces)==2 and isinstance(receipt,dict)
    for piece,expected,duration in zip(pieces,archived,durations):
        assert piece.duration==pytest.approx(duration,abs=1e-14)
        # The adapter uses normalized coefficients, the archived executable
        # uses ascending powers of physical seconds.
        physical = piece.c/duration**np.arange(8)[:,None]
        np.testing.assert_allclose(physical,expected,atol=3e-7,rtol=2e-8)
    first,last = pieces
    for order in range(4):
        actual_head = _polynomial_state(first.c,0.,order)/first.duration**order
        actual_tail = _polynomial_state(last.c,1.,order)/last.duration**order
        np.testing.assert_allclose(actual_head,head[order],atol=2e-8,rtol=2e-9)
        np.testing.assert_allclose(actual_tail,tail[order],atol=2e-8,rtol=2e-9)
    np.testing.assert_allclose(_polynomial_state(first.c,1.),middle,atol=2e-8,rtol=0.)
    for order in range(7):
        left = _polynomial_state(first.c,1.,order)/first.duration**order
        right = _polynomial_state(last.c,0.,order)/last.duration**order
        np.testing.assert_allclose(left,right,atol=3e-5,rtol=2e-8)
    for actual,expected in zip((head,tail,middle,durations),unchanged):
        np.testing.assert_array_equal(actual,expected)


@pytest.mark.parametrize('fault',['head_shape','tail_nonfinite','middle_nonfinite',
                                'zero_duration','nonfinite_duration'])
def test_numpy_minimum_snap_rejects_invalid_construction_inputs(fault):
    from rm27_non_rl.minco_terminal import minimum_snap_two_piece
    head,tail,middle,durations = np.zeros((4,3)),np.ones((4,3)),np.zeros(3),np.ones(2)
    if fault=='head_shape':head=head[:3]
    elif fault=='tail_nonfinite':tail[2,1]=np.nan
    elif fault=='middle_nonfinite':middle[0]=np.inf
    elif fault=='zero_duration':durations[0]=0.
    else:durations[1]=np.inf
    with pytest.raises(ValueError):
        minimum_snap_two_piece(head,tail,middle,durations)


def _contact_diagnostic_fixture(*,acceleration=None,jerk=None,height=.021,lateral=0.,forward_speed=.2,target=None):
    """An explicit cubic physical curve represented by the real Septic class."""
    from rm27_non_rl.asm2_contact_control import ContactGeometry, Observation
    from rm27_contact_physics.model import TargetState, VehicleEstimate
    duration=.2
    p=np.array([0.,lateral,height]);v=np.array([forward_speed,0.,0.])
    if target is None:
        target=TargetState(np.zeros(3),np.array([0.,0.,1.]),np.zeros((3,3)),1.)
    p+=target.position
    a=np.zeros(3) if acceleration is None else np.asarray(acceleration,dtype=float)
    j=np.array([2.,0.,0.]) if jerk is None else np.asarray(jerk,dtype=float)
    end=(p+duration*v+.5*duration**2*a+duration**3*j/6,
         v+duration*a+.5*duration**2*j,a+duration*j,j)
    ref=Reference(Septic((p,v,a,j),end,duration),1.)
    state=VehicleEstimate(p,v,np.eye(3),np.zeros(3),1.,'SENSOR_ESTIMATED_SYNTHETIC')
    geometry=ContactGeometry(np.array([[.04,0.,-.02]]),np.zeros((1,3)),np.array([.045,.05]))
    config=dict(maximum_speed_m_s=.95,maximum_rate_rad_s=5.7,maximum_tilt_deg=46.,
        contact_max_normal_speed_m_s=.1,contact_max_tangent_speed_m_s=.25,
        contact_attitude_error_deg=10.,contact_surface_normal_error_deg=10.,
        contact_planning=dict(contact_lead_clearance_m=.005))
    return ref,Observation(state,target),geometry,config


@pytest.mark.parametrize('fault', ['none', 'policy', 'normal_speed', 'motor'])
def test_prefix_parameter_projection_preserves_entire_physical_screen(fault):
    from rm27_non_rl.terminal_selection import prefix_screening_parameters, sampled_screen
    from rm27_exchange.handover import digest
    ref, obs, geometry, config = _contact_diagnostic_fixture()
    config.update(flight_box_relative_m=[[-2.]*3, [2.]*3],
        footprint_reserve=dict(horizon_s=.04, attitude_stress_deg=.5,
                               position_stress_m=.003, velocity_stress_m_s=.022),
        green_guidance=dict(inverse_arrival=dict(unused_large_table=list(range(100)))))
    if fault == 'policy':
        config['green_guidance']['contact_feedback'] = dict(enabled=True, forward_policy='UNKNOWN')
    if fault == 'normal_speed':
        config['contact_max_normal_speed_m_s'] = 0.
    tracker = SimpleNamespace(dt=.005, reference_demand=lambda *a: None if fault == 'motor' else {})
    before = deepcopy(config)
    projected = prefix_screening_parameters(config)
    assert projected['full_candidate_config_sha256'] == digest(config)
    assert 'inverse_arrival' not in projected['green_guidance']
    assert sampled_screen(ref, obs, geometry, tracker, config, np.zeros(4), dt=.001) == sampled_screen(
        ref, obs, geometry, tracker, projected, np.zeros(4), dt=.001)
    assert config == before
    projected['footprint_reserve']['horizon_s'] = 99.
    assert config == before


def test_contact_diagnostic_decomposes_real_septic_com_and_rotating_contact_point():
    from rm27_non_rl.contact_diagnostics import diagnose
    ref,obs,geometry,config=_contact_diagnostic_fixture()
    result=diagnose(ref,obs,geometry,config,dt=.005)
    assert result['status']=='DIAGNOSTIC_COMPLETE'
    assert result['first_near']['time_s']==pytest.approx(ref.start)
    peak=result['peak_contact_point']
    t=peak['time_s']-ref.start
    theta=np.arctan2(2*t,9.81)
    rotation=np.array([[np.cos(theta),0.,np.sin(theta)],
                       [0.,1.,0.],[-np.sin(theta),0.,np.cos(theta)]])
    world_rate=np.array([0.,2*9.81/(9.81**2+4*t*t),0.])
    expected_com=np.array([.2+t*t,0.,0.])
    expected_rotation=np.cross(world_rate,rotation@geometry.pads[0])
    np.testing.assert_allclose(peak['com_world_m_s'],expected_com,atol=2e-7,rtol=0.)
    np.testing.assert_allclose(peak['rotation_world_m_s'],expected_rotation,atol=1e-5,rtol=0.)
    np.testing.assert_allclose(peak['point_world_m_s'],expected_com+expected_rotation,atol=1e-5,rtol=0.)
    np.testing.assert_allclose(np.asarray(peak['com_tangent_axes_m_s'])+
        np.asarray(peak['rotation_tangent_axes_m_s']),peak['point_tangent_axes_m_s'],atol=1e-12,rtol=0.)
    assert peak['tangent_m_s']==pytest.approx(np.linalg.norm(peak['point_tangent_axes_m_s']))
    assert np.linalg.norm(peak['rotation_world_m_s'])>1e-3


@pytest.mark.parametrize('force,reason',[(np.zeros(3),'SINGULAR_THRUST_FRAME'),
                                       (np.array([1.,0.,0.]),'SINGULAR_HEADING_FRAME')])
def test_contact_diagnostic_rejects_force_frame_singularities(force,reason):
    from rm27_non_rl.contact_diagnostics import diagnose
    ref,obs,geometry,config=_contact_diagnostic_fixture(
        acceleration=force-[0.,0.,9.81],jerk=np.zeros(3))
    result=diagnose(ref,obs,geometry,config,dt=.005)
    assert result['status']=='INVALID' and reason in result['reasons']


def test_contact_diagnostic_does_not_fabricate_a_near_window():
    from rm27_non_rl.contact_diagnostics import diagnose
    ref,obs,geometry,config=_contact_diagnostic_fixture(height=.5)
    result=diagnose(ref,obs,geometry,config,dt=.005)
    assert result['status']=='DIAGNOSTIC_COMPLETE'
    assert result['first_near']['status']=='NOT_OBSERVED'


def test_contact_diagnostic_preserves_signed_finite_plate_correction():
    from rm27_non_rl.contact_diagnostics import diagnose
    ref,obs,geometry,config=_contact_diagnostic_fixture(lateral=.08)
    result=diagnose(ref,obs,geometry,config,dt=.005)
    margin=result['contact_margins']
    assert min(margin['axis_edge_m'])<-.029
    assert margin['world_correction_m'][1]<-.029
    assert abs(margin['world_correction_m'][2])<1e-10


def _approach_feedback_fixture():
    """Mathematical inputs; no claim that this parent/state is reachable."""
    obs,tracker,cfg,parent=_long_arrival_fixture()
    normal=np.array([-.46,0.,.89]);normal/=np.linalg.norm(normal)
    obs=replace(obs,target=replace(obs.target,normal=normal))
    cfg.update(forward_braking_s=.33,contact_alignment_s=.04,
        braking_forward_waypoint=[0.,.01,0.,0.],contact_plane_error_m=.005,
        contact_max_tangent_speed_m_s=.25,contact_attitude_error_deg=10.,
        contact_surface_normal_error_deg=10.)
    cfg['green_guidance'].update(contact_feedback=dict(enabled=True),
        search=dict(handover_leads_s=[.06,.11,.16]))
    cfg['green_guidance']['inverse_arrival']['duration_bounds_s']=[.85,1.6]
    est=dict(epoch_id=3,state_time_s=obs.vehicle.timestamp,world_alignment_observed=True,
        covariance=None,channels={key:dict(valid=True,acquisition_s=.98,
            delivery_s=.99,represented_s=1.,epoch_id=3)
            for key in ('position','velocity','attitude','body_rate')})
    geometry=SimpleNamespace(terminal=lambda target,config:(np.array([.9,0.,1.]),
        np.array([.1,0.,0.]),np.zeros(3),np.eye(3)))
    return obs,est,parent,tracker,cfg,geometry


def test_contact_feedback_with_no_diagnostic_keeps_request_and_reports_missing_support():
    from rm27_non_rl.approach_feedback import requirement
    obs,est,parent,_,cfg,geo=_approach_feedback_fixture()
    plain=requirement(obs,est,parent,geo,cfg,dict(candidates=[]))
    rejected=requirement(obs,est,parent,geo,cfg,dict(candidates=[
        dict(identity='not_generated',reason='FORWARD_REACCELERATION',generated=False)]))
    assert rejected['source']=='CONTACT_CONSTRAINT_FEEDBACK'
    assert rejected['action']=='KEEP_NO_SUPPORTED_CORRECTION'
    assert rejected['corrections']==[]
    assert rejected['desired_not_observed'] is True
    assert rejected['recovery']=='NOT_RUN'
    np.testing.assert_allclose(rejected['parameters'],plain['parameters'],atol=0.,rtol=0.)
    assert rejected['epoch']==3 and rejected['parent_start_s']==parent.start
    assert rejected['state_time_s']==est['state_time_s']
    assert rejected['expires_s']==pytest.approx(obs.vehicle.timestamp+cfg['plan_period_s'])
    assert rejected['physical_reachability']=='NOT_RUN'


def test_contact_feedback_without_diagnostic_depends_on_actual_state_not_inverse_table():
    from rm27_non_rl.approach_feedback import requirement
    obs,est,parent,_,cfg,geo=_approach_feedback_fixture()
    baseline=requirement(obs,est,parent,geo,cfg,dict(candidates=[]))
    changed_table=deepcopy(cfg)
    for row in changed_table['green_guidance']['inverse_arrival']['contracts']:
        row['parameters']=[.7,.5,.2,1.6]
    no_old_table=requirement(obs,est,parent,geo,changed_table,dict(candidates=[]))
    np.testing.assert_allclose(baseline['parameters'],no_old_table['parameters'],atol=0.,rtol=0.)
    changed=replace(obs,vehicle=replace(obs.vehicle,
        velocity=obs.vehicle.velocity+[.1,0.,.02],position=obs.vehicle.position+[0.,0.,.01]))
    updated=requirement(changed,est,parent,geo,cfg,dict(candidates=[]))
    assert baseline['parameters']!=updated['parameters']
    assert baseline['parameters'][0]==pytest.approx(float(obs.vehicle.velocity@sc.axis_for(obs.target)))
    assert baseline['parameters'][1]==pytest.approx(float(obs.vehicle.position[2]-obs.target.position[2]))
    assert baseline['parameters'][2]==pytest.approx(float(obs.vehicle.velocity[2]))


def test_contact_feedback_does_not_ratchet_approach_command_to_measured_speed_overshoot():
    from rm27_non_rl.approach_feedback import requirement
    obs,est,parent,tracker,cfg,geo=_approach_feedback_fixture()
    cfg['green_guidance']['approach_speed_m_s']=.45
    cfg['green_guidance'].update(state_conditioned=True,minimum_moving_speed_m_s=.3)
    cfg['green_guidance']['contact_feedback']['moving_splice']='DIRECT_PARENT_C3'
    original=requirement(obs,est,parent,geo,cfg,dict(candidates=[]))
    changed=replace(obs,vehicle=replace(obs.vehicle,velocity=obs.vehicle.velocity+[.25,0.,0.]))
    measured_velocity=changed.vehicle.velocity.copy()
    updated=requirement(changed,est,parent,geo,cfg,dict(candidates=[]))
    assert original['parameters'][0]==pytest.approx(.4)
    assert updated['parameters'][0]==pytest.approx(.45)
    assert updated['velocity_m_s'][0]==pytest.approx(.45)
    assert updated['baseline_parameters'][0]==pytest.approx(.45)
    assert updated['measured_deficit']['forward_speed_m_s']==pytest.approx(.2)
    proposals=sc.adjustment_choices(changed,tracker,cfg,parent,updated)
    assert len(proposals)==2
    for _,ref,detail in proposals:
        assert ref.at(ref.end)[1][0]<=.45+1e-10
        assert detail['velocity_m_s'][0]<=.45
    np.testing.assert_array_equal(changed.vehicle.velocity,measured_velocity)
    assert changed.vehicle.source==obs.vehicle.source
    assert updated['desired_not_observed'] and updated['physical_reachability']=='NOT_RUN'


def test_explicit_speed_request_changes_proposal_not_observation_and_yields_to_slow():
    from rm27_non_rl.approach_feedback import requirement
    from rm27_non_rl.contact_diagnostics import diagnose
    obs,est,parent,tracker,cfg,geo=_approach_feedback_fixture()
    cfg['green_guidance'].update(approach_speed_m_s=.55, minimum_moving_speed_m_s=.12,
        state_conditioned=True)
    feedback=cfg['green_guidance']['contact_feedback']
    feedback['moving_splice']='DIRECT_PARENT_C3'
    before=obs.vehicle.velocity.copy()
    legacy=requirement(obs,est,parent,geo,cfg,dict(candidates=[]))
    feedback['forward_speed_request_m_s']=.5
    requested=requirement(obs,est,parent,geo,cfg,dict(candidates=[]))
    assert requested['parameters'][0]==pytest.approx(.5)
    assert requested['baseline_parameters'][0]==pytest.approx(.5)
    assert requested['duration_seed']==legacy['duration_seed']
    choices=sc.adjustment_choices(obs,tracker,cfg,parent,requested)
    assert choices
    assert all(detail['velocity_m_s'][0]==pytest.approx(.5) for _,_,detail in choices)
    curve,diag_obs,contact_geo,contact_cfg=_contact_diagnostic_fixture(
        lateral=.08,forward_speed=.5,height=.042,target=obs.target)
    diagnostic=diagnose(curve,diag_obs,contact_geo,contact_cfg,dt=.005)
    corrected=requirement(obs,est,parent,geo,cfg,dict(candidates=[dict(
        generated=True,contact_diagnostic=diagnostic)]))
    assert 'SLOW' in corrected['actions']
    assert corrected['baseline_parameters'][0]==pytest.approx(before[0])
    choices=sc.adjustment_choices(obs,tracker,cfg,parent,corrected)
    assert choices
    assert all(detail['velocity_m_s'][0]<before[0] for _,_,detail in choices)
    np.testing.assert_array_equal(obs.vehicle.velocity,before)


@pytest.mark.parametrize('speed_request',[float('nan'),float('inf'),-.1,.1,.56])
def test_explicit_speed_request_rejects_invalid_navigation_desires(speed_request):
    from rm27_non_rl.approach_feedback import requirement
    obs,est,parent,_,cfg,geo=_approach_feedback_fixture()
    cfg['green_guidance'].update(approach_speed_m_s=.55,minimum_moving_speed_m_s=.12)
    cfg['green_guidance']['contact_feedback']['forward_speed_request_m_s']=speed_request
    with pytest.raises(ValueError,match='INVALID_FORWARD_SPEED_REQUEST'):
        requirement(obs,est,parent,geo,cfg,dict(candidates=[]))


def test_contact_feedback_direct_c3_corrects_parent_without_ratifying_measured_drift():
    from rm27_non_rl.approach_feedback import requirement
    from rm27_non_rl.contact_diagnostics import diagnose
    from rm27_non_rl.arrival_selection import tracking_margin
    obs,est,parent,_,cfg,geo=_approach_feedback_fixture()
    cfg['green_guidance']['contact_feedback']['moving_splice']='DIRECT_PARENT_C3'
    measured_offset=np.array([0.,.03,.012])
    obs=replace(obs,vehicle=replace(obs.vehicle,position=obs.vehicle.position+measured_offset))
    measured_position=obs.vehicle.position.copy()
    curve,diag_obs,contact_geo,contact_cfg=_contact_diagnostic_fixture(
        lateral=0.,forward_speed=.1,target=obs.target)
    diagnostic=diagnose(curve,diag_obs,contact_geo,contact_cfg,dt=.005)
    margin=tracking_margin(obs,parent,cfg,dict(axis_reserve_m=[.008,.008],horizon_s=.04))
    assert margin['passed'] is False
    updated=requirement(obs,est,parent,geo,cfg,dict(candidates=[dict(identity='drifting_estimate',
        generated=True,contact_diagnostic=diagnostic,tracking_before_generation=margin)]))
    parent_position=parent.at(obs.vehicle.timestamp)[0]
    lateral_delta=sum(c['delta_m'] for c in updated['corrections'] if c['kind']=='LATERAL')
    height_delta=sum(c['delta_m'] for c in updated['corrections'] if c['kind']=='HEIGHT')
    assert lateral_delta<0.
    assert updated['position_m'][1]==pytest.approx(parent_position[1]+lateral_delta)
    assert updated['position_m'][2]==pytest.approx(parent_position[2]+height_delta)
    assert updated['parameters'][1]==pytest.approx(parent_position[2]-obs.target.position[2]+height_delta)
    preserved=updated['diagnostic_basis'][0]['observed_tracking']['position_residual_m']
    np.testing.assert_allclose(preserved,measured_offset,atol=1e-12,rtol=0.)
    np.testing.assert_array_equal(obs.vehicle.position,measured_position)
    assert obs.vehicle.source in ('SYNTHETIC_SENSORS','SENSOR_ESTIMATE','SENSOR_ESTIMATED_SYNTHETIC')
    assert updated['desired_not_observed'] and updated['recovery']=='NOT_RUN'


def test_contact_feedback_entry_region_depends_on_speed_and_terminal_time_without_reverse_request():
    from rm27_non_rl.approach_feedback import requirement
    obs,est,parent,_,cfg,geo=_approach_feedback_fixture()
    cfg['green_guidance']['contact_feedback']['moving_splice']='DIRECT_PARENT_C3'
    baseline=requirement(obs,est,parent,geo,cfg,dict(candidates=[]))
    faster=replace(obs,vehicle=replace(obs.vehicle,velocity=obs.vehicle.velocity+[.05,0.,0.]))
    fast=requirement(faster,est,parent,geo,cfg,dict(candidates=[]))
    shorter=deepcopy(cfg)
    shorter['green_guidance']['inverse_arrival']['duration_bounds_s'][1]=1.2
    short=requirement(obs,est,parent,geo,shorter,dict(candidates=[]))
    assert fast['parameters'][0]>baseline['parameters'][0]
    assert short['parameters'][3]<baseline['parameters'][3]
    assert fast['distance_m']>baseline['distance_m']>short['distance_m']
    for request in (fast,baseline,short):
        assert request['distance_m']==pytest.approx(request['entry_region_model']['distance_m'])
        assert request['entry_region_model']['missed'] is False
        assert request['position_m'][0]>obs.vehicle.position[0]
        assert request['physical_reachability']=='NOT_RUN'
    near=replace(obs,vehicle=replace(obs.vehicle,position=obs.vehicle.position+[1.85,0.,0.]))
    missed=requirement(near,est,parent,geo,cfg,dict(candidates=[]))
    assert missed['entry_region_model']['missed'] is True
    assert missed['distance_m']<missed['entry_region_model']['distance_m']
    assert missed['position_m'][0]>=near.vehicle.position[0]
    assert missed['velocity_m_s'][0]>0.


def test_contact_feedback_translates_real_contact_deficit_into_changed_moving_reference():
    """Check the real polynomial proposal after feedback, not just a label."""
    from rm27_non_rl.approach_feedback import requirement
    from rm27_non_rl.contact_diagnostics import diagnose
    obs,est,parent,tracker,cfg,geo=_approach_feedback_fixture()
    curve,diagnostic_obs,contact_geometry,contact_config=_contact_diagnostic_fixture(
        lateral=.08,forward_speed=.5,height=.042,target=obs.target)
    diagnostic=diagnose(curve,diagnostic_obs,contact_geometry,contact_config,dt=.005)
    assert diagnostic['contact_margins']['tangent_speed_m_s']<0.
    before=(obs.vehicle.position.copy(),obs.vehicle.velocity.copy(),
        parent.trajectory.c.copy(),tracker.expected_activation.copy(),deepcopy(cfg))
    baseline=requirement(obs,est,parent,geo,cfg,dict(candidates=[]))
    report=dict(candidates=[dict(identity='unit_contact_deficit',
        reason='CONTACT_POINT_VELOCITY',generated=True,contact_diagnostic=diagnostic)])
    corrected=requirement(obs,est,parent,geo,cfg,report)
    assert corrected['source']=='CONTACT_CONSTRAINT_FEEDBACK'
    assert corrected['diagnostic_basis'] and corrected['corrections']
    assert corrected['parameters'][0]<baseline['parameters'][0]
    assert corrected['desired_not_observed'] and corrected['recovery']=='NOT_RUN'
    original=sc.adjustment_choices(obs,tracker,cfg,parent,baseline)
    updated=sc.adjustment_choices(obs,tracker,cfg,parent,corrected)
    assert original and updated
    old_ref,new_ref=original[0][1],updated[0][1]
    np.testing.assert_allclose(new_ref.at(new_ref.start),parent.at(new_ref.start),atol=1e-10,rtol=0.)
    assert new_ref.at(new_ref.end)[1]@sc.axis_for(obs.target)>0.
    assert not np.allclose(old_ref.at(old_ref.end)[1],new_ref.at(new_ref.end)[1],atol=1e-8,rtol=0.)
    np.testing.assert_array_equal(obs.vehicle.position,before[0])
    np.testing.assert_array_equal(obs.vehicle.velocity,before[1])
    np.testing.assert_array_equal(parent.trajectory.c,before[2])
    np.testing.assert_array_equal(tracker.expected_activation,before[3])
    assert cfg==before[4]


@pytest.mark.parametrize('fault',['none','epoch','parent','expiry','identity'])
def test_contact_duration_hint_reaches_bounded_grid_and_rejects_stale_context(fault):
    obs,est,parent,tracker,cfg,geo=setup()
    cfg['green_guidance']['contact_feedback']=dict(enabled=True)
    hint=dict(epoch=est['epoch_id'],parent_start_s=parent.start,parent_identity=7,
              query_s=obs.vehicle.timestamp-.1,expires_s=obs.vehicle.timestamp+.1,
              parameters=[.4,.1,0.,.95])
    if fault=='epoch':hint['epoch']+=1
    if fault=='parent':hint['parent_start_s']-=.005
    if fault=='identity':hint['parent_identity']+=1
    if fault=='expiry':hint['expires_s']=obs.vehicle.timestamp-.005
    _,choices,_=sc.descriptors(obs,est,parent,tracker,np.ones(4),geo,cfg,
        entry_hint=hint,parent_identity=7)
    assert choices and all(c['duration_hint_used']==(fault=='none') for c in choices)
    assert len(choices)<=9
    if fault=='none':
        assert all(c['duration_seed_s']==.95 for c in choices)


def test_dynamic_minimum_snap_keeps_parent_command_and_full_serialized_motion():
    from rm27_non_rl.minco_terminal import generate
    from rm27_non_rl.asm2_integrated import reference_record
    obs,est,parent,tracker,cfg,geo=setup()
    from rm27_non_rl.asm2_contact_control import ApproachTracker
    cfg.update(maximum_rate_rad_s=6.,controller_rate_limit_rad_s=4.)
    tracker=ApproachTracker(dict(mass_kg=.142,max_rotor_thrust_N=1.104,
        inertia_body_kg_m2=np.diag([.0001,.0001,.0002]),
        mixer_collective_and_body_torque_per_rotor_N=np.eye(4),rate_gain_per_s=17.,
        motor_time_constant_s=[.03]*4,hover_motor_thrust_N=[.142*9.81/4.]*4),cfg)
    curve=generate(obs,cfg,geo,tracker,parent,1.3,.5)
    np.testing.assert_allclose(curve.at(curve.start),parent.at(curve.start),atol=1e-10)
    assert sc.continuous(parent,curve,curve.start,tracker,obs.vehicle)
    np.testing.assert_allclose(curve.at(curve.departure),curve.motion.at(curve.departure),atol=1e-9)
    record=reference_record(curve)
    deferred=record['deferred_reference']
    assert record['polynomial_role']=='HEADER_INTERPOLANT_NOT_EXECUTED'
    assert deferred['motion']['start_s']==curve.departure
    np.testing.assert_array_equal(deferred['motion']['forward_segments'][0]['coefficients'],curve.motion.forward_segments[0].c)
    shifted=replace(parent,trajectory=__import__('rm27_contact_physics.control',fromlist=['Septic']).Septic(
        tuple(x+([.01,0.,0.] if i==0 else np.zeros(3)) for i,x in enumerate(parent.at(parent.start))),
        tuple(x+([.01,0.,0.] if i==0 else np.zeros(3)) for i,x in enumerate(parent.at(parent.end))),parent.end-parent.start))
    other=generate(obs,cfg,geo,tracker,shifted,1.3,.5)
    assert not np.allclose(curve.motion.forward_segments[0].c,other.motion.forward_segments[0].c)
    assert record!=reference_record(other)


def test_terminal_parent_keeps_actual_minco_descriptor_duration_and_one_tick_prefix():
    import json
    from rm27_non_rl.asm2_contact_control import _plan_profile
    from rm27_non_rl.minco_terminal import generate
    from rm27_sim.experiments.asm2_contact import DEFAULT_CONFIG
    obs,_,parent,tracker,parameters,geometry=setup()
    config=json.loads(DEFAULT_CONFIG.read_text())
    config.update(parameters,plan_durations_s=[1.3])
    config['green_guidance']['contact_feedback']=dict(enabled=True,
        forward_policy='CONTACT_FEEDBACK_PHYSICAL_GATES')
    tracker.dt=config['control_dt_s']
    tracker.reference_demand=lambda *a:None
    parent=replace(parent,contact_preview=dict(time_s=1.95),aligned=.04)
    constructed=[]
    attempts=[]
    _plan_profile(obs,config,geometry,tracker,parent,tracker.expected_activation,
        candidate_factory=generate,reference_observer=constructed.append,diagnostics=attempts)
    assert len(constructed)==1 and len(attempts)==1
    curve=constructed[0]
    assert attempts[0]['duration_s']==pytest.approx(1.3) and attempts[0]['blend_s']==0.
    assert curve.end==pytest.approx(obs.vehicle.timestamp+1.3)
    assert curve.departure==pytest.approx(obs.vehicle.timestamp+tracker.dt)
    assert curve.construction_receipt['requested_total_duration_s']==1.3
    assert curve.construction_receipt['actual_weighted_blend_s']==0.
    np.testing.assert_allclose(curve.at(curve.departure),parent.at(curve.departure),atol=1e-8)
    # This numerical construction is still subject to the original checker;
    # its existence is not terminal qualification or physical adoption.


def _terminal_runtime_fixture(monkeypatch,*,method='online'):
    """Real FlightRuntime/guide paths, mocked sensor and candidate qualification."""
    import json
    from rm27_contact_physics.control import motor_mixer
    from rm27_non_rl import asm2_integrated as integrated
    from rm27_sim.experiments.asm2_contact import DEFAULT_CONFIG
    obs,template,parent,_,parameters,geometry=setup()
    config=json.loads(DEFAULT_CONFIG.read_text())
    config.update(parameters,scheduled_separation=False)
    config['green_guidance']['contact_feedback']=dict(enabled=True,
        execution='LOCAL_SENSOR_ESTIMATED_CONTACT',forward_policy='CONTACT_FEEDBACK_PHYSICAL_GATES')
    metadata=dict(mass_kg=.142,max_rotor_thrust_N=1.104,
        inertia_body_kg_m2=np.diag([.0001,.0001,.0002]),
        mixer_collective_and_body_torque_per_rotor_N=motor_mixer(.046,.013),
        rate_gain_per_s=17.,motor_time_constant_s=.04,hover_motor_thrust_N=[.348255]*4)
    mapping=dict(armor_normal=obs.target.normal.tolist(),armor_surface_center_m=obs.target.position.tolist(),
                 marker_center_m=(obs.target.position+[0.,0.,.2]).tolist())
    scene_calls=[]
    scene=SimpleNamespace(check=lambda *a,**k:scene_calls.append((a,k)) or (True,None))
    runtime=integrated.FlightRuntime(metadata,mapping,config,method=method,initialize=False,clearance=scene)
    parent=replace(parent,contact_preview=dict(time_s=1.95,earliest_window_s=1.93),aligned=.04)
    runtime.reference=parent
    runtime.alignment=dict(source='TEST_SENSOR_HISTORY')
    runtime.phase='APPROACH'
    runtime.first_plan=parent.start
    runtime.next_plan=1.
    guide=runtime.guidance
    guide.current=parent
    guide.kind='TERMINAL'
    guide.terminal=True
    guide.identity=guide.serial=7
    guide.last_command=np.full(4,.35)
    clock=[10.]
    monkeypatch.setattr(integrated.time,'perf_counter',lambda:clock[0])
    faults={}
    def estimate(now):
        result=deepcopy(template)
        result.update(time_s=now,state_time_s=now,position_m=obs.vehicle.position.tolist(),
            velocity_m_s=obs.vehicle.velocity.tolist(),rotation_body_to_local=np.eye(3).tolist(),
            angular_velocity_body_rad_s=[0.,0.,0.])
        for channel in result['channels'].values():
            channel.update(acquisition_s=now-.005,delivery_s=now,represented_s=now)
        if faults.get('epoch'):
            result['epoch_id']+=1
            for channel in result['channels'].values():channel['epoch_id']=result['epoch_id']
        if faults.get('invalid'):
            result['channels']['attitude']['valid']=False
        if faults.get('invalid_time'):
            result['channels']['attitude']['represented_s']=now+config['control_dt_s']
        return result
    monkeypatch.setattr(runtime.estimator,'estimate',estimate)
    commands=[]
    motors=np.full(4,.35)
    action=SimpleNamespace(body_rates_flu_rad_s=np.zeros(3),thrust_N=1.4)
    def command(state,reference,now):
        commands.append((state,reference,now))
        return action,motors.copy(),False
    monkeypatch.setattr(runtime.tracker,'command',command)
    candidate=replace(parent,start=1.06,previous=parent,blend=0.,blend_delay_s=.005,
        trajectory=Septic(parent.at(1.06),parent.at(parent.end-.04),parent.end-.04-1.06),
        contact_preview=dict(parent.contact_preview))
    search_calls=[]
    def search(*args,**kwargs):
        search_calls.append((args,kwargs))
        return dict(selected='TEST_QUALIFIED',selected_parameters=dict(
            center_offset_m=-.006,duration_s=1.2),candidates=[]),candidate
    monkeypatch.setattr(sc,'search',search)
    monkeypatch.setattr(integrated,'plan_reference',lambda *a,**k:pytest.fail(
        'local continuation switched back to the legacy generator'))
    screen_calls=[]
    def screen(*args,**kwargs):
        screen_calls.append((args,kwargs))
        return dict(status='SAMPLED_PASS',footprint_reserve=dict(minimum_reserve_m=.006))
    monkeypatch.setattr(sc,'sampled_screen',screen)
    monkeypatch.setattr(sc,'tracking_margin',lambda *a,**k:dict(passed=True))
    monkeypatch.setattr(sc,'continuous',lambda *a:True)
    return SimpleNamespace(runtime=runtime,guide=guide,config=config,geometry=geometry,
        parent=parent,candidate=candidate,clock=clock,faults=faults,search_calls=search_calls,
        commands=commands,screen_calls=screen_calls,scene_calls=scene_calls)


@pytest.mark.parametrize('method',['fixed','online'])
def test_runtime_terminal_continuation_uses_same_family_only_in_online_mode(monkeypatch,method):
    ctx=_terminal_runtime_fixture(monkeypatch,method=method)
    ctx.runtime.update(1.,ctx.geometry)
    assert ctx.commands[-1][1] is ctx.parent
    if method=='fixed':
        assert not ctx.search_calls and ctx.runtime.pending_reference is None
        assert not ctx.runtime.replans
        return
    assert len(ctx.search_calls)==1
    args,kwargs=ctx.search_calls[0]
    assert args[2] is ctx.parent and args[3] is ctx.runtime.tracker
    np.testing.assert_array_equal(args[4],np.full(4,.35))
    assert args[7] is ctx.config
    assert args[7]['green_guidance']['search']['handover_leads_s']==[.06,.11,.16]
    assert kwargs['parent_identity']==7 and kwargs['wall_deadline']==pytest.approx(10.029)
    assert kwargs['terminal_replan'] is True
    assert ctx.runtime.pending_reference is ctx.candidate
    assert isinstance(ctx.runtime.pending_contract,sc.LocalContactPlan)
    assert ctx.guide.pending is ctx.runtime.pending_contract
    assert ctx.runtime.pending_contract.terminal_parameters['plan_durations_s']==[1.2]
    entry=ctx.runtime.replans[-1]
    assert entry['parent_identity']==7 and entry['parent_end_s']==ctx.parent.end
    assert entry['parent_contact_s']==ctx.parent.contact_preview['time_s']
    assert entry['candidate_end_s']==ctx.candidate.end
    assert entry['expiry_s']==pytest.approx(1.065)
    assert entry['actual_application_s'] is None
    ctx.runtime.update(1.06,ctx.geometry)
    assert ctx.runtime.reference is ctx.guide.current is ctx.candidate
    assert ctx.runtime.pending_reference is ctx.runtime.pending_contract is ctx.guide.pending is None
    assert ctx.runtime.replans[-1]['status']=='APPLIED'
    assert ctx.runtime.replans[-1]['actual_application_s']==pytest.approx(1.06)
    assert ctx.commands[-1][1] is ctx.candidate
    assert len(ctx.screen_calls)==1 and len(ctx.scene_calls)==1


@pytest.mark.parametrize('fault,reason',[
    ('epoch','ESTIMATOR_EPOCH_CHANGED'),('parent','PARENT_REFERENCE_CHANGED'),
    ('expired','REFERENCE_EXPIRED'),('invalid_time','MEASUREMENT_TIME_OR_EPOCH'),
    ('late_application','APPLICATION_DEADLINE'),
])
def test_runtime_terminal_continuation_rechecks_live_application_contract(monkeypatch,fault,reason):
    ctx=_terminal_runtime_fixture(monkeypatch)
    ctx.runtime.update(1.,ctx.geometry)
    when=1.06
    if fault=='epoch':ctx.faults['epoch']=True
    elif fault=='parent':ctx.guide.identity+=1
    elif fault=='expired':when=1.07
    elif fault=='invalid_time':ctx.faults['invalid_time']=True
    else:
        def slow_scene(*args,**kwargs):
            ctx.scene_calls.append((args,kwargs))
            assert args[2]==pytest.approx(10.03)
            ctx.clock[0]=10.0305
            return True,None
        ctx.guide.clearance=SimpleNamespace(check=slow_scene)
    ctx.runtime.update(when,ctx.geometry)
    assert ctx.runtime.reference is ctx.guide.current is ctx.parent
    assert ctx.runtime.pending_reference is ctx.runtime.pending_contract is ctx.guide.pending is None
    assert ctx.runtime.replans[-1]['status']=='REJECTED'
    assert ctx.runtime.replans[-1]['reason']==reason
    assert ctx.runtime.replans[-1]['actual_application_s'] is None
    assert ctx.commands[-1][1] is ctx.parent
    if fault!='late_application':assert not ctx.screen_calls and not ctx.scene_calls


def test_runtime_invalid_attitude_stops_before_pending_reference_or_control_is_used(monkeypatch):
    ctx=_terminal_runtime_fixture(monkeypatch)
    ctx.runtime.update(1.,ctx.geometry)
    command_count=len(ctx.commands)
    ctx.faults['invalid']=True
    with pytest.raises(RuntimeError,match='ATTITUDE_ESTIMATE_UNAVAILABLE'):
        ctx.runtime.update(1.06,ctx.geometry)
    assert ctx.runtime.reference is ctx.guide.current is ctx.parent
    assert len(ctx.commands)==command_count and not ctx.screen_calls and not ctx.scene_calls


def test_terminal_continuation_refuses_precomputed_opportunities():
    obs,estimate,parent,tracker,config,geometry=setup()
    report,candidate=sc.search(obs,estimate,parent,tracker,np.full(4,.35),geometry,None,config,
        terminal_replan=True,opportunity_states=[])
    assert candidate is None and report['generated']==0
    assert report['reason']=='TERMINAL_REPLAN_REQUIRES_LIVE_OPPORTUNITIES'


def test_runtime_terminal_commitment_suppresses_query(monkeypatch):
    ctx=_terminal_runtime_fixture(monkeypatch)
    commit=ctx.config['terminal_commit_s']
    ctx.runtime.update(ctx.parent.end-commit-.05,ctx.geometry)
    assert not ctx.search_calls and ctx.runtime.pending_reference is None


def test_runtime_terminal_rejects_late_selected_application(monkeypatch):
    ctx=_terminal_runtime_fixture(monkeypatch)
    commit=ctx.config['terminal_commit_s']
    original_search=sc.search
    late=replace(ctx.candidate,start=ctx.parent.end-commit+.005)
    def search(*args,**kwargs):
        report,_=original_search(*args,**kwargs)
        return report,late
    monkeypatch.setattr(sc,'search',search)
    ctx.runtime.update(1.,ctx.geometry)
    assert len(ctx.search_calls)==1
    assert ctx.runtime.pending_reference is ctx.runtime.pending_contract is ctx.guide.pending is None
    assert ctx.runtime.replans[-1]['reason']=='TERMINAL_COMMITMENT_WINDOW'
    assert ctx.runtime.replans[-1]['parent_identity']==7
    assert ctx.runtime.replans[-1]['state_valid_at_s']==1.
    assert ctx.runtime.replans[-1]['candidate_end_s'] is None


def test_runtime_terminal_application_one_tick_after_commitment_clears_both_pending_paths(monkeypatch):
    ctx=_terminal_runtime_fixture(monkeypatch)
    latest=ctx.parent.end-ctx.config['terminal_commit_s']
    boundary_candidate=replace(ctx.candidate,start=latest,
        trajectory=Septic(ctx.parent.at(latest),ctx.parent.at(ctx.parent.end-.04),
                          ctx.parent.end-.04-latest))
    original_search=sc.search
    def search(*args,**kwargs):
        report,_=original_search(*args,**kwargs)
        return report,boundary_candidate
    monkeypatch.setattr(sc,'search',search)
    ctx.runtime.update(1.,ctx.geometry)
    assert ctx.runtime.pending_reference is boundary_candidate
    ctx.runtime.update(latest+ctx.config['control_dt_s'],ctx.geometry)
    assert ctx.runtime.reference is ctx.guide.current is ctx.parent
    assert ctx.runtime.pending_reference is ctx.runtime.pending_contract is ctx.guide.pending is None
    assert ctx.runtime.replans[-1]['reason']=='APPLICATION_COMMITMENT_WINDOW'
    assert not ctx.screen_calls and not ctx.scene_calls


def _progress_descriptor_fixture(remaining):
    obs,estimate,parent,tracker,config,geometry=setup()
    config['terminal_commit_s']=.28
    config['green_guidance']['contact_feedback']=dict(enabled=True,
        execution='LOCAL_SENSOR_ESTIMATED_CONTACT')
    parent=replace(parent,trajectory=Septic(parent.at(parent.start),parent.at(parent.end),1.5))
    parent=replace(parent,contact_preview=dict(time_s=parent.end-.005,
                                              earliest_window_s=parent.end-.06))
    now=parent.end-remaining
    obs=replace(obs,vehicle=replace(obs.vehicle,timestamp=now),
                target=replace(obs.target,timestamp=now))
    estimate['state_time_s']=now
    for channel in estimate['channels'].values():
        channel.update(acquisition_s=now-.01,delivery_s=now,represented_s=now)
    return obs,estimate,parent,tracker,config,geometry


def test_terminal_replan_descriptors_use_remaining_time_without_changing_initial_bounds():
    obs,estimate,parent,tracker,config,geometry=_progress_descriptor_fixture(1.08)
    _,choices,_=sc.descriptors(obs,estimate,parent,tracker,np.full(4,.35),geometry,config,
                              terminal_replan=True)
    assert 0<len(choices)<=9
    assert {round(c['lead_s'],2) for c in choices}=={.06,.11,.16}
    for c in choices:
        assert .85<=c['duration_s']<=1.6
        assert obs.vehicle.timestamp+c['lead_s']+c['duration_s']<=parent.end+1e-9
        assert c['terminal_progress']['latest_contact_s']==parent.contact_preview['time_s']
    assert max(c['duration_s'] for c in choices if c['opportunity']==0)==pytest.approx(1.02)
    uncommitted=replace(parent,contact_preview=None)
    _,initial,_=sc.descriptors(obs,estimate,uncommitted,tracker,np.full(4,.35),geometry,config)
    assert any(obs.vehicle.timestamp+c['lead_s']+c['duration_s']>parent.end+1e-9
               for c in initial)
    assert config['green_guidance']['inverse_arrival']['duration_bounds_s']==[.85,1.6]


def test_terminal_replan_does_not_round_insufficient_remaining_time_up_to_minimum(monkeypatch):
    obs,estimate,parent,tracker,config,geometry=_progress_descriptor_fixture(.88)
    monkeypatch.setattr(sc,'_plan_profile',lambda *a,**k:pytest.fail('Must not construct an out-of-bounds replacement'))
    report,candidate=sc.search(obs,estimate,parent,tracker,np.full(4,.35),geometry,None,config,
                               terminal_replan=True)
    assert candidate is None and report['generated']==0
    assert report['reason']=='TERMINAL_REMAINING_BELOW_DURATION_BOUND'
    assert len(report['candidates'])==3
    assert all(c['reason']=='TERMINAL_REMAINING_BELOW_DURATION_BOUND' for c in report['candidates'])
    assert max(c['duration_s'] for c in report['candidates'])==pytest.approx(.82)


@pytest.mark.parametrize('fault,reason',[
    ('end','TERMINAL_END_POSTPONED'),('contact','TERMINAL_CONTACT_POSTPONED'),
    ('missing','TERMINAL_PROGRESS_PREVIEW_REQUIRED'),('nan','TERMINAL_PROGRESS_NONFINITE_CLOCK')])
def test_terminal_progress_policy_distinguishes_end_and_actual_contact_clock(fault,reason):
    _,_,parent,_,_,_=_progress_descriptor_fixture(1.08)
    candidate=replace(parent)
    if fault=='end':candidate=replace(parent,start=parent.start+.01)
    elif fault=='contact':candidate=replace(parent,contact_preview=dict(parent.contact_preview,
        time_s=parent.contact_preview['time_s']+.01))
    elif fault=='missing':candidate=replace(parent,contact_preview=None)
    else:candidate=replace(parent,contact_preview=dict(parent.contact_preview,time_s=np.nan))
    assert sc.terminal_progress_reason(parent,candidate,.005)==reason


def test_terminal_progress_does_not_assign_false_precision_to_sampled_contact_time():
    _,_,parent,_,_,_=_progress_descriptor_fixture(1.08)
    candidate=replace(parent,contact_preview=dict(parent.contact_preview,
        time_s=parent.contact_preview['time_s']+.000004935))
    assert sc.terminal_progress_reason(parent,candidate,.005) is None
    # Preview uncertainty must not permit even a sub-tick extension of end.
    delayed_end=replace(candidate,start=parent.start+.000001)
    assert sc.terminal_progress_reason(parent,delayed_end,.005)=='TERMINAL_END_POSTPONED'


def test_runtime_terminal_progress_is_rechecked_at_selection_and_actual_application(monkeypatch):
    ctx=_terminal_runtime_fixture(monkeypatch)
    original_search=sc.search
    delayed=replace(ctx.candidate,contact_preview=dict(ctx.candidate.contact_preview,
        time_s=ctx.parent.contact_preview['time_s']+.01))
    monkeypatch.setattr(sc,'search',lambda *a,**k:(original_search(*a,**k)[0],delayed))
    ctx.runtime.update(1.,ctx.geometry)
    assert ctx.runtime.pending_reference is ctx.guide.pending is None
    assert ctx.runtime.replans[-1]['reason']=='TERMINAL_CONTACT_POSTPONED'
    assert ctx.runtime.reference is ctx.parent
    ctx=_terminal_runtime_fixture(monkeypatch)
    ctx.runtime.update(1.,ctx.geometry)
    # A mutable preview must not make an already-pending plan slip its clock.
    ctx.candidate.contact_preview['time_s']+=.01
    ctx.runtime.update(1.06,ctx.geometry)
    assert ctx.runtime.reference is ctx.parent
    assert ctx.runtime.pending_reference is ctx.guide.pending is None
    assert ctx.runtime.replans[-1]['reason']=='TERMINAL_CONTACT_POSTPONED'
    assert not ctx.screen_calls and not ctx.scene_calls


def test_terminal_replan_opportunities_are_explicit_and_keep_all_lead_slots():
    obs,estimate,parent,tracker,config,geometry=setup()
    config['terminal_commit_s']=.15
    config['green_guidance']['contact_feedback']=dict(enabled=True,
        execution='LOCAL_SENSOR_ESTIMATED_CONTACT')
    parent=replace(parent,contact_preview=dict(time_s=1.95),aligned=.04)
    tracker.dt=config['control_dt_s']
    with pytest.raises(ValueError,match='TERMINAL_ALREADY_COMMITTED'):
        sc.opportunities(obs,estimate,parent,tracker,np.ones(4),config,
                         config['green_guidance']['search'])
    when=parent.end-config['terminal_commit_s']-.10
    obs=replace(obs,vehicle=replace(obs.vehicle,timestamp=when),target=replace(obs.target,timestamp=when))
    for channel in estimate['channels'].values():
        channel.update(acquisition_s=when-.01,delivery_s=when,represented_s=when)
    states=sc.opportunities(obs,estimate,parent,tracker,np.ones(4),config,
        config['green_guidance']['search'],terminal_replan=True)
    assert len(states)==3 and states[0].observation is not None
    assert states[0].observation.vehicle.timestamp==pytest.approx(when+.06)
    assert all(item.observation is None and item.provenance['reason']=='TERMINAL_COMMITMENT_WINDOW'
               for item in states[1:])
    assert config['green_guidance']['search']['handover_leads_s']==[.06,.11,.16]
    with pytest.raises(ValueError,match='TERMINAL_ALREADY_COMMITTED'):
        when=parent.end-config['terminal_commit_s']
        obs=replace(obs,vehicle=replace(obs.vehicle,timestamp=when),target=replace(obs.target,timestamp=when))
        for channel in estimate['channels'].values():
            channel.update(acquisition_s=when-.01,delivery_s=when,represented_s=when)
        sc.opportunities(obs,estimate,parent,tracker,np.ones(4),config,
            config['green_guidance']['search'],terminal_replan=True)


@pytest.mark.parametrize('fault',['no_preview','state_conditioned','feedback','execution'])
def test_terminal_replan_opportunities_refuse_unapproved_scope(fault):
    obs,estimate,parent,tracker,config,_=setup()
    config['terminal_commit_s']=.15
    config['green_guidance']['contact_feedback']=dict(enabled=True,
        execution='LOCAL_SENSOR_ESTIMATED_CONTACT')
    parent=replace(parent,contact_preview=dict(time_s=1.95))
    if fault=='no_preview':parent=replace(parent,contact_preview=None)
    elif fault=='state_conditioned':config['green_guidance']['state_conditioned']=False
    elif fault=='feedback':config['green_guidance']['contact_feedback']['enabled']=False
    else:config['green_guidance']['contact_feedback']['execution']='NONCONTACT_DEVELOPMENT_ONLY'
    with pytest.raises(ValueError,match='TERMINAL_REPLAN_SCOPE'):
        sc.opportunities(obs,estimate,parent,tracker,np.ones(4),config,
            config['green_guidance']['search'],terminal_replan=True)


@pytest.mark.parametrize('lateral_error',[.001,.03])
def test_contact_feedback_keeps_tracking_inside_existing_reserve_and_corrects_only_excess(lateral_error):
    from rm27_non_rl.approach_feedback import requirement
    from rm27_non_rl.contact_diagnostics import diagnose
    from rm27_non_rl.arrival_selection import tracking_margin
    obs,est,parent,tracker,cfg,geo=_approach_feedback_fixture()
    obs=replace(obs,vehicle=replace(obs.vehicle,position=obs.vehicle.position+[0.,lateral_error,0.]))
    curve,diag_obs,contact_geo,contact_cfg=_contact_diagnostic_fixture(
        lateral=0.,forward_speed=.1,target=obs.target)
    diagnostic=diagnose(curve,diag_obs,contact_geo,contact_cfg,dt=.005)
    margin=tracking_margin(obs,parent,cfg,dict(axis_reserve_m=[.008,.008],horizon_s=.04))
    corrected=requirement(obs,est,parent,geo,cfg,dict(candidates=[dict(identity='measured_tracking',
        generated=True,contact_diagnostic=diagnostic,tracking_before_generation=margin)]))
    lateral=[c for c in corrected['corrections'] if c['kind']=='LATERAL']
    if lateral_error==.001:
        assert not lateral
        assert corrected['position_m'][1]==pytest.approx(obs.vehicle.position[1])
    else:
        assert lateral and lateral[0]['reason']=='OBSERVED_TRACKING_CONSUMES_EXISTING_RESERVE'
        delta=corrected['position_m'][1]-obs.vehicle.position[1]
        assert -.02000000001<=delta<0.
        assert corrected['position_m'][1]!=pytest.approx(obs.target.position[1])
        assert corrected['physical_reachability']=='NOT_RUN'


def test_tracking_feedback_does_not_double_count_an_existing_edge_correction():
    from rm27_non_rl.approach_feedback import requirement
    from rm27_non_rl.contact_diagnostics import diagnose
    from rm27_non_rl.arrival_selection import tracking_margin
    obs,est,parent,tracker,cfg,geo=_approach_feedback_fixture()
    obs=replace(obs,vehicle=replace(obs.vehicle,position=obs.vehicle.position+[0.,.015,0.]))
    curve,diag_obs,contact_geo,contact_cfg=_contact_diagnostic_fixture(
        lateral=.06,forward_speed=.1,target=obs.target)
    diagnostic=diagnose(curve,diag_obs,contact_geo,contact_cfg,dt=.005)
    margin=tracking_margin(obs,parent,cfg,dict(axis_reserve_m=[.01,.01],horizon_s=.04))
    result=requirement(obs,est,parent,geo,cfg,dict(candidates=[dict(identity='edge_and_tracking',
        generated=True,contact_diagnostic=diagnostic,tracking_before_generation=margin)]))
    lateral=[c for c in result['corrections'] if c['kind']=='LATERAL']
    assert len(lateral)==1 and lateral[0]['reason']=='SIGNED_FINITE_EDGE_DEFICIT'
    assert result['position_m'][1]-obs.vehicle.position[1]==pytest.approx(-.01)


def _moving_lifetime_fixture(available_m):
    """Synthetic proposal inputs; preserving the corridor does not qualify flight."""
    obs,_,parent,tracker,cfg,_=_approach_feedback_fixture()
    cfg['green_guidance'].update(state_conditioned=True,minimum_moving_speed_m_s=.3)
    cfg['green_guidance']['contact_feedback']['moving_splice']='DIRECT_PARENT_C3'
    upper_x=obs.vehicle.position[0]+available_m
    cfg['navigation']=dict(corridor_relative_m=[[-5.,-1.,-1.],
        [upper_x-obs.target.position[0],1.,1.]])
    request=dict(query_s=.94,distance_m=.2,parameters=[.48,.11,-.04,1.03],
        baseline_parameters=[.48,.11,-.04,1.03],position_m=[.8,0.,1.11],
        velocity_m_s=[.48,0.,-.04])
    return obs,parent,tracker,cfg,request


def test_moving_lifetime_reduces_requested_speed_before_crossing_original_corridor(monkeypatch):
    obs,parent,tracker,cfg,request=_moving_lifetime_fixture(.3)
    original=deepcopy(cfg)
    seen=[]
    def capture(observation,actual_tracker,config,previous,*,limit):
        assert observation is obs and actual_tracker is tracker and previous is parent
        assert limit==2
        seen.extend(config['green_guidance']['inverse_arrival']['contracts'])
        return []
    monkeypatch.setattr(sc,'guided_arrival',capture)
    assert sc.adjustment_choices(obs,tracker,cfg,parent,request)==[]
    assert len(seen)==2
    bounds=np.asarray(cfg['navigation']['corridor_relative_m'])+obs.target.position
    for row in seen:
        assert .3<=row['parameters'][0]<request['parameters'][0]
        assert row['velocity_m_s'][0]==pytest.approx(row['parameters'][0])
        assert np.all(np.asarray(row['position_m'])>=bounds[0]-1e-12)
        assert np.all(np.asarray(row['position_m'])<=bounds[1]+1e-12)
    assert cfg==original


def test_moving_lifetime_rejects_insufficient_room_without_lowering_minimum_speed(monkeypatch):
    obs,parent,tracker,cfg,request=_moving_lifetime_fixture(.1)
    original=deepcopy(cfg)
    seen=[]
    def capture(observation,actual_tracker,config,previous,*,limit):
        seen.extend(config['green_guidance']['inverse_arrival']['contracts'])
        assert config['green_guidance']['minimum_moving_speed_m_s']==.3
        return []
    monkeypatch.setattr(sc,'guided_arrival',capture)
    assert sc.adjustment_choices(obs,tracker,cfg,parent,request)==[]
    assert seen==[]
    assert cfg==original


def test_moving_lifetime_uses_requirement_absolute_query_clock(monkeypatch):
    from rm27_non_rl import green_guidance
    obs,parent,tracker,cfg,request=_moving_lifetime_fixture(1.65)
    obs=replace(obs,vehicle=replace(obs.vehicle,timestamp=18.3))
    request['query_s']=18.24
    calls=[]
    def reserve(config,adoption,next_query=None):
        calls.append((adoption,next_query))
        return .8
    monkeypatch.setattr(green_guidance,'moving_duration_floor',reserve)
    monkeypatch.setattr(sc,'guided_arrival',lambda *a,**k:[])
    sc.adjustment_choices(obs,tracker,cfg,parent,request)
    np.testing.assert_allclose(calls,[(18.3,18.44),(18.3,18.44)],atol=1e-12,rtol=0.)


def test_moving_lifetime_real_generator_preserves_original_corridor_endpoint():
    obs,parent,tracker,cfg,request=_moving_lifetime_fixture(1.65)
    proposals=sc.adjustment_choices(obs,tracker,cfg,parent,request)
    assert 0<len(proposals)<=2
    bounds=np.asarray(cfg['navigation']['corridor_relative_m'])+obs.target.position
    for _,ref,details in proposals:
        endpoint=ref.at(ref.end)[0]
        assert np.all(endpoint>=bounds[0]-1e-9)
        assert np.all(endpoint<=bounds[1]+1e-9)
        assert endpoint[0]==pytest.approx(.65)
        assert ref.at(ref.end)[1][0]>=cfg['green_guidance']['minimum_moving_speed_m_s']
        np.testing.assert_allclose(ref.at(ref.start),parent.at(ref.start),atol=1e-10,rtol=0.)
        assert details['lifetime_distance_joint_proposal'] is True
        assert details['reference_endpoint_is_entry_point'] is False
    # These are generated proposals, not checker PASS or physically adopted references.


def test_short_terminal_lead_preserves_guidance_states_config_and_replan_timing():
    obs, estimate, parent, tracker, cfg, _ = setup()
    cfg['green_guidance']['contact_feedback'] = dict(enabled=True,
        execution='LOCAL_SENSOR_ESTIMATED_CONTACT', terminal_first_apply_lead_s=.04)
    original = deepcopy(cfg)
    baseline = sc.opportunities(obs, estimate, parent, tracker, np.ones(4), cfg,
                                 cfg['green_guidance']['search'])
    selected = sc.terminal_opportunities(obs, estimate, parent, tracker, np.ones(4), cfg,
        cfg['green_guidance']['search'], baseline_states=baseline)
    assert [s.observation.vehicle.timestamp for s in baseline] == [1.06, 1.11, 1.16]
    assert [s.observation.vehicle.timestamp for s in selected] == [1.04, 1.11, 1.16]
    assert cfg == original
    assert selected[0].provenance['lead_policy']['scope'] == 'INITIAL_LOCAL_TERMINAL_ONLY'
    # A terminal replan retains the original lead grid and commitment guards.
    cfg['terminal_commit_s'] = .15
    committed = replace(parent, contact_preview=dict(time_s=1.95))
    replans = sc.terminal_opportunities(obs, estimate, committed, tracker, np.ones(4), cfg,
        cfg['green_guidance']['search'], terminal_replan=True)
    assert [s.observation.vehicle.timestamp for s in replans] == [1.06, 1.11, 1.16]


@pytest.mark.parametrize('lead', [.03, .031, .041, .07, True, float('nan')])
def test_short_terminal_lead_rejects_timing_and_scope_bypass(lead):
    obs, estimate, parent, tracker, cfg, _ = setup()
    cfg['green_guidance']['contact_feedback'] = dict(enabled=True,
        execution='LOCAL_SENSOR_ESTIMATED_CONTACT', terminal_first_apply_lead_s=lead)
    with pytest.raises(ValueError, match='INVALID_LOCAL_TERMINAL_FIRST_LEAD'):
        sc.terminal_opportunities(obs, estimate, parent, tracker, np.ones(4), cfg,
                                  cfg['green_guidance']['search'])
    cfg['green_guidance']['contact_feedback'].update(
        execution='NONCONTACT_DEVELOPMENT_ONLY', terminal_first_apply_lead_s=.04)
    with pytest.raises(ValueError, match='INVALID_LOCAL_TERMINAL_FIRST_LEAD'):
        sc.terminal_opportunities(obs, estimate, parent, tracker, np.ones(4), cfg,
                                  cfg['green_guidance']['search'])


def test_coupled_normal_coast_policy_preserves_baseline_or_changes_timing_and_shape_together():
    obs, estimate, parent, tracker, cfg, geo = setup()
    tracker.dt = .005
    cfg['braking_forward_waypoint'] = [.01, .01, 0., 0.]
    cfg['braking_vertical_waypoint'] = [0., 0., 0., 0.]
    cfg['green_guidance']['contact_feedback'] = dict(enabled=True,
        execution='LOCAL_SENSOR_ESTIMATED_CONTACT', terminal_first_apply_lead_s=.04,
        normal_coast_selection=True)
    original = deepcopy(cfg)
    baseline = sc.opportunities(obs, estimate, parent, tracker, np.ones(4), cfg,
                                cfg['green_guidance']['search'])
    # Distant endpoint: a forward-biased knot need not be removed.
    kept = sc.terminal_opportunities(obs, estimate, parent, tracker, np.ones(4), cfg,
        cfg['green_guidance']['search'], baseline_states=baseline, geometry=geo)
    assert kept is baseline
    # Move the terminal much closer while retaining measured state and parent.
    close = SimpleNamespace(terminal=lambda target, config: (
        np.array([.02, 0., 1.]), np.zeros(3), np.zeros(3), np.eye(3)))
    selected = sc.terminal_opportunities(obs, estimate, parent, tracker, np.ones(4), cfg,
        cfg['green_guidance']['search'], baseline_states=baseline, geometry=close)
    assert selected[0].observation.vehicle.timestamp == 1.04
    assert [s.observation.vehicle.timestamp for s in baseline] == [1.06, 1.11, 1.16]
    receipts = [s.provenance['lead_policy']['normal_coast_selection'] for s in selected]
    assert all(r == receipts[0] and r['remove_inward_bias'] for r in receipts)
    effective = sc.parameters_for(cfg, -.008, .85, .04, [0., 0.])
    assert effective['braking_forward_waypoint'] == [0., .01, 0., 0.]
    assert effective['braking_vertical_waypoint'] == [0., 0., 0., 0.]
    assert cfg == original
    # Replanning keeps its original time grid, without rerunning the first guard.
    cfg['terminal_commit_s'] = .15
    terminal = replace(parent, contact_preview=dict(time_s=1.95))
    replans = sc.terminal_opportunities(obs, estimate, terminal, tracker, np.ones(4), cfg,
        cfg['green_guidance']['search'], terminal_replan=True)
    assert [s.observation.vehicle.timestamp for s in replans] == [1.06, 1.11, 1.16]


@pytest.mark.parametrize('policy,lead', [('yes', .04), (True, None), (True, .03)])
def test_coupled_normal_coast_policy_rejects_invalid_configuration_before_retaining_baseline(policy, lead):
    obs, estimate, parent, tracker, cfg, geo = setup()
    cfg['green_guidance']['contact_feedback'] = dict(enabled=True,
        execution='LOCAL_SENSOR_ESTIMATED_CONTACT', normal_coast_selection=policy)
    if lead is not None:
        cfg['green_guidance']['contact_feedback']['terminal_first_apply_lead_s'] = lead
    with pytest.raises(ValueError, match='INVALID_'):
        sc.terminal_opportunities(obs, estimate, parent, tracker, np.ones(4), cfg,
            cfg['green_guidance']['search'], geometry=geo)


@pytest.mark.parametrize('alignments', [[], 'bad', [.06, .06], [True]])
def test_normal_coast_guard_uses_existing_alignment_validation(alignments):
    obs, estimate, parent, tracker, cfg, geo = setup()
    tracker.dt = .005
    cfg['green_guidance']['contact_feedback'] = dict(enabled=True,
        execution='LOCAL_SENSOR_ESTIMATED_CONTACT', normal_coast_selection=True,
        terminal_first_apply_lead_s=.04, alignment_candidates_s=alignments)
    with pytest.raises(ValueError, match='INVALID_LOCAL_ALIGNMENT_CANDIDATES'):
        sc.terminal_opportunities(obs, estimate, parent, tracker, np.ones(4), cfg,
            cfg['green_guidance']['search'], geometry=geo)



def test_search_does_not_start_second_dense_stage_that_cannot_fit_observed_query_cost(monkeypatch):
    obs, estimate, parent, tracker, cfg, geo = setup()
    obs = replace(obs, target=replace(obs.target, normal=np.array([-.8, 0., .6])))
    tracker.dt = .005
    cfg['flight_box_relative_m'] = [[-2., -2., -2.], [2., 2., 2.]]
    cfg['green_guidance']['contact_feedback'] = dict(enabled=True)
    wall = [0.]
    screens = []
    def producer(*args, **kwargs):
        wall[0] += .003
        ref = SimpleNamespace(construction_receipt={})
        kwargs['diagnostics'].append(dict(rejection=None))
        kwargs['reference_observer'](ref)
        return ref
    def screen(*args, **kwargs):
        screens.append(args[0])
        wall[0] += .012
        return dict(status='FAIL')
    monkeypatch.setattr(sc, '_plan_profile', producer)
    monkeypatch.setattr(sc, 'sampled_screen', screen)
    report, candidate = sc.search(obs, estimate, parent, tracker, np.ones(4), geo, None,
                                  cfg, wall_deadline=.020, clock=lambda: wall[0])
    assert candidate is None
    assert len(screens) == 1
    skipped = [r for r in report['candidates'] if r['reason'] == 'DENSE_SCREEN_BUDGET']
    assert len(skipped) == 1 and skipped[0]['dense_stage']['status'] == 'NOT_RUN'
    assert skipped[0]['status'] == 'NOT_RUN'
    assert 'independent' not in skipped[0]
    assert report['decision'] == 'CONTINUE_GUIDANCE'


def test_terminal_rejection_reserves_next_tick_fresh_brake_support():
    from rm27_non_rl.asm2_contact_control import Reference
    from rm27_contact_physics.control import Septic
    obs,est,parent,tracker,cfg,geo = setup()
    zeros=np.zeros(3)
    boundary=(np.array([0.,0.,1.]),zeros,zeros,zeros)
    parent=Reference(Septic(boundary,boundary,2.599513),0.)
    early=sc.terminal_rejection_support(parent,1.94,cfg,.005,now=1.88)
    assert early['passed']
    assert early['next_query_s']==pytest.approx(1.945)
    assert early['brake_application_s']==pytest.approx(2.005)
    assert early['required_until_s']==pytest.approx(2.510)
    late=sc.terminal_rejection_support(parent,2.07,cfg,.005,now=2.01)
    assert not late['passed']
    assert late['required_until_s']==pytest.approx(2.640)


def test_rejected_terminal_queries_next_tick_with_fresh_observation(monkeypatch):
    obs,est,parent,tracker,cfg,geo,guide,future,terminal,wall,calls=_local_contact_dispatch_fixture(monkeypatch)
    sc.update(guide,obs,est,tracker,geo)
    monkeypatch.setattr(sc,'tracking_margin',lambda *a:dict(passed=False))
    sc.update(guide,future,_estimate_at(est,1.06),tracker,geo)
    assert len(calls['search'])==1
    later=replace(future,vehicle=replace(future.vehicle,timestamp=1.06+tracker.dt))
    def fresh(observation, estimate, *args, **kwargs):
        assert observation is later
        assert all(c['represented_s']==later.vehicle.timestamp for c in estimate['channels'].values())
        raise RuntimeError('FRESH_NEXT_TICK_QUERY')
    monkeypatch.setattr(sc,'search',fresh)
    with pytest.raises(RuntimeError,match='FRESH_NEXT_TICK_QUERY'):
        sc.update(guide,later,_estimate_at(est,later.vehicle.timestamp),tracker,geo)


def test_terminal_without_rejection_time_uses_this_query_checked_brake(monkeypatch):
    from rm27_non_rl import green_guidance
    obs,est,parent,tracker,cfg,geo,guide,future,terminal,wall,calls=_local_contact_dispatch_fixture(monkeypatch)
    brake=replace(parent,start=future.vehicle.timestamp,previous=parent)
    monkeypatch.setattr(sc,'terminal_rejection_support',lambda *a,**k:dict(passed=False))
    monkeypatch.setattr(green_guidance,'approach_reference',lambda *a,**k:brake)
    monkeypatch.setattr(sc,'adjustment_feasible',lambda *a:True)
    checked=[]
    guide.strict_clearance=SimpleNamespace(check=lambda ref,*a: (checked.append(ref) or True,None))
    sc.update(guide,obs,est,tracker,geo)
    assert checked==[brake]
    assert guide.pending.kind=='BRAKE' and guide.pending.reference is brake
    assert any(a.get('reason')=='TERMINAL_REJECTION_BRAKE_SUPPORT'
               for a in guide.events[-1]['adjustments'])
