"""Small registered geometry fixtures; no aircraft flight or physical rollout."""
from copy import deepcopy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import mujoco
import numpy as np
import pytest

from rm27_contact_physics.model import VehicleEstimate
from rm27_exchange.offline_contracts import Blocked, FrameRegistration
from rm27_exchange.px4_planning_scene import attach_native_scene


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value) if not isinstance(value, str) else value)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fixture(root, *, native=True, plate='fixed', pitched=False, alternate=False, missing=False):
    root.mkdir()
    vertices = '-.02 -.02 -.02 .02 -.02 -.02 -.02 .02 -.02 .02 .02 -.02 -.02 -.02 .02 .02 -.02 .02 -.02 .02 .02 .02 .02 .02'
    plate_xml = ('<geom name="plate" type="box" pos="11 0 1" size=".2 .2 .01"'
                 + (' contype="0" conaffinity="0"' if plate == 'disabled' else '') + '/>')
    other = '<geom name="other_plate" type="box" pos="-11 0 1" size=".2 .2 .01"/>' if alternate else ''
    field = f'''<mujoco><compiler fusestatic="false"/><asset><mesh name="part" vertex="{vertices}"/></asset>
      <worldbody>{plate_xml if plate != 'moving' else ''}
        {other}
        <geom name="rmuc2027_surface_00001" type="box" pos="11 0 .97" size=".2 .2 .02"/>
        <body name="blue_rail_carriage"><joint name="rail" type="slide" axis="0 1 0"/>
          <geom name="lamp" type="sphere" pos="11 0 1.3" size=".02" mass="1"/>
          {plate_xml if plate == 'moving' else ''}
        </body>
        <body name="blue_rail_support"><geom type="box" pos="11 0 .2" size=".02 .02 .02"/></body>
      </worldbody><actuator><position name="drive" joint="rail" kp="1"/></actuator></mujoco>'''
    aircraft = '''<body name="drone"><freejoint name="flight"/>
          <geom name="shell" type="mesh" mesh="part" pos="0 0 .1" mass=".132"/>
          <geom name="pad" type="mesh" mesh="part" mass=".01"/>
        </body>'''
    scene = field.replace(other, '') if alternate else field
    if missing:
        scene = scene.replace(plate_xml, '')
    scene = scene.replace('</worldbody>', aircraft+'</worldbody>')
    scene_sha = save(root/'scene.xml', scene)
    aircraft_sha = save(root/'aircraft.xml', scene)
    field_sha = save(root/'field.xml', field)
    metadata = dict(mass_kg=.142, contact_patches=[dict(name='pad')])
    metadata_sha = save(root/'plant.json', metadata)
    provenance_sha = save(root/'provenance.json', dict(payload_sha256='a'*64))
    registry = dict(plant_metadata='plant.json', provenance='provenance.json', archive_payload_sha256='a'*64,
                    entries=dict(default=dict(path='aircraft.xml', sha256=aircraft_sha, collision_geoms=2)))
    registry_sha = save(root/'aircraft.json', registry)
    mapping = dict(field_sha256=field_sha, armor_surface_center_m=[11., 0., 1.], armor_normal=[0., 0., 1.],
        slope_axis=[1., 0., 0.], across_axis=[0., 1., 0.], contact_region_halfsize_slope_across_m=[.2, .2],
        marker_center_m=[11., 0., 1.3], marker_normal=[-1., 0., 0.],
        registered_contact_geoms=['plate', 'other_plate'] if alternate else ['plate'],
        marker_motion=dict(default_position_m=0., joint='rail', body='blue_rail_carriage', actuator='drive'))
    mapping_sha = save(root/'target.json', mapping)
    c = np.array([[0., 1., 0.], [1., 0., 0.], [0., 0., -1.]])
    start, hover = np.array([.2, .3, .4]), np.array([1.5, 2., 2.])
    registration = dict(saved_to_local_ned_rotation=c.tolist(), hover_goal_ned_m=hover.tolist(),
                         initial_yaw_rad=float(np.pi/2))
    mission = dict(reference=dict(registration=registration))
    mission_sha = save(root/'mission/summary.json', mission)
    local_from_world = np.diag([1., -1., -1.])
    if pitched:
        from scipy.spatial.transform import Rotation
        local_from_world = Rotation.from_euler('x', .1).as_matrix() @ local_from_world
    model = dict(registry=registry, mujoco=mujoco.__version__, scene_sha256=scene_sha,
        source_sha256={str(root/name): value for name, value in (
            ('aircraft.xml', aircraft_sha), ('plant.json', metadata_sha),
            ('provenance.json', provenance_sha), ('aircraft.json', registry_sha))})
    from rm27_sim.integration import native_scene
    selector = Path(native_scene.__file__).resolve()
    model['source_sha256'][str(selector)] = hashlib.sha256(selector.read_bytes()).hexdigest()
    if native:
        model['native_scene'] = dict(field_path=str(root/'field.xml'), source_sha256={str(root/'field.xml'):field_sha},
            target_mapping_sha256=mapping_sha, aircraft_body='drone', aircraft_joint='flight',
            route_bounds_nwu_m=[[8.25, -.55, -.55], [12.45, .55, 2.25]],
            subset_counts=dict(source_geoms=4+int(alternate), retained_geoms=4, crossing_retained=0,
                               outside_removed=int(alternate), hfields_retained=0),
            carriage=dict(position_m=0., joint='rail', body='blue_rail_carriage', actuator='drive'),
            landmark=dict(name='lamp', position_nwu_m=mapping['marker_center_m']),
            frame_registration=dict(rotation_nwu_to_ned=local_from_world.tolist(),
                local_reference_ned_m=[1., 2., 3.], world_reference_nwu_m=[10., 0., 0.]))
    model_sha = save(root/'model.json', model)
    summary = dict(evidence_sha256={'model.json':model_sha, 'mission/summary.json':mission_sha})
    summary_sha = save(root/'summary.json', summary)
    identity = dict(directory=str(root), summary_sha256=summary_sha, model_sha256=model_sha,
                    mission_sha256=mission_sha, scene_sha256=scene_sha)
    frame = FrameRegistration('unit-frame', 'unit-saved', 'unit-local', 'unit-clock', 0, (0., 100.),
        tuple(map(tuple, c)), tuple(hover-c@start), 'FLU', 'COM')
    vehicle = VehicleEstimate(np.array([.2, .8, 1.]), np.zeros(3), np.eye(3), np.zeros(3), 8.99,
                              'SENSOR_ESTIMATED_SYNTHETIC')
    return dict(capture=dict(directory=str(root), summary=summary, model=model, mission=mission,
                            hashes={'summary.json':summary_sha, 'scene.xml':scene_sha, **summary['evidence_sha256']}),
        provenance=dict(capture_identity=identity, target_registration='NOT_SUPPLIED'), reference_registration=registration,
        candidate_start_position_saved_m=tuple(start), snapshot_frame=frame, metadata=metadata,
        config=dict(front_plate_backing_indices=['00001']), vehicle=vehicle,
        estimate=dict(state_time_s=vehicle.timestamp), parent=object(), held=np.ones(4),
        tracker=SimpleNamespace(normal_feedback_axis=None)), root/'target.json'


