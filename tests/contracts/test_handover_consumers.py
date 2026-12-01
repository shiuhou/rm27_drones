"""Real native constructors, in separate installed component environments."""
from copy import deepcopy
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

from rm27_exchange.handover import HandoverRegistry, digest, encode
from rm27_exchange.handover_consumers import INTERPRETERS, interpreter_for, project_native
from rm27_exchange.offline_contracts import Blocked
from rm27_exchange.validation import ROOT, loads_json, read_json
from test_handover_snapshot import recorded_unit_fixture


FIXTURE = ROOT / 'tests/contracts/fixtures/handover_synthetic.json'
NATIVE_SOURCES = {
    'rl': ROOT / 'components/rm27_sim/packages/physics/src/rm27_contact_physics/model.py',
    'non_rl': ROOT / 'components/rm27_non_rl/rm27_non_rl/asm2_estimation_integrity.py',
}


class NativeConsumerTests(unittest.TestCase):
    def setUp(self):
        self.fixture = read_json(FIXTURE)
        for consumer in INTERPRETERS:
            py = interpreter_for(consumer)
            if not py.is_file():
                self.skipTest(f'{consumer} interpreter unavailable: {py}')

    def test_common_handover_worker_dispatches_to_actual_native_types(self):
        import sys
        for consumer in ('rl', 'non_rl'):
            process = subprocess.run(
                [sys.executable, '-m', 'rm27_exchange.handover', '--fixture', str(FIXTURE),
                 '--consumer', consumer], cwd=ROOT,
                input=encode({'operation': 'native-read', 'snapshot': self.fixture['snapshot'],
                              'now_s': 10.01}) + '\n',
                capture_output=True, text=True, timeout=30, check=True,
            )
            row = loads_json(process.stdout)
            self.assertEqual(row['status'], 'PASS', row)
            self.assertEqual(row['consumer'], consumer)
            self.assertEqual(row['snapshot'], self.fixture['snapshot'])
            self.assertEqual(row['snapshot_sha256'], digest(self.fixture['snapshot']))
            self.assertIn('native_type', row)

    def project(self, consumer, fixture=None, *, now_s=10.01):
        fixture = fixture or self.fixture
        python = INTERPRETERS[consumer]
        if not python.is_file():
            self.skipTest(f'BLOCKED: existing {consumer} interpreter unavailable: {python}')
        environment = {key: value for key, value in os.environ.items()
                       if key not in ('PYTHONPATH', 'PYTHONHOME')}
        environment['PYTHONDONTWRITEBYTECODE'] = '1'
        result = subprocess.run(
            [sys.executable, '-m', 'rm27_exchange.handover_consumers', '--consumer', consumer],
            cwd=ROOT, env=environment, input=encode({
                'snapshot': fixture['snapshot'],
                'registry': fixture.get('registry', fixture.get('registration')), 'now_s': now_s,
            }) + '\n', text=True, capture_output=True, timeout=30, check=True,
        )
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 1, result.stdout)
        return loads_json(lines[0])

    def test_same_snapshot_constructs_actual_installed_types_in_both_processes(self):
        before = deepcopy(self.fixture)
        results = {consumer: self.project(consumer) for consumer in INTERPRETERS}
        for consumer, result in results.items():
            with self.subTest(consumer=consumer):
                self.assertEqual(result['status'], 'PASS', result)
                self.assertEqual(result['snapshot_sha256'], digest(self.fixture['snapshot']))
                self.assertEqual(result['source_metadata'], self.fixture['snapshot']['state']['record']['metadata'])
                self.assertEqual(Path(result['python']), INTERPRETERS[consumer])
                native = result['native_type']
                self.assertTrue(Path(native['path']).is_file())
                self.assertEqual(len(native['sha256']), 64)
                self.assertEqual(result['native_frame']['body'], 'FLU')
        self.assertEqual(results['rl']['native_type']['type'],
                         'rm27_contact_physics.model.VehicleEstimate')
        self.assertEqual(results['non_rl']['native_type']['type'],
                         'rm27_non_rl.asm2_estimation_integrity.StateSample')
        self.assertEqual(results['rl']['native_values']['source'],
                         'G0_OFFLINE_SYNTHETIC_RECONSTRUCTION')
        self.assertEqual(results['rl']['native_capability']['policy_observation']['status'], 'BLOCKED')
        for sample in results['non_rl']['native_values']:
            self.assertEqual(sample['source'], 'RECONSTRUCTED_SYNTHETIC')
            self.assertTrue(sample['propagated'])
            self.assertIsNone(sample['propagation_integrity_id'])
        self.assertEqual(self.fixture, before)

    def test_registered_recorded_simulation_constructs_views_without_native_execution_claim(self):
        fixture = recorded_unit_fixture()
        before = deepcopy(fixture)
        for consumer in INTERPRETERS:
            with self.subTest(consumer=consumer):
                result = self.project(consumer, fixture)
                self.assertEqual(result['status'], 'PASS', result)
                self.assertEqual(result['scope'], 'RECORDED_SIMULATION_OFFLINE_NATIVE_TYPE_CONSTRUCTION_ONLY')
                self.assertEqual(result['snapshot_sha256'], digest(fixture['snapshot']))
                self.assertEqual(result['source_metadata'], fixture['snapshot']['state']['record']['metadata'])
                self.assertEqual(result['provenance_registration'],
                                 fixture['registry']['recorded_simulation']['registration'])
                self.assertEqual(result['native_capability']['runtime_control']['status'], 'BLOCKED')
                if consumer == 'rl':
                    self.assertEqual(result['native_values']['source'],
                        'G0_OFFLINE_RECORDED_SIMULATION_ESTIMATE:unit-only-estimator')
                    self.assertEqual(result['native_capability']['policy_observation']['status'], 'BLOCKED')
                else:
                    self.assertEqual({row['source'] for row in result['native_values']},
                                     {'RECONSTRUCTED_SYNTHETIC'})
        self.assertEqual(fixture, before)

    def test_recorded_native_view_cannot_mutate_registered_state_or_provenance(self):
        for field in ('position', 'lineage'):
            fixture = recorded_unit_fixture()
            state = fixture['snapshot']['state']['record']
            if field == 'position':
                state['position_W_m'][0] += .01
            else:
                state['metadata']['lineage'][-1]['transform'] = 'DIRECT_TRUTH_STATE'
            for consumer in INTERPRETERS:
                with self.subTest(field=field, consumer=consumer):
                    self.assertEqual(self.project(consumer, fixture)['status'], 'BLOCKED')

    def test_actual_recorded_navigation_consumers_preserve_estimates_and_history_sidecar(self):
        path = ROOT / 'tests/contracts/fixtures/handover_navigation_estimated.json'
        before_bytes = path.read_bytes()
        recording = read_json(path)
        before = deepcopy(recording)
        for row in recording['rows']:
            fixture = {'snapshot': row['snapshot'], 'registration': recording['registration']}
            expected = row['payload']['estimate']
            for consumer in INTERPRETERS:
                with self.subTest(scenario=row['scenario_id'], consumer=consumer):
                    result = self.project(consumer, fixture, now_s=row['replay_now_s'])
                    self.assertEqual(result['status'], 'PASS', result)
                    self.assertEqual(Path(result['python']), INTERPRETERS[consumer])
                    expected_source = NATIVE_SOURCES[consumer]
                    self.assertEqual(Path(result['native_type']['path']).resolve(), expected_source.resolve())
                    self.assertEqual(result['native_type']['sha256'], sha256(expected_source.read_bytes()).hexdigest())
                    self.assertEqual(result['scope'], 'RECORDED_SIMULATION_OFFLINE_NATIVE_TYPE_CONSTRUCTION_ONLY')
                    self.assertEqual(result['source_metadata'], row['snapshot']['state']['record']['metadata'])
                    self.assertEqual(result['snapshot_sha256'], digest(row['snapshot']))
                    self.assertEqual(result['snapshot_sha256'], recording['registration'][
                        'recorded_simulation']['snapshot_sha256'][row['scenario_id']])
                    metadata = result['source_metadata']
                    evidence = metadata['extensions']['rm27.g0.recorded_navigation']['data']
                    self.assertEqual(evidence['original_estimate'], expected)
                    self.assertEqual(evidence['raw_control_history'], row['snapshot']['state'][
                        'record']['metadata']['extensions']['rm27.g0.recorded_navigation']['data'][
                        'raw_control_history'])
                    self.assertEqual(evidence['diagnostic_actuator_truth']['input_kind'], 'GROUND_TRUTH')
                    self.assertEqual(metadata['availability']['actuator_state']['status'], 'UNKNOWN')
                    self.assertEqual(result['native_capability']['runtime_control']['status'], 'BLOCKED')
                    if consumer == 'rl':
                        native = result['native_values']
                        views = {'position': native['position'], 'velocity': native['velocity'],
                                 'rotation': native['rotation'], 'omega': native['omega_body']}
                    else:
                        native = {sample['quantity']: sample for sample in result['native_values']}
                        views = {'position': native['position']['value'], 'velocity': native['velocity']['value'],
                                 'rotation': native['attitude']['value'], 'omega': native['body_rate']['value']}
                        self.assertTrue(all(sample['source'] == 'RECONSTRUCTED_SYNTHETIC'
                                            for sample in native.values()))
                    for name, field in (('position', 'position_m'), ('velocity', 'velocity_m_s'),
                                        ('rotation', 'rotation_body_to_local'),
                                        ('omega', 'angular_velocity_body_rad_s')):
                        np.testing.assert_allclose(views[name], expected[field], atol=1e-12, rtol=0.)
                    self.assertFalse(np.array_equal(views['position'], row['payload']['position_offline']))
        self.assertEqual(recording, before)
        self.assertEqual(path.read_bytes(), before_bytes)

    def test_actual_recorded_navigation_rejects_stale_epoch_truth_or_runtime_promotion(self):
        recording = read_json(ROOT / 'tests/contracts/fixtures/handover_navigation_estimated.json')
        row = recording['rows'][0]
        for case in ('stale', 'epoch', 'truth_state', 'direct_truth_values', 'runtime', 'synthetic_test'):
            fixture = {'snapshot': deepcopy(row['snapshot']),
                       'registration': deepcopy(recording['registration'])}
            now = row['replay_now_s']
            if case == 'stale':
                now += .11
            elif case == 'epoch':
                fixture['registration']['epoch'] += 1
            elif case == 'truth_state':
                fixture['snapshot']['state']['schema'] = 'state.schema.json#/$defs/GroundTruthState'
                fixture['snapshot']['state']['record']['metadata']['input_kind'] = 'GROUND_TRUTH'
            elif case == 'direct_truth_values':
                fixture['snapshot']['state']['record']['position_W_m'] = row['payload']['position_offline']
            else:
                fixture['registration']['mode'] = ('RUNTIME_ESTIMATED' if case == 'runtime'
                                                   else 'SYNTHETIC_TEST')
            for consumer in INTERPRETERS:
                with self.subTest(case=case, consumer=consumer):
                    result = self.project(consumer, fixture, now_s=now)
                    self.assertEqual(result['status'], 'BLOCKED', result)

    def test_inverse_registered_frame_clock_and_body_rates(self):
        fixture = deepcopy(self.fixture)
        a = Rotation.from_euler('zy', [0.4, 0.2]).as_matrix()
        shift = np.array([0.1, -0.2, 0.3])
        fixture['registry']['frame']['rotation_ned_native'] = a.tolist()
        fixture['registry']['frame']['translation_ned_m'] = shift.tolist()
        fixture['registry']['clock'].update(scale=2., offset_s=1.)
        state = fixture['snapshot']['state']['record']
        result = self.project('rl', fixture)
        self.assertEqual(result['status'], 'PASS', result)
        native = result['native_values']
        np.testing.assert_allclose(native['position'], a.T @ (np.array(state['position_W_m']) - shift))
        np.testing.assert_allclose(native['velocity'], a.T @ state['velocity_W_m_s'])
        np.testing.assert_allclose(native['rotation'], a.T @ np.diag([1., -1., -1.]))
        np.testing.assert_allclose(native['omega_body'], [0.1, 0.2, -0.05])
        self.assertEqual(native['timestamp'], 4.5)
        non_rl = self.project('non_rl', fixture)
        self.assertEqual(non_rl['status'], 'PASS', non_rl)
        for sample in non_rl['native_values']:
            self.assertAlmostEqual(sample['acquisition_s'], 4.4975)
            self.assertAlmostEqual(sample['delivery_s'], 4.505)
            self.assertAlmostEqual(sample['state_time_s'], 4.5)
            self.assertAlmostEqual(sample['max_age_s'], 0.1)

    def test_reject_before_native_projection_on_missing_registration_or_stale_state(self):
        for changed in ('registration', 'stale'):
            fixture = deepcopy(self.fixture)
            if changed == 'registration':
                fixture['snapshot']['registration'] = None
            else:
                fixture['registry']['max_age_s'] = 0.001
            for consumer in INTERPRETERS:
                with self.subTest(case=changed, consumer=consumer):
                    self.assertEqual(self.project(consumer, fixture)['status'], 'BLOCKED')

    def test_runtime_and_predicted_state_do_not_gain_native_source_qualifications(self):
        fixture = deepcopy(self.fixture)
        fixture['snapshot']['state']['record']['metadata']['input_kind'] = 'PREDICTED'
        for consumer in INTERPRETERS:
            with self.subTest(consumer=consumer):
                result = self.project(consumer, fixture)
                self.assertEqual(result['status'], 'BLOCKED')
                self.assertIn('runtime/predicted', result['reason'])
        registry = HandoverRegistry.from_dict(self.fixture['registry'])
        with self.assertRaisesRegex(Blocked, 'unknown native consumer'):
            project_native(self.fixture['snapshot'], registry, 'unregistered', 10.01)

    def test_constructor_only_child_cannot_report_conformance_pass(self):
        payload = {'values': {'position': [0., 0., 0.], 'velocity': [0., 0., 0.],
                              'rotation': np.eye(3).tolist(), 'omega_body': [0., 0., 0.]},
                   'stamp': 0.}
        result = subprocess.run(
            [str(interpreter_for('rl')), '-m', 'rm27_exchange.handover_consumers',
             '--construct-only', '--consumer', 'rl'], cwd=ROOT,
            env={**{key: value for key, value in os.environ.items()
                    if key not in ('PYTHONPATH', 'PYTHONHOME')}, 'PYTHONDONTWRITEBYTECODE': '1'},
            input=encode(payload) + '\n', text=True, capture_output=True, timeout=30, check=True,
        )
        child = loads_json(result.stdout)
        self.assertNotEqual(child.get('status'), 'PASS')
        self.assertEqual(child['scope'], 'UNADMITTED_NATIVE_CONSTRUCTOR_ONLY')


if __name__ == '__main__':
    unittest.main()
