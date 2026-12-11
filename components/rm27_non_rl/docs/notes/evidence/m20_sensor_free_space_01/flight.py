"""Isolated free-space body-speed step and stop. All feedback is received MAVLink."""
import csv
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

HERE = Path(__file__).resolve().parent
BASE = next(p for p in HERE.parents if (p / '.agents/runs/m20_fast_noncontact_brake_01').is_dir()) / '.agents/runs/m20_fast_noncontact_brake_01'
sys.path.insert(0, str(BASE/'runner'))
import bench as b


def run(speed, output, result):
    reg = b.read(BASE/'0.50_fixed/registration.json')
    plant = b.BenchAircraft(output, reg)
    runtime_dir = output/'px4'
    runtime_dir.mkdir()
    rt = b.Runtime(plant, runtime_dir, instance=80, source=b.ROOT/reg['firmware'], profile=reg['profile'])
    b.configure_private_firmware(rt, reg)
    b.configure_private_sensor(rt, reg)
    assert not rt.external_vision
    rt.telemetry_rates.pop('LOCAL_POSITION_NED', None)
    rt.telemetry_rates.update(OPTICAL_FLOW_RAD=50)
    gate = b.HeightConsistencyGate()
    heartbeat = params = 0.
    action = 10.
    armed = released = last_flow = last_stamp = anchor = None
    v = np.zeros(2)
    h = dh = None
    distance_travelled = 0.
    with rt, (output/'sensors.csv').open('w', buffering=1) as file:
        writer = csv.writer(file)
        writer.writerow(['elapsed','body_vx','body_vy','relative_height','command_body_vx','tilt_deg'])
        adapter = b.PX4Adapter(b.ForceMapping(float(plant.maximum.sum())),rt.system)
        start = time.monotonic()
        while time.monotonic()-start < 300:
            t = rt.step()['timestamp']
            for msg in rt.receive():
                if msg.get_type() == 'ESTIMATOR_STATUS':
                    gate.observe(msg,t)
                if msg.get_type() == 'OPTICAL_FLOW_RAD' and msg.time_usec != last_stamp:
                    span = msg.integration_time_us*1e-6
                    if (0 < span <= .08 and msg.quality > 0 and .1 < msg.distance < 4
                            and 0 <= t-msg.time_usec*1e-6 < .15):
                        v = np.array([msg.integrated_y-msg.integrated_ygyro,
                                      msg.integrated_xgyro-msg.integrated_x])*msg.distance/span
                        if np.isfinite(v).all():
                            last_flow, last_stamp = t, msg.time_usec
            if t >= heartbeat:
                rt.heartbeat()
                heartbeat = t+1
            tel=rt.telemetry
            rates=np.zeros(3)
            force=.142*9.81
            good=(last_flow is not None and t-last_flow < .12
                  and 0 <= t-tel.get('attitude_time',-10.) < .10
                  and 0 <= t-tel.get('distance_time',-10.) < .12 and .1 < tel.get('distance_m',0) < 4)
            if released is None:
                if t >= params:
                    rt.mav.param_request_list_send(rt.system,1)
                    params=t+5
                verified=all(k in rt.parameters and math.isclose(val,rt.parameters[k],abs_tol=1e-5,rel_tol=1e-5)
                             for k,val in rt.expected.items())
                if verified and t>=action:
                    action=t+2
                    if tel.get('mode')!='OFFBOARD': rt.mode('OFFBOARD')
                    elif not tel.get('armed'): rt.command(b.mavlink.MAV_CMD_COMPONENT_ARM_DISARM,1)
                if tel.get('armed') and tel.get('mode')=='OFFBOARD':
                    if armed is None: armed=t
                    if t-armed>=4 and good and gate.ready(t):
                        anchor=h=tel['distance_m']
                        dh=0.
                        released=t
                        plant.release()
                if t>35: raise RuntimeError(f"SUPPORT_TIMEOUT flow={last_flow} armed={armed} sensors={good}")
            else:
                if not good or not tel.get('armed') or tel.get('mode')!='OFFBOARD':
                    raise RuntimeError('SENSOR_OR_AUTHORITY_LOST')
                elapsed=t-released
                roll,pitch,_=Rotation.from_quat(np.roll(tel['quaternion'],-1)).as_euler('xyz')
                cos_tilt=math.cos(roll)*math.cos(pitch)
                raw=tel['distance_m']*cos_tilt
                dz=(raw-h)*.004/.16
                h+=dz
                dh+=.004/.16*(dz/.004-dh)
                target=-speed*min(1.,elapsed/.8) if elapsed<2.5 else 0.
                pitch_ref=-np.clip(2.8*(target-v[0])/9.81,-.28,.28)
                roll_ref=np.clip(-2.8*v[1]/9.81,-.20,.20)
                rates=np.array([5*(roll_ref-roll),-5*(pitch_ref-pitch),0.])
                force=.142*(9.81+4*(anchor-h)-2.5*dh)/cos_tilt
                distance_travelled += np.linalg.norm(v)*.004
                if (cos_tilt<math.cos(math.radians(25)) or abs(h-anchor)>.5 or distance_travelled>5
                        or np.linalg.norm(v)>max(.95,1.25*speed) or np.linalg.norm(rates)>6
                        or not 0 < force < plant.maximum.sum()):
                    raise RuntimeError('FREE_SPACE_ENVELOPE')
                writer.writerow([elapsed,*v,h-anchor,target,math.degrees(math.acos(min(1,cos_tilt)))])
                if elapsed>=6.5:
                    result.update(status='FINISHED',released_s=released)
                    return
            rt.mav.set_attitude_target_send(**adapter.packet(b.RateThrust(rates,force),t))
    raise TimeoutError('WALL_DEADLINE')


if __name__=='__main__':
    speed=float(sys.argv[1])
    assert speed in (.5,.8,1.2)
    output=HERE/f'{speed:.2f}'
    output.mkdir()
    result=dict(status='STARTED',speed=speed)
    try: run(speed,output,result)
    except Exception as exc:
        result.update(status='FAIL',reason=repr(exc))
        raise
    finally: b.save(output/'result.json', result)
