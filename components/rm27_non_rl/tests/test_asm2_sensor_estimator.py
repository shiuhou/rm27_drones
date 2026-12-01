"""Sensor-only numerical observer tests; no aircraft physics or sensor claims."""
import math
from copy import deepcopy

import numpy as np
import pytest

from rm27_non_rl.asm2_sensor_estimator import (
    SYNTHETIC, PairedTranslationConfig, SensorEstimator, SensorEstimatorConfig, SensorPacket, time_ns,
)


def packet(kind, acquired, value, delivered=None, **flags):
    return dict(kind=kind, acquisition_s=acquired,
                delivery_s=acquired if delivered is None else delivered,
                value=value, source=SYNTHETIC, **flags)


def imu(estimator, timestamp, gyro=(0., 0., 0.), accel=(0., 0., 9.81), now=None):
    for kind, value in [('gyro', gyro), ('accel', accel)]:
        assert estimator.ingest(packet(kind, timestamp, value),
                                now_s=timestamp if now is None else now)['accepted']


def external(t, p=(2., 4., 6.), v=(1., 2., 3.), delivered=None):
    return packet('external', t, {'position': p, 'velocity': v}, delivered)


def registered():
    return SensorEstimator(SensorEstimatorConfig(external_frame_registration='DECLARED_TEST_WORLD_EQUALS_LOCAL'))


def paired():
    return SensorEstimator(SensorEstimatorConfig(
        external_frame_registration='DECLARED_TEST_WORLD_EQUALS_LOCAL',
        paired_translation=PairedTranslationConfig()))


def test_paired_translation_joint_innovations_preserve_unarmed_filter_and_unknown_trust():
    ordinary, candidate = registered(), paired()
    for estimator in (ordinary, candidate):
        imu(estimator, 0.)
        estimator.ingest(external(0.), now_s=0.)
    assert ordinary.estimate(.005) == candidate.estimate(.005)
    candidate.activate_paired_translation(.005)
    # No new acquisition: activation neither changes old corrections nor state.
    assert ordinary.estimate(.005) == candidate.estimate(.005)
    prior = candidate._recompute(time_ns(.02))
    candidate._advance(prior, time_ns(.02))
    before = np.array([prior.core.position.copy(), prior.core.velocity.copy()])
    measurement = np.array([[3., -2., 5.], [-.1, .2, -.3]])
    np.testing.assert_allclose(candidate.paired_translation_gain,
        [[.11077980312987508, .01192422509376543],
         [.4292721033755557, .5061178526167316]], atol=1e-14, rtol=0.)
    candidate.ingest(external(.02, *measurement), now_s=.02)
    result = candidate.estimate(.02)
    expected = before + candidate.paired_translation_gain @ (measurement-before)
    np.testing.assert_array_equal(result['position_m'], expected[0])
    np.testing.assert_array_equal(result['velocity_m_s'], expected[1])
    assert result['covariance'] is None and not result['world_attitude_trusted']
    assert all(not c['trusted'] for c in result['channels'].values())


def test_paired_translation_delayed_replay_uses_acquisition_boundary():
    ordinary, candidate = registered(), paired()
    for estimator in (ordinary, candidate):
        imu(estimator, 0.)
        estimator.ingest(external(0.), now_s=0.)
        estimator.estimate(.025)
    candidate.activate_paired_translation(.025)
    # Old acquisition delivered after activation still uses original gains.
    for estimator in (ordinary, candidate):
        estimator.ingest(external(.02, (1., 3., 2.), (.2, .3, -.1), .03), now_s=.03)
    assert ordinary.estimate(.03) == candidate.estimate(.03)
    for estimator in (ordinary, candidate):
        estimator.ingest(external(.04, (2., 1., 3.), (.3, .2, -.2), .05), now_s=.05)
    assert ordinary.estimate(.05)['position_m'] != candidate.estimate(.05)['position_m']


@pytest.mark.parametrize('fault', ['disabled', 'double', 'late', 'corrected_boundary'])
def test_paired_translation_activation_refuses_ambiguous_history(fault):
    estimator = registered() if fault == 'disabled' else paired()
    estimator.estimate(.005)
    if fault == 'double': estimator.activate_paired_translation(.005)
    if fault == 'corrected_boundary':
        estimator.ingest(external(.005), now_s=.005)
        estimator.estimate(.005)
    with pytest.raises(RuntimeError, match='ACTIVATION'):
        estimator.activate_paired_translation(.004 if fault == 'late' else .005)


@pytest.mark.parametrize('fault', ['missing', 'epoch', 'barrier', 'period'])
def test_paired_translation_rejects_incompatible_external_anchor(fault):
    estimator = paired()
    estimator.ingest(external(0.), now_s=0.)
    estimator.estimate(.005)
    estimator.activate_paired_translation(.005)
    context = estimator._recompute(time_ns(.005))
    context.time = time_ns(.02)
    if fault == 'missing': context.external = None
    elif fault == 'epoch': context.epoch += 1
    elif fault == 'barrier': context.barrier = 0
    else: context.external = SensorPacket.from_mapping(external(.001))
    with pytest.raises(ValueError, match='EXTERNAL_PERIOD_CHANGED'):
        estimator._apply(context, (context.time, 3, SensorPacket.from_mapping(external(.02))))


@pytest.mark.parametrize('field', ['external_period_s', 'position_noise_m',
    'velocity_noise_m_s', 'acceleration_noise_density_m2_s3'])
@pytest.mark.parametrize('value', [True, 0., -1., float('nan'), float('inf'), '0.02'])
def test_paired_translation_rejects_invalid_noise_model(field, value):
    with pytest.raises(ValueError): PairedTranslationConfig(**{field:value})