def test_same_capture_static_geometry_maps_to_saved_world_without_execution(tmp_path, monkeypatch):
    from rm27_sim.simulation.asm2 import ContactScorer
    context, mapping = fixture(tmp_path/'native')
    before = deepcopy(context['capture'])
    original_provenance = deepcopy(context['provenance'])
    def forbidden(*args):
        raise AssertionError('Scene attachment must not integrate, reset a plant, or score contacts')
    for name in ('mj_step', 'mj_forward', 'mj_integratePos'):
        monkeypatch.setattr(mujoco, name, forbidden)
    monkeypatch.setattr(ContactScorer, 'active', forbidden)
    attached = attach_native_scene(context, mapping_path=mapping)
    np.testing.assert_allclose(attached['observation'].target.position, [.2, .8, .4], atol=1e-14)
    np.testing.assert_allclose(attached['mapping']['marker_center_m'], [.2, .8, .7], atol=1e-14)
    np.testing.assert_allclose(attached['mapping']['slope_axis'], [0., 1., 0.], atol=1e-14)
    np.testing.assert_allclose(attached['mapping']['across_axis'], [-1., 0., 0.], atol=1e-14)
    np.testing.assert_allclose(attached['clearance'].data.geom('plate').xpos, [.2, .8, .4], atol=1e-14)
    assert attached['observation'].vehicle is context['vehicle']
    assert attached['parent'] is context['parent']
    assert attached['observation'].target.timestamp == 8.99
    assert attached['observation'].target.covariance is None
    assert attached['provenance']['scene']['aircraft_truth_used'] is False
    assert attached['provenance']['scene']['physics_steps'] == 0
    assert attached['provenance']['scene']['control_authority'] == 'NOT_ESTABLISHED'
    assert attached['provenance']['target_registration'] == 'SAME_CAPTURE_NATIVE_STATIC_MAP'
    assert attached['clearance'].static_context['scene_joint_qpos'] == (('rail', 0, (0.,)),)
    assert context['capture'] == before and context['provenance'] == original_provenance
    assert context['tracker'].normal_feedback_axis is None


def test_opposite_field_plate_excluded_only_by_original_region_proof(tmp_path):
    context, mapping = fixture(tmp_path/'native', alternate=True)
    attached = attach_native_scene(context, mapping_path=mapping)
    proof = attached['provenance']['scene']['registered_target_subset']
    assert proof['original_registered_contact_geoms'] == ['plate', 'other_plate']
    assert attached['mapping']['registered_contact_geoms'] == ['plate']
    assert json.loads(mapping.read_text())['registered_contact_geoms'] == ['plate', 'other_plate']
    assert proof['excluded_registered_contact_geoms']['other_plate']['source_side'] == 'NEGATIVE_X'
    np.testing.assert_allclose(proof['excluded_registered_contact_geoms']['other_plate']['world_bounds_m'],
                               [[-11.2, -.2, .99], [-10.8, .2, 1.01]])


@pytest.mark.parametrize('case', ['flat', 'mixed', 'mapping', 'frame', 'disabled', 'moving', 'gravity', 'missing'])
def test_scene_attachment_rejects_missing_or_mixed_registration(tmp_path, case):
    context, mapping = fixture(tmp_path/'source', native=case != 'flat',
        plate=case if case in ('disabled', 'moving') else 'fixed', pitched=case == 'gravity', missing=case == 'missing')
    if case == 'mixed':
        other, _ = fixture(tmp_path/'other')
        context['capture'] = other['capture']
    elif case == 'mapping':
        mapping.write_text(mapping.read_text()+' ')
    elif case == 'frame':
        context['snapshot_frame'] = replace(context['snapshot_frame'], translation_ned_m=(0., 0., 0.))
    with pytest.raises(Blocked):
        attach_native_scene(context, mapping_path=mapping)
