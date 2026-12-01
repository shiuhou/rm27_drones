"""Verify and rebuild an interface snapshot offline; never uses the source checkout."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def main():
    p=argparse.ArgumentParser();p.add_argument('--envs',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    base=Path(__file__).resolve().parent;root=base/'workspace';envs=a.envs.resolve()
    manifest=json.loads((base/'manifest.json').read_text())
    for prefix,items in ((root,manifest['sources']),(base,manifest['bundle_files'])):
        for name,digest in items.items():
            path=(prefix/name).resolve()
            if not path.is_relative_to(prefix) or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
                raise ValueError('snapshot checksum mismatch: '+name)
    if sys.version_info[:2]!=(3,12):raise RuntimeError('requires CPython 3.12')
    envs.mkdir(parents=True,exist_ok=False)
    env={k:v for k,v in os.environ.items() if k not in ('PYTHONPATH','PYTHONHOME')}
    env.update(PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1',UV_OFFLINE='1')
    def run(cmd,**kw):subprocess.run([str(x) for x in cmd],check=True,env=env,**kw)
    config=json.loads((root/'configs/interface_exchange.json').read_text())
    for role in config['workers']:
        run(['uv','venv',envs/role,'--python',sys.executable,'--no-managed-python'])
        python=envs/role/'bin/python'
        lock=base/'locks'/f'{role}.txt'
        if lock.read_text().strip():
            run(['uv','pip','install','--python',python,'--no-index','--find-links',base/'wheelhouse','--require-hashes','-r',lock])
        if role in ('sim','rl'):
            cmd=['uv','pip','install','--python',python,'--no-deps','--no-build-isolation','-e',root/'components/rm_uav_mujoco/packages/physics']
            if role=='rl':cmd+=['-e',root/'components/rm27_RL']
            run(cmd)
    run([sys.executable,'-m','rm27_exchange','--envs',envs,'--output',a.output.resolve()],cwd=root)

if __name__=='__main__':main()