def test_paired_translation_checks_loaded_producer_model():
    model = PairedTranslationConfig()
    sensors = dict(translation_period_s=.02, position_noise_m=.002, velocity_noise_m_s=.012,
                   imu=dict(accel=dict(vibration_std_m_s2=2.5, odr_hz=1600.)))
    model.validate_producer(sensors)
    for name in ('translation_period_s', 'position_noise_m', 'velocity_noise_m_s'):
        changed = deepcopy(sensors); changed[name] *= 2.
        with pytest.raises(ValueError, match='PRODUCER_MODEL_MISMATCH'):
            model.validate_producer(changed)
    changed = deepcopy(sensors); changed['imu']['accel']['odr_hz'] *= 2.
    with pytest.raises(ValueError, match='PRODUCER_MODEL_MISMATCH'):
        model.validate_producer(changed)
    with pytest.raises(ValueError, match='frame registration'):
        SensorEstimatorConfig(paired_translation=model)


_PHASE_FILTERS=dict(sample_hz=2000.,internal_cutoff_hz=532.,software_cutoff_hz=80.)


def _phase_estimate(*,now=1.002,latest=1.,epoch=0,omega=(.3,-.4,.2)):
    """Declared estimator-output seam, not sensor or flight qualification."""
    from scipy.spatial.transform import Rotation
    channels={}
    for name in ('attitude','body_rate','position','velocity'):
        acquisition=latest if name in ('attitude','body_rate') else latest-.02
        channels[name]=dict(acquisition_s=acquisition,delivery_s=acquisition+.0005,
            represented_s=latest if name=='body_rate' else now,
            epoch_id=epoch,measurement_epoch_id=epoch,valid=True,reasons=[],
            source=SYNTHETIC,trusted=False)
    return dict(state_time_s=now,timestamp_s=now,time_s=now,epoch_id=epoch,generation=epoch,
        world_alignment_observed=True,world_attitude_trusted=False,
        position_m=[2.,4.,6.],velocity_m_s=[1.,2.,3.],covariance=None,
        rotation_body_to_local=Rotation.from_euler('xyz',[.2,-.1,.4]).as_matrix().tolist(),
        angular_velocity_body_rad_s=list(omega),channels=channels,
        covariance_reason='M3_COMPLEMENTARY_FILTER_HAS_NO_COVARIANCE')


def _phase_lead():
    from rm27_non_rl.asm2_sensor_estimator import GyroFilterPhaseLead
    return GyroFilterPhaseLead(_PHASE_FILTERS,imu_gap_s=.01)


def _phase_observe_pair(lead,estimate,*,alpha=(1.2,-.8,.3),interval=.0005):
    latest=estimate['channels']['body_rate']['acquisition_s']
    omega=np.asarray(estimate['angular_velocity_body_rad_s'])
    previous=packet('gyro',latest-interval,(omega-np.asarray(alpha)*interval).tolist(),
                    latest-interval+.0005)
    current=packet('gyro',latest,omega.tolist(),latest+.0005)
    lead.observe(previous);lead.observe(current)
    return previous,current


def test_gyro_phase_lead_delay_comes_from_declared_two_butterworth_filters():
    from rm27_non_rl.asm2_sensor_estimator import GyroFilterPhaseLead
    lead=_phase_lead()
    expected=sum(1./(math.sqrt(2.)*math.tan(math.pi*cutoff/2000.))
                 for cutoff in (532.,80.))/2000.
    assert lead.delay_s==pytest.approx(expected,abs=1e-14)
    assert lead.delay_s==pytest.approx(.003118347510,abs=5e-13)
    slower=GyroFilterPhaseLead({k:v/2. for k,v in _PHASE_FILTERS.items()},imu_gap_s=.01)
    assert slower.delay_s==pytest.approx(2.*expected,abs=1e-14)


@pytest.mark.parametrize('fault',['missing','extra','not_mapping','bool','nonfinite',
    'string','vector','zero_sample','zero_cutoff','negative_cutoff','nyquist','above_nyquist'])
def test_gyro_phase_lead_rejects_unusable_or_privileged_filter_metadata(fault):
    from rm27_non_rl.asm2_sensor_estimator import GyroFilterPhaseLead
    filters=dict(_PHASE_FILTERS)
    if fault=='missing':del filters['software_cutoff_hz']
    elif fault=='extra':filters['truth_delay_s']=.003
    elif fault=='not_mapping':filters=list(filters.values())
    elif fault=='bool':filters['sample_hz']=True
    elif fault=='nonfinite':filters['software_cutoff_hz']=np.nan
    elif fault=='string':filters['sample_hz']='2000'
    elif fault=='vector':filters['internal_cutoff_hz']=[532.]
    elif fault=='zero_sample':filters['sample_hz']=0.
    elif fault=='zero_cutoff':filters['software_cutoff_hz']=0.
    elif fault=='negative_cutoff':filters['software_cutoff_hz']=-80.
    elif fault=='nyquist':filters['internal_cutoff_hz']=1000.
    else:filters['internal_cutoff_hz']=1100.
    with pytest.raises(ValueError,match='INVALID_GYRO_FILTER_METADATA'):
        GyroFilterPhaseLead(filters,imu_gap_s=.01)


@pytest.mark.parametrize('gap',[0.,-.01,np.nan,np.inf,True])
def test_gyro_phase_lead_requires_a_finite_positive_gap(gap):
    from rm27_non_rl.asm2_sensor_estimator import GyroFilterPhaseLead
    with pytest.raises(ValueError,match='INVALID_GYRO_PHASE_GAP'):
        GyroFilterPhaseLead(_PHASE_FILTERS,imu_gap_s=gap)


