from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

root=Path(__file__).resolve().parent
fig,axes=plt.subplots(2,1,sharex=True,figsize=(8,5.5),layout='constrained')
for speed in (.5,.8,1.2):
    path=root/f'{speed:.2f}'
    assert (path/'result.json').exists()
    data=np.genfromtxt(path/'sensors.csv',delimiter=',',names=True)
    if not data.size: continue
    t=data['elapsed']-2.5
    axes[0].plot(t,np.hypot(data['body_vx'],data['body_vy']),label=f'{speed:.2f} m/s')
    axes[1].plot(t,100*data['relative_height'])
for ax in axes:
    ax.axvline(0,color='gray',lw=.8); ax.grid(alpha=.2)
axes[0].axhline(.12,color='gray',lw=.8,ls='--')
axes[0].set_ylabel('Flow-derived speed (m/s)')
axes[0].legend()
axes[1].set_xlabel('Time from brake command (s)')
axes[1].set_ylabel('Filtered range height change (cm)')
fig.savefig(root/'sensor_flights.png',dpi=150)
