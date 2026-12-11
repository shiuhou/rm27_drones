"""Summarize measured, signed speed along the commanded negative-body-x direction."""
import csv
import json
from pathlib import Path

import numpy as np
here=Path(__file__).resolve().parent
rows=[]
for path in sorted(here.glob('[01].*/result.json')):
    result=json.loads(path.read_bytes())
    data=np.genfromtxt(path.parent/'sensors.csv',delimiter=',',names=True)
    t=data['elapsed']
    q=2.5
    window=(t>=q-.25)&(t<q)
    v=np.hypot(data['body_vx'],data['body_vy'])
    row={'requested_m_s':result['speed'],'status':result['status']}
    if t.size and window.any():
        row.update(last_quarter_second_mean_forward_m_s=(-data['body_vx'][window]).mean(),
                   before_brake_m_s=v[t<q][-1],peak_m_s=max(v))
    if result['status']=='FINISHED':
        tail=t>=t[-1]-2.-1e-8
        ix=np.flatnonzero((t>=q)&np.logical_and.accumulate((v<=.12)[::-1])[::-1])
        row.update(sustained_below_012_after_s=t[ix[0]]-q if ix.size else None,
                   last2s_max_speed_m_s=max(v[tail]),last2s_max_abs_filtered_range_change_mm=1000*max(abs(data['relative_height'][tail])))
    rows.append(row)
with (here/'flights.csv').open('w') as f:
    w=csv.DictWriter(f,list(dict.fromkeys(k for row in rows for k in row)), lineterminator='\n');w.writeheader();w.writerows(rows)