def test_gyro_phase_lead_analytic_rotation_rate_and_measurement_provenance():
    from scipy.spatial.transform import Rotation
    lead=_phase_lead();estimate=_phase_estimate();before=deepcopy(estimate)
    alpha=np.array([1.2,-.8,.3]);pair=_phase_observe_pair(lead,estimate,alpha=alpha)
    packets_before=deepcopy(pair)
    result=lead.apply(estimate)
    omega=np.asarray(estimate['angular_velocity_body_rad_s'])
    expected=np.asarray(estimate['rotation_body_to_local'])@Rotation.from_rotvec(lead.delay_s*omega).as_matrix()
    np.testing.assert_allclose(result['rotation_body_to_local'],expected,rtol=0.,atol=1e-14)
    np.testing.assert_allclose(result['angular_velocity_body_rad_s'],omega+lead.delay_s*alpha,
                               rtol=0.,atol=1e-14)
    assert estimate==before and pair==packets_before
    for name in ('position_m','velocity_m_s','covariance','covariance_reason',
                 'epoch_id','generation','state_time_s','world_attitude_trusted'):
        assert result[name]==estimate[name]
    for name in ('position','velocity'):
        assert result['channels'][name]==estimate['channels'][name]
    for name in ('attitude','body_rate'):
        for field in ('acquisition_s','delivery_s','epoch_id','measurement_epoch_id',
                      'valid','reasons','source'):
            assert result['channels'][name][field]==estimate['channels'][name][field]
        assert result['channels'][name]['represented_s']==estimate['state_time_s']
        assert not result['channels'][name]['trusted']
    diagnostic=result['gyro_filter_phase_lead']
    assert diagnostic['applied'] and diagnostic['reason'] is None
    assert diagnostic['acquisition_bracket_s']==[.9995,1.]
    assert diagnostic['available_s']<=estimate['state_time_s']
    assert diagnostic['source']=='RECONSTRUCTED_SYNTHETIC_FILTER_MODEL_NOT_FRESH_MEASUREMENT'
    assert diagnostic['covariance']=='UNAVAILABLE_NOT_CALIBRATED'
    result['position_m'][0]=99.;result['channels']['position']['reasons'].append('TEST')
    assert estimate==before


@pytest.mark.parametrize('count',[0,1])
def test_gyro_phase_lead_requires_two_consecutive_samples_without_changing_original(count):
    lead=_phase_lead();estimate=_phase_estimate()
    if count:lead.observe(packet('gyro',1.,estimate['angular_velocity_body_rad_s'],1.0005))
    result=lead.apply(estimate)
    assert not result['gyro_filter_phase_lead']['applied']
    assert result.pop('gyro_filter_phase_lead')['reason']=='CONSECUTIVE_GYRO_REQUIRED'
    assert result==estimate


@pytest.mark.parametrize('fault',['unaligned','attitude_invalid','rate_invalid'])
def test_gyro_phase_lead_never_upgrades_original_alignment_or_validity(fault):
    lead=_phase_lead();estimate=_phase_estimate();_phase_observe_pair(lead,estimate)
    if fault=='unaligned':estimate['world_alignment_observed']=False
    else:estimate['channels']['attitude' if fault=='attitude_invalid' else 'body_rate']['valid']=False
    result=lead.apply(estimate)
    assert not result['gyro_filter_phase_lead']['applied']
    assert result.pop('gyro_filter_phase_lead')['reason']=='ORIGINAL_ESTIMATE_NOT_VALID'
    assert result==estimate


@pytest.mark.parametrize('fault,reason',[
    ('previous_invalid','GYRO_INVALID_OR_CLIPPED'),('latest_invalid','GYRO_INVALID_OR_CLIPPED'),
    ('previous_clipped','GYRO_INVALID_OR_CLIPPED'),('latest_clipped','GYRO_INVALID_OR_CLIPPED'),
    ('gap','GYRO_GAP_OR_STALE'),('stale','GYRO_GAP_OR_STALE'),
    ('future_acquisition','GYRO_NOT_AVAILABLE'),('future_delivery','GYRO_NOT_AVAILABLE'),
    ('sample_mismatch','GYRO_ESTIMATE_SAMPLE_MISMATCH'),
    ('value_mismatch','GYRO_ESTIMATE_VALUE_MISMATCH')])
def test_gyro_phase_lead_rejects_noncausal_or_broken_derivative_brackets(fault,reason):
    lead=_phase_lead();estimate=_phase_estimate()
    previous=packet('gyro',.9995,[.2994,-.3996,.19985],1.)
    latest=packet('gyro',1.,estimate['angular_velocity_body_rad_s'],1.0005)
    if fault=='previous_invalid':previous['valid']=False
    elif fault=='latest_invalid':latest['valid']=False
    elif fault=='previous_clipped':previous['clipped']=True
    elif fault=='latest_clipped':latest['clipped']=True
    elif fault=='gap':previous.update(acquisition_s=.98,delivery_s=.981)
    elif fault=='stale':estimate['state_time_s']=1.02
    elif fault=='future_acquisition':latest.update(acquisition_s=1.003,delivery_s=1.003)
    elif fault=='future_delivery':latest['delivery_s']=1.003
    elif fault=='sample_mismatch':estimate['channels']['body_rate']['acquisition_s']=1.001
    else:estimate['angular_velocity_body_rad_s']=[.31,-.4,.2]
    lead.observe(previous);lead.observe(latest)
    before=deepcopy(estimate);result=lead.apply(estimate)
    assert not result['gyro_filter_phase_lead']['applied']
    assert result.pop('gyro_filter_phase_lead')['reason']==reason
    assert result==before and estimate==before


def test_gyro_phase_lead_ignores_reordered_duplicate_and_nongyro_packets():
    lead=_phase_lead();estimate=_phase_estimate();_phase_observe_pair(lead,estimate)
    expected=lead.apply(estimate)
    lead.observe(packet('gyro',.9997,[99.,99.,99.],1.001,valid=False))
    lead.observe(packet('gyro',1.,[99.,99.,99.],1.001))
    lead.observe(packet('gyro',1.0000000000000002,[99.,99.,99.],1.001))
    lead.observe(packet('accel',1.001,[0.,0.,9.81]))
    assert lead.apply(estimate)==expected


