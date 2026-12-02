"""Allowlisted local interface snapshot with hashed offline wheels; no Git publication."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def build(root,envs,summary_path,dest,wheel_cache=None):
    env={k:v for k,v in os.environ.items() if k not in ('PYTHONPATH','PYTHONHOME')}
    env['PYTHONNOUSERSITE']='1'
    summary=json.loads(summary_path.read_text())
    if not summary.get('passed'):raise ValueError('passing native integration required')
    dest.mkdir(parents=True,exist_ok=False)
    snapshot=dest/'workspace';snapshot.mkdir()
    config=json.loads((root/'configs/interface_exchange.json').read_text())
    names=set(config['inputs'])|{'configs/interface_exchange.json','configs/interface_sources.json','tests/test_interface_exchange.py',
           'docs/INTEGRATION.md','docs/MILESTONES.md','docs/REAL_HARDWARE.md','report.md','README.md','AGENTS.md'}
    names.update(json.loads((root/config['source_lock']).read_text())['sources'])
    names.update(str(p.relative_to(root)) for p in (root/'rm27_exchange').glob('*.py'))
    repos={'.',*config['workers'].values(),'components/rm_mjcf','rm27/perception/vision/maixcam2_dart_vision'}
    for rel in repos:
        for f in ('interface_worker.py','README.md','AGENTS.md','.agents/docs/SPEC.md','.agents/docs/DESIGN.md'):
            p=root/rel/f
            if p.is_file():names.add(str(p.relative_to(root)))
    for info in summary['identities'].values():
        for value in info['modules'].values():
            p=Path(value).resolve()
            if p.is_relative_to(root) and p.is_file():names.add(str(p.relative_to(root)))
    # Complete tiny editable Python packages, not other experiments or their data.
    for rel in ('components/rm_uav_mujoco/packages/physics','components/rm27_RL/src/rm27_contact_rl'):
        for p in (root/rel).rglob('*.py'):names.add(str(p.relative_to(root)))
    for rel in ('components/rm_uav_mujoco/packages/physics/pyproject.toml','components/rm27_RL/pyproject.toml'):
        names.add(rel)
    # Parent package initialization is needed even if loaded as a namespace in this run.
    for rel in list(names):
        for parent in (root/rel).parents:
            if parent==root or not parent.is_relative_to(root):break
            p=parent/'__init__.py'
            if p.is_file():names.add(str(p.relative_to(root)))
    source_hashes={}
    for name in sorted(names):
        p=root/name
        if not p.is_file():raise ValueError('required snapshot input missing: '+name)
        if not p.resolve().is_relative_to(root):raise ValueError('external symlink not allowed: '+name)
        target=snapshot/name;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(p,target);source_hashes[name]=sha(target)
    versions={}
    for rel in sorted(repos):
        def git(*args):return subprocess.check_output(['git','-C',str(root/rel),*args],text=True).strip()
        versions[rel]=dict(head=git('rev-parse','HEAD'),branch=git('branch','--show-current'),
                          dirty_status=git('status','--porcelain'),parent_gitlink=None)
        if rel!='.':
            versions[rel]['parent_gitlink']=subprocess.check_output(['git','ls-tree','HEAD',rel],cwd=root,text=True).strip()
    manifest=dict(scope='ALLOWLISTED_INTERFACE_RECONSTRUCTION_NOT_COMPLETE_REPOSITORY_OR_FLIGHT_SCENE',
                  sources=source_hashes,repositories=versions,qualification='INTERFACE_INTEGRATION_ONLY',
                  input_result=sha(summary_path),python='CPython 3.12 Linux x86_64',source_pdf_sha256=config['pdf_sha256'])
    (dest/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (dest/'locks').mkdir();(dest/'wheelhouse').mkdir()
    dependency_roots={
        'target': [], 'vio': [], 'slam': [],
        'sim': ['numpy','scipy','mujoco','pytest','setuptools'],
        'rl': ['numpy','scipy','mujoco','stable-baselines3','pytest','setuptools'],
        'px4': ['numpy','scipy','mujoco','pymavlink','pytest'],
    }
    for role in config['workers']:
        python=envs/role/'bin/python' 
        # Lock the installed dependency closure used by this interface, including
        # requested transitive extras. Optional training telemetry is not executed.
        query = """
