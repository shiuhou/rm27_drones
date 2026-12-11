"""Receiver-owned contact lease records for the private native bench."""
from copy import deepcopy
import pytest

from rm27_exchange.handover import Blocked, HandoverRegistry, admit_snapshot
from rm27_exchange.offline_contracts import ClockRegistration, FrameRegistration

import components.rm27_non_rl.rm27_non_rl.contact_lease_runtime as runtime
from test_handover_snapshot import live_unit_fixture


def _fixture():
    base = live_unit_fixture()
    identity = deepcopy(base['snapshot']['identity'])
    source = base['snapshot']['source']
    frame = FrameRegistration(
        registration_id='rm27.test.nwu_flu_to_ned_frd',
        source_id='RM27_NWU_FLU', destination_id='RM27_NED_FRD',
        source_clock_id='MUJOCO_NATIVE_LOCKSTEP', epoch=0,
        source_valid_s=(0., 20.),
        # NWU -> NED flips the lateral and vertical axes; this is a proper
        # rotation.  FLU -> FRD is applied separately by the registration.
        rotation_ned_native=((1., 0., 0.), (0., -1., 0.), (0., 0., -1.)),
        translation_ned_m=(0., 0., 0.), source_body='FLU', body_origin='COM')
    clock = ClockRegistration(
        registration_id='rm27.test.native_clock',
        source_id='MUJOCO_NATIVE_LOCKSTEP', destination_id='MUJOCO_NATIVE_LOCKSTEP',
        epoch=0, source_valid_s=(0., 20.), scale=1., offset_s=0., uncertainty_s=0.)
    target = runtime._target_record(
        identity['geometry'], 'rm27-target', (11.4561, 0., -1.079),
        (-.4617, 0., -.887), ('target-surface-1',))
    source_artifact = deepcopy(source['artifact'])
    estimator = {'id': 'rm27-estimator', 'version': 'private', 'sha256': 'b' * 64}
    sensor = {'id': 'rm27-sensor-generation', 'version': 'private', 'sha256': 'c' * 64}
    truth = {'id': 'rm27-offline-scorer', 'version': 'private', 'sha256': 'd' * 64}
    registry = runtime.build_contact_registry(
        identity=identity, frame=frame, clock=clock,
        run_id=source['run_id'], family_id=source['trajectory_family_id'],
        source_artifact=source_artifact, estimator_identity=estimator,
        sensor_identity=sensor, truth_identity=truth, target_record=target)
    snapshot = runtime.build_receiver_snapshot(
        run_id=source['run_id'], family_id=source['trajectory_family_id'],
        snapshot_id='rm27-test-snapshot', state_time_s=10.,
        telemetry={
            'local_position': [1., 2., 3.],
            'local_velocity': [.1, .2, .3],
            'quaternion': [1., 0., 0., 0.],
            'rates': [.01, .02, .03],
            'local_time': 10., 'attitude_time': 10.,
        }, identity=identity, frame=frame, clock=clock,
        profile=registry['contact_simulation'], source_artifact=source_artifact,
        target_record=target)
    predecessor, successor, request, reference, effective = runtime.make_transfer_records(
        snapshot=snapshot, registry_dict=registry, state_time_s=10.,
        target_id=target['target_id'])
    return dict(base=base, identity=identity, frame=frame, clock=clock,
                registry=registry, snapshot=snapshot, target=target,
                predecessor=predecessor, successor=successor, request=request,
                reference=reference, effective=effective)


def test_receiver_snapshot_is_estimated_and_admitted_without_direct_ground_truth():
    fixture = _fixture()
    state = fixture['snapshot']['state']['record']
    assert state['metadata']['input_kind'] == 'ESTIMATED'
    assert not any(link['input_kind'] == 'GROUND_TRUTH'
                   for link in state['metadata']['lineage'])
    assert admit_snapshot(
        fixture['snapshot'], HandoverRegistry.from_dict(fixture['registry']), now_s=10.01) == state


def test_protocol_records_receiver_owned_transfer_and_close():
    fixture = _fixture()
    recorder = runtime.ContactLeaseRecorder(
        fixture['registry'], fixture['predecessor'],
        parent_reference_id='contact-parent-reference',
        snapshot=fixture['snapshot'], request=fixture['request'],
        reference=fixture['reference'], successor=fixture['successor'],
        request_id=fixture['request']['request_id'])
    result = recorder.execute(
        request_time_s=10.01, accept_time_s=10.015,
        ack_time_s=10.02, commit_time_s=10.06)
    assert result['status'] == 'ACK'
    recorder.record_dispatch(time_s=10.07, command_digest='e' * 64, sequence=1)
    recorder.close(time_s=10.08, reason='private bench lease boundary complete')
    witness = recorder.witness(
        run_id=fixture['snapshot']['source']['run_id'], source_run='private-test',
        stream_sha256='f' * 64,
        outcome={'profile': 'rm27.contact_outcome.v1',
                 'qualified_first_contact': True, 'separation_s': 10.7,
                 'recovery': {'passed': True}})
    assert witness['status'] == 'PRIVATE_SIMULATION_LEASE_PASS'
    assert witness['formal_authority'] is False
    assert [row['phase'] for row in witness['protocol']['phase_records']] == [
        'REQUEST', 'ACCEPT', 'ACK', 'COMMIT', 'DISPATCH', 'CLOSE']


@pytest.mark.parametrize('mutation, reason', [
    (lambda f: f['snapshot']['state']['record']['metadata']['extensions']
        [runtime.CONTACT_SIM_EXTENSION]['data'].__setitem__('scope', 'NONCONTACT_DEVELOPMENT_ONLY'),
     'scope'),
    (lambda f: f['registry'].__setitem__('epoch', 1), 'epoch'),
    (lambda f: f['request']['reference']['record'].__setitem__('target_id', 'wrong-target'),
     'target'),
    (lambda f: f['request']['reference']['record'].__setitem__('parent_id', 'wrong-parent'),
     'parent'),
])
def test_contact_lease_rejects_scope_epoch_target_and_parent_mutations(mutation, reason):
    fixture = _fixture()
    mutation(fixture)
    if reason in ('scope', 'epoch'):
        with pytest.raises(Blocked, match=reason):
            admit_snapshot(fixture['snapshot'], HandoverRegistry.from_dict(fixture['registry']), now_s=10.01)
        return
    with pytest.raises(Blocked, match=reason):
        runtime.ContactLeaseRecorder(
            fixture['registry'], fixture['predecessor'],
            parent_reference_id='contact-parent-reference',
            snapshot=fixture['snapshot'], request=fixture['request'],
            reference=fixture['reference'], successor=fixture['successor'],
            request_id=fixture['request']['request_id']).execute(
                request_time_s=10.01, accept_time_s=10.015,
                ack_time_s=10.02, commit_time_s=10.06)


def test_ground_truth_lineage_is_not_accepted_as_runtime_snapshot():
    fixture = _fixture()
    fixture['snapshot']['state']['record']['metadata']['lineage'].append({
        'input_kind': 'GROUND_TRUTH', 'source': 'unregistered-ground-truth'})
    with pytest.raises(Blocked, match='unregistered contact simulation lineage'):
        admit_snapshot(fixture['snapshot'], HandoverRegistry.from_dict(fixture['registry']), now_s=10.01)