@pytest.mark.parametrize('latest,applied',[(.9400000000000001,True),(.940000001,False)])
def test_gyro_phase_lead_uses_existing_nanosecond_clock_without_future_tolerance(latest,applied):
    lead=_phase_lead();estimate=_phase_estimate(now=.94,latest=latest)
    for name in ('attitude','body_rate'):
        estimate['channels'][name]['delivery_s']=latest
    lead.observe(packet('gyro',.9395,estimate['angular_velocity_body_rad_s']))
    lead.observe(packet('gyro',latest,estimate['angular_velocity_body_rad_s']))
    result=lead.apply(estimate)
    assert result['gyro_filter_phase_lead']['applied'] is applied
    if applied:
        assert time_ns(latest)==time_ns(.94)
        assert result['channels']['body_rate']['acquisition_s']==latest
        assert result['channels']['body_rate']['delivery_s']==latest
        assert result['channels']['body_rate']['represented_s']==.94
    else:
        assert time_ns(latest)>time_ns(.94)
        assert result.pop('gyro_filter_phase_lead')['reason']=='GYRO_NOT_AVAILABLE'
        assert result==estimate


def test_gyro_phase_lead_old_valid_packet_cannot_repair_new_invalid_sample():
    lead=_phase_lead();estimate=_phase_estimate()
    lead.observe(packet('gyro',.9995,[.3,-.4,.2],1.))
    lead.observe(packet('gyro',1.,[.3,-.4,.2],1.0005,valid=False))
    lead.observe(packet('gyro',.9997,[.3,-.4,.2],1.001))
    result=lead.apply(estimate)
    assert not result['gyro_filter_phase_lead']['applied']
    assert result['gyro_filter_phase_lead']['reason']=='GYRO_INVALID_OR_CLIPPED'


def test_gyro_phase_lead_epoch_transition_requires_two_new_postbarrier_samples():
    lead=_phase_lead();estimate=_phase_estimate();_phase_observe_pair(lead,estimate)
    assert lead.apply(estimate)['gyro_filter_phase_lead']['applied']
    changed=_phase_estimate(epoch=1)
    result=lead.apply(changed)
    assert not result['gyro_filter_phase_lead']['applied']
    assert result.pop('gyro_filter_phase_lead')['reason']=='EPOCH_CHANGED_REACQUIRE_GYRO'
    assert result==changed and not lead.samples
    one=_phase_estimate(now=1.003,latest=1.0025,epoch=1)
    lead.observe(packet('gyro',1.0025,one['angular_velocity_body_rad_s'],1.003))
    assert lead.apply(one)['gyro_filter_phase_lead']['reason']=='CONSECUTIVE_GYRO_REQUIRED'
    two=_phase_estimate(now=1.0035,latest=1.003,epoch=1)
    lead.observe(packet('gyro',1.003,two['angular_velocity_body_rad_s'],1.0035))
    result=lead.apply(two)
    assert result['gyro_filter_phase_lead']['applied']
    assert result['gyro_filter_phase_lead']['acquisition_bracket_s']==[1.0025,1.003]
    assert result['epoch_id']==1 and not result['world_attitude_trusted']


def test_gyro_phase_lead_pre_epoch_packets_cannot_reinitialize_the_new_bracket():
    lead=_phase_lead();estimate=_phase_estimate();_phase_observe_pair(lead,estimate)
    lead.apply(estimate)
    lead.apply(_phase_estimate(epoch=1))
    estimate=_phase_estimate(now=1.003,latest=1.0005,epoch=1)
    lead.observe(packet('gyro',1.,estimate['angular_velocity_body_rad_s'],1.0005))
    lead.observe(packet('gyro',1.0005,estimate['angular_velocity_body_rad_s'],1.001))
    result=lead.apply(estimate)
    assert not result['gyro_filter_phase_lead']['applied']
    assert result.pop('gyro_filter_phase_lead')['reason']=='GYRO_GAP_OR_STALE'
    assert result==estimate


def test_sensor_estimator_default_does_not_add_phase_compensation_or_trust():
    estimator=registered()
    imu(estimator,0.);imu(estimator,.005)
    estimator.ingest(external(.005),now_s=.005)
    result=estimator.estimate(.005)
    assert 'gyro_filter_phase_lead' not in result
    assert result['covariance'] is None and not result['world_attitude_trusted']


def flight_packets(excited=True):
    from scipy.spatial.transform import Rotation

    orientation = Rotation.from_euler('xyz', [8., -6., 31.], degrees=True).as_matrix()
    records = []
    velocity, position = np.zeros(3), np.zeros(3)
    for index in range(1001):
        timestamp = index*.001
        acceleration = np.array([2.*np.sin(8.*timestamp), np.cos(5.*timestamp), 0.]) if excited else np.zeros(3)
        force = orientation.T @ (acceleration+[0., 0., 9.81])
        records.extend([packet('accel', timestamp, force.tolist()), packet('gyro', timestamp, [0., 0., 0.])])
        if index % 20 == 0:
            records.append(external(timestamp, position.tolist(), velocity.tolist(), timestamp+.015))
        position += velocity*.001
        velocity += acceleration*.001
    return records, orientation


def test_flight_alignment_uses_excitation_and_delayed_measurements():
    from rm27_non_rl.asm2_flight_alignment import solve_alignment

    records, orientation = flight_packets()
    result = solve_alignment(records, now_s=1.)
    assert result is not None
    np.testing.assert_allclose(result.rotation, orientation, atol=1e-10)
    assert result.acquisition_s == .98
    assert result.residual_m_s < 1e-10


def test_static_history_cannot_observe_world_heading():
    from rm27_non_rl.asm2_flight_alignment import solve_alignment

    records, _ = flight_packets(excited=False)
    assert solve_alignment(records, now_s=1.) is None