import importlib.metadata as m,json,sys
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
pending=[Requirement(x) for x in json.loads(sys.argv[1])]; seen=set(); result={}
while pending:
    req=pending.pop(); name=canonicalize_name(req.name)
    dist=m.distribution(name); result[dist.metadata['Name']]=dist.version
    extras={''}|set(req.extras)
    for extra in extras:
        if (name,extra) in seen: continue
        seen.add((name,extra))
        for raw in dist.requires or []:
            child=Requirement(raw)
            if child.marker is None or child.marker.evaluate({'extra':extra}): pending.append(child)
print(json.dumps(result))
"""
        roots=dependency_roots[role]
        deps=(json.loads(subprocess.check_output([str(python),'-c',query,json.dumps(roots)],text=True,env=env))
              if roots else {})
        def wheels(folder,name,version):
            normalized=name.lower().replace('-','_').replace('.','_')
            return [p for p in folder.glob('*.whl') if p.name.split('-')[0].lower().replace('.','_')==normalized and p.name.split('-')[1]==version]
        for name,version in sorted(deps.items()):
            if wheels(dest/'wheelhouse',name,version): continue
            cached=wheels(wheel_cache,name,version) if wheel_cache else []
            if len(cached)==1:
                shutil.copyfile(cached[0],dest/'wheelhouse'/cached[0].name)
                continue
            requirement=name+'=='+version
            if name.lower()=='torch':
                requirement='torch @ https://download-r2.pytorch.org/whl/cpu/torch-2.14.1%2Bcpu-cp312-cp312-manylinux_2_28_x86_64.whl'
            with (dest/f'download-{role}.log').open('a') as log:
                subprocess.run([sys.executable,'-m','pip','download','--only-binary=:all:','--no-deps',
                                '--timeout','60','--dest',str(dest/'wheelhouse'),requirement],
                               stdout=log,stderr=subprocess.STDOUT,check=True,env=env)
        # Find the exact wheel for each installed distribution and hash it.
        lines=[]
        for name,version in sorted(deps.items()):
            normalized=name.lower().replace('-','_').replace('.','_')
            matches=[p for p in (dest/'wheelhouse').glob('*.whl') if p.name.split('-')[0].lower().replace('.','_')==normalized and p.name.split('-')[1]==version]
            if len(matches)!=1:raise ValueError('ambiguous/missing wheel '+name+' '+version)
            lines.append(f'{name}=={version} --hash=sha256:{sha(matches[0])}')
        (dest/'locks'/f'{role}.txt').write_text('\n'.join(lines)+'\n')
    shutil.copyfile(root/'rm27_exchange/bootstrap.py',dest/'bootstrap.py')
    manifest['bundle_files']={str(p.relative_to(dest)):sha(p) for folder in ('locks','wheelhouse') for p in (dest/folder).iterdir() if p.is_file()}
    manifest['bundle_files']['bootstrap.py']=sha(dest/'bootstrap.py')
    (dest/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (dest/'README.txt').write_text('Local Linux x86_64 CPython 3.12 interface snapshot, not complete flight assets.\nRequires Python 3.12 and uv. No index/network used during bootstrap.\npython3 bootstrap.py --envs /new/empty/envs --output /new/empty/result\nOriginal commits/dirty state and exact included files: manifest.json.\nNo estimator, training, firmware or hardware is started.\n')
    print('bundle ready:',dest)


def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path.cwd());p.add_argument('--envs',type=Path,required=True)
    p.add_argument('--wheel-cache',type=Path);p.add_argument('--summary',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    build(a.root.resolve(),a.envs.resolve(),a.summary.resolve(),a.output.resolve(),a.wheel_cache.resolve() if a.wheel_cache else None)

if __name__=='__main__':main()
