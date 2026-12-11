"""Contract tests for the explicitly separated contact-simulation lease."""
from copy import deepcopy

import pytest

from rm27_exchange.handover import (
    Blocked,
    CONTACT_SIM_EXTENSION,
    CONTACT_SIM_MODE,
    CONTACT_SIM_SCOPE,
    HandoverProtocol,
    HandoverRegistry,
    admit_snapshot,
)
from rm27_exchange.validation import read_json

from test_handover_snapshot import live_unit_fixture


def contact_fixture():
    fixture = live_unit_fixture()
    profile = fixture['registry'].pop('live_simulation')
    snapshot = fixture['snapshot']
    profile.update(
        trajectory_family_id=snapshot['source']['trajectory_family_id'],
        scope=CONTACT_SIM_SCOPE,
        evaluation_profile='rm27.contact_outcome.v1',
    )
    fixture['registry'].update(mode=CONTACT_SIM_MODE, contact_simulation=profile)
    metadata = snapshot['state']['record']['metadata']
    metadata['extensions'] = {CONTACT_SIM_EXTENSION: {'version': '1', 'data': {
        'scope': CONTACT_SIM_SCOPE,
        'trusted': False,
        'evaluation_profile': 'rm27.contact_outcome.v1',
    }}}
    # The request carries its own state snapshot; contact admission must
    # validate that copy as well as the standalone boundary fixture.
    request_metadata = fixture['request']['snapshot']['state']['record']['metadata']
    request_metadata['source'] = metadata['source']
    request_metadata['lineage'] = deepcopy(metadata['lineage'])
    request_metadata['extensions'] = deepcopy(metadata['extensions'])
    fixture['request']['snapshot']['source'] = deepcopy(snapshot['source'])
    for authority in (fixture['initial_authority'],
                      fixture['request']['authority']['record']['authority'],
                      fixture['request']['authority']['record']['handoff']['predecessor'],
                      fixture['request']['authority']['record']['handoff']['successor'],
                      fixture['request']['reference']['record']['authority']):
        authority['phase'] = CONTACT_SIM_SCOPE
    return fixture


def test_contact_profile_is_admitted_only_with_registered_scope_and_lineage():
    fixture = contact_fixture()
    registry = HandoverRegistry.from_dict(fixture['registry'])
    assert admit_snapshot(fixture['snapshot'], registry, now_s=10.01)['metadata']['source'] == \
        registry.contact_simulation['roles']['estimator']['source']


@pytest.mark.parametrize('mutation, reason', [
    (lambda f: f['snapshot']['source'].__setitem__('trajectory_family_id', 'wrong-family'),
     'run/family'),
    (lambda f: f['snapshot']['state']['record']['metadata'].__setitem__('reset_epoch', 3),
     'epoch'),
    (lambda f: f['snapshot']['state']['record']['metadata']['extensions']
        [CONTACT_SIM_EXTENSION]['data'].__setitem__('scope', 'NONCONTACT_DEVELOPMENT_ONLY'),
     'scope'),
    (lambda f: f['snapshot']['state']['record']['metadata'].__setitem__('lineage', []),
     'missing source lineage'),
])
def test_contact_snapshot_mutations_are_rejected(mutation, reason):
    fixture = contact_fixture()
    mutation(fixture)
    registry = HandoverRegistry.from_dict(fixture['registry'])
    with pytest.raises(Blocked, match=reason):
        admit_snapshot(fixture['snapshot'], registry, now_s=10.01)


def test_contact_protocol_enforces_phase_on_initial_request_successor_and_ack():
    fixture = contact_fixture()
    registry = HandoverRegistry.from_dict(fixture['registry'])
    initial = deepcopy(fixture['initial_authority'])
    initial['phase'] = 'NONCONTACT_DEVELOPMENT_ONLY'
    with pytest.raises(Blocked, match='initial authority phase'):
        HandoverProtocol(registry, initial, parent_reference_id=fixture['parent_reference_id'])

    protocol = HandoverProtocol(registry, fixture['initial_authority'],
                                parent_reference_id=fixture['parent_reference_id'])
    request = deepcopy(fixture['request'])
    request['authority']['record']['handoff']['successor']['phase'] = 'NONCONTACT_DEVELOPMENT_ONLY'
    with pytest.raises(Blocked, match='successor authority phase'):
        protocol.request(request, now_s=10.01)

    request = deepcopy(fixture['request'])
    assert protocol.request(request, now_s=10.01)['status'] == 'REQUEST'
    protocol.decide(request['request_id'], 'ACCEPT', now_s=10.012)
    bad = deepcopy(request['authority']['record']['handoff']['successor'])
    bad['phase'] = 'NONCONTACT_DEVELOPMENT_ONLY'
    with pytest.raises(Blocked, match='successor authority phase'):
        protocol.acknowledge(request['request_id'], request['snapshot'],
                             request['reference']['record']['reference_id'], bad, now_s=10.015)
