"""Scheduler-only CPU regressions; mocked positives do not qualify real flight.

The dependency seams below isolate whole-query scheduling from candidate
physics. Original production screens are exercised separately in the registered
recorded-prefix experiment; no simulation or optimizer is invoked here.
"""
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from rm27_non_rl import green_guidance
from rm27_non_rl import state_conditioned as sc
from test_asm2_contact import _HandoverGateSpy
from test_state_conditioned import setup


def scheduler(monkeypatch, *, terminal=False, moving=True):
    obs, estimate, parent, tracker, config, geometry = setup()
    config['green_guidance']['contact_feedback'] = dict(enabled=True)
    tracker.dt = config['control_dt_s']
    clock = [10.]
    monkeypatch.setattr(sc.time, 'perf_counter', lambda: clock[0])
    calls = []
    guide = green_guidance.GreenGuidance(config, None, obs.target.position)
    guide.current, guide.started, guide.kind = parent, .76, 'MOVING'
    guide.identity = guide.serial = 7
    guide.next_query = obs.vehicle.timestamp
    guide.last_command = np.full(4, .25)
    guide.moving_support = lambda *a, **k: dict(passed=True, reason=None)
    future = replace(obs, vehicle=replace(obs.vehicle, timestamp=1.06))
    states = [SimpleNamespace(observation=future, activation=np.full(4, .5))]
    proposed = replace(parent, start=1.06)
    brake = replace(parent, start=1.06, aligned=.1)
    terminal_reference = replace(parent, start=1.06, aligned=.04)
    prefix = sc.NoncontactPrefix(terminal_reference.trajectory, terminal_reference.start,
        previous=parent, terminal_reference=terminal_reference,
        brake_reference=replace(brake, start=1.66), terminal_parameters=config)
    gate = _HandoverGateSpy()
    guide.prefix_gate = gate

    def opportunities(*args):
        calls.append(('opportunities',))
        return states

    def search(*args, **kwargs):
        calls.append(('search', kwargs))
        assert kwargs['opportunity_states'] is states
        assert kwargs['wall_deadline'] == pytest.approx(10.024)
        clock[0] = 10.023
        return dict(candidates=[], selected_parameters=dict(
            center_offset_m=-.008, duration_s=1.6)), (terminal_reference if terminal else None)

    def clearance(*args, **kwargs):
        calls.append(('clearance', args[0]))
        return True, None

    def feasible(*args):
        calls.append(('dynamics', args[1]))
        expected = tracker.expected_activation if args[1] is prefix else states[0].activation
        np.testing.assert_array_equal(args[-1], expected)
        return True

    def choices(*args):
        calls.append(('adjustments',))
        return [(0., proposed, {})] if moving else []

    def brake_reference(*args, **kwargs):
        calls.append(('brake', kwargs['kind']))
        assert kwargs['kind'] == 'BRAKE'
        return brake

    request = dict(position_m=obs.vehicle.position.tolist(), query_s=1.,
        parent_start_s=parent.start, epoch=estimate['epoch_id'], expires_s=1.2,
        parameters=[.3, 0., 0., 1.2])
    monkeypatch.setattr(sc, 'opportunities', opportunities)
    monkeypatch.setattr(sc, 'search', search)
    monkeypatch.setattr(sc, 'entry_requirement', lambda *a: deepcopy(request))
    monkeypatch.setattr(sc, 'adjustment_choices', choices)
    monkeypatch.setattr(sc, 'adjustment_feasible', feasible)
    monkeypatch.setattr(sc, 'continuous', lambda *a: True)
    monkeypatch.setattr(green_guidance, 'approach_reference', brake_reference)
    monkeypatch.setattr(sc, 'prefix_package', lambda *a, **k:
        (prefix, dict(passed=True, reason=None)))
    monkeypatch.setattr(sc, 'sampled_screen', lambda *a, **k: dict(status='SAMPLED_PASS'))
    monkeypatch.setattr(sc, 'tracking_margin', lambda *a, **k: dict(passed=True))
    guide.strict_clearance = guide.clearance = SimpleNamespace(check=clearance)
    return SimpleNamespace(obs=obs, estimate=estimate, parent=parent, tracker=tracker,
        config=config, geometry=geometry, guide=guide, clock=clock, calls=calls,
        states=states, proposed=proposed, brake=brake, terminal=terminal_reference,
        prefix=prefix, gate=gate, future=future)


