"""Cross-repository interface acceptance; never connects hardware or starts training."""
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile

import pytest

from rm27_exchange.protocol import Admission, Rejected, Worker, Session
from rm27_exchange.runner import execute, preflight

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / ".agents/runs/pdf-interface-alignment/local-rebuild"
BUNDLE_SHA256 = "512235f3b4426672d3331434f1f2e13a658ed992d00a1e1e8dbafeb590662e8f"
CONFIG = json.loads((ROOT / "configs/interface_exchange.json").read_text())
CURRENT = dict(CONFIG, source_lock="configs/interface_sources_current.json")


def _verified_bundle():
    manifest = (BUNDLE / "manifest.json").read_bytes()
    if hashlib.sha256(manifest).hexdigest() != BUNDLE_SHA256:
        raise ValueError("unexpected interface reconstruction manifest")
    return json.loads(manifest)


@pytest.fixture(scope="module")
def native_workers():
    """Verify the original six interpreters and compare current code in the same isolated envs."""
    manifest = _verified_bundle()
    preflight(ROOT, CURRENT)
    baseline = BUNDLE / "evidence/original-summary.json"
    assert hashlib.sha256(baseline.read_bytes()).hexdigest() == manifest["bundle_files"]["evidence/original-summary.json"]
    expected = json.loads(baseline.read_bytes())
    assert expected["passed"] and len(expected["checks"]) == 35
    if os.environ.get("RM27_EXCHANGE_ENVS"):
        yield ROOT, Path(os.environ["RM27_EXCHANGE_ENVS"]), expected
        return

    with tempfile.TemporaryDirectory(prefix="rm27-exchange-") as temp:
        stage = Path(temp)
        envs, workspace = stage / "envs", stage / "workspace"
        # Copy only allowlisted files. Bootstrap verifies every source and wheel
        # before the offline install. Editable imports stay inside this workspace.
        for prefix, entries in (("workspace", manifest["sources"]), ("", manifest["bundle_files"])):
            for name in entries:
                dest = stage / prefix / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(BUNDLE / prefix / name, dest)
        shutil.copyfile(BUNDLE / "manifest.json", stage / "manifest.json")
        script = stage / "bootstrap.py"
        assert hashlib.sha256(script.read_bytes()).hexdigest() == manifest["bundle_files"]["bootstrap.py"]
        subprocess.run([sys.executable, script, "--envs", envs, "--output", stage / "original"],
                       check=True, timeout=180, env=dict(os.environ, UV_CACHE_DIR=str(stage / "cache")))
        original = json.loads((stage / "original/summary.json").read_text())
        assert original["passed"] and original["checks"] == expected["checks"]
        assert original["samples"] == expected["samples"]

        # Same locked inputs and environments. Exercise the current modules, not
        # an old worker accidentally imported through an editable installation.
        current = json.loads((ROOT / CURRENT["source_lock"]).read_text())["sources"]
        frozen = json.loads((workspace / CONFIG["source_lock"]).read_text())["sources"]
        assert current.keys() >= frozen.keys()
        for name in [*current, CURRENT["source_lock"]]:
            shutil.copyfile(ROOT / name, workspace / name)
        yield workspace, envs, expected


def test_all_native_cross_process_paths(native_workers):
    root, envs, expected = native_workers
    result = execute(root, envs, CURRENT)
    assert result["checks"] == expected["checks"]
    assert result["samples"] == expected["samples"]
    assert result['passed'], result.get('error')
    assert result['status'] == 'INTERFACE_INTEGRATION_PASS'
    assert result['samples']['inference']['learning_steps'] == 0
    assert result['identities']['sim']['versions']['mujoco'] == '3.17.0'
    assert result['identities']['rl']['versions']['mujoco'] == '3.12.0'


def test_frozen_sources_and_current_sources_are_not_interchangeable(tmp_path):
    current = json.loads((ROOT / CURRENT["source_lock"]).read_text())
    assert current["baseline_sha256"] == hashlib.sha256((ROOT / CONFIG["source_lock"]).read_bytes()).hexdigest()
    preflight(BUNDLE / "workspace", CONFIG)
    preflight(ROOT, CURRENT)
    with pytest.raises(Rejected, match="source hash mismatch"):
        preflight(ROOT, CONFIG)
    lock = json.loads((ROOT / CURRENT["source_lock"]).read_text())
    lock["sources"]["rm27_exchange/validation.py"] = "0" * 64
    wrong = tmp_path / "wrong.json"
    wrong.write_text(json.dumps(lock))
    with pytest.raises(Rejected, match="source hash mismatch: rm27_exchange/validation.py"):
        preflight(ROOT, dict(CURRENT, source_lock=str(wrong)))


def test_preflight_rejects_changed_asset_hash():
    config=copy.deepcopy(CONFIG)
    first=next(iter(config['inputs']))
    config['inputs'][first]='0'*64
    with pytest.raises(Rejected,match='hash mismatch'):
        preflight(ROOT,config)


