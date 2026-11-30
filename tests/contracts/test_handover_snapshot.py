"""Snapshot conformance using frozen records and actual recorded navigation."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from rm27_exchange.handover import (
    Blocked, CHANNELS, LIVE_SIM_EXTENSION, LIVE_SIM_SCOPE, HandoverRegistry,
    admit_snapshot, assert_continuity,
    build_snapshot, decode_snapshot, digest, encode, validate_snapshot,
)
from rm27_exchange.handover_scenarios import replay_records, replay_snapshots
from rm27_exchange.offline_contracts import verify_local_asm2, verify_sha256
from rm27_exchange.recorded_attitude import RECORDING, RECORDING_SHA256, RUN_ID, replay_attitude
from rm27_exchange.validation import read_json
import rm27_exchange.handover as handover_module

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / 'tests/contracts/fixtures/handover_synthetic.json'


def recorded_unit_fixture():
    """Hand-authored gate unit input, not actual recorded navigation evidence."""
    fixture = deepcopy(read_json(FIXTURE))
    snapshot = fixture['snapshot']
    source = snapshot['source']
    artifact = {'id': 'unit-only-estimator-trace', 'version': 'test', 'sha256': 'a' * 64}
    roles = {name: {'source': f'unit-only-{name}', 'identity': {
        'id': f'unit-only-{name}-implementation', 'version': 'test', 'sha256': digit * 64}}
        for name, digit in (('estimator', 'b'), ('sensor_generation', 'c'), ('truth', 'd'))}
    source.update(input_kind='RECORDED', artifact=artifact)
    state = snapshot['state']['record']
    state['metadata']['source'] = roles['estimator']['source']
    state['metadata']['lineage'] = [
        {'input_kind': 'ESTIMATED', 'source': roles['estimator']['source'],
         'transform': fixture['registry'][name]['registration_id']}
        for name in ('frame', 'clock')
    ] + [
        {'input_kind': 'SYNTHETIC', 'source': roles['sensor_generation']['source']},
        {'input_kind': 'RECORDED', 'source': artifact['id']},
        {'input_kind': 'GROUND_TRUTH', 'source': roles['truth']['source'],
         'transform': roles['sensor_generation']['identity']['id']},
    ]
    del state['actuator_state']
    snapshot['control_history'] = {
        'availability': {'status': 'UNKNOWN', 'reason': 'Gate unit fixture has no command evidence'},
        'records': [],
    }
    fixture['registry'].update(mode='RECORDED_SIM_ESTIMATED', recorded_simulation={
        'registration': {'id': 'unit-only-recorded-simulation-registration',
                         'version': 'test', 'sha256': 'e' * 64},
        'source_run_id': source['run_id'], 'source_artifact': deepcopy(artifact), 'roles': roles,
        'runtime_inputs': [{'role': 'sensor_generation', 'artifact': {
            'id': 'unit-only-sensor-packets', 'version': 'test', 'sha256': 'f' * 64}}],
        'snapshot_sha256': {snapshot['snapshot_id']: digest(snapshot)},
    })
    return fixture


def live_unit_fixture():
    """Unit-only live-sensor registration, never physical-flight evidence."""
    fixture = recorded_unit_fixture()
    profile = fixture['registry'].pop('recorded_simulation')
    snapshot = fixture['snapshot']
    profile.pop('snapshot_sha256')
    profile.update(trajectory_family_id=snapshot['source']['trajectory_family_id'],
                   scope=LIVE_SIM_SCOPE, trusted=False)
    fixture['registry'].update(mode='LIVE_SIM_ESTIMATED', live_simulation=profile)
    snapshot['source']['input_kind'] = 'SYNTHETIC'
    metadata = snapshot['state']['record']['metadata']
    metadata['lineage'] = [link for link in metadata['lineage']
                           if link['input_kind'] != 'RECORDED']
    metadata['extensions'] = {LIVE_SIM_EXTENSION: {'version': '1', 'data': {
        'scope': LIVE_SIM_SCOPE, 'trusted': False,
        'reason': 'Synthetic development registration is not calibrated sensor trust',
    }}}
    return fixture


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.fixture = read_json(FIXTURE)
        self.snapshot = deepcopy(self.fixture['snapshot'])
        self.registry = HandoverRegistry.from_dict(self.fixture['registry'])

    def admit(self, value=None, registry=None, now=10.01):
        return admit_snapshot(self.snapshot if value is None else value,
                              self.registry if registry is None else registry, now_s=now)

    def test_canonical_identity_and_synthetic_fixture_digest(self):
        identity = verify_local_asm2(ROOT)
        for key, value in identity.items():
            self.assertEqual(self.snapshot['identity'][key], value)
        manifest = read_json(ROOT / 'configs/handover_scenarios_v1.json')
        verify_sha256(FIXTURE, manifest['synthetic_fixture']['sha256'])

    def test_structural_cache_is_content_bound_and_does_not_cache_failures(self):
        state = deepcopy(self.snapshot['state']['record'])
        schema = self.snapshot['state']['schema']
        handover_module._validated_structure.cache_clear()
        original_validate = handover_module._schema_validate
        with patch.object(handover_module, '_schema_validate', wraps=original_validate) as checked:
            handover_module.validate_record(schema, state)
            handover_module.validate_record(schema, deepcopy(state))
            self.assertEqual(checked.call_count, 1)
            # A mutation of the same Python object must be validated again.
            state['metadata']['contract_version'] = 'unknown-version'
            for _ in range(2):
                with self.assertRaisesRegex(Blocked, 'invalid contract record'):
                    handover_module.validate_record(schema, state)
            self.assertEqual(checked.call_count, 3)
            with self.assertRaises(Blocked):
                handover_module.validate_record('unknown.schema.json', self.snapshot['state']['record'])
            self.assertEqual(checked.call_count, 4)
        handover_module._validated_structure.cache_clear()

    def test_cached_structure_never_bypasses_semantic_admission(self):
        self.admit()  # Prime successful structural checks.
        with self.assertRaisesRegex(Blocked, 'stale'):
            self.admit(now=10.3)
        fixture = live_unit_fixture()
        registry = HandoverRegistry.from_dict(fixture['registry'])
        changed = fixture['snapshot']
        self.admit(changed, registry)
        changed['state']['record']['metadata']['source'] = 'different-source'
        # Source remains structurally valid, but its live registration is not.
        with self.assertRaisesRegex(Blocked, 'registered estimator'):
            self.admit(changed, registry)
        for invalid in (float('nan'), {1: 'coerced-key'}, (1, 2)):
            with self.subTest(value=invalid), self.assertRaises(Blocked):
                handover_module.validate_record('common.schema.json#/$defs/Identity', invalid)

    def test_lossless_schema_semantic_roundtrip_and_no_zero_fill(self):
        snapshot = decode_snapshot(encode(self.snapshot))
        self.assertEqual(snapshot, self.snapshot)
        self.assertEqual(self.admit(), snapshot['state']['record'])
        self.assertEqual(digest(snapshot), digest(decode_snapshot(encode(snapshot))))
        self.assertNotIn('rotor_speed_rad_s', snapshot['state']['record']['actuator_state'])
        self.assertIsNone(snapshot['state']['record']['uncertainty'])
        self.assertEqual(snapshot['state']['record']['metadata']['availability']['uncertainty']['status'], 'UNKNOWN')

    def test_copy_ownership_does_not_mutate_original_or_previous_delivery(self):
        fields = {k: v for k, v in self.snapshot.items() if k != 'format'}
        copy = build_snapshot(**fields)
        copy['state']['record']['position_W_m'][0] = 999
        self.assertNotEqual(copy, self.snapshot)
        admitted = self.admit()
        admitted['actuator_state']['rotor_thrust_N'][0] = 999
        self.assertEqual(self.admit()['actuator_state']['rotor_thrust_N'][0], .308)

    def test_malformed_schema_nonfinite_duplicate_and_quaternion_rejected(self):
        with self.assertRaises(ValueError):
            decode_snapshot('{"format":"x","format":"y"}')
        for value in (float('nan'), float('inf'), -float('inf')):
            with self.subTest(value=value), self.assertRaises(ValueError):
                encode({'time': value})
        for path, value in ((('state', 'record', 'q_WB_wxyz'), [2, 0, 0, 0]),
                            (('state', 'record', 'metadata', 'reset_epoch'), None),
                            (('state', 'record', 'frames', 'body'), 'FLU')):
            snapshot = deepcopy(self.snapshot)
            target = snapshot
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.admit(snapshot)
        snapshot = deepcopy(self.snapshot)
        del snapshot['state']['record']['metadata']['contract_version']
        with self.assertRaises(Blocked):
            validate_snapshot(snapshot)

    def test_missing_channels_validity_uncertainty_are_not_invented(self):
        for channel in CHANNELS:
            snapshot = deepcopy(self.snapshot)
            del snapshot['state']['record'][channel]
            validate_snapshot(snapshot)  # Structurally optional != admitted.
            with self.subTest(channel=channel), self.assertRaises(Blocked):
                self.admit(snapshot)
        for key in ('initialized', 'aligned', 'finite', 'current'):
            snapshot = deepcopy(self.snapshot)
            snapshot['state']['record']['validity'][CHANNELS[0]][key] = None
            with self.subTest(key=key), self.assertRaises(Blocked):
                self.admit(snapshot)

    def test_frame_clock_identity_epoch_and_validity_registration_fail_closed(self):
        alternatives = [
            replace(self.registry, epoch=3),
            replace(self.registry, clock=replace(self.registry.clock, destination_id='unknown-clock')),
            replace(self.registry, frame=replace(self.registry.frame, destination_id='unknown-frame')),
            replace(self.registry, frame=replace(self.registry.frame, body_origin='UNKNOWN')),
            replace(self.registry, frame=replace(self.registry.frame, source_valid_s=(0, 5))),
            replace(self.registry, frame=replace(self.registry.frame, source_valid_s=(10, 20))),
            replace(self.registry, clock=replace(self.registry.clock, source_valid_s=(0, 5))),
            replace(self.registry, frame=replace(self.registry.frame, source_clock_id='unknown')),
        ]
        for registry in alternatives:
            with self.subTest(registry=registry), self.assertRaises(Blocked):
                self.admit(registry=registry)
        for key in ('model', 'geometry', 'plant_profile', 'config_hash'):
            snapshot = deepcopy(self.snapshot)
            if key == 'config_hash':
                snapshot['identity'][key] = '0' * 64
            else:
                snapshot['identity'][key]['sha256'] = '0' * 64
            with self.subTest(key=key), self.assertRaises(Blocked):
                self.admit(snapshot)
        for key in ('model', 'geometry', 'config_hash'):
            snapshot = deepcopy(self.snapshot)
            snapshot['state']['record']['metadata'].pop(key)
            with self.subTest(state_identity=key), self.assertRaises(Blocked):
                self.admit(snapshot)

    def test_future_stale_and_unmapped_measurement_rejection(self):
        for now in (9.999, 10.3):
            with self.subTest(now=now), self.assertRaises(Blocked):
                self.admit(now=now)
        for time, clock in ((9.0, self.registry.clock.destination_id),
                            (10.005, self.registry.clock.destination_id), (9.995, 'unknown')):
            snapshot = deepcopy(self.snapshot)
            snapshot['state']['record']['measurement_times_s'][CHANNELS[0]] = {
                'time_s': time, 'clock_id': clock}
            with self.subTest(time=time, clock=clock), self.assertRaises(Blocked):
                self.admit(snapshot)
        snapshot = deepcopy(self.snapshot)
        del snapshot['state']['record']['measurement_times_s'][CHANNELS[0]]
        with self.assertRaises(Blocked):
            self.admit(snapshot)

    def test_prediction_cannot_refresh_informative_measurement_age(self):
        snapshot = deepcopy(self.snapshot)
        state = snapshot['state']['record']
        state['metadata']['input_kind'] = 'PREDICTED'
        state['metadata']['lineage'].append({'input_kind': 'ESTIMATED', 'source': 'synthetic-prior-estimate'})
        state['state_time_s'] = 10.1
        self.admit(snapshot, now=10.11)
        state['state_time_s'] = 10.3
        with self.assertRaisesRegex(Blocked, 'stale'):
            self.admit(snapshot, now=10.31)

    def test_storage_provenance_never_erases_truth(self):
        snapshot = deepcopy(self.snapshot)
        state = snapshot['state']['record']
        state['metadata']['lineage'].append({'input_kind': 'GROUND_TRUTH', 'source': 'simulator oracle'})
        with self.assertRaisesRegex(Blocked, 'ground truth'):
            self.admit(snapshot)
        snapshot['source']['input_kind'] = 'RECORDED'
        state['metadata']['lineage'].append({'input_kind': 'RECORDED', 'source': 'stored truth-derived output'})
        with self.assertRaisesRegex(Blocked, 'ground truth'):
            self.admit(snapshot, registry=replace(self.registry, mode='RUNTIME_ESTIMATED'))
        snapshot['state']['schema'] = 'state.schema.json#/$defs/GroundTruthState'
        state['metadata']['input_kind'] = 'GROUND_TRUTH'
        validate_snapshot(snapshot)  # May archive truth; may not give it authority.
        with self.assertRaises(Blocked):
            self.admit(snapshot)

    def test_synthetic_mode_is_explicitly_distinct_from_runtime(self):
        with self.assertRaisesRegex(Blocked, 'synthetic'):
            self.admit(registry=replace(self.registry, mode='RUNTIME_ESTIMATED'))
        snapshot = deepcopy(self.snapshot)
        snapshot['state']['record']['metadata']['lineage'] = []
        with self.assertRaisesRegex(Blocked, 'lineage'):
            self.admit(snapshot)

    def test_registered_recorded_simulation_preserves_all_source_kinds(self):
        fixture = recorded_unit_fixture()
        snapshot = fixture['snapshot']
        registry = HandoverRegistry.from_dict(fixture['registry'])
        state = self.admit(snapshot, registry)
        self.assertEqual(state, snapshot['state']['record'])
        self.assertEqual(snapshot['source']['input_kind'], 'RECORDED')
        self.assertEqual(state['metadata']['input_kind'], 'ESTIMATED')
        self.assertEqual({link['input_kind'] for link in state['metadata']['lineage']},
                         {'ESTIMATED', 'SYNTHETIC', 'RECORDED', 'GROUND_TRUTH'})
        self.assertNotIn('actuator_state', state)
        self.assertIsNone(state['uncertainty'])
        self.assertEqual(decode_snapshot(encode(snapshot)), snapshot)
        for other_mode in ('RUNTIME_ESTIMATED', 'SYNTHETIC_TEST'):
            with self.subTest(mode=other_mode), self.assertRaisesRegex(Blocked, 'ground truth'):
                self.admit(snapshot, replace(registry, mode=other_mode))

    def test_recorded_simulation_rejects_missing_or_unregistered_source_evidence(self):
        original = recorded_unit_fixture()
        for case in ('missing_registry', 'artifact', 'run', 'source', 'snapshot_hash',
                     'estimator_identity', 'missing_sensor', 'truth_input', 'truth_artifact',
                     'ground_truth_transform', 'unknown_lineage'):
            fixture = deepcopy(original)
            profile = fixture['registry']['recorded_simulation']
            snapshot = fixture['snapshot']
            if case == 'missing_registry':
                fixture['registry'].pop('recorded_simulation')
            elif case == 'artifact':
                snapshot['source']['artifact']['sha256'] = '0' * 64
            elif case == 'run':
                profile['source_run_id'] = 'unregistered-run'
            elif case == 'source':
                snapshot['state']['record']['metadata']['source'] = profile['roles']['truth']['source']
            elif case == 'snapshot_hash':
                snapshot['state']['record']['position_W_m'][0] = 999
            elif case == 'estimator_identity':
                profile['roles']['estimator']['identity'].pop('sha256')
            elif case == 'missing_sensor':
                snapshot['state']['record']['metadata']['lineage'] = [
                    link for link in snapshot['state']['record']['metadata']['lineage']
                    if link['input_kind'] != 'SYNTHETIC']
            elif case == 'truth_input':
                profile['runtime_inputs'][0]['role'] = 'truth'
            elif case == 'truth_artifact':
                profile['runtime_inputs'][0]['artifact'] = deepcopy(profile['roles']['truth']['identity'])
            elif case == 'ground_truth_transform':
                snapshot['state']['record']['metadata']['lineage'][-1]['transform'] = 'DIRECT_TRUTH_STATE'
            else:
                snapshot['state']['record']['metadata']['lineage'][0]['source'] = 'unknown-estimator'
            with self.subTest(case=case), self.assertRaises(Blocked):
                self.admit(snapshot, HandoverRegistry.from_dict(fixture['registry']))

    def test_recorded_simulation_does_not_relabel_ground_truth_state(self):
        fixture = recorded_unit_fixture()
        snapshot = fixture['snapshot']
        snapshot['state']['schema'] = 'state.schema.json#/$defs/GroundTruthState'
        snapshot['state']['record']['metadata']['input_kind'] = 'GROUND_TRUTH'
        profile = fixture['registry']['recorded_simulation']
        profile['snapshot_sha256'][snapshot['snapshot_id']] = digest(snapshot)
        with self.assertRaisesRegex(Blocked, 'ground truth'):
            self.admit(snapshot, HandoverRegistry.from_dict(fixture['registry']))

    def test_live_simulation_is_a_distinct_untrusted_sensor_profile(self):
        fixture = live_unit_fixture()
        registry = HandoverRegistry.from_dict(fixture['registry'])
        snapshot = fixture['snapshot']
        state = self.admit(snapshot, registry)
        self.assertEqual(state, snapshot['state']['record'])
        self.assertIsNone(state['uncertainty'])
        self.assertIs(state['metadata']['extensions'][LIVE_SIM_EXTENSION]['data']['trusted'], False)
        self.assertEqual(snapshot['source']['input_kind'], 'SYNTHETIC')
        self.assertEqual(decode_snapshot(encode(snapshot)), snapshot)
        for mode in ('RUNTIME_ESTIMATED', 'SYNTHETIC_TEST', 'RECORDED_SIM_ESTIMATED'):
            with self.subTest(mode=mode), self.assertRaises(Blocked):
                self.admit(snapshot, replace(registry, mode=mode))
        # Live estimates evolve, unlike exact immutable recorded Snapshots.
        newer = deepcopy(snapshot)
        newer['snapshot_id'] += ':next'
        newer['state']['record']['metadata']['sequence'] += 1
        newer['state']['record']['position_W_m'][0] += .001
        self.admit(newer, registry)

    def test_live_simulation_source_mutation_and_privilege_promotion_are_rejected(self):
        original = live_unit_fixture()
        cases = ('missing_registry', 'artifact', 'run', 'family', 'source',
                 'estimator_identity', 'truth_input', 'truth_artifact', 'duplicate_input',
                 'ground_truth_transform', 'unknown_lineage', 'recorded_ancestry',
                 'missing_sensor', 'missing_estimator', 'same_source_roles',
                 'same_code_roles', 'scope', 'trusted_profile', 'trusted_state',
                 'missing_state_scope', 'direct_truth', 'configuration')
        for case in cases:
            fixture = deepcopy(original)
            snapshot = fixture['snapshot']
            metadata = snapshot['state']['record']['metadata']
            profile = fixture['registry']['live_simulation']
            if case == 'missing_registry':
                fixture['registry'].pop('live_simulation')
            elif case == 'artifact':
                snapshot['source']['artifact']['sha256'] = '0' * 64
            elif case == 'run':
                snapshot['source']['run_id'] = 'unknown-run'
            elif case == 'family':
                snapshot['source']['trajectory_family_id'] = 'unknown-family'
            elif case == 'source':
                metadata['source'] = profile['roles']['truth']['source']
            elif case == 'estimator_identity':
                profile['roles']['estimator']['identity'].pop('sha256')
            elif case == 'truth_input':
                profile['runtime_inputs'][0]['role'] = 'truth'
            elif case == 'truth_artifact':
                profile['runtime_inputs'][0]['artifact'] = deepcopy(profile['roles']['truth']['identity'])
            elif case == 'duplicate_input':
                profile['runtime_inputs'].append(deepcopy(profile['runtime_inputs'][0]))
            elif case == 'ground_truth_transform':
                metadata['lineage'][-1]['transform'] = 'DIRECT_TRUTH_STATE'
            elif case == 'unknown_lineage':
                metadata['lineage'][0]['source'] = 'unregistered-estimator'
            elif case == 'recorded_ancestry':
                metadata['lineage'].append({'input_kind': 'RECORDED', 'source': 'old-recording'})
            elif case in ('missing_sensor', 'missing_estimator'):
                kind = 'SYNTHETIC' if case == 'missing_sensor' else 'ESTIMATED'
                metadata['lineage'] = [link for link in metadata['lineage']
                                       if link['input_kind'] != kind]
            elif case == 'same_source_roles':
                profile['roles']['truth']['source'] = profile['roles']['estimator']['source']
            elif case == 'same_code_roles':
                profile['roles']['truth']['identity'] = deepcopy(profile['roles']['estimator']['identity'])
            elif case == 'scope':
                profile['scope'] = 'REAL_FLIGHT_APPROVED'
            elif case == 'trusted_profile':
                profile['trusted'] = True
            elif case == 'trusted_state':
                metadata['extensions'][LIVE_SIM_EXTENSION]['data']['trusted'] = True
            elif case == 'missing_state_scope':
                metadata.pop('extensions')
            elif case == 'configuration':
                snapshot['identity']['config_hash'] = '0' * 64
            else:
                snapshot['state']['schema'] = 'state.schema.json#/$defs/GroundTruthState'
                metadata['input_kind'] = 'GROUND_TRUTH'
            with self.subTest(case=case), self.assertRaises(Blocked):
                self.admit(snapshot, HandoverRegistry.from_dict(fixture['registry']))

    def test_live_simulation_preserves_frame_clock_freshness_epoch_and_validity_gates(self):
        fixture = live_unit_fixture()
        registry = HandoverRegistry.from_dict(fixture['registry'])
        snapshot = fixture['snapshot']
        alternatives = [
            replace(registry, epoch=3),
            replace(registry, frame=replace(registry.frame, source_body='UNKNOWN')),
            replace(registry, clock=replace(registry.clock, destination_id='unknown')),
            replace(registry, frame=replace(registry.frame, source_valid_s=(0, 5))),
        ]
        for value in alternatives:
            with self.subTest(registry=value), self.assertRaises(Blocked):
                self.admit(snapshot, value)
        for now in (9.999, 10.3):
            with self.subTest(now=now), self.assertRaises(Blocked):
                self.admit(snapshot, registry, now=now)
        changed = deepcopy(snapshot)
        changed['state']['record']['validity'][CHANNELS[0]]['initialized'] = False
        with self.assertRaisesRegex(Blocked, 'validity'):
            self.admit(changed, registry)

    def test_live_control_history_allows_control_owner_but_not_truth_lineage(self):
        fixture = live_unit_fixture()
        snapshot = fixture['snapshot']
        metadata = snapshot['state']['record']['metadata']
        history = deepcopy(self.snapshot['control_history'])
        for wrapper in history['records']:
            wrapper['record']['metadata']['lineage'] = deepcopy(metadata['lineage'])
        snapshot['control_history'] = history
        registry = HandoverRegistry.from_dict(fixture['registry'])
        self.admit(snapshot, registry)
        history['records'][0]['record']['metadata']['lineage'].append({
            'input_kind': 'GROUND_TRUTH',
            'source': fixture['registry']['live_simulation']['roles']['truth']['source'],
            'transform': 'UNREVIEWED_DIRECT_TRUTH_CONTROL',
        })
        with self.assertRaisesRegex(Blocked, 'sensor-generation-only'):
            self.admit(snapshot, registry)

    def test_runtime_history_cannot_smuggle_oracle_or_synthetic_evidence(self):
        snapshot = deepcopy(self.snapshot)
        snapshot['source']['input_kind'] = 'RECORDED'
        meta = snapshot['state']['record']['metadata']
        for link in meta['lineage']:
            link['input_kind'] = 'ESTIMATED'
        meta['lineage'].append({'input_kind': 'RECORDED', 'source': 'test-only hypothetical sensor record'})
        with self.assertRaisesRegex(Blocked, 'oracle or synthetic ancestry'):
            self.admit(snapshot, registry=replace(self.registry, mode='RUNTIME_ESTIMATED'))

    def test_actuator_history_and_boundary_are_not_reset(self):
        snapshot = decode_snapshot(encode(self.snapshot))
        assert_continuity(self.snapshot, snapshot)
        snapshot['state']['record']['q_WB_wxyz'] = [-x for x in snapshot['state']['record']['q_WB_wxyz']]
        assert_continuity(self.snapshot, snapshot)
        for category in ('state', 'history', 'sequence', 'epoch'):
            snapshot = deepcopy(self.snapshot)
            if category == 'state':
                snapshot['state']['record']['actuator_state']['rotor_thrust_N'] = [0] * 4
            elif category == 'history':
                snapshot['control_history']['records'].pop(0)
            else:
                snapshot['state']['record']['metadata']['reset_epoch' if category == 'epoch' else 'sequence'] += 1
            with self.subTest(category=category), self.assertRaises(Blocked):
                assert_continuity(self.snapshot, snapshot)

    def test_history_order_lengths_clock_and_last_applied_consistency(self):
        for category in ('sequence', 'time', 'epoch', 'motor_length', 'last_applied', 'clock'):
            snapshot = deepcopy(self.snapshot)
            record = snapshot['control_history']['records'][-1]['record']
            if category == 'sequence':
                record['metadata']['sequence'] = 0
            elif category == 'time':
                record['timing']['apply_time_s'] = 9.0
            elif category == 'epoch':
                record['metadata']['reset_epoch'] = 1
            elif category == 'motor_length':
                record['motor_command_applied']['values'].pop()
            elif category == 'last_applied':
                record['motor_command_applied']['values'][0] = 0
            else:
                record['metadata']['clock_id'] = 'unmapped-clock'
            with self.subTest(category=category), self.assertRaises(Blocked):
                self.admit(snapshot)

    def test_history_sequence_is_scoped_to_producer_not_global(self):
        snapshot = deepcopy(self.snapshot)
        records = snapshot['control_history']['records']
        records[0]['record']['metadata'].update(source='other-allocator', sequence=1)
        self.admit(snapshot)  # Two producer streams may both have sequence=1.

    def test_unknown_actuator_history_stays_unknown(self):
        snapshot = deepcopy(self.snapshot)
        del snapshot['state']['record']['actuator_state']
        snapshot['control_history'] = {
            'availability': {'status': 'UNKNOWN', 'reason': 'No activation or command records available'},
            'records': [],
        }
        state = self.admit(snapshot)
        self.assertNotIn('actuator_state', state)
        self.assertEqual(decode_snapshot(encode(snapshot)), snapshot)

    def test_registered_target_geometry_only_and_optional(self):
        target = read_json(ROOT / 'contracts/v0.1.0/examples/valid/geometry-manifest-stable-patch-ids.json')
        target = deepcopy(target['record']['target'])
        target['target_frame_WT']['parent_frame_id'] = self.registry.frame.destination_id
        target['registration_epoch'] = self.registry.epoch
        wrapper = {'schema': 'geometry.schema.json#/$defs/TargetGeometry', 'record': target}
        snapshot = deepcopy(self.snapshot)
        snapshot['target_geometry'] = wrapper
        with self.assertRaises(Blocked):
            self.admit(snapshot)
        registry = replace(self.registry, targets={target['target_id']: deepcopy(target)})
        self.admit(snapshot, registry)
        snapshot['state']['record']['target_relative'] = {'target_id': 'different-target'}
        with self.assertRaisesRegex(Blocked, 'target-relative'):
            self.admit(snapshot, registry)
        del snapshot['state']['record']['target_relative']
        snapshot['target_geometry']['record']['geometry']['sha256'] = '0' * 64
        with self.assertRaises(Blocked):
            self.admit(snapshot, registry)

    def test_recorded_native_navigation_is_lossless_but_not_admitted(self):
        rows = [row for row in replay_records(ROOT, verify_originals=True) if 'snapshot' not in row]
        self.assertEqual(len(rows), 3)
        for row in rows:
            source = row['source']
            snapshot = build_snapshot(
                snapshot_id=row['scenario_id'],
                source={'run_id': source['source_run_id'],
                        'trajectory_family_id': source['source_family_id'], 'input_kind': 'RECORDED',
                        'artifact': {'id': source['source_path'], 'version': 'recorded',
                                     'sha256': source['source_sha256']},
                        'record_locator': f"line:{row['source_line']}"}, native_record=row,
            )
            self.assertEqual(decode_snapshot(encode(snapshot))['native_record']['payload'], row['payload'])
            self.assertIsNone(snapshot['state'])
            with self.assertRaisesRegex(Blocked, 'native recording'):
                self.admit(snapshot)

    def test_scenario_cli_emits_the_same_diagnostic_snapshots(self):
        snapshots = list(replay_snapshots(ROOT, verify_originals=True))
        process = subprocess.run([sys.executable, '-m', 'rm27_exchange.handover_scenarios',
                                  '--snapshots', '--verify-originals'], cwd=ROOT,
                                 text=True, capture_output=True, timeout=20, check=True)
        self.assertEqual([decode_snapshot(line) for line in process.stdout.splitlines()], snapshots)
        diagnostics = [snapshot for snapshot in snapshots if snapshot['native_record'] is not None]
        self.assertEqual(len(diagnostics), 3)
        self.assertTrue(all(snapshot['state'] is None for snapshot in diagnostics))
        self.assertTrue(all(snapshot['state'] is not None for snapshot in snapshots
                            if snapshot['native_record'] is None))
        self.assertEqual(snapshots, list(replay_snapshots(ROOT)))

    def test_actual_ulog_state_keeps_measurement_time_and_missing_channels(self):
        records = replay_attitude(ROOT / RECORDING, receiver_boot_us=79_160_000, max_age_us=60_000)
        self.assertEqual(len(records), 9)
        for record in records:
            snapshot = build_snapshot(snapshot_id=record['metadata']['record_id'], source={
                'run_id': RUN_ID, 'trajectory_family_id': RUN_ID, 'input_kind': 'RECORDED',
                'artifact': {'id': str(RECORDING), 'version': 'original-ULog', 'sha256': RECORDING_SHA256},
                'record_locator': f"vehicle_attitude:{record['metadata']['sequence']}"},
                state={'schema': 'state.schema.json#/$defs/EstimatedState', 'record': record})
            self.assertEqual(decode_snapshot(encode(snapshot))['state']['record'], record)
            self.assertNotIn('position_W_m', snapshot['state']['record'])
            self.assertEqual(snapshot['source']['input_kind'], 'RECORDED')
            self.assertEqual(snapshot['state']['record']['metadata']['input_kind'], 'ESTIMATED')
            with self.assertRaises(Blocked):
                self.admit(snapshot, registry=replace(self.registry, mode='RUNTIME_ESTIMATED'), now=79.16)

    def test_two_consumers_inspect_same_recorded_snapshot_and_reject_runtime_use(self):
        row = next(row for row in replay_records(ROOT) if 'snapshot' not in row)
        source = row['source']
        snapshot = build_snapshot(snapshot_id=row['scenario_id'], source={
            'run_id': source['source_run_id'], 'trajectory_family_id': source['source_family_id'],
            'input_kind': 'RECORDED', 'artifact': {'id': source['source_path'], 'version': 'recorded',
                                                 'sha256': source['source_sha256']},
            'record_locator': f"line:{row['source_line']}"}, native_record=row)
        results = []
        for consumer in ('rl', 'non_rl'):
            process = subprocess.run([sys.executable, '-m', 'rm27_exchange.handover',
                                      '--fixture', str(FIXTURE), '--consumer', consumer],
                                     cwd=ROOT, input=encode({'operation': 'inspect', 'snapshot': snapshot,
                                                            'now_s': 23.55}) + '\n',
                                     text=True, capture_output=True, timeout=20, check=True)
            output = json.loads(process.stdout)
            self.assertEqual(output['status'], 'PASS')
            self.assertEqual(output['admission']['status'], 'BLOCKED')
            self.assertEqual(output['snapshot'], snapshot)
            results.append(output['snapshot_sha256'])
        self.assertEqual(results[0], results[1])


class PX4NativeAdapterTests(unittest.TestCase):
    """Synthetic native values exercise G0; these are not flight evidence."""

    def setUp(self):
        sys.path.insert(0, str(ROOT / 'onboard/python'))
        self.addCleanup(sys.path.pop, 0)
        from runtime_contracts import (
            ClockMapping, SourceIdentity, Status, SynchronizedTimestamp, Timestamp, VehicleState,
        )
        from rm27_exchange.offline_contracts import NativeContext
        from rm27_exchange.px4_handover import native_clock_registration

        self.fixture = read_json(FIXTURE)
        self.registry = HandoverRegistry.from_dict(self.fixture['registry'])
        proof = ClockMapping('unit-px4:boot=2', 'unit-host-epoch',
            1816474712854369, 35596000000, 1816474732797954,
            4000000, 10000., 1816475232797954, 113, 3)
        stamp = SynchronizedTimestamp(35664000000, 'px4_boot', proof.source_clock_epoch,
                                      'px4_odometry_timestamp_sample_us', proof)
        self.vehicle = VehicleState(SourceIdentity('unit-px4:odometry', 2, 7603, 'estimator'),
            stamp, 'local_ned', (1., 2., -3.), (.5, .5, .5, .5), (.1, .2, .3), (.4, .5, .6),
            'unit-px4-estimator', validity=Status.VALID, angular_velocity_frame='body_frd')
        self.decision = Timestamp(1816474833253007, 'linux_monotonic', proof.host_clock_epoch,
                                  'unit-control-decision')
        self.clock = native_clock_registration(self.vehicle, self.decision, 'unit-px4-timesync')
        self.frame = replace(self.registry.frame, source_id='unit-saved-local-NWU',
            destination_id='unit-px4-local-NED', source_clock_id=self.clock.source_id,
            source_valid_s=self.clock.source_valid_s,
            rotation_ned_native=((0, 1, 0), (1, 0, 0), (0, 0, -1)),
            translation_ned_m=(4., 5., 6.), source_body='FLU')
        self.context = NativeContext(self.fixture['snapshot']['source']['run_id'], 'unit-native',
            self.vehicle.source.sequence, self.frame.source_id, self.clock.source_id,
            self.vehicle.source.epoch, 'Explicit synthetic receiver epoch', 'ESTIMATED',
            synthetic_fixture_id='unit-only-px4-native')

    def adapt(self, **changes):
        from rm27_exchange.px4_handover import adapt_px4_state
        arguments = dict(vehicle=self.vehicle, decision=self.decision, context=self.context,
            frame=self.frame, clock=self.clock, expected_identity=self.registry.identity,
            observed_identity=self.registry.identity, current_epoch=2, max_age_s=.09,
            expected_source_id=self.vehicle.source.id, body_origin='COM')
        return adapt_px4_state(**(arguments | changes))

    def registered_snapshot(self, *, state=None, registry=None):
        registry = registry or replace(self.registry, frame=self.frame, clock=self.clock, max_age_s=.09)
        snapshot = build_snapshot(snapshot_id='unit-px4', source=self.fixture['snapshot']['source'],
            state=dict(schema='state.schema.json#/$defs/EstimatedState',
                       record=self.adapt() if state is None else state),
            identity=registry.identity, registration=dict(
                frame=registry.frame.registration_id, clock=registry.clock.registration_id))
        return snapshot, registry

    def test_px4_native_roundtrip_admits_kinematics_and_projects_registered_nwu(self):
        import numpy as np
        from rm27_exchange.handover_consumers import project_estimated_values
        from rm27_exchange.px4_handover import EXTENSION
        from runtime_contracts import contract_to_dict, timestamp_age

        original = contract_to_dict(self.vehicle)
        state = self.adapt()
        registry = replace(self.registry, frame=self.frame, clock=self.clock, max_age_s=.09)
        snapshot = build_snapshot(snapshot_id='unit-px4', source=self.fixture['snapshot']['source'],
            state=dict(schema='state.schema.json#/$defs/EstimatedState', record=state),
            identity=registry.identity,
            registration=dict(frame=self.frame.registration_id, clock=self.clock.registration_id))
        now = self.decision.timestamp_ns / 1e9
        admitted = admit_snapshot(decode_snapshot(encode(snapshot)), registry, now_s=now)
        np.testing.assert_allclose(admitted['position_W_m'], self.vehicle.position_m, atol=1e-14)
        np.testing.assert_allclose(admitted['velocity_W_m_s'], self.vehicle.linear_velocity_m_s, atol=1e-14)
        np.testing.assert_allclose(admitted['q_WB_wxyz'], self.vehicle.orientation_wxyz, atol=1e-14)
        np.testing.assert_allclose(admitted['body_rates_B_rad_s'], self.vehicle.angular_velocity_rad_s, atol=1e-14)
        projected = project_estimated_values(snapshot, registry, now_s=now)
        np.testing.assert_allclose(projected['values']['position'], (-3., -3., 9.), atol=1e-14)
        np.testing.assert_allclose(projected['values']['velocity'], (.2, .1, -.3), atol=1e-14)
        np.testing.assert_allclose(projected['values']['omega_body'], (.4, -.5, -.6), atol=1e-14)
        extension = admitted['metadata']['extensions'][EXTENSION]['data']
        self.assertEqual(extension['original_vehicle'], original)
        self.assertEqual(extension['decision'], contract_to_dict(self.decision))
        self.assertEqual(contract_to_dict(self.vehicle), original)
        self.assertNotIn('actuator_state', admitted)
        self.assertIsNone(admitted['uncertainty'])
        self.assertEqual(snapshot['control_history']['availability']['status'], 'UNKNOWN')
        self.assertEqual(snapshot['control_history']['records'], [])
        _, minimum, maximum, _ = timestamp_age(self.vehicle.stamp, self.decision)
        age = now - admitted['state_time_s']
        self.assertLessEqual(age - self.clock.uncertainty_s, minimum)
        self.assertGreaterEqual(age + self.clock.uncertainty_s, maximum)
        for channel in CHANNELS:
            self.assertEqual(admitted['measurement_times_s'][channel]['time_s'], admitted['state_time_s'])
        self.assertLess(self.clock.source_valid_s[1] - self.clock.source_valid_s[0], 1e-9)

    def test_px4_native_proof_expiry_future_staleness_and_epoch_fail_closed(self):
        proof = self.vehicle.stamp.mapping
        decisions = [
            replace(self.decision, timestamp_ns=proof.expires_host_ns),
            replace(self.decision, timestamp_ns=proof.h2_ns),
            replace(self.decision, timestamp_ns=self.decision.timestamp_ns + 100000000),
            replace(self.decision, clock_epoch='different-host-epoch'),
        ]
        for decision in decisions:
            with self.subTest(decision=decision), self.assertRaises(Blocked):
                self.adapt(decision=decision)
        with self.assertRaises(Blocked):
            self.adapt(max_age_s=.06)  # The original maximum age is over 61 ms.

    def test_px4_native_registration_source_identity_com_and_channels_fail_closed(self):
        from runtime_contracts import Status
        alternatives = [
            dict(expected_source_id='other-px4'), dict(current_epoch=3), dict(body_origin='UNKNOWN'),
            dict(context=replace(self.context, sequence=self.context.sequence + 1)),
            dict(context=replace(self.context, clock_id='px4_boot')),
            dict(clock=replace(self.clock, uncertainty_s=self.clock.uncertainty_s / 2)),
            dict(clock=replace(self.clock, offset_s=self.clock.offset_s + .001)),
            dict(clock=replace(self.clock, source_id='generic-boot-clock')),
            dict(clock=replace(self.clock, destination_id='other-host')),
            dict(frame=replace(self.frame, body_origin='IMU')),
            dict(frame=replace(self.frame, source_valid_s=(0., 1.))),
            dict(observed_identity={**self.registry.identity, 'config_hash': '0' * 64}),
            dict(vehicle=replace(self.vehicle, validity=Status.INVALID, reason='invalid')),
            dict(vehicle=replace(self.vehicle, angular_velocity_rad_s=None, angular_velocity_frame=None)),
            dict(vehicle=replace(self.vehicle, frame='local_frd')),
            dict(vehicle=replace(self.vehicle, orientation_wxyz=(1.001, 0., 0., 0.))),
            dict(vehicle=replace(self.vehicle, source=replace(self.vehicle.source, kind='ground_truth'))),
            dict(vehicle=replace(self.vehicle, stamp=replace(self.vehicle.stamp, mapping=None))),
        ]
        for changes in alternatives:
            with self.subTest(changes=changes), self.assertRaises(Blocked):
                self.adapt(**changes)

    def test_px4_decision_prediction_preserves_acquisition_and_uses_explicit_host_time(self):
        import math
        import numpy as np
        from rm27_exchange.handover_consumers import project_estimated_values, project_px4_decision_values
        from runtime_contracts import contract_to_dict, timestamp_age

        vehicle = replace(self.vehicle, orientation_wxyz=(1., 0., 0., 0.),
                          angular_velocity_rad_s=(0., 0., 2.))
        snapshot, registry = self.registered_snapshot(state=self.adapt(vehicle=vehicle))
        original = deepcopy(snapshot)
        now = self.decision.timestamp_ns / 1e9
        acquired = project_estimated_values(snapshot, registry, now_s=now)
        result = project_px4_decision_values(snapshot, registry, decision=self.decision)
        age, minimum, maximum, _ = timestamp_age(vehicle.stamp, self.decision)
        np.testing.assert_allclose(result['values']['position'],
                                   [-3. + .2*age, -3. + .1*age, 9. - .3*age], atol=1e-14)
        # Registered consumer yaw starts at +90 degrees; FRD +Z becomes FLU -Z.
        sine, cosine = math.sin(2*age), math.cos(2*age)
        np.testing.assert_allclose(result['values']['rotation'],
                                   [[sine, -cosine, 0.], [cosine, sine, 0.], [0., 0., 1.]], atol=1e-14)
        self.assertEqual(result['values']['velocity'], acquired['values']['velocity'])
        self.assertEqual(result['values']['omega_body'], acquired['values']['omega_body'])
        self.assertEqual(result['original_estimated_values'], acquired['values'])
        self.assertEqual(result['source_metadata'], original['state']['record']['metadata'])
        self.assertEqual(result['source'], contract_to_dict(vehicle.source))
        self.assertEqual(result['acquisition_stamp'], contract_to_dict(vehicle.stamp))
        self.assertEqual(result['prediction']['decision_stamp'], contract_to_dict(self.decision))
        self.assertEqual(result['prediction']['age_bounds_s'], [minimum, maximum])
        self.assertEqual(result['stamp'], now)
        self.assertEqual((result['clock_domain'], result['clock_id']),
                         ('linux_monotonic', self.decision.clock_epoch))
        self.assertEqual((result['world_frame_id'], result['body_frame'], result['epoch_id']),
                         (self.frame.source_id, 'FLU', vehicle.source.epoch))
        self.assertEqual(set(result['channels']), {'position', 'velocity', 'attitude', 'body_rate'})
        for channel in result['channels'].values():
            self.assertEqual(channel['acquisition_s'], original['state']['record']['state_time_s'])
            self.assertEqual(channel['represented_s'], now)
            self.assertEqual(channel['delivery_s'], now)
            self.assertEqual(channel['clock_id'], self.decision.clock_epoch)
        self.assertIsNone(result['original_delivery_stamp'])
        self.assertEqual(result['delivery_semantics'], 'SELECTED_BY_RECORDED_DECISION_NOT_ORIGINAL_DELIVERY')
        self.assertEqual(result['source_admission'], 'ESTIMATED_SNAPSHOT')
        self.assertEqual(result['input_kind'], 'PREDICTED')
        self.assertFalse(result['trusted'])
        self.assertFalse(result['prediction']['source_acquisition_rewritten'])
        self.assertFalse(result['prediction']['clock_mapping_extended'])
        self.assertIsNone(result['covariance'])
        self.assertEqual(result['uncertainty_status'], 'UNKNOWN')
        self.assertEqual(result['control_authority'], 'NOT_ESTABLISHED')
        self.assertEqual(snapshot, original)
        self.assertEqual(result['snapshot_sha256'], digest(original))
        with self.assertRaisesRegex(Blocked, 'outside registration validity'):
            self.clock.map(result['prediction']['decision_in_px4_clock_nominal_ns'] / 1e9,
                           source_id=self.clock.source_id, epoch=vehicle.source.epoch)

    def test_px4_decision_prediction_rejects_unrelated_native_evidence_and_reprediction(self):
        from rm27_exchange.handover_consumers import project_px4_decision_values
        from rm27_exchange.px4_handover import EXTENSION

        snapshot, registry = self.registered_snapshot()
        for change in ('native_position', 'shared_position', 'proof', 'decision', 'missing', 'predicted'):
            altered = deepcopy(snapshot)
            state = altered['state']['record']
            evidence = state['metadata']['extensions'][EXTENSION]['data']
            decision = self.decision
            if change == 'native_position':
                evidence['original_vehicle']['position_m'][0] += .1
            elif change == 'shared_position':
                state['position_W_m'][0] += .1
            elif change == 'proof':
                evidence['original_vehicle']['stamp']['mapping']['h0_ns'] += 10000
            elif change == 'decision':
                decision = replace(self.decision, timestamp_ns=self.decision.timestamp_ns + 1)
            elif change == 'missing':
                del state['metadata']['extensions'][EXTENSION]
            else:
                state['metadata']['input_kind'] = 'PREDICTED'
            with self.subTest(change=change), self.assertRaises(Blocked):
                project_px4_decision_values(altered, registry, decision=decision)

    def test_px4_decision_prediction_cannot_extend_original_ninety_ms_limit(self):
        from rm27_exchange.handover_consumers import project_estimated_values, project_px4_decision_values
        from rm27_exchange.px4_handover import native_clock_registration

        later = replace(self.decision, timestamp_ns=self.decision.timestamp_ns + 80000000)
        clock = native_clock_registration(self.vehicle, later, self.clock.registration_id)
        frame = replace(self.frame, source_valid_s=clock.source_valid_s)
        registry = replace(self.registry, clock=clock, frame=frame, max_age_s=.2)
        state = self.adapt(decision=later, clock=clock, frame=frame, max_age_s=.2)
        snapshot, _ = self.registered_snapshot(state=state, registry=registry)
        project_estimated_values(snapshot, registry, now_s=later.timestamp_ns / 1e9)
        with self.assertRaisesRegex(Blocked, 'native PX4 state expired'):
            project_px4_decision_values(snapshot, registry, decision=later)

    def test_px4_planning_reference_keeps_plain_ancestry_and_rejects_other_wrappers(self):
        import numpy as np
        from rm27_contact_physics.control import Septic
        from rm27_non_rl.asm2_contact_control import Reference
        from rm27_non_rl.reference_codec import reference_from_record
        from rm27_exchange.px4_planning_inputs import _plain_reference_content

        stationary = np.zeros((4, 3))
        destination = stationary.copy()
        destination[0, 1] = -.04
        parent = Reference(Septic(stationary, stationary, 2.), 8.)
        child = Reference(Septic(stationary, destination, 1.), 8.89,
                          previous=parent, blend=.1)
        record = _plain_reference_content(child)
        self.assertEqual(record['previous']['start_s'], parent.start)
        restored = reference_from_record(record)
        self.assertEqual(_plain_reference_content(restored), record)
        for when in (8.89, 8.94, 9.5, 9.89):
            np.testing.assert_array_equal(restored.at(when), child.at(when))

        class OtherReference(Reference):
            pass

        other = OtherReference(parent.trajectory, parent.start)
        for reference in (other, replace(child, previous=other)):
            with self.assertRaisesRegex(Blocked, 'ordinary saved Reference'):
                _plain_reference_content(reference)

    def planning_case(self, *, overlap=False, missing_application=False, preceding_actuator=False):
        """Small invented capture; no simulation or flight artifacts are required."""
        from hashlib import sha256
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        import numpy as np
        from rm27_contact_physics.control import Septic
        from rm27_non_rl import asm2_contact_control
        from rm27_exchange.handover_consumers import project_px4_decision_values
        from rm27_exchange.px4_planning_inputs import _plain_reference_content as reference_content
        from runtime_contracts import contract_to_dict

        temporary = TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        directory = Path(temporary.name); (directory/'mission').mkdir()
        def write(name, value):
            raw = (encode(value)+'\n').encode()
            (directory/name).write_bytes(raw)
            return sha256(raw).hexdigest()
        metadata_path = ROOT/'data/shared_aircraft/v1.0.0/models/plant.json'
        metadata = read_json(metadata_path)
        config = dict(control_dt_s=.005, maximum_rate_rad_s=6., controller_rate_limit_rad_s=3.2,
            max_observation_age_s=.09, approach_position_gain_per_s2=18., approach_velocity_gain_per_s=8.)
        config_sha = write('planner.json', config)
        parent = asm2_contact_control.Reference(Septic(np.zeros((4, 3)), np.zeros((4, 3)), 2.), 8.)
        record = reference_content(parent)
        candidate = SimpleNamespace(reference=parent, record=record, start_s=8., end_s=10.,
            start_position_saved_m=(0., 0., 0.), config=config, metadata=metadata, receipt=dict(
                reference_sha256=digest(record), config=dict(path=str(directory/'planner.json'), sha256=config_sha),
                plant_metadata=dict(path=str(metadata_path), sha256=sha256(metadata_path.read_bytes()).hexdigest()),
                sources={'components/rm27_non_rl/rm27_non_rl/asm2_contact_control.py':
                    dict(sha256=sha256(Path(asm2_contact_control.__file__).read_bytes()).hexdigest())}))
        now = self.decision.timestamp_ns/1e9
        registration = dict(source_start_s=8., start_host_s=now-1., original_control_dt_s=.005,
            control_dt_s=.02, translation_gains=[2., 2.], saved_to_local_ned_rotation=np.asarray(self.frame.rotation_ned_native).tolist(),
            hover_goal_ned_m=list(self.frame.translation_ned_m))
        preliminary, basic_registry = self.registered_snapshot()
        view = project_px4_decision_values(preliminary, basic_registry, decision=self.decision)
        prediction = deepcopy(view['prediction'])
        prediction.update(derived_position_saved_m=view['values']['position'],
                          derived_rotation_body_flu_to_saved=view['values']['rotation'])
        tracking = dict(source=contract_to_dict(self.vehicle.source), acquisition_stamp=contract_to_dict(self.vehicle.stamp),
            reference_time_s=9., elapsed_s=1., prediction=prediction,
            nominal_world_rate_rad_s=[.2, 0., 0.], reference_rate_limited=False)
        row = dict(phase='REFERENCE', evaluated_monotonic_s=now,
            reference_observation=dict(native_selected_state=contract_to_dict(self.vehicle),
                decision_stamp=contract_to_dict(self.decision), tracking=tracking),
            actions=[dict(kind='body_rates', packet=dict(target_system=91, target_component=1))])
        trace_sha = write('mission/trace.jsonl', row)
        mission = dict(passed=True, sources_unchanged=True, reference=dict(candidate=candidate.receipt, registration=registration))
        mission_sha = write('mission/summary.json', mission)
        maximum, tau = metadata['max_rotor_thrust_N'], metadata['motor_time_constant_s']
        scene = '<mujoco><actuator>'+('<position name="carriage_servo"/>' if preceding_actuator else '')+''.join(
            f'<general name="motor_{i}" dyntype="filterexact" actearly="false" dynprm="{tau}" ctrlrange="0 {maximum}"/>'
            for i in range(4))+'</actuator></mujoco>'
        (directory/'scene.xml').write_text(scene)
        model = dict(source_sha256={}, scene_sha256=sha256(scene.encode()).hexdigest(), physics_dt_s=.001)
        model_sha = write('model.json', model)
        header = dict(record_type='metadata', schema_version=1, max_records=3,
            provenance=dict(firmware_commit='test', binary_sha256='b'*64, backend_sources={},
                model_sources=model['source_sha256'], scene_sha256=model['scene_sha256']),
            initial_activation=dict(source='DECLARED_FRESH_MJDATA_ZERO_INITIALIZATION', time_sim_s=0., values_N=[0.]*4, measured=False),
            physics_dt_s=.001, control_period_s=.004, mapping=dict(hil_motor_order=list(range(4)), normalized_limits=[0., 1.],
                channels=[dict(hil_control_index=i, actuator_id=i+int(preceding_actuator), actuator_name=f'motor_{i}', force_target_scale_N=maximum,
                               actuator_dyntype=3, actuator_dynprm=[tau]+[0.]*9) for i in range(4)]))
        applications = []
        for i, (hs, he) in enumerate(((now-.006, now-.005), (now-.004, now-.003),
                                      (now-.001 if overlap else now+.001, now+.002))):
            applications.append(dict(record_type='application', application_index=i, apply_start_sim_s=i*.004,
                apply_end_sim_s=(i+1)*.004, host_apply_start_monotonic_s=hs, host_apply_end_monotonic_s=he,
                controls_normalized=[0. if i == 0 else .2]*4, source_kind='STARTUP_ZERO' if i == 0 else 'HIL_ACTUATOR_CONTROLS',
                source_time_usec=None if i == 0 else i*4000, source_system=None if i == 0 else 91,
                source_component=None if i == 0 else 1, source_message_sequence=None if i == 0 else i,
                source_mode=None if i == 0 else 129, source_flags=None if i == 0 else 1))
        if missing_application:
            applications.pop(1)
        raw = ''.join(encode(item)+'\n' for item in [header, *applications]).encode()
        (directory/'actuator_commands.jsonl').write_bytes(raw); journal_sha = sha256(raw).hexdigest()
        summary = dict(passed=True, runner_unchanged=True, truth_used_for_control=False,
            execution=dict(mode='local_child', mission_clock='shared_host_monotonic'),
            firmware_commit='test', binary_sha256='b'*64, backend_sources={},
            evidence_sha256={'mission/trace.jsonl':trace_sha, 'mission/summary.json':mission_sha,
                             'model.json':model_sha, 'actuator_commands.jsonl':journal_sha},
            actuator_recording=dict(status='PASS', complete=True, records=len(applications), sha256=journal_sha,
                persisted_sha256=journal_sha, bytes=len(raw), persisted_bytes=len(raw), startup_zero_records=1,
                hil_records=len(applications)-1, end_sim_s=.012, expected_end_sim_s=.012))
        summary_sha = write('summary.json', summary)
        fixture = recorded_unit_fixture(); profile = fixture['registry']['recorded_simulation']
        source = fixture['snapshot']['source']; source['artifact']['sha256'] = trace_sha
        source['record_locator'] = 'line:1:native_selected_state'
        profile['source_artifact'] = deepcopy(source['artifact']); profile['registration']['sha256'] = summary_sha
        state = self.adapt(); state['metadata']['source'] = profile['roles']['estimator']['source']
        state['metadata']['lineage'] = deepcopy(fixture['snapshot']['state']['record']['metadata']['lineage'])
        for item in state['metadata']['lineage']:
            if item.get('transform') == fixture['registry']['frame']['registration_id']:
                item['transform'] = self.frame.registration_id
            elif item.get('transform') == fixture['registry']['clock']['registration_id']:
                item['transform'] = self.clock.registration_id
        snapshot = build_snapshot(snapshot_id='unit-px4', source=source,
            state=dict(schema='state.schema.json#/$defs/EstimatedState', record=state), identity=self.registry.identity,
            registration=dict(frame=self.frame.registration_id, clock=self.clock.registration_id))
        profile['snapshot_sha256'] = {snapshot['snapshot_id']:digest(snapshot)}
        registry = replace(basic_registry, mode='RECORDED_SIM_ESTIMATED', recorded_simulation=profile)
        return snapshot, registry, dict(decision=self.decision, candidate=candidate, reference_registration=registration,
            tracking=tracking, journal_path=directory/'actuator_commands.jsonl', recording_summary=directory/'summary.json')

    def test_px4_planning_inputs_preserve_source_and_bind_actual_motor_prefix_to_parent_clock(self):
        import numpy as np
        import mujoco
        from rm27_non_rl.asm2_contact_control import ApproachTracker
        from rm27_exchange.px4_planning_inputs import prepare_px4_planning_inputs

        snapshot, registry, arguments = self.planning_case()
        original = deepcopy(snapshot); original_registration = deepcopy(arguments['reference_registration'])
        with (patch.object(ApproachTracker, 'command', side_effect=AssertionError('No controller replay')),
              patch.object(mujoco, 'mj_step', side_effect=AssertionError('No physics'))):
            context = prepare_px4_planning_inputs(snapshot, registry, **arguments)
        self.assertEqual(snapshot, original)
        self.assertEqual(arguments['reference_registration'], original_registration)
        self.assertIs(context['parent'], arguments['candidate'].reference)
        self.assertEqual(context['vehicle'].timestamp, 9.)
        self.assertEqual(context['estimate']['input_kind'], 'PREDICTED')
        self.assertFalse(context['estimate']['trusted'])
        self.assertEqual(context['tracker'].dt, .005)
        np.testing.assert_array_equal(context['tracker'].reference_rate, [.2, 0., 0.])
        maximum = arguments['candidate'].metadata['max_rotor_thrust_N']
        np.testing.assert_allclose(context['tracker'].expected_activation,
                                   np.full(4, .2*maximum*(1.-np.exp(-.004/.04))), rtol=0, atol=1e-15)
        np.testing.assert_array_equal(context['held'], np.full(4, .2*maximum))
        provenance = context['provenance']
        self.assertEqual(provenance['command_history']['count'], 2)
        self.assertEqual(provenance['command_history']['physical_endpoint']['simulation_s'], .008)
        self.assertEqual(provenance['actual_px4_control_dt_s'], .02)
        self.assertEqual(provenance['nominal_translation_gains'], [18., 8.])
        self.assertEqual(provenance['actual_translation_gains'], [2., 2.])
        self.assertFalse(provenance['query_executed'])
        self.assertFalse(provenance['execution_qualified'])
        self.assertEqual(provenance['target_registration'], 'NOT_SUPPLIED')
        for channel in context['estimate']['channels'].values():
            self.assertEqual(channel['represented_s'], 9.)
            self.assertEqual(channel['delivery_s'], 9.)
            self.assertLess(channel['acquisition_s'], 9.)

    def test_px4_planning_inputs_reject_overlap_incomplete_prefix_and_mixed_capture(self):
        from rm27_exchange.px4_planning_inputs import prepare_px4_planning_inputs

        for options, reason in ((dict(overlap=True), 'overlaps'),
                                (dict(missing_application=True), 'incomplete actual motor prefix')):
            with self.subTest(options=options):
                snapshot, registry, arguments = self.planning_case(**options)
                with self.assertRaisesRegex(Blocked, reason):
                    prepare_px4_planning_inputs(snapshot, registry, **arguments)
        snapshot, registry, arguments = self.planning_case()
        _, _, other = self.planning_case(overlap=True)
        for change in ('journal', 'summary', 'tracking', 'clock'):
            altered = dict(arguments)
            if change == 'journal': altered['journal_path'] = other['journal_path']
            elif change == 'summary': altered['recording_summary'] = other['recording_summary']
            elif change == 'tracking':
                altered['tracking'] = deepcopy(arguments['tracking']); altered['tracking']['nominal_world_rate_rad_s'][0] += .1
            else:
                altered['reference_registration'] = deepcopy(arguments['reference_registration'])
                altered['reference_registration']['start_host_s'] += .001
            with self.subTest(change=change), self.assertRaises(Blocked):
                prepare_px4_planning_inputs(snapshot, registry, **altered)

    def test_px4_planning_inputs_preserve_four_motor_controls_after_preceding_scene_actuator(self):
        import numpy as np
        from rm27_exchange.px4_planning_inputs import prepare_px4_planning_inputs

        snapshot, registry, arguments = self.planning_case()
        baseline = prepare_px4_planning_inputs(snapshot, registry, **arguments)
        snapshot, registry, arguments = self.planning_case(preceding_actuator=True)
        native = prepare_px4_planning_inputs(snapshot, registry, **arguments)
        np.testing.assert_array_equal(native['held'], baseline['held'])
        np.testing.assert_array_equal(native['tracker'].expected_activation, baseline['tracker'].expected_activation)
        self.assertEqual(native['provenance']['command_history']['physical_endpoint'],
                         baseline['provenance']['command_history']['physical_endpoint'])


if __name__ == '__main__':
    unittest.main()