def test_reserved_phase_reuses_forecast_and_checks_adjustment(monkeypatch):
    ctx = scheduler(monkeypatch)
    original_activation = ctx.tracker.expected_activation.copy()
    returned, phase = sc.update(ctx.guide, ctx.obs, ctx.estimate, ctx.tracker, ctx.geometry)
    assert returned is ctx.parent and phase == 'GUIDANCE_MOVING'
    assert [c[0] for c in ctx.calls].count('opportunities') == 1
    assert ctx.guide.pending.reference is ctx.proposed
    assert ctx.guide.pending.kind == 'MOVING'
    assert ('dynamics', ctx.proposed) in ctx.calls
    assert ('clearance', ctx.proposed) in ctx.calls
    assert not ctx.gate.prepared and not ctx.gate.authorized
    event = ctx.guide.events[-1]
    assert event['terminal_phase_budget_s'] == pytest.approx(.024)
    assert event['adjustment_dispatch_reserved_s'] == pytest.approx(.006)
    assert event['terminal_phase_budget_s']+event['adjustment_dispatch_reserved_s']==pytest.approx(.03)
    assert event['solve_wall_s'] < .03
    np.testing.assert_array_equal(ctx.tracker.expected_activation, original_activation)


def test_no_terminal_or_moving_candidate_checks_brake_before_pending(monkeypatch):
    ctx = scheduler(monkeypatch, moving=False)
    sc.update(ctx.guide, ctx.obs, ctx.estimate, ctx.tracker, ctx.geometry)
    assert ctx.guide.pending.reference is ctx.brake
    assert ctx.guide.pending.kind == 'BRAKE'
    assert ('brake', 'BRAKE') in ctx.calls
    assert ('dynamics', ctx.brake) in ctx.calls
    assert ('clearance', ctx.brake) in ctx.calls
    assert not ctx.gate.prepared
    # This checks software selection only; no native hold/exit is claimed.
    assert ctx.guide.events[-1]['action'] == 'BRAKE'


def test_qualified_terminal_retains_priority_and_authority(monkeypatch):
    ctx = scheduler(monkeypatch, terminal=True)
    sc.update(ctx.guide, ctx.obs, ctx.estimate, ctx.tracker, ctx.geometry)
    assert ctx.guide.pending.reference is ctx.prefix
    assert ctx.guide.pending.kind == 'TERMINAL_PREFIX'
    assert len(ctx.gate.prepared) == 1
    assert not any(c[0] in ('adjustments', 'brake') for c in ctx.calls)
    # Application must still run full current-state checks and authority.
    sc.update(ctx.guide, ctx.future, ctx.estimate, ctx.tracker, ctx.geometry)
    assert ctx.guide.current is ctx.prefix
    assert len(ctx.gate.authorized) == 1
    assert ('dynamics', ctx.prefix) in ctx.calls
    assert ('clearance', ctx.prefix) in ctx.calls


@pytest.mark.parametrize('terminal,supported,expected',[
    (False,True,None),(True,True,'TERMINAL_PREFIX'),(False,False,'BRAKE')])
def test_transverse_settling_preserves_supported_motion_but_keeps_terminal_and_urgent_exit(
        monkeypatch,terminal,supported,expected):
    from rm27_non_rl.minco_terminal import DeferredReference
    ctx=scheduler(monkeypatch,terminal=terminal,moving=False)
    current=DeferredReference(ctx.parent.trajectory,ctx.parent.start,motion=ctx.parent,
        construction_receipt=dict(transverse_settling_at_s=1.5))
    ctx.guide.current=current
    ctx.guide.moving_support=lambda *a,**k:dict(passed=supported,
        reason=None if supported else 'INSUFFICIENT_SUCCESSOR_SUPPORT')
    returned,phase=sc.update(ctx.guide,ctx.obs,ctx.estimate,ctx.tracker,ctx.geometry)
    assert returned is current and phase=='GUIDANCE_MOVING'
    assert sum(call[0]=='search' for call in ctx.calls)==1
    if expected is None:
        assert ctx.guide.pending is None
        assert not any(call[0] in ('adjustments','brake') for call in ctx.calls)
    else:
        assert ctx.guide.pending.kind==expected
        if terminal:
            assert ctx.guide.pending.reference is ctx.prefix and len(ctx.gate.prepared)==1
            assert not any(call[0] in ('adjustments','brake') for call in ctx.calls)
        else:
            assert ctx.guide.pending.reference is ctx.brake
            assert ('dynamics',ctx.brake) in ctx.calls and ('clearance',ctx.brake) in ctx.calls


