"""Retrospective speed predicate only, preserve native records and denominators."""
import csv
import json
from pathlib import Path
here=Path(__file__).resolve().parent
with (here/'historical_speed.csv').open('w') as out:
    w=csv.writer(out, lineterminator="\n")
    w.writerow(['case','first_interval_pairs','archived_pairs_with_speeds','min_normal','max_normal','min_tangent','max_tangent','any_speed_pair_040_025','any_speed_pair_060_0375','any_speed_pair_080_050'])
    for case in sorted((next(p for p in here.parents if (p/'.agents/runs/m19_multidirection_01').is_dir())/'.agents/runs/m19_multidirection_01').glob('angle_*')):
        src=case/'path_inverse/contacts.json'
        events=json.loads(src.read_bytes()) if src.is_file() else []
        first=events[0]['records'] if events else []
        pairs=[(r['normal_speed_m_s'],r['tangent_speed_m_s']) for r in first
               if r.get('normal_speed_m_s') is not None and r.get('tangent_speed_m_s') is not None]
        limits=[(.4,.25),(.6,.375),(.8,.5)]
        vals=[f(x[i] for x in pairs) for i in (0,1) for f in (min,max)] if pairs else ['']*4
        w.writerow([case.name,len(first),len(pairs),*vals,*[any(0<=n<=N and 0<=t<=T for n,t in pairs) if pairs else '' for N,T in limits]])
