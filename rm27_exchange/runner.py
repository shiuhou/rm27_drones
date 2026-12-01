"""Executable cross-process acceptance. Synthetic data never becomes estimator qualification."""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import sys
from .protocol import Worker, Admission, Rejected, Session


def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def preflight(root, config):
    if config['schema_version']!=1: raise Rejected('configuration schema')
    for name, digest in config['inputs'].items():
        path=(root/name).resolve()
        if not path.is_relative_to(root) or not path.is_file() or sha(path)!=digest:
            raise Rejected('source/model hash mismatch: '+name)
    identity_config=dict(config)
    if config.get('source_lock'):
        locked=json.loads((root/config['source_lock']).read_text())
        identity_config['source_lock_sha256']=sha(root/config['source_lock'])
        for name,digest in locked['sources'].items():
            path=(root/name).resolve()
            if not path.is_relative_to(root) or not path.is_file() or sha(path)!=digest:
                raise Rejected('source hash mismatch: '+name)
    return hashlib.sha256(json.dumps(identity_config,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def localization(now=1_000_000_000,epoch=0):
    def stamp(t):
        return dict(raw_value=t,unit='ns',clock_domain='mujoco_simulation',semantic='SYNTHETIC_SAMPLE',evidence_status='VERIFIED')
    cov=[[float(i==j)*.01 for j in range(6)] for i in range(6)]
    return dict(schema_version=2,source_time=stamp(now),publish_time=stamp(now),parent_frame='world_nwu',child_frame='body_flu',
                translation=[1.,2.,3.],orientation_wxyz=[1.,0.,0.,0.],tracking_state='TRACKING',valid=True,
                initialized=True,relocalizing=False,localization_epoch=epoch,scale_state='METRIC',translation_unit='m',
                velocity=[.1,.2,.3],velocity_unit='m/s',velocity_frame='world_nwu',
                quality=dict(flight_qualified=False,pose_covariance=cov,velocity_covariance=cov))


def registration(config):
    return dict(registration=dict(parent_frame='world_nwu',child_frame='body_flu',clock_domain=config['clock'],
              rotation_ned_parent=[[1,0,0],[0,-1,0],[0,0,-1]],translation_ned_parent=[0,0,0],
              rotation_child_frd=[[1,0,0],[0,-1,0],[0,0,-1]]),max_age_s=config['max_age_ns']/1e9)


def execute(root, envs, config):
    identity=preflight(root,config)
    cfg=dict(config,identity=identity)
    workers={}; identities={}; checks=[]; samples={}
    def check(name, fn):
        result=fn()
        checks.append(dict(name=name,passed=True))
        return result
    def require(condition,reason):
        if not condition: raise AssertionError(reason)
    def validate_paths(source,info):
        for name,path in info['modules'].items():
            if name.startswith('rm27_contact_physics'):
                expected=root/config['workers']['sim']/'packages/physics/src'
            elif name.startswith('rm27_contact_rl'):
                expected=root/config['workers']['rl']/'src'
            else:
                expected=root/config['workers'][source]
            require(Path(path).resolve().is_relative_to(expected.resolve()),'foreign native module: '+path)
    def refused(fn):
        try: fn()
        except Rejected: return
        raise AssertionError('expected admission rejection')
    try:
        for source,rel in config['workers'].items():
            w=Worker(source,root/rel,envs/source/'bin/python')
            workers[source]=w
            identities[source]=w.hello()
            validate_paths(source,identities[source])
            for package,version in config['required_versions'].get(source,{}).items():
                require(identities[source]['versions'].get(package)==version,source+' dependency mismatch '+package)
            checks.append(dict(name='isolated_identity_'+source,passed=True))
        for source in ('vio','slam'):
            w=workers[source]; px=workers['px4']
            px.call('register',registration(config))
            value=w.call('localization',localization())
            require(value['quality']['flight_qualified'] is False,'qualification promoted')
            response=px.call('localization',dict(estimate=value,now_ns=1_000_000_000))
            m=response['message']; require(m['mavpackettype']=='ODOMETRY','wrong packet')
            require([m['x'],m['y'],m['z']]==[1.,-2.,-3.],'NED position')
            require(all(abs(a-b)<1e-6 for a,b in zip([m['vx'],m['vy'],m['vz']],[.1,-.2,-.3])),'NED velocity')
            checks.append(dict(name=source+'_native_localization_to_mavlink',passed=True))
            samples[source+'_odometry']=m
        workers['px4'].call('register',registration(config))
        rotated=localization()
        rotated['orientation_wxyz']=[math.sqrt(.5),0.,0.,math.sqrt(.5)]
        rotated=workers['slam'].call('localization',rotated)
        attitude=workers['px4'].call('localization',dict(estimate=rotated,now_ns=1_000_000_000))['message']['q']
        expected=[math.sqrt(.5),0.,0.,-math.sqrt(.5)]
        require(min(sum((a-b)**2 for a,b in zip(attitude,expected)),
                    sum((a+b)**2 for a,b in zip(attitude,expected)))<1e-10,'NWU/FLU to NED/FRD attitude')
        checks.append(dict(name='nonidentity_attitude_frame_conversion',passed=True))
        for name,mutate in {
            'unknown_scale':lambda e:e.update(scale_state='UNKNOWN',translation_unit='UNKNOWN',velocity_unit='UNKNOWN'),
            'missing_velocity':lambda e:[e.pop(k) for k in ('velocity','velocity_unit','velocity_frame')],
            'missing_covariance':lambda e:e['quality'].pop('pose_covariance'),
            'unknown_clock':lambda e:e['source_time'].update(clock_domain='UNKNOWN'),
            'unknown_time_evidence':lambda e:e['source_time'].update(evidence_status='UNKNOWN'),
            'invalid_localization':lambda e:e.update(valid=False,tracking_state='LOST'),
            'reset_in_progress':lambda e:e.update(relocalizing=True,tracking_state='RELOCALIZING',valid=False),
            'wrong_frame':lambda e:e.update(parent_frame='unregistered'),
        }.items():
            px=workers['px4'];px.call('register',registration(config))
            value=localization();mutate(value)
            # Actual native schema is the producer, then actual PX4 admission rejects it.
            value=workers['vio'].call('localization',value)
            px.call('localization',dict(estimate=value,now_ns=1_000_000_000),reject=True)
            checks.append(dict(name='reject_'+name,passed=True))
        for name,now in [('stale',1_200_000_000),('future',999_999_999)]:
            workers['px4'].call('register',registration(config))
            workers['px4'].call('localization',dict(estimate=localization(),now_ns=now),reject=True)
            checks.append(dict(name='px4_'+name,passed=True))
        workers['px4'].call('register',registration(config))
        for epoch,now,expected in [(0,1_000_000_000,0),(1,1_010_000_000,1)]:
            value=workers['vio'].call('localization',localization(now,epoch))
            out=workers['px4'].call('localization',dict(estimate=value,now_ns=now))
            require(out['message']['reset_counter']==expected,'reset counter')
        checks.append(dict(name='native_epoch_to_mavlink_reset_counter',passed=True))
        workers['vio'].call('localization',dict(localization(),schema_version=999),reject=True)
        workers['vio'].call('hello',{},reject=True,envelope={'source':'spoof'})
        workers['vio'].call('hello',{},reject=True,envelope={'seq':0})
        workers['vio'].call('hello',{},reject=True,envelope={'version':2})
        checks.append(dict(name='worker_schema_source_sequence_rejection',passed=True))

        # Native bearing parser and guidance consumer with transport age accounted for.
        target=dict(schema_version=2,timestamp_us=1_000_000,measurement_age_us=0,valid=True,safe_for_control=True,
                    predicted=False,yaw_rad=.1,pitch_rad=0.,confidence=.9)
        t=workers['target']
        out=t.call('target',dict(estimate=target,now_us=1_000_000))
        require(out['state']=='ALIGN' and out['command']['yaw_rate_rad_s']>0,'bearing sign/guidance')
        out=t.call('target',dict(estimate=dict(target,predicted=True),now_us=1_001_000))
        require(out['predicted'] is True and out['capability']=='BEARING_ONLY','prediction erased')
        out=t.call('target',dict(estimate=target,now_us=1_300_000))
        require(out['reject_reason']=='stale_measurement','transport age ignored')
        out=t.call('target',dict(estimate=None,now_us=1_600_000))
        require(out['command']['vx_body_mps']==0,'dropout retains motion')
        out=t.call('target',dict(estimate=dict(target,timestamp_us=1_700_000),now_us=1_700_000))
        require(out['state']=='ALIGN','target reacquisition')
        t.call('target',dict(estimate=target,now_us=999_999),reject=True)
        t.call('target',dict(estimate=target,now_us=1_000_000,require_pose=True),reject=True)
        checks.append(dict(name='native_target_prediction_age_dropout_reacquisition',passed=True))
        samples['guidance']=out

        # Sim-owned native state -> real Contact observation -> actual untrained Torch actor.
        state=workers['sim'].call('state',dict(position=[.8,0.,1.3],velocity=[-.1,0.,0.],rotation=[[1,0,0],[0,1,0],[0,0,1]],
                                   omega_body=[0.,0.,0.],timestamp=1.,source='SYNTHETIC_INTERFACE_FIXTURE'))
        request=dict(state=state,target_position=[0.,0.,1.],target_normal=[1.,0.,0.],previous_action=[1.4715,0.,0.,0.],
                     remaining_s=5.,seed=config['seed'],observation_schema='contact_world_v1')
        inferred=workers['rl'].call('infer',request)
        require(inferred['learning_steps']==0 and len(inferred['observation'])==26,'RL interface')
        second=workers['rl'].call('infer',request)
        require(inferred==second,'fixed actor inference not deterministic')
        workers['rl'].call('infer',dict(request,observation_schema='arrival_world_v1'),reject=True)
        payload=dict(action=inferred['action'],frame='FLU',units=['N','rad/s'],time_ns=1_000_000_000,
                     maximum_collective_N=inferred['maximum_collective_N'],mapping=config['proxy_mapping'])
        session=Session(workers,cfg)
        gate=session.admission
        def message(source,seq,epoch=0,time_ns=1_000_000_000,payload=None,**changes):
            kind=('localization' if source in ('vio','slam') else
                  'recovery' if payload and 'phase' in payload else 'control')
            d=dict(version=1,kind=kind,input_kind='synthetic',source=source,seq=seq,epoch=epoch,time_ns=time_ns,clock=cfg['clock'],
                   identity=identity,payload=payload or {})
            d.update(changes);return d
        session.localization(message('vio',1,payload=localization()),1_000_000_000,registration(config))
        token=gate.acquire('rl')
        motor,packet=session.control(message('rl',1,payload=payload),1_000_000_000,token)
        require(len(motor['motors_N'])==4 and all(0<=x<=payload['maximum_collective_N']/4 for x in motor['motors_N']),'motor mapping')
        m=packet['message'];v=payload['action']
        require(all(abs(a-b)<1e-5 for a,b in zip([m['body_roll_rate'],m['body_pitch_rate'],m['body_yaw_rate']],[v[1],-v[2],-v[3]])),'FLU FRD')
        require(abs(m['thrust']-v[0]/payload['maximum_collective_N'])<1e-6,'force mapping')
        samples['inference']=inferred;samples['motor']=motor;samples['ctbr_mavlink']=m
        checks.append(dict(name='sim_to_actual_untrained_rl_to_sim_and_px4',passed=True))
        bad=copy.deepcopy(payload);bad.pop('maximum_collective_N')
        workers['px4'].call('ctbr',bad,reject=True)
        workers['sim'].call('ctbr',dict(payload,frame='FRD'),reject=True)
        checks.append(dict(name='missing_force_mapping_wrong_control_frame',passed=True))

        # Exercise the same admission gate used before the successful control route.
        for name,change in [('source',{'source':'spoof'}),('schema',{'version':2}),('future',{'time_ns':1_100_000_000}),
                            ('stale',{'time_ns':800_000_000}),('clock',{'clock':'unknown'}),('model',{'identity':'wrong'})]:
            check('gate_reject_'+name,lambda change=change:refused(lambda:Admission(cfg).receive(dict(message('vio',1),**change),1_000_000_000)))
        for name,seq in [('duplicate',1),('reversed',0)]:
            g=Admission(cfg);g.receive(message('vio',1),1_000_000_000)
            check('gate_'+name,lambda g=g,seq=seq:refused(lambda:g.receive(message('vio',seq),1_000_000_000)))
        g=Admission(cfg);g.receive(message('vio',1),1_000_000_000);g.register(0);old=g.acquire('rl')
        refused(lambda:g.acquire('navigation'))
        g.release('rl');new=g.acquire('navigation')
        refused(lambda:g.control(message('rl',1,payload=payload),1_000_000_000,old))
        g.control(message('navigation',1,payload=payload),1_000_000_000,new)
        g.receive(message('vio',2,epoch=1),1_000_000_000)
        refused(lambda:g.control(message('navigation',2,epoch=1,payload=payload),1_000_000_000,new))
        g.register(1);fresh=g.acquire('recovery')
        g.control(message('recovery',1,epoch=1,payload=payload),1_000_000_000,fresh)
        g.invalidate()
        refused(lambda:g.control(message('recovery',2,epoch=1,payload=payload),1_000_000_000,fresh))
        checks.append(dict(name='exclusive_control_handoff_epoch_recovery_dropout',passed=True))
        # The peer is genuinely stopped; this is not a fake EOF response.
        event=session.event(message('recovery',1,payload={'phase':'ESTIMATION_RECOVERY','valid':False}),1_000_000_000)
        require(not event['registered'] and event['owner'] is None,'recovery event did not revoke')
        refused(lambda:session.control(message('rl',2,payload=payload),1_000_000_000,token))
        event=session.event(message('recovery',2,payload={'phase':'MISSION_RECOVERY','valid':True}),1_000_000_000)
        require(not event['registered'],'event alone rearmed control')
        session.localization(message('vio',2,time_ns=1_001_000_000,payload=localization(1_001_000_000)),1_001_000_000,registration(config))
        token=gate.acquire('rl')
        checks.append(dict(name='routed_recovery_event_requires_localization_readmission',passed=True))
        workers['slam'].process.terminate();workers['slam'].process.wait(timeout=2)
        try:session.call('slam','hello',{})
        except RuntimeError:
            require(gate.owner is None and not gate.registered,'peer loss retained control')
            checks.append(dict(name='actual_worker_exit_revokes_session',passed=True))
        else:raise AssertionError('worker exit unobserved')
        identities.update({s:w.hello() for s,w in workers.items() if s!='slam'})
        for source,info in identities.items():validate_paths(source,info)
        return dict(passed=True,status='INTERFACE_INTEGRATION_PASS',checks=checks,identities=identities,samples=samples,
                    config_sha256=identity,inputs=config['inputs'],limits=['synthetic contracts only','no trained-policy qualification',
                    'no VIO/SLAM backend execution','no firmware SITL','no flight or RK3576 qualification',
                    'Ver2/field identity only; historical Contact proxy for RL interface'])
    except Exception as exc:
        return dict(passed=False,status='FAIL',checks=checks,identities=identities,error=repr(exc))
    finally:
        for w in workers.values():w.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path.cwd())
    parser.add_argument('--envs',type=Path,required=True)
    parser.add_argument('--config',default='configs/interface_exchange.json')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();root=args.root.resolve()
    args.output.mkdir(parents=True,exist_ok=False)
    try:result=execute(root,args.envs.resolve(),json.loads((root/args.config).read_text()))
    except Exception as exc:result=dict(passed=False,status='FAIL',error=repr(exc))
    (args.output/'summary.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    print(json.dumps({k:result[k] for k in ('passed','status','error') if k in result}))
    raise SystemExit(0 if result['passed'] else 1)