def test_final_dispatch_cost_cannot_leave_late_pending(monkeypatch):
    ctx = scheduler(monkeypatch)

    def guard(*args):
        ctx.clock[0] = 10.031

    ctx.guide.handover_gate = SimpleNamespace(guard=guard)
    returned, phase = sc.update(ctx.guide, ctx.obs, ctx.estimate, ctx.tracker, ctx.geometry)
    assert returned is ctx.parent and phase == 'GUIDANCE_MOVING'
    assert ctx.guide.pending is None and ctx.guide.pending_arrival is None
    assert ctx.guide.events[-1]['reason'] == 'SOLVER_DEADLINE'
    assert ctx.guide.events[-1]['solve_wall_s'] == pytest.approx(.031)


def _local_allocation(monkeypatch, *, ready=False, supported=True, terminal=False,
                      expected_budget=.029, tracking_ready=True):
    from rm27_non_rl.minco_terminal import DeferredReference
    from test_state_conditioned import _local_contact_dispatch_fixture
    obs,estimate,parent,tracker,config,geometry,guide,future,candidate,clock,calls=(
        _local_contact_dispatch_fixture(monkeypatch))
    current=DeferredReference(parent.trajectory,parent.start,motion=parent,
        construction_receipt=dict(transverse_settling_at_s=.9 if ready else 1.5))
    guide.current=current
    if not tracking_ready:
        monkeypatch.setattr(sc,'tracking_margin',lambda *a,**k:dict(passed=False))
    support_calls=[]
    def support(reference,now):
        support_calls.append((reference,now))
        return dict(passed=supported,
            reason=None if supported else 'INSUFFICIENT_SUCCESSOR_SUPPORT')
    guide.moving_support=support
    budget=expected_budget
    phase_order=[]
    def search(*args,**kwargs):
        phase_order.append('search')
        calls['search'].append((args,kwargs))
        assert kwargs['wall_deadline']==pytest.approx(10.+budget)
        clock[0]=10.+budget-.0005
        return dict(candidates=[],selected_parameters=dict(
            center_offset_m=-.006,duration_s=1.2)),candidate if terminal else None
    monkeypatch.setattr(sc,'search',search)
    adjustment_calls=[]
    monkeypatch.setattr(sc,'adjustment_choices',lambda *a:
        adjustment_calls.append('choices') or [])
    brake=replace(parent,start=future.vehicle.timestamp)
    def approach(*args,**kwargs):
        assert kwargs['kind']=='BRAKE'
        phase_order.append('brake')
        adjustment_calls.append('brake')
        return brake
    def dynamics(*args):
        phase_order.append('dynamics')
        adjustment_calls.append('dynamics')
        return True
    monkeypatch.setattr(green_guidance,'approach_reference',approach)
    monkeypatch.setattr(sc,'adjustment_feasible',dynamics)
    def geometry_check(*args,**kwargs):
        phase_order.append('geometry')
        adjustment_calls.append('geometry')
        return True,None
    guide.strict_clearance=SimpleNamespace(check=geometry_check)
    return SimpleNamespace(obs=obs,estimate=estimate,parent=current,tracker=tracker,
        config=config,geometry=geometry,guide=guide,clock=clock,calls=calls,
        future=future,terminal=candidate,brake=brake,budget=budget,
        adjustment_calls=adjustment_calls,support_calls=support_calls,
        phase_order=phase_order)


@pytest.mark.parametrize('terminal',[False,True])
def test_local_supported_settling_reuses_adjustment_reserve_only_when_not_due(
        monkeypatch,terminal):
    ctx=_local_allocation(monkeypatch,terminal=terminal)
    returned,phase=sc.update(ctx.guide,ctx.obs,ctx.estimate,ctx.tracker,ctx.geometry)
    assert returned is ctx.parent and phase=='GUIDANCE_MOVING'
    assert ctx.support_calls==[(ctx.parent,ctx.obs.vehicle.timestamp)]
    assert not ctx.adjustment_calls
    event=ctx.guide.events[-1]
    assert event['terminal_phase_budget_s']==pytest.approx(.029)
    assert event['adjustment_dispatch_reserved_s']==pytest.approx(.001)
    assert event['final_bookkeeping_reserved_s']==pytest.approx(.001)
    assert event['allocation_reason']=='SUPPORTED_PARENT_SUCCESSOR'
    assert not event['query_local_brake_checked']
    assert event['solve_wall_s']==pytest.approx(.0285)
    if terminal:
        assert isinstance(ctx.guide.pending,sc.LocalContactPlan)
        assert ctx.guide.pending.kind=='TERMINAL'
        assert ctx.guide.pending.reference is ctx.terminal
    else:
        assert ctx.guide.pending is None and event['status']=='CONTINUE'