def test_timeout_terminates_real_worker(native_workers):
    root, envs, _ = native_workers
    w=Worker('vio', root/'components/rm27_vio', envs/'vio/bin/python', timeout_s=5)
    try:
        w.hello()
        os.kill(w.process.pid,signal.SIGSTOP)
        w.timeout=.05
        with pytest.raises(TimeoutError): w.call('hello',{})
        assert w.process.poll() is not None
    finally: w.close()


def test_missing_mapping_is_not_an_implicit_identity_transform(native_workers):
    root, envs, _ = native_workers
    w=Worker('px4',root/'components/rm27_drone_px4',envs/'px4/bin/python')
    try:
        from rm27_exchange.runner import localization
        response=w.call('localization',{'estimate':localization(),'now_ns':1_000_000_000},reject=True)
        assert 'registration required' in response['error']
    finally:w.close()


def test_epoch_revokes_old_control_even_at_same_timestamp():
    config=dict(CONFIG,identity='fixture')
    gate=Admission(config)
    def msg(source,seq,epoch):
        return dict(version=1,kind='localization' if source=='vio' else 'control',input_kind='synthetic',source=source,seq=seq,epoch=epoch,time_ns=100,
                    clock=config['clock'],identity='fixture',payload={})
    gate.receive(msg('vio',0,0),100)
    gate.register(0);token=gate.acquire('rl')
    gate.control(msg('rl',0,0),100,token)
    gate.receive(msg('vio',1,1),100)
    with pytest.raises(Rejected):gate.control(msg('rl',1,1),100,token)
    gate.register(1);new=gate.acquire('rl')
    assert new!=token
    gate.control(msg('rl',2,1),100,new)


def test_bad_input_revokes_control_without_synthesizing_hover():
    gate=Admission(dict(CONFIG,identity='fixture'))
    message=dict(version=1,kind='localization',input_kind='synthetic',source='vio',seq=0,epoch=0,time_ns=100,
                 clock=CONFIG['clock'],identity='fixture',payload={})
    gate.receive(message,100);gate.register(0);gate.acquire('rl')
    with pytest.raises(Rejected):gate.receive(dict(message,seq=1,identity='other-aircraft'),100)
    assert gate.owner is None and not gate.registered


def test_fresh_control_cannot_outlive_localization_stream():
    session=Session({},dict(CONFIG,identity='fixture'))
    message=dict(version=1,kind='localization',input_kind='synthetic',source='vio',seq=0,epoch=0,time_ns=100,
                 clock=CONFIG['clock'],identity='fixture',payload={})
    session.admission.receive(message,100)
    session.admission.register(0)
    session.localization_time_ns=100
    generation=session.admission.acquire('rl')
    now=100+CONFIG['max_age_ns']+1
    with pytest.raises(Rejected,match='localization stream stale'):
        session.control(dict(message,kind='control',source='rl',seq=1,time_ns=now,payload={'time_ns':now}),now,generation)
    assert session.admission.owner is None and not session.admission.registered
@pytest.mark.parametrize('defect', ['empty', 'payload', 'stamp', 'epoch', 'generation'])
def test_malformed_envelope_revokes_without_calling_worker(defect):
    session = Session({}, dict(CONFIG, identity='fixture'))
    gate = session.admission
    message = dict(version=1, kind='localization', input_kind='synthetic', source='vio', seq=0,
                   epoch=0, time_ns=100, clock=CONFIG['clock'], identity='fixture', payload={})
    gate.receive(message, 100)
    gate.register(0)
    token = gate.acquire('rl')
    with pytest.raises(Rejected):
        if defect == 'epoch':
            gate.register(False)
        elif defect == 'generation':
            gate.control(dict(message, kind='control', source='rl'), 100, True)
        elif defect == 'stamp':
            session.localization(dict(message, seq=1, payload={'source_time': None, 'localization_epoch': 0}), 100, {})
        else:
            gate.receive(None if defect == 'empty' else dict(message, seq=1, payload=[]), 100)
    assert gate.owner is None and not gate.registered and gate.generation == token + 1


@pytest.mark.parametrize('reply', ['invalid', '[]', '{"seq":1,"seq":1}', '{"seq":NaN}',
                                   '{"version":1,"seq":true,"kind":"probe","source":"fixture",'
                                   '"input_kind":"synthetic","ok":true,"payload":{}}'])
def test_bad_worker_reply_revokes_old_admission(tmp_path, reply):
    import sys
    (tmp_path/'interface_worker.py').write_text(f"input()\nprint({reply!r}, flush=True)\n")
    worker = Worker('fixture', tmp_path, sys.executable, timeout_s=2)
    session = Session({'fixture': worker}, {})
    session.admission.owner, session.admission.registered = 'nonrl', True
    try:
        with pytest.raises(Rejected):
            session.call('fixture', 'probe', {})
        assert session.admission.owner is None and not session.admission.registered
        assert session.admission.generation == 1
    finally:
        worker.close()


def test_write_and_read_share_timeout(tmp_path):
    import sys
    (tmp_path/'interface_worker.py').write_text('import time\ntime.sleep(2)\n')
    worker = Worker('fixture', tmp_path, sys.executable, timeout_s=.1)
    try:
        with pytest.raises(TimeoutError, match='write timeout'):
            worker.call('probe', {'data': 'x' * 1_000_000})
        assert worker.process.poll() is not None
    finally:
        worker.close()
