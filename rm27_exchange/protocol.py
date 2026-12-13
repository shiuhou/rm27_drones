"""Bounded JSONL process transport and receiver-side admission for integration tests."""
from __future__ import annotations
import json
import os
from pathlib import Path
import select
import subprocess
import tempfile
import time

from .validation import loads_json

class Rejected(ValueError):
    pass


def finite_json(value):
    return json.dumps(value, allow_nan=False)


class Worker:
    def __init__(self, source, repo, python, timeout_s=30.):
        self.source, self.repo, self.seq = source, Path(repo).resolve(), 0
        self.timeout = timeout_s
        self.log = tempfile.TemporaryFile()
        env = {k:v for k,v in os.environ.items() if k not in ('PYTHONPATH','PYTHONHOME')}
        env.update(PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1', OMP_NUM_THREADS='1')
        self.process = subprocess.Popen([str(python), '-u', '-m', 'interface_worker'], cwd=self.repo,
                                        env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=self.log)
        os.set_blocking(self.process.stdin.fileno(), False)
        self.buffer = b''

    def call(self, kind, payload, *, reject=False, envelope=None):
        self.seq += 1
        request = dict(version=1,source='coordinator',seq=self.seq,input_kind='synthetic',kind=kind,payload=payload)
        if envelope: request.update(envelope)
        deadline = time.monotonic() + self.timeout
        pending = memoryview((finite_json(request)+'\n').encode())
        while pending:
            wait = deadline - time.monotonic()
            if wait <= 0 or not select.select([], [self.process.stdin], [], wait)[1]:
                self.close()
                raise TimeoutError('worker write timeout: '+self.source)
            try:
                written = os.write(self.process.stdin.fileno(), pending)
            except BlockingIOError:
                continue
            except OSError as exc:
                raise RuntimeError('worker disconnected: '+self.source) from exc
            if not written:
                raise RuntimeError('worker disconnected: '+self.source)
            pending = pending[written:]
        while b'\n' not in self.buffer:
            wait=deadline-time.monotonic()
            if wait<=0 or not select.select([self.process.stdout],[],[],max(0,wait))[0]:
                self.close()
                raise TimeoutError('worker timeout: '+self.source)
            chunk=os.read(self.process.stdout.fileno(),65536)
            if not chunk:
                self.log.seek(0); detail=self.log.read(6000).decode(errors='replace')
                raise RuntimeError('worker EOF: '+self.source+' '+detail)
            self.buffer+=chunk
            if len(self.buffer)>1_000_000:
                self.close(); raise RuntimeError('oversized worker reply')
        line,self.buffer=self.buffer.split(b'\n',1)
        try:
            reply = loads_json(line, label='worker reply')
        except (ValueError, RecursionError) as exc:
            raise Rejected('invalid worker reply') from exc
        if (not isinstance(reply, dict) or type(reply.get('version')) is not int
                or type(reply.get('seq')) is not int or reply.get('version')!=1
                or reply.get('source')!=self.source or reply.get('seq')!=request['seq']
                or reply.get('ok') is True and 'payload' not in reply
                or reply.get('kind')!=kind or reply.get('input_kind')!='synthetic' or type(reply.get('ok')) is not bool):
            raise Rejected('reply identity/schema mismatch')
        if reject:
            if reply['ok']: raise AssertionError('expected refusal from '+self.source)
            return reply
        if not reply['ok']: raise Rejected(self.source+': '+str(reply.get('error','unknown')))
        return reply['payload']

    def hello(self):
        info=self.call('hello',{})
        if Path(info['worker']).resolve()!=self.repo/'interface_worker.py':
            raise Rejected('worker source mismatch')
        for name,path in info['modules'].items():
            if name.startswith('rm27.') and not Path(path).resolve().is_relative_to(self.repo):
                raise Rejected('foreign rm27 import: '+path)
        return info

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try: self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill(); self.process.wait(timeout=2)
        for stream in (self.process.stdin,self.process.stdout):
            if stream and not stream.closed:
                try: stream.close()
                except BrokenPipeError: pass
        if not self.log.closed: self.log.close()


class Admission:
    """A test integration boundary. Refusal revokes control; it does not command hover."""
    def __init__(self, config):
        self.config=config
        self.last={}
        self.epoch=None
        self.registered=False
        self.owner=None
        self.generation=0

    def invalidate(self):
        self.registered=False
        self.owner=None
        self.generation+=1

    def receive(self, message, now_ns):
        try:
            if (not isinstance(message, dict) or not isinstance(message.get('payload'), dict)
                    or type(message.get('version')) is not int or message.get('version')!=1 or message.get('input_kind')!='synthetic'
                    or message.get('source') not in self.config['sources']
                    or message.get('kind') not in ('localization','control','recovery')):
                raise Rejected('source/schema/input_kind')
            source=message['source']; seq=message['seq']; stamp=message['time_ns']
            if type(seq) is not int or seq<0 or type(stamp) is not int or type(now_ns) is not int:
                raise Rejected('sequence/time type')
            previous=self.last.get(source)
            if previous and (seq<=previous[0] or stamp<previous[1]): raise Rejected('out of order/duplicate')
            if message.get('clock')!=self.config['clock']: raise Rejected('unregistered clock')
            if not 0<=now_ns-stamp<=self.config['max_age_ns']: raise Rejected('stale/future')
            if message.get('identity')!=self.config['identity']: raise Rejected('model/config/source identity')
            epoch=message['epoch']
            if type(epoch) is not int or epoch<0 or (self.epoch is not None and epoch<self.epoch):
                raise Rejected('epoch reversed/invalid')
            finite_json(message)
            if self.epoch!=epoch:
                self.invalidate(); self.epoch=epoch
            self.last[source]=(seq,stamp)
            return message['payload']
        except (ValueError,KeyError,TypeError) as exc:
            self.invalidate()
            if isinstance(exc,Rejected): raise
            raise Rejected(str(exc)) from exc

    def register(self, epoch):
        if type(epoch) is not int or epoch!=self.epoch:
            self.invalidate()
            raise Rejected('epoch registration mismatch')
        self.registered=True

    def acquire(self, owner):
        if not self.registered or owner not in self.config['controllers']: raise Rejected('not registered/controller')
        if self.owner is not None: raise Rejected('control already owned')
        self.owner=owner
        return self.generation

    def release(self, owner):
        if self.owner!=owner: raise Rejected('wrong owner')
        self.owner=None; self.generation+=1

    def control(self, message, now_ns, generation):
        payload=self.receive(message,now_ns)
        if message['kind']!='control':
            self.invalidate(); raise Rejected('control message kind required')
        if type(generation) is not int:
            self.invalidate()
            raise Rejected('invalid generation type')
        if not self.registered or self.owner!=message['source'] or generation!=self.generation:
            raise Rejected('control ownership/registration revoked')
        return payload


class Session:
    """Actual routing boundary used by acceptance, including transport-failure revocation."""
    def __init__(self, workers, config):
        self.workers=workers
        self.admission=Admission(config)
        self.localization_started=False
        self.localization_time_ns=None

    def call(self, source, kind, payload):
        try:
            return self.workers[source].call(kind,payload)
        except (ValueError, RuntimeError, OSError, KeyError, TypeError):
            self.admission.invalidate()
            raise

    def localization(self, message, now_ns, registration):
        payload=self.admission.receive(message,now_ns)
        source_time = payload.get('source_time')
        if (message['kind']!='localization' or message['source'] not in ('vio','slam')
                or type(payload.get('localization_epoch')) is not int
                or payload.get('localization_epoch')!=message['epoch']
                or not isinstance(source_time, dict) or type(source_time.get('raw_value')) is not int
                or source_time['raw_value']!=message['time_ns'] or not isinstance(registration, dict)):
            self.admission.invalidate()
            raise Rejected('localization envelope/payload mismatch')
        # Registration only becomes usable after the actual PX4 adapter accepts the estimate.
        self.call('px4','register',dict(registration, reset_stream=not self.localization_started))
        self.localization_started=True
        result=self.call('px4','localization',{'estimate':payload,'now_ns':now_ns})
        self.admission.register(message['epoch'])
        self.localization_time_ns=message['time_ns']
        return result

    def control(self, message, now_ns, generation):
        payload=self.admission.control(message,now_ns,generation)
        if (self.localization_time_ns is None or
                not 0<=now_ns-self.localization_time_ns<=self.admission.config['max_age_ns']):
            self.admission.invalidate()
            raise Rejected('localization stream stale')
        if type(payload.get('time_ns')) is not int or payload.get('time_ns')!=message['time_ns']:
            self.admission.invalidate()
            raise Rejected('control envelope/payload time mismatch')
        # Session.call revokes once on either transport failure.
        packet=self.call('px4','ctbr',payload)
        motor=self.call('sim','ctbr',payload)
        return motor,packet

    def event(self, message, now_ns):
        event=self.admission.receive(message,now_ns)
        phase=event.get('phase')
        if message['kind']!='recovery' or phase not in ('ATTITUDE_RECOVERY','ESTIMATION_RECOVERY','MISSION_RECOVERY','INVALID'):
            self.admission.invalidate()
            raise Rejected('unknown recovery event')
        if phase!='MISSION_RECOVERY' or event.get('valid') is not True:
            self.admission.invalidate()
        # A mission-recovery notification alone never registers a pose or grants control.
        return {'phase':phase,'registered':self.admission.registered,'owner':self.admission.owner}