@pytest.mark.parametrize('terminal',[False,True])
def test_local_ready_supported_parent_keeps_full_terminal_budget(monkeypatch,terminal):
    ctx=_local_allocation(monkeypatch,ready=True,supported=True,terminal=terminal)
    sc.update(ctx.guide,ctx.obs,ctx.estimate,ctx.tracker,ctx.geometry)
    event=ctx.guide.events[-1]
    assert event['terminal_phase_budget_s']==pytest.approx(.029)
    assert event['adjustment_dispatch_reserved_s']==pytest.approx(.001)
    assert event['final_bookkeeping_reserved_s']==pytest.approx(.001)
    assert event['allocation_reason']=='SUPPORTED_PARENT_SUCCESSOR'
    assert event['solve_wall_s']==pytest.approx(.0285)
    if terminal:
        assert ctx.guide.pending.kind=='TERMINAL'
        assert ctx.guide.pending.reference is ctx.terminal
        assert not ctx.adjustment_calls
        assert not event['query_local_brake_checked']
    else:
        assert ctx.guide.pending.kind=='BRAKE'
        assert ctx.guide.pending.reference is ctx.brake
        assert ctx.adjustment_calls==['choices','brake','dynamics','geometry']
        assert ctx.phase_order==['search','brake','dynamics','geometry']
        assert event['query_local_brake_qualified']


@pytest.mark.parametrize('terminal',[False,True])
@pytest.mark.parametrize('tracking_ready,budget',[(True,.029),(False,.020)])
def test_local_short_parent_checks_brake_once_before_search_and_keeps_terminal_priority(
        monkeypatch,terminal,tracking_ready,budget):
    ctx=_local_allocation(monkeypatch,supported=False,terminal=terminal,
                          expected_budget=budget,tracking_ready=tracking_ready)
    sc.update(ctx.guide,ctx.obs,ctx.estimate,ctx.tracker,ctx.geometry)
    event=ctx.guide.events[-1]
    assert ctx.phase_order==['brake','dynamics','geometry','search']
    assert ctx.adjustment_calls.count('brake')==1
    assert ctx.adjustment_calls.count('dynamics')==1
    assert ctx.adjustment_calls.count('geometry')==1
    assert event['terminal_phase_budget_s']==pytest.approx(budget)
    assert event['adjustment_dispatch_reserved_s']==pytest.approx(.03-budget)
    assert event['terminal_budget_tracking_ready'] is tracking_ready
    assert event['allocation_reason']=='CHECKED_QUERY_LOCAL_BRAKE'
    assert event['query_local_brake_checked'] and event['query_local_brake_qualified']
    assert ctx.guide.pending.kind==('TERMINAL' if terminal else 'BRAKE')
    assert ctx.guide.pending.reference is (ctx.terminal if terminal else ctx.brake)
    if terminal:
        assert 'choices' not in ctx.adjustment_calls
    # This is one software decision, not physical adoption or a stable hold.
    assert event['status']=='PENDING' and event['solve_wall_s']==pytest.approx(budget-.0005)


@pytest.mark.parametrize('valid',[False,True])
def test_tracking_budget_keeps_full_time_for_unknown_or_mixed_opportunities(monkeypatch,valid):
    ctx=_local_allocation(monkeypatch,supported=False,terminal=True)
    states=[SimpleNamespace(observation=None,activation=np.ones(4))]
    if valid:
        states.extend(SimpleNamespace(observation=replace(ctx.future,
            vehicle=replace(ctx.future.vehicle,timestamp=t)),activation=np.ones(4))
            for t in (1.06,1.11))
    else:
        # Retain a valid adjustment opportunity, while simulating an unavailable
        # tracking assessment; None is never evidence of an unsettled entry.
        states.append(SimpleNamespace(observation=ctx.future,activation=np.ones(4)))
    monkeypatch.setattr(sc,'opportunities',lambda *a:states)
    monkeypatch.setattr(sc,'tracking_margin',lambda observation,*a,**k:
        dict(passed=(observation.vehicle.timestamp>1.1) if valid else None))
    sc.update(ctx.guide,ctx.obs,ctx.estimate,ctx.tracker,ctx.geometry)
    assert ctx.guide.events[-1]['terminal_phase_budget_s']==pytest.approx(.029)