def test_flight_alignment_rejects_unknown_gyro_interval():
    from rm27_non_rl.asm2_flight_alignment import solve_alignment

    records, _ = flight_packets()
    records = [record for record in records if not (
        record['kind'] == 'gyro' and .3 < record['acquisition_s'] < .4)]
    assert solve_alignment(records, now_s=1.) is None


def test_flight_alignment_replays_at_measurement_time_without_truth_input():
    records, orientation = flight_packets()
    est = registered()
    for record in sorted(records, key=lambda record: record['delivery_s']):
        if record['delivery_s'] <= 1.:
            est.ingest(record)
    assert est.initialize_flight_history(records, now_s=1.) is not None
    result = est.estimate(1.)
    np.testing.assert_allclose(result['rotation_body_to_local'], orientation, atol=1e-10)
    assert result['world_alignment_observed']
    assert all(channel['valid'] for channel in result['channels'].values())
    assert result['covariance'] is None
    assert not result['world_attitude_trusted']


def command_alignment_packets(*,excited=True,command_step=False):
    """Analytic rotating IMU/velocity fixture; no plant or physics execution."""
    from scipy.spatial.transform import Rotation

    orientation=Rotation.from_euler('xyz',[8.,-6.,31.],degrees=True).as_matrix()
    step=.001;rate=.8 if excited else 0.;gravity=9.81;mass=.142
    records=[];local_impulse=np.zeros(3);position=np.zeros(3)
    for index in range(1001):
        timestamp=index*step
        relative=Rotation.from_rotvec([rate*timestamp,0.,0.]).as_matrix()
        velocity=orientation@local_impulse-[0.,0.,gravity*timestamp]
        force=gravity+(4*.04/mass)*(1.-math.exp(-max(0.,timestamp-.25)/.04)) if command_step else gravity
        records.extend([packet('accel',timestamp,[0.,0.,force]),
                        packet('gyro',timestamp,[rate,0.,0.])])
        if index%20==0:
            records.append(external(timestamp,position.tolist(),velocity.tolist(),timestamp+.015))
        position+=velocity*step
        local_impulse+=relative@np.array([0.,0.,force])*step
    history=[dict(time_s=index*.005,available_s=index*.005,
                  command_N=[mass*gravity/4.+(.04 if command_step and index>=50 else 0.)]*4)
             for index in range(201)]
    model=dict(mass_kg=mass,motor_time_constant_s=.04,
               hover_motor_thrust_N=[mass*gravity/4.]*4)
    expected=orientation@Rotation.from_rotvec([rate*.98,0.,0.]).as_matrix()
    return records,history,model,expected


def test_command_alignment_optional_default_is_exactly_the_original_measured_fit():
    from rm27_non_rl.asm2_flight_alignment import solve_alignment

    records,_=flight_packets()
    original=solve_alignment(records,now_s=1.)
    explicit=solve_alignment(records,now_s=1.,command_history=None,actuator_model=None)
    np.testing.assert_array_equal(explicit.rotation,original.rotation)
    assert explicit.acquisition_s==original.acquisition_s
    assert explicit.residual_m_s==original.residual_m_s
    assert explicit.excitation_ratio==original.excitation_ratio
    assert explicit.force_reference=='MEASURED_SYNTHETIC_IMU'


def test_command_alignment_reconstructs_force_and_keeps_raw_measurements_immutable():
    from rm27_non_rl.asm2_flight_alignment import solve_alignment

    records,history,model,expected=command_alignment_packets()
    before=deepcopy((records,history,model))
    result=solve_alignment(records,now_s=1.,command_history=history,actuator_model=model)
    assert result is not None and result.force_reference=='RECONSTRUCTED_COMMAND_MODEL_BODY_Z'
    assert result.acquisition_s==.98 and result.delivery_s==1.
    np.testing.assert_allclose(result.rotation,expected,atol=1e-10,rtol=0.)
    assert result.residual_m_s<1e-10 and result.measured_residual_m_s<1e-10
    assert result.measured_excitation_ratio>=.001
    assert (records,history,model)==before


def test_command_alignment_uses_held_command_step_and_original_motor_lag():
    from rm27_non_rl.asm2_flight_alignment import solve_alignment

    records,history,model,expected=command_alignment_packets(command_step=True)
    model['motor_time_constant_s']=[.04]*4
    result=solve_alignment(records,now_s=1.,command_history=history,actuator_model=model)
    assert result is not None
    np.testing.assert_allclose(result.rotation,expected,atol=1e-10,rtol=0.)
    assert result.residual_m_s<1e-10 and result.measured_residual_m_s<1e-10
    wrong=deepcopy(history)
    for row in wrong:row['command_N']=model['hover_motor_thrust_N'].copy()
    assert solve_alignment(records,now_s=1.,command_history=wrong,actuator_model=model) is None


@pytest.mark.parametrize('fault',['missing_start','future','unavailable','noncausal',
    'duplicate','nonfinite','negative','shape','truth_field'])
def test_command_alignment_rejects_unusable_or_privileged_command_history(fault):
    from rm27_non_rl.asm2_flight_alignment import solve_alignment

    records,history,model,_=command_alignment_packets()
    if fault=='missing_start':del history[0]
    elif fault=='future':history[-1].update(time_s=1.005,available_s=1.005)
    elif fault=='unavailable':history[-1]['available_s']=1.02
    elif fault=='noncausal':history[1]['available_s']=0.
    elif fault=='duplicate':history[1]['time_s']=history[0]['time_s']
    elif fault=='nonfinite':history[1]['command_N'][0]=float('nan')
    elif fault=='negative':history[1]['command_N'][0]=-.1
    elif fault=='shape':history[1]['command_N']=[.3]*3
    else:history[1]['truth_motor_force_N']=[.3]*4
    with pytest.raises(ValueError,match='ALIGNMENT_COMMAND_'):
        solve_alignment(records,now_s=1.,command_history=history,actuator_model=model)


