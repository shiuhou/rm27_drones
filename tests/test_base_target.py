import json
import xml.etree.ElementTree as ET
from pathlib import Path
import mujoco
import numpy as np
import pytest
from rm27.integration.base_target import add


def test_patch_contact_and_marker_noncollision():
    _check_patch("components/rm27_sim/configs/base_target_rmuc2026.json", .0275)


def test_current_patch_proxy_contact_and_marker_noncollision():
    _check_patch("configs/base_target.json", .0285)


def _check_patch(asset, radius):
    cfg=json.loads(Path(asset).read_text())
    root=ET.fromstring('<mujoco><option timestep=".002" gravity="0 0 0" integrator="RK4"/><worldbody/></mujoco>')
    p,n=add(root,cfg)
    assert cfg['friendly_team'] == 'red' and cfg['target_team'] == 'blue'
    if asset == "configs/base_target.json":
        assert p[0] > 0 and n[0] < 0
        np.testing.assert_allclose(p, [11.4561, 0., 1.079], atol=1e-12, rtol=0)
    else:
        assert p[0] < 0 and n[0] > 0
        np.testing.assert_allclose(p, [-11.468, .02, 1.0758], atol=1e-12, rtol=0)
    body=ET.SubElement(root.find('worldbody'),'body',pos=' '.join(map(str,p+n*.05)))
    ET.SubElement(body,'freejoint')
    ET.SubElement(body,'geom',name='probe',type='sphere',size='.01',mass='.18')
    m=mujoco.MjModel.from_xml_string(ET.tostring(root,encoding='unicode'));d=mujoco.MjData(m)
    d.qvel[:3]=-n*.08
    touched=False
    for _ in range(400):
        mujoco.mj_step(m,d)
        for contact in d.contact:
            names={m.geom(contact.geom1).name,m.geom(contact.geom2).name}
            if names=={'probe','rm27_base_armor'}: touched=True
        assert np.isfinite(d.qpos).all()
    assert touched
    assert np.dot(d.qpos[:3]-p,n)>0
    assert m.geom_contype[m.geom('rm27_base_marker').id]==0
    assert m.geom_conaffinity[m.geom('rm27_base_marker').id]==0
    assert m.geom_size[m.geom('rm27_base_marker').id, 0] == pytest.approx(radius)
    mujoco.mj_forward(m,d)
    np.testing.assert_allclose(d.site_xpos[m.site('rm27_base_armor_center').id],p)
    np.testing.assert_allclose(d.site_xmat[m.site('rm27_base_armor_center').id].reshape(3,3)[:,2],n,atol=1e-12)
    with pytest.raises(ValueError,match='already present'): add(root,cfg)


def test_rejects_friendly_target():
    cfg=json.loads(Path('configs/base_target.json').read_text())
    cfg['target_team'] = 'red'
    root=ET.fromstring('<mujoco><worldbody/></mujoco>')
    with pytest.raises(ValueError, match='red aircraft'):
        add(root, cfg)