@pytest.mark.parametrize('terminal',[False,True])
@pytest.mark.parametrize('fault,reason',[
    ('support','BRAKE_PARENT_SUPPORT'),
    ('dynamics','BRAKE_DYNAMICS'),
    ('geometry','FORBIDDEN_SCENE_CONTACT'),
    ('continuity','BRAKE_DISCONTINUITY'),
])
def test_local_unqualified_brake_never_dispatches_or_blocks_independent_terminal(
        monkeypatch,terminal,fault,reason):
    ctx=_local_allocation(monkeypatch,supported=False,terminal=terminal)
    if fault=='support':
        monkeypatch.setattr(sc,'parent_support',lambda *a,**k:dict(passed=False))
    elif fault=='dynamics':
        monkeypatch.setattr(sc,'adjustment_feasible',lambda *a,**k:False)
    elif fault=='geometry':
        ctx.guide.strict_clearance=SimpleNamespace(check=lambda *a,**k:
            (False,'FORBIDDEN_SCENE_CONTACT'))
    else:
        monkeypatch.setattr(sc,'continuous',lambda *a,**k:False)
    sc.update(ctx.guide,ctx.obs,ctx.estimate,ctx.tracker,ctx.geometry)
    event=ctx.guide.events[-1]
    brakes=[row for row in event['adjustments'] if row['kind']=='BRAKE']
    assert len(brakes)==1 and not brakes[0]['passed'] and brakes[0]['reason']==reason
    assert event['query_local_brake_checked'] and not event['query_local_brake_qualified']
    assert event['allocation_reason']=='NO_QUALIFIED_QUERY_LOCAL_EXIT'
    assert len(ctx.calls['search'])==1
    if terminal:
        assert ctx.guide.pending.reference is ctx.terminal
        assert ctx.guide.pending.kind=='TERMINAL' and event['status']=='PENDING'
    else:
        assert ctx.guide.pending is None and event['status']=='REJECTED'


@pytest.mark.parametrize(('fault','reason'),[
    ('epoch','ESTIMATOR_EPOCH_CHANGED'),
    ('parent','PARENT_REFERENCE_CHANGED'),
    ('invalid','ESTIMATE_UNAVAILABLE'),
    ('expiry','REFERENCE_EXPIRED'),
])
def test_local_terminal_application_rejects_changed_contract_before_qualification(
        monkeypatch,fault,reason):
    ctx=_local_allocation(monkeypatch,terminal=True)
    sc.update(ctx.guide,ctx.obs,ctx.estimate,ctx.tracker,ctx.geometry)
    assert ctx.guide.pending.kind=='TERMINAL'
    estimate=deepcopy(ctx.estimate)
    when=ctx.future.vehicle.timestamp
    if fault=='epoch':
        estimate['epoch_id']+=1
    elif fault=='parent':
        ctx.guide.identity+=1
    elif fault=='invalid':
        estimate['channels']['attitude']['valid']=False
    else:
        when+=.01
    obs=replace(ctx.future,vehicle=replace(ctx.future.vehicle,timestamp=when))
    sc.update(ctx.guide,obs,estimate,ctx.tracker,ctx.geometry)
    assert ctx.guide.current is ctx.parent and ctx.guide.pending is None
    assert not ctx.calls['screen'] and not ctx.calls['scene'] and not ctx.calls['tracking']
    assert ctx.guide.events[-1]['status']=='REJECTED'
    assert ctx.guide.events[-1]['reason']==reason


def test_local_extended_terminal_budget_still_rejects_late_final_dispatch(monkeypatch):
    ctx=_local_allocation(monkeypatch,terminal=True)
    dispatch=ctx.guide._dispatch
    pending_at_dispatch=[]
    def slow_dispatch(*args):
        pending_at_dispatch.append(ctx.guide.pending.kind)
        value=dispatch(*args)
        ctx.clock[0]=10.0305
        return value
    ctx.guide._dispatch=slow_dispatch
    returned,phase=sc.update(ctx.guide,ctx.obs,ctx.estimate,ctx.tracker,ctx.geometry)
    assert returned is ctx.parent and phase=='GUIDANCE_MOVING'
    assert pending_at_dispatch==['TERMINAL']
    assert ctx.guide.pending is None and ctx.guide.pending_arrival is None
    assert not ctx.guide.terminal and not ctx.adjustment_calls
    assert ctx.guide.events[-1]['reason']=='SOLVER_DEADLINE'
    assert ctx.guide.events[-1]['solve_wall_s']==pytest.approx(.0305)


def test_last_brake_query_reserves_dispatch_even_with_ready_tracking(monkeypatch):
    ctx=_local_allocation(monkeypatch,supported=False,expected_budget=.020)
    # This parent can cover today's brake, but not a fresh brake next period.
    ctx.config['plan_period_s']=ctx.parent.end-ctx.obs.vehicle.timestamp
    sc.update(ctx.guide,ctx.obs,ctx.estimate,ctx.tracker,ctx.geometry)
    event=ctx.guide.events[-1]
    assert event['terminal_budget_tracking_ready'] is True
    assert not event['next_period_brake_support']['passed']
    assert ctx.guide.pending.kind=='BRAKE'
    assert event['solve_wall_s']<.03