@pytest.mark.parametrize('fault',['missing_history','missing_model','mass','tau','truth_model','truth_sensor'])
def test_command_alignment_rejects_incomplete_model_or_truth_fields(fault):
    from rm27_non_rl.asm2_flight_alignment import solve_alignment

    records,history,model,_=command_alignment_packets()
    if fault=='missing_history':history=None
    elif fault=='missing_model':model=None
    elif fault=='mass':model['mass_kg']=0.
    elif fault=='tau':model['motor_time_constant_s']=[.04,.04,0.,.04]
    elif fault=='truth_model':model['truth_attitude']=np.eye(3).tolist()
    else:records[0]['true_rotation']=np.eye(3).tolist()
    with pytest.raises(ValueError):
        solve_alignment(records,now_s=1.,command_history=history,actuator_model=model)


def test_command_alignment_keeps_measured_accel_and_excitation_hard_guards():
    from rm27_non_rl.asm2_flight_alignment import solve_alignment

    records,history,model,_=command_alignment_packets()
    assert solve_alignment(records,now_s=1.,command_history=history,actuator_model=model) is not None
    assert solve_alignment(records,now_s=1.,command_history=history,actuator_model=model,
                           minimum_excitation_ratio=1.) is None
    inconsistent=deepcopy(records)
    for row in inconsistent:
        if row['kind']=='accel':row['value'][0]+=.6
    assert solve_alignment(inconsistent,now_s=1.,command_history=history,actuator_model=model) is None
    static,static_history,static_model,_=command_alignment_packets(excited=False)
    assert solve_alignment(static,now_s=1.,command_history=static_history,actuator_model=static_model) is None


def test_command_alignment_complete_held_history_is_not_rejected_by_an_invented_age_gate():
    from rm27_non_rl.asm2_flight_alignment import solve_alignment

    records,history,model,expected=command_alignment_packets()
    # One known held command is a complete log for this constant-command fixture.
    result=solve_alignment(records,now_s=1.,command_history=history[:1],actuator_model=model)
    assert result is not None
    np.testing.assert_allclose(result.rotation,expected,atol=1e-10,rtol=0.)


def test_command_alignment_estimator_pass_through_preserves_epoch_and_ingested_history():
    from scipy.spatial.transform import Rotation

    records,history,model,expected=command_alignment_packets()
    est=registered()
    for row in sorted(records,key=lambda row:row['delivery_s']):
        if row['delivery_s']<=1.:est.ingest(row,now_s=row['delivery_s'])
    before=est.estimate(1.);accepted=est.accepted_packets
    barrier,last_reinit=est._latest_barrier,est._last_reinit
    result=est.initialize_flight_history(records,now_s=1.,command_history=history,actuator_model=model)
    assert result is not None and result['force_reference']=='RECONSTRUCTED_COMMAND_MODEL_BODY_Z'
    output=est.estimate(1.)
    assert output['epoch_id']==before['epoch_id'] and est.accepted_packets==accepted
    assert est._latest_barrier==barrier and est._last_reinit==last_reinit
    expected_now=expected@Rotation.from_rotvec([.8*.02,0.,0.]).as_matrix()
    np.testing.assert_allclose(output['rotation_body_to_local'],expected_now,atol=1e-10,rtol=0.)
    assert output['world_alignment_observed'] and not output['world_attitude_trusted']
    assert output['covariance'] is None


def test_rest_window_bias_is_used_in_flight_alignment_without_rewriting_packets():
    from rm27_non_rl.asm2_flight_alignment import solve_alignment, startup_gyro_calibration

    records, orientation = flight_packets()
    bias = [-.002, .0005, -.005]
    for record in records:
        if record['kind'] == 'gyro':
            record['value'] = bias.copy()
    calibration = startup_gyro_calibration(records, now_s=.2, imu_gap_s=.01)
    assert calibration['sample_count'] == 200
    np.testing.assert_allclose(calibration['bias_rad_s'], bias, atol=1e-14)
    raw = solve_alignment(records, now_s=1.)
    corrected = solve_alignment(records, now_s=1., gyro_bias_rad_s=calibration['bias_rad_s'])
    assert np.linalg.norm(raw.rotation - orientation) > 1e-3
    np.testing.assert_allclose(corrected.rotation, orientation, atol=1e-10)
    assert next(r['value'] for r in records if r['kind'] == 'gyro') == bias


@pytest.mark.parametrize('withhold', ('late', 'clipped', 'missing'))
def test_rest_window_calibration_rejects_missing_or_invalid_coverage(withhold):
    from rm27_non_rl.asm2_flight_alignment import startup_gyro_calibration

    records = [packet('gyro', i*.005, [0., 0., 0.]) for i in range(40)]
    if withhold == 'late':
        for record in records[-3:]:
            record['delivery_s'] = .21
    elif withhold == 'clipped':
        records[13]['clipped'] = True
    else:
        del records[10:14]
    with pytest.raises(ValueError, match='CALIBRATION_MISSING_OR_INVALID'):
        startup_gyro_calibration(records, now_s=.2, imu_gap_s=.01)


def calibrate(estimator, now=0.):
    estimator.reinitialize_stationary(now_s=now, mean_specific_force_body=(0., 0., 9.81),
                                     stationary_status=True, evidence_id='HAND_AUTHORED_STATIC_TEST')


def test_actual_m3_inertial_integration_without_truth_or_covariance():
    est = registered()
    for t in [0., .005, .01]:
        imu(est, t, accel=(2., 0., 9.81))
    result = est.estimate(.01)
    np.testing.assert_allclose(result['position_m'], [.0001, 0., 0.], atol=1e-14)
    np.testing.assert_allclose(result['velocity_m_s'], [.02, 0., 0.], atol=1e-14)
    assert result['covariance'] is None
    assert not result['channels']['attitude']['valid']
    assert result['channels']['body_rate']['valid']  # No world alignment needed.
    assert not result['world_attitude_trusted']


