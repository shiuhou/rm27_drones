"""Finite prepared timing rejects plans without abandoning valid parent flight."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace as NS
from dataclasses import replace
import numpy as np
import pytest
from rm27_non_rl.asm2_contact_control import Reference
from rm27_contact_physics.control import Septic

PATH=Path(__file__).resolve().parents[1]/'.agents/runs/n1_b_terminal_admission_01/admission.py'
pytestmark=pytest.mark.skipif(not PATH.exists(),reason='local diagnostic source not installed')

@pytest.fixture
def fixture(monkeypatch):
 spec=importlib.util.spec_from_file_location('admission_test',PATH);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
 zero=np.zeros(3);boundary=(zero,zero,zero,zero);parent=Reference(Septic(boundary,boundary,3.),0.)
 refs={name:Reference(Septic(boundary,boundary,1.6),start,parent,.5,blend_delay_s=.005) for name,start in [('h0',1.06),('h1',1.11)]}
 entries=[dict(id=name,geometry_eligible=True,reference_for_staging=name,gates={},local_config=dict(plan_wall_deadline_s=.03),independent_screen=dict(footprint_reserve={})) for name in refs]
 est=dict(epoch_id=0,state_time_s=1.,world_alignment_observed=True,channels={'velocity':dict(valid=True,acquisition_s=.98)})
 machine=m.Admission(entries,parent,7,0,1.,est,refs.__getitem__)
 tracker=NS(dt=.005,expected_activation=np.ones(4),reference_demand=lambda *a:{'passed':True})
 obs=lambda t:NS(vehicle=NS(timestamp=t))
 monkeypatch.setattr(m,'tracking_margin',lambda o,*a:dict(passed=o.vehicle.timestamp>=1.11))
 monkeypatch.setattr(m,'continuous',lambda *a:True)
 monkeypatch.setattr(m,'sampled_screen',lambda *a,**k:dict(failures=['FORWARD_REACCELERATION']))
 clearance=NS(check=lambda *a,**k:(True,None))
 def tick(t,**overrides):
  args=dict(observation=obs(t),estimate=est,tracker=tracker,current=parent,parent_id=7,geometry=None,clearance=clearance)
  args.update(overrides);return machine.tick(**args)
 return m,machine,tracker,est,parent,tick

def test_reject_then_later_adopt_preserves_parent(fixture):
 _,s,_,_,parent,tick=fixture
 assert tick(1.06) is None and s.waiting
 assert s.events[-1]['reason']=='TRACKING_NOT_SETTLED'
 assert tick(1.10) is None
 ref=tick(1.11)
 assert ref.start==1.11 and ref.previous is parent and s.events[-1]['status']=='DISPATCHED'

def test_motor_failure_is_never_waived(fixture):
 _,s,tracker,_,_,tick=fixture;tick(1.06)
 tracker.reference_demand=lambda *a:None
 assert tick(1.11) is None and s.events[-1]['reason']=='APPLICATION_MOTOR_AUTHORITY'

def test_expired_candidate_is_not_shifted(fixture):
 _,s,_,_,_,tick=fixture
 assert tick(1.065) is None and s.events[-1]['reason']=='REFERENCE_EXPIRED'
 assert tick(1.11).start==1.11

def test_epoch_change_invalidates_all(fixture):
 _,s,_,est,_,tick=fixture
 assert tick(1.06,estimate=dict(est,epoch_id=1)) is None
 assert not s.waiting and all(e['reason']=='ESTIMATOR_EPOCH_CHANGED' for e in s.events)

def test_parent_replacement_invalidates_all(fixture):
 _,s,_,_,parent,tick=fixture
 assert tick(1.06,current=replace(parent)) is None
 assert not s.waiting and all(e['reason']=='PARENT_REFERENCE_CHANGED' for e in s.events)

def test_deadline_still_prevents_dispatch(fixture):
 _,s,_,_,_,tick=fixture;tick(1.06);clock=iter([0.,.031]).__next__
 assert tick(1.11,clock=clock) is None and s.events[-1]['reason']=='APPLICATION_DEADLINE'