def test_short_parent_query_overrun_retries_fresh_next_tick(monkeypatch):
    ctx=_local_allocation(monkeypatch,supported=False)
    def overdue(*args,**kwargs):
        ctx.clock[0]=10.031
        return dict(candidates=[],selected_parameters=None),None
    monkeypatch.setattr(sc,'search',overdue)
    sc.update(ctx.guide,ctx.obs,ctx.estimate,ctx.tracker,ctx.geometry)
    assert ctx.guide.pending is None
    assert ctx.guide.events[-1]['reason']=='SOLVER_DEADLINE'
    assert ctx.guide.next_query==pytest.approx(ctx.obs.vehicle.timestamp+ctx.tracker.dt)
    assert ctx.phase_order==['brake','dynamics','geometry']


@pytest.mark.parametrize('late_dispatch',[False,True])
def test_prechecked_brake_can_dispatch_in_bookkeeping_reserve_but_never_after_30ms(
        monkeypatch,late_dispatch):
    ctx=_local_allocation(monkeypatch,supported=False,terminal=False,tracking_ready=False)
    def search(*args,**kwargs):
        ctx.phase_order.append('search')
        ctx.calls['search'].append((args,kwargs))
        assert kwargs['wall_deadline']==pytest.approx(10.020)
        ctx.clock[0]=10.0292
        return dict(candidates=[],selected_parameters=None),None
    monkeypatch.setattr(sc,'search',search)
    if late_dispatch:
        dispatch=ctx.guide._dispatch
        def slow_dispatch(*args):
            assert ctx.guide.pending.kind=='BRAKE'
            result=dispatch(*args)
            ctx.clock[0]=10.0305
            return result
        ctx.guide._dispatch=slow_dispatch
    sc.update(ctx.guide,ctx.obs,ctx.estimate,ctx.tracker,ctx.geometry)
    # No new adjustment generation, dynamics or geometry starts after search.
    assert ctx.phase_order==['brake','dynamics','geometry','search']
    assert ctx.adjustment_calls==['brake','dynamics','geometry']
    event=ctx.guide.events[-1]
    assert event['query_local_brake_qualified']
    if late_dispatch:
        assert ctx.guide.pending is None and ctx.guide.pending_arrival is None
        assert event['reason']=='SOLVER_DEADLINE'
        assert event['solve_wall_s']==pytest.approx(.0305)
    else:
        assert ctx.guide.pending.kind=='BRAKE' and ctx.guide.pending.reference is ctx.brake
        assert event['status']=='PENDING' and event['solve_wall_s']==pytest.approx(.0292)


def test_checked_brake_reserve_allows_fully_checked_moving_after_dense_tail(monkeypatch):
    ctx=_local_allocation(monkeypatch,supported=False,expected_budget=.020,tracking_ready=False)
    moving=replace(ctx.brake, start=ctx.future.vehicle.timestamp)
    def search(*args,**kwargs):
        assert kwargs['wall_deadline']==pytest.approx(10.020)
        ctx.phase_order.append('search')
        ctx.clock[0]=10.024  # A nonpreemptible screen completes after soft time.
        return dict(candidates=[],selected_parameters=None),None
    def choices(*args):
        ctx.adjustment_calls.append('choices')
        return [(0.,moving,{})]
    monkeypatch.setattr(sc,'search',search)
    monkeypatch.setattr(sc,'adjustment_choices',choices)
    ctx.guide.moving_support=lambda ref,now:dict(passed=ref is moving,
        reason=None if ref is moving else 'INSUFFICIENT_SUCCESSOR_SUPPORT')
    sc.update(ctx.guide,ctx.obs,ctx.estimate,ctx.tracker,ctx.geometry)
    assert ctx.guide.pending.kind=='MOVING'
    assert ctx.guide.pending.reference is moving
    assert ctx.phase_order==['brake','dynamics','geometry','search','dynamics','geometry']
    assert ctx.adjustment_calls==['brake','dynamics','geometry','choices','dynamics','geometry']
    assert ctx.guide.events[-1]['solve_wall_s']==pytest.approx(.024)