def test_new_gyro_is_not_integrated_backwards_and_body_rate_clock_is_original():
    est = registered()
    imu(est, 0.)
    imu(est, .005, gyro=(0., 0., 1.))
    result = est.estimate(.01)
    rotation = np.array(result['rotation_body_to_local'])
    assert math.atan2(rotation[1, 0], rotation[0, 0]) == pytest.approx(.005)
    assert result['channels']['body_rate']['represented_s'] == .005
    assert result['state_time_s'] == .01


def test_all_axes_use_actual_external_complementary_updates():
    est = registered()
    imu(est, 0.)
    assert est.ingest(external(0.))['accepted']
    result = est.estimate(0.)
    np.testing.assert_allclose(result['position_m'], [1., 2., 3.])
    np.testing.assert_allclose(result['velocity_m_s'], [.35, .7, 1.05])
    assert result['channels']['position']['acquisition_s'] == 0.


def test_missing_registration_never_silently_mixes_world_and_local():
    est = SensorEstimator()
    imu(est, 0.)
    est.ingest(external(0.))
    result = est.estimate(0.)
    np.testing.assert_array_equal(result['position_m'], [0., 0., 0.])
    assert 'EXTERNAL_FRAME_REGISTRATION_NOT_DECLARED' in result['channels']['position']['reasons']


def test_delayed_reordered_updates_rewind_to_acquisition_and_match_ordered_result():
    ordered, delayed = registered(), registered()
    events = []
    for t in np.arange(0., .0301, .005):
        events += [packet('gyro', float(t), (0., 0., .2)),
                   packet('accel', float(t), (1., 0., 9.81))]
    ext = external(.01, delivered=.025)
    for event in sorted(events + [ext], key=lambda e:e['acquisition_s']):
        ordered.ingest(event, now_s=.03)
    for event in events:
        delayed.ingest(event, now_s=.03)
    delayed.estimate(.03)
    delayed.ingest(ext, now_s=.03)
    a, b = ordered.estimate(.03), delayed.estimate(.03)
    for name in ('position_m', 'velocity_m_s', 'rotation_body_to_local'):
        np.testing.assert_array_equal(a[name], b[name])
    assert b['channels']['velocity']['acquisition_s'] == .01
    assert b['channels']['velocity']['delivery_s'] == .025


def test_no_future_packet_is_ingested_or_used():
    est = registered()
    assert est.ingest(external(.01, delivered=.02), now_s=.015)['reason'] == 'NOT_DELIVERED'
    np.testing.assert_array_equal(est.estimate(.015)['position_m'], [0., 0., 0.])
    assert est.accepted_packets == 0


def test_impact_increments_generation_preserves_state_rejects_old_external():
    est = registered()
    calibrate(est)
    imu(est, 0.)
    est.ingest(external(.001, p=(1., 0., 0.), v=(0., 0., 0.)), now_s=.001)
    before = est.estimate(.001)
    event = packet('impact', .002, {'lower_s': .0015, 'upper_s': .002, 'event_id': 'i1'})
    est.ingest(event)
    after = est.estimate(.002)
    assert after['generation'] == before['generation'] + 1
    np.testing.assert_array_equal(after['position_m'], before['position_m'])
    assert not after['channels']['position']['valid']
    assert 'POST_EVENT_EXTERNAL_REACQUISITION_REQUIRED' in after['channels']['position']['reasons']
    assert est.ingest(external(.002, delivered=.003))['reason'] == 'PRE_IMPACT_OR_REINITIALIZATION_EXTERNAL'
    assert est.ingest(external(.003, p=(1., 0., 0.), v=(0., 0., 0.)))['accepted']
    assert est.estimate(.003)['channels']['position']['valid']
    assert est.ingest(event, now_s=.003)['reason'] == 'DUPLICATE'


def test_delayed_impact_orders_at_interval_upper_not_notification_acquisition():
    est = registered()
    calibrate(est)
    imu(est, 0.)
    est.ingest(external(.003), now_s=.005)
    est.ingest(packet('impact', .004, {'lower_s': .001, 'upper_s': .002}, .005), now_s=.005)
    result = est.estimate(.005)
    assert result['channels']['position']['valid']
    assert result['channels']['position']['measurement_epoch_id'] == result['generation']


def test_gap_latches_attitude_until_explicit_measured_stationary_reinit():
    est = registered()
    calibrate(est)
    imu(est, 0.)
    gap = est.estimate(.02)
    assert 'GYRO_GAP_LATCHED' in gap['faults']
    imu(est, .02)
    result = est.estimate(.02)
    assert not result['channels']['attitude']['valid']
    assert result['channels']['body_rate']['valid']
    calibrate(est, .021)
    assert est.estimate(.021)['channels']['attitude']['valid']


def test_gyro_clipping_latches_attitude_but_new_body_rate_can_be_observed():
    est = registered()
    calibrate(est)
    imu(est, 0.)
    est.ingest(packet('gyro', .002, (0., 0., 3.), clipped=True))
    assert not est.estimate(.002)['channels']['body_rate']['valid']
    est.ingest(packet('gyro', .003, (0., 0., 0.)))
    result = est.estimate(.003)
    assert not result['channels']['attitude']['valid']
    assert result['channels']['body_rate']['valid']
    assert result['channels']['attitude']['held_context_valid_through_ns'] is None
    assert result['channels']['body_rate']['held_context_valid_through_ns'] == time_ns(.013)


