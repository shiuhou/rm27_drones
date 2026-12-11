"""Independent static optical bench, centered passive calibration card at three ranges."""
from pathlib import Path
import csv
import cv2
import mujoco
import numpy as np
from PIL import Image, ImageDraw

here=Path(__file__).resolve().parent
w,h=640,360
vfov=np.rad2deg(2*np.arctan(h/w*np.tan(np.deg2rad(56))))
tiles=[]
for i in range(7):
    for j in range(6):
        shade=.15 if (i+j)%2 else .9
        tiles.append(f'<geom type="box" pos="{(i-3)*.129/7} {(j-2.5)*.114/6} .001" size="{.129/14} {.114/12} .001" rgba="{shade} {shade} {shade} 1"/>')
board='<body pos="0 0 .80" euler="27.5 0 0">'+''.join(tiles)+'</body>'
canvas=Image.new('RGB',(w,3*(h+32)))
draw=ImageDraw.Draw(canvas)
metrics=[]
for i,dist in enumerate((.15,.30,.50)):
    # Optical axis angled down 12 degrees relative to level.
    pitch=np.deg2rad(12)
    cam=f'<camera name="front" pos="0 {-dist*np.cos(pitch)} {.80+dist*np.sin(pitch)}" xyaxes="1 0 0 0 {np.sin(pitch)} {np.cos(pitch)}" fovy="{vfov}"/>'
    xml='<mujoco><visual><map znear=".001"/><global offwidth="640" offheight="360"/></visual><worldbody><light pos="0 -1 2" diffuse=".8 .8 .8"/><geom type="plane" size="2 2 .01" rgba=".35 .4 .42 1"/>'+cam+board+'</worldbody></mujoco>'
    model=mujoco.MjModel.from_xml_string(xml)
    data=mujoco.MjData(model)
    mujoco.mj_forward(model,data)
    with mujoco.Renderer(model,height=h,width=w) as renderer:
        renderer.update_scene(data,camera='front')
        frame=Image.fromarray(renderer.render())
        renderer.enable_segmentation_rendering()
        seg=renderer.render()
        mask=(seg[:,:,1]==int(mujoco.mjtObj.mjOBJ_GEOM)) & (seg[:,:,0]>=1)
        yy,xx=np.nonzero(mask)
    gray=np.asarray(frame.convert('L'))
    found,corners=cv2.findChessboardCornersSB(gray,(6,5))
    metrics.append((dist,np.ptp(xx)+1,np.ptp(yy)+1,len(corners) if found else 0))
    frame.save(here/f'camera_{int(dist*100)}cm.png')
    canvas.paste(frame,(0,i*(h+32)+32))
    draw.text((12,i*(h+32)+8),f'{dist*100:.0f} cm    |    112 deg HFOV    |    native 640 x 360',fill='white')
canvas.save(here/'camera_compare.png')
with (here/'camera.csv').open('w') as f:
    wr=csv.writer(f, lineterminator="\n"); wr.writerow(['optical_axis_m','visible_width_px','visible_height_px','detected_internal_corners']);wr.writerows(metrics)