@pytest.mark.parametrize(('fault', 'reason'), [
    ('epoch', 'ESTIMATOR_EPOCH_CHANGED'),
    ('parent', 'PARENT_REFERENCE_CHANGED'),
    ('invalid', 'ESTIMATE_UNAVAILABLE'),
    ('expiry', 'REFERENCE_EXPIRED'),
])
def test_application_rejects_changed_live_contract_before_dynamics(monkeypatch, fault, reason):
    ctx = scheduler(monkeypatch)
    sc.update(ctx.guide, ctx.obs, ctx.estimate, ctx.tracker, ctx.geometry)
    assert ctx.guide.pending is not None
    estimate = deepcopy(ctx.estimate)
    when = ctx.future.vehicle.timestamp
    if fault == 'epoch':
        estimate['epoch_id'] += 1
    elif fault == 'parent':
        ctx.guide.identity += 1
    elif fault == 'invalid':
        estimate['channels']['attitude']['valid'] = False
    else:
        when += .01
    calls_before = len(ctx.calls)
    obs = replace(ctx.future, vehicle=replace(ctx.future.vehicle, timestamp=when))
    sc.update(ctx.guide, obs, estimate, ctx.tracker, ctx.geometry)
    assert ctx.guide.current is ctx.parent and ctx.guide.pending is None
    assert not any(c[0] == 'dynamics' for c in ctx.calls[calls_before:])
    assert ctx.guide.events[-1]['status'] == 'REJECTED'
    assert ctx.guide.events[-1]['reason'] == reason


def search_context(monkeypatch, *, qualified=False):
    obs, estimate, parent, tracker, config, geometry = setup()
    config['green_guidance']['contact_feedback'] = dict(enabled=True)
    config['flight_box_relative_m'] = [[-2., -2., -2.], [2., 2., 2.]]
    tracker.dt = config['control_dt_s']
    future = replace(obs, vehicle=replace(obs.vehicle, timestamp=1.06))
    state = SimpleNamespace(observation=future, activation=np.ones(4), provenance={})
    choices = [dict(identity=f'c{index}', opportunity=0, lead_s=.06,
        duration_s=1.6, profile='existing', center_offset_m=-.008) for index in range(3)]
    calls = []
    candidate = SimpleNamespace(start=1.06, construction_receipt={})
    monkeypatch.setattr(sc, 'descriptors', lambda *a, **k: ([state], choices, []))
    monkeypatch.setattr(sc, 'tracking_margin', lambda *a, **k: dict(passed=True))
    monkeypatch.setattr(sc, 'continuous', lambda *a: True)

    def plan(*args, **kwargs):
        calls.append(('generate',))
        kwargs['reference_observer'](candidate)
        kwargs['diagnostics'].append(dict(rejection=None if qualified else 'SPEED_TILT_OR_VERTICAL_FORCE'))
        return candidate if qualified else None

    def diagnose(*args, **kwargs):
        calls.append(('diagnostic', kwargs['dt']))
        return dict(status='DIAGNOSTIC_COMPLETE')

    def screen(*args, **kwargs):
        calls.append(('screen', kwargs['dt']))
        return dict(status='SAMPLED_PASS', footprint_reserve=dict(minimum_reserve_m=.001),
                    coast_speed_squared_m2_s2=.01)

    monkeypatch.setattr(sc, '_plan_profile', plan)
    from rm27_non_rl import contact_diagnostics
    monkeypatch.setattr(contact_diagnostics, 'diagnose', diagnose)
    monkeypatch.setattr(sc, 'sampled_screen', screen)
    clearance = SimpleNamespace(check=lambda *a, **k: (True, None))
    return obs, estimate, parent, tracker, config, geometry, clearance, calls


def test_feedback_uses_one_coarse_diagnostic_without_qualifying_it(monkeypatch):
    obs, est, parent, tracker, cfg, geo, clearance, calls = search_context(monkeypatch)
    report, reference = sc.search(obs, est, parent, tracker, np.ones(4), geo, clearance, cfg,
                                  clock=lambda: 10., wall_deadline=10.024)
    assert reference is None
    assert calls.count(('generate',)) == 3
    assert calls.count(('diagnostic', .005)) == 1
    assert not any(c[0] == 'screen' for c in calls)
    assert report['diagnostic_calls'] == 1
    assert not any(row['status'] == 'OFFLINE_FEASIBLE' for row in report['candidates'])


def test_first_full_qualification_stops_generation_but_keeps_dense_screen(monkeypatch):
    obs, est, parent, tracker, cfg, geo, clearance, calls = search_context(monkeypatch, qualified=True)
    report, reference = sc.search(obs, est, parent, tracker, np.ones(4), geo, clearance, cfg,
                                  clock=lambda: 10., wall_deadline=10.024)
    assert reference is not None and report['selected'] == 'c0'
    assert calls.count(('generate',)) == 1
    assert calls.count(('screen', .001)) == 1
    assert not any(call[0]=='diagnostic' for call in calls)
    assert report['diagnostic_calls']==0
    assert all(row['reason'] == 'QUALIFIED_EARLIER_CANDIDATE'
               for row in report['candidates'][1:])
    assert report['selection_policy'] == 'FIRST_FULLY_QUALIFIED_IN_DESCRIPTOR_ORDER'