@pytest.mark.parametrize('limiter', ['accel', 'external'])
def test_held_context_expiry_uses_all_prerequisites_and_inclusive_clock(limiter):
    est = SensorEstimator(SensorEstimatorConfig(
        external_frame_registration='DECLARED_TEST_WORLD_EQUALS_LOCAL', external_max_age_s=.006))
    calibrate(est)
    imu(est, 0.)
    assert est.ingest(external(.001))['accepted']
    if limiter == 'accel':
        est.ingest(packet('gyro', .005, (0., 0., 0.)))
        est.ingest(external(.005))
        expiry, gyro_expiry = .010, .015
    else:
        imu(est, .005)
        expiry, gyro_expiry = .007, .015
    result = est.estimate(.005)
    for name in ('position', 'velocity'):
        assert result['channels'][name]['held_context_valid_through_ns'] == time_ns(expiry)
        assert not result['channels'][name]['trusted']
    for name in ('attitude', 'body_rate'):
        assert result['channels'][name]['held_context_valid_through_ns'] == time_ns(gyro_expiry)
    assert est.estimate(expiry)['channels']['position']['valid']
    expired = est.estimate(expiry + 1e-9)
    assert not expired['channels']['position']['valid']
    assert expired['channels']['position']['held_context_valid_through_ns'] is None
    assert expired['channels']['attitude']['valid']


def test_missing_or_clipped_accel_does_not_prevent_aligned_gyro_attitude():
    est = registered()
    calibrate(est)
    est.ingest(packet('gyro', 0., (0., 0., 1.)))
    result = est.estimate(.005)
    assert result['channels']['attitude']['valid']
    assert not result['channels']['position']['valid']
    assert np.array(result['rotation_body_to_local'])[1, 0] == pytest.approx(math.sin(.005))
    est.ingest(packet('accel', .005, (0., 0., 100.), clipped=True))
    assert est.estimate(.005)['channels']['attitude']['valid']


def test_stationary_gravity_reinit_is_measured_roll_pitch_with_unobserved_yaw():
    est = registered()
    force = np.array([-2., 3., math.sqrt(9.81**2-13.)])
    est.reinitialize_stationary(now_s=0., mean_specific_force_body=force,
                               stationary_status=True, evidence_id='DECLARED_TEST_STATIC_WINDOW')
    imu(est, 0., accel=force)
    result = est.estimate(0.)
    np.testing.assert_allclose(np.array(result['rotation_body_to_local']) @ force, [0., 0., 9.81], atol=1e-14)
    assert result['channels']['attitude']['valid']
    assert not result['world_attitude_trusted']
    assert result['alignment_evidence_id'] == 'DECLARED_TEST_STATIC_WINDOW'


@pytest.mark.parametrize('status,force', [(False,[0.,0.,9.81]), (True,[0.,0.,0.])])
def test_no_stationary_alignment_without_supported_evidence(status, force):
    with pytest.raises(ValueError):
        registered().reinitialize_stationary(now_s=0., mean_specific_force_body=force,
                                           stationary_status=status, evidence_id='test')


def test_history_is_bounded_and_expired_late_samples_rejected():
    est = registered()
    for t in np.arange(0., .2001, .005):
        imu(est, float(t))
        est.estimate(float(t))
    assert len(est._events) <= 44
    assert est.ingest(external(.01, delivered=.2))['reason'] == 'OUTSIDE_RETAINED_HISTORY'


@pytest.mark.parametrize('field,value', [('truth',[1.,2.,3.]), ('model',object()),
                                         ('rotation_body_to_world',np.eye(3))])
def test_unknown_gt_and_model_fields_rejected(field, value):
    record = packet('gyro', 0., [0.,0.,0.])
    record[field] = value
    with pytest.raises(ValueError, match='unknown packet fields'):
        SensorPacket.from_mapping(record)


def test_gt_sources_and_unknown_nested_fields_rejected():
    record = packet('gyro', 0., [0.,0.,0.])
    record['source'] = 'GROUND_TRUTH'
    with pytest.raises(ValueError, match='synthetic'):
        SensorPacket.from_mapping(record)
    record = external(0.)
    record['value']['true_position'] = [0.,0.,0.]
    with pytest.raises(ValueError):
        SensorPacket.from_mapping(record)


def test_integer_ns_conversion_and_duplicate_packet_order():
    assert time_ns(.03) == time_ns(.030000000000000002)
    est = registered()
    sample = packet('gyro', .03, [0.,0.,0.])
    assert est.ingest(sample)['accepted']
    assert est.ingest(sample)['reason'] == 'DUPLICATE'
    assert not est.estimate(.03)['channels']['attitude']['valid']


@pytest.mark.parametrize('query_during_gap', [False, True])
def test_missing_first_gyro_after_calibration_latches_unknown_interval(query_during_gap):
    est = registered()
    calibrate(est)
    if query_during_gap:
        missing = est.estimate(.015)
        assert not missing['channels']['attitude']['valid']
        assert 'GYRO_GAP_LATCHED' in missing['faults']
    # This first measurement cannot reconstruct the 20 ms since gravity alignment.
    imu(est, .02, gyro=(0., 0., 1.))
    fresh = est.estimate(.02)
    assert fresh['channels']['body_rate']['valid']
    assert not fresh['channels']['attitude']['valid']
    assert 'GYRO_GAP_LATCHED' in fresh['faults']
    calibrate(est, .021)
    assert est.estimate(.021)['channels']['attitude']['valid']


@pytest.mark.parametrize('flags', [{'valid': False}, {'clipped': True}])
def test_invalid_body_rate_vector_and_clock_are_from_the_same_raw_sample(flags):
    est = registered()
    imu(est, 0., gyro=(.1, .2, .3))
    est.ingest(packet('gyro', .002, (1., 2., 3.), delivered=.003, **flags))
    result = est.estimate(.003)
    np.testing.assert_array_equal(result['angular_velocity_body_rad_s'], [1., 2., 3.])
    channel = result['channels']['body_rate']
    assert not channel['valid']
    assert channel['acquisition_s'] == channel['represented_s'] == .002
    assert channel['delivery_s'] == .003