def test_rejected_diagnostic_cannot_delay_next_fully_qualified_candidate(monkeypatch):
    obs,est,parent,tracker,cfg,geo,clearance,calls=search_context(monkeypatch,qualified=True)
    def screen(*args,**kwargs):
        calls.append(('screen',kwargs['dt']))
        if calls.count(('screen',.001))==1:
            return dict(status='FAIL',failures=['CONTACT_POINT_VELOCITY'])
        return dict(status='SAMPLED_PASS',footprint_reserve=dict(minimum_reserve_m=.001),
            coast_speed_squared_m2_s2=.01)
    monkeypatch.setattr(sc,'sampled_screen',screen)
    report,reference=sc.search(obs,est,parent,tracker,np.ones(4),geo,clearance,cfg,
        clock=lambda:10.,wall_deadline=10.024)
    assert reference is not None and report['selected']=='c1'
    assert calls.count(('generate',))==2 and calls.count(('screen',.001))==2
    assert not any(call[0]=='diagnostic' for call in calls)
    assert report['diagnostic_calls']==0
    assert report['candidates'][0]['reason']=='INDEPENDENT_SCREEN'
    assert report['candidates'][1]['status']=='OFFLINE_FEASIBLE'
    assert report['candidates'][2]['reason']=='QUALIFIED_EARLIER_CANDIDATE'


def test_feedback_defers_contact_diagnostic_until_dense_rejection(monkeypatch):
    obs,est,parent,tracker,cfg,geo,clearance,calls=search_context(monkeypatch,qualified=True)
    def screen(*args,**kwargs):
        calls.append(('screen',kwargs['dt']))
        return dict(status='FAIL',failures=['CONTACT_POINT_VELOCITY'])
    monkeypatch.setattr(sc,'sampled_screen',screen)
    report,reference=sc.search(obs,est,parent,tracker,np.ones(4),geo,clearance,cfg,
        clock=lambda:10.,wall_deadline=10.024)
    assert reference is None and report['selected'] is None
    assert calls.count(('generate',))==3 and calls.count(('screen',.001))==3
    assert calls.count(('diagnostic',.005))==1 and report['diagnostic_calls']==1
    assert calls.index(('screen',.001))<calls.index(('diagnostic',.005))


def test_feedback_moving_horizon_supports_current_and_successor_blends():
    from test_asm2_contact import _long_arrival_fixture
    from dataclasses import replace
    obs,tracker,cfg,parent=_long_arrival_fixture()
    cfg['green_guidance']['search']=dict(handover_leads_s=[.06,.11,.16])
    cfg['green_guidance']['contact_feedback']=dict(enabled=True)
    obs=replace(obs,vehicle=replace(obs.vehicle,position=np.array([.25,0.,1.11]),velocity=np.array([.4,0.,0.])))
    req=dict(distance_m=.5,parameters=[.4,.11,-.04,1.2],baseline_parameters=[.4,.11,-.04,1.2],
        position_m=[.5,0.,1.11],velocity_m_s=[.4,0.,-.04])
    choices=sc.adjustment_choices(obs,tracker,cfg,parent,req)
    assert choices
    required=cfg['plan_period_s']+.16+2*(cfg['plan_blend_s'][0]+cfg['control_dt_s'])
    assert all(ref.end-ref.start >= required-1e-9 for _,ref,_ in choices)


def test_short_terminal_forecast_does_not_change_moving_application_state(monkeypatch):
    ctx = scheduler(monkeypatch)
    ctx.config['green_guidance']['contact_feedback'].update(
        execution='LOCAL_SENSOR_ESTIMATED_CONTACT', terminal_first_apply_lead_s=.04)
    ctx.guide.prefix_gate = None
    terminal_future = replace(ctx.future, vehicle=replace(ctx.future.vehicle, timestamp=1.04))
    terminal_states = [SimpleNamespace(observation=terminal_future, activation=np.full(4, .7))]
    monkeypatch.setattr(sc, 'terminal_opportunities', lambda *a, **k: terminal_states)
    def search(*args, **kwargs):
        assert kwargs['opportunity_states'] is terminal_states
        ctx.clock[0] = 10.023
        return dict(candidates=[]), None
    monkeypatch.setattr(sc, 'search', search)
    def choices(observation, *args):
        assert observation is ctx.future  # Original60ms forecast and activation.
        return [(0., ctx.proposed, {})]
    monkeypatch.setattr(sc, 'adjustment_choices', choices)
    sc.update(ctx.guide, ctx.obs, ctx.estimate, ctx.tracker, ctx.geometry)
    assert ctx.guide.pending.kind == 'MOVING'
    assert ctx.guide.pending.reference.start == 1.06
