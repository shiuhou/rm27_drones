"""Bind one PX4 capture's native scene to its passive saved-reference context.

Only static geometry is compiled. Aircraft truth, physics integration, contact
authority and future carriage motion are not inputs or claims of this adapter.
"""
from copy import deepcopy
from hashlib import file_digest
from pathlib import Path
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import mujoco
import numpy as np
from scipy.spatial.transform import Rotation

from .handover import Blocked, _require
from .offline_contracts import _array, _rotation
from .validation import read_json


def _verified(path, expected):
    path = Path(path).resolve()
    try:
        with path.open('rb') as stream:
            actual = file_digest(stream, 'sha256').hexdigest()
    except OSError as exc:
        raise Blocked('missing native planning input: ' + str(path)) from exc
    _require(actual == expected, 'changed native planning input: ' + str(path))
    return path


def _fixed_collision(model, name):
    geom = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, name)
    _require(geom >= 0 and bool(model.geom_contype[geom] | model.geom_conaffinity[geom]),
             'missing or disabled registered contact plate geometry: ' + name)
    body = int(model.geom_bodyid[geom])
    while body:
        _require(model.body_jntnum[body] == 0 and model.body_mocapid[body] < 0,
                 'registered contact plate must be fixed: ' + name)
        body = int(model.body_parentid[body])
    return geom


def _named_geometry(root, names):
    """Read registered source poses, without selecting or altering geometry."""
    from rm27_sim.integration.field_subset import _pose

    found = {}
    pending = [(root.find('worldbody'), np.zeros(3), np.eye(3), True)]
    while pending:
        parent, position, rotation, fixed = pending.pop()
        for node in parent:
            if node.tag == 'body':
                p, r = _pose(node)
                stationary = (fixed and node.find('joint') is None and node.find('freejoint') is None
                              and node.get('mocap', 'false') == 'false')
                pending.append((node, position+rotation@p, rotation@r, stationary))
            elif node.tag == 'geom' and node.get('name') in names:
                p, r = _pose(node)
                _require(node.get('name') not in found, 'duplicate registered source geometry')
                found[node.get('name')] = (node, position+rotation@p, rotation@r, fixed)
    return found


def verify_native_target_subset(recorded, scene, model, *, mapping_path, backing_indices):
    """Prove the captured corridor retained its registered target geometry.

    The global map also lists the opposite field's fixed plate. Only the owning
    Sim selector may justify those omissions; a missing in-corridor surface is
    still an error. This static proof also serves captures without a flight state.
    ``scene`` and ``model`` must be the caller's verified captured XML and model.
    """
    from rm27_sim.integration import field, field_subset, native_scene

    native = recorded['native_scene']
    mapping_path = _verified(mapping_path, native['target_mapping_sha256'])
    mapping = read_json(mapping_path)
    sources = native['source_sha256']
    for path, expected in sources.items():
        _verified(path, expected)
    field_path = Path(native['field_path']).resolve()
    _require(sources.get(str(field_path)) == mapping['field_sha256'],
             'target mapping belongs to another field')
    selector_path = Path(native_scene.__file__).resolve()
    selector_sha = recorded['source_sha256'].get(str(selector_path))
    _require(selector_sha is not None, 'captured native selector identity is missing')
    _verified(selector_path, selector_sha)
    helpers = {}
    for module in (field, field_subset):
        path = Path(module.__file__).resolve()
        with path.open('rb') as stream:
            actual = file_digest(stream, 'sha256').hexdigest()
        expected = recorded['source_sha256'].get(str(path))
        _require(expected is None or actual == expected, 'changed captured field helper: ' + str(path))
        helpers[str(path)] = dict(sha256=actual, captured=expected is not None)
    source = field.expanded_root(field_path)
    bounds = _array(native['route_bounds_nwu_m'], (2, 3))
    selected, counts, retained_bounds = native_scene._select_region(source, bounds, native_scene.WHOLE_BODIES)
    _require(counts == native['subset_counts'], 'captured native region differs from original selection')
    registered = set(mapping['registered_contact_geoms'])
    backing = {f'rmuc2027_surface_{index}' for index in backing_indices}
    names = registered | backing
    original = _named_geometry(source, names)
    chosen = _named_geometry(selected, names)
    captured = _named_geometry(scene, names)
    _require(registered and set(original) == names, 'registered plate missing from original field')
    active = registered & chosen.keys()
    _require(active and backing <= chosen.keys() and set(captured) == active | backing,
             'captured scene is missing or adds registered in-corridor plate geometry')
    for name in active | backing:
        expected, position, rotation, fixed = original[name]
        actual, actual_position, actual_rotation, actual_fixed = captured[name]
        _require(fixed and actual_fixed and expected.attrib == actual.attrib
                 and np.allclose(position, actual_position, rtol=0., atol=1e-12)
                 and np.allclose(rotation, actual_rotation, rtol=0., atol=1e-12),
                 'captured plate geometry differs from fixed original source: ' + name)
        _fixed_collision(model, name)
    meshes = {node.get('name'): node for node in source.findall('asset/mesh')}
    excluded = {}
    for name in sorted(registered-active):
        node, position, rotation, fixed = original[name]
        _require(fixed, 'omitted registered plate is not fixed: ' + name)
        if node.get('type') == 'mesh':
            points = native_scene._source_vertices(meshes[node.get('mesh')])
        else:
            _require(node.get('type') == 'box', 'unsupported omitted registered plate geometry')
            points = native_scene._CORNERS * _array(np.fromstring(node.get('size', ''), sep=' '), (3,))
        points = points @ rotation.T + position
        low, high = points.min(axis=0), points.max(axis=0)
        _require(not native_scene._intersects(low, high, bounds),
                 'omitted registered plate intersects captured corridor: ' + name)
        excluded[name] = dict(world_bounds_m=[low.tolist(), high.tolist()],
            source_side=('NEGATIVE_X' if high[0] < 0. else 'POSITIVE_X' if low[0] > 0. else 'CROSSES_X_ZERO'),
            reason='ORIGINAL_REGISTERED_GEOMETRY_OUTSIDE_CAPTURED_CORRIDOR')
    center = _array(mapping['armor_surface_center_m'], (3,))
    slope, across = (_array(mapping[key], (3,)) for key in ('slope_axis', 'across_axis'))
    halfwidth = _array(mapping['contact_region_halfsize_slope_across_m'], (2,))
    corners = np.asarray([center+s*halfwidth[0]*slope+a*halfwidth[1]*across
                          for s in (-1, 1) for a in (-1, 1)])
    _require(np.all(halfwidth > 0.) and np.all(corners >= bounds[0]) and np.all(corners <= bounds[1]),
             'central contact footprint lies outside captured corridor')
    active_mapping = deepcopy(mapping)
    active_mapping['registered_contact_geoms'] = [name for name in mapping['registered_contact_geoms'] if name in active]
    proof = dict(original_mapping_sha256=native['target_mapping_sha256'],
        original_registered_contact_geoms=mapping['registered_contact_geoms'],
        active_registered_contact_geoms=active_mapping['registered_contact_geoms'], backing_geoms=sorted(backing),
        excluded_registered_contact_geoms=excluded, source_sha256=sources,
        selector=dict(path=str(selector_path), sha256=selector_sha, captured=True, helpers=helpers),
        route_bounds_nwu_m=bounds.tolist(), whole_bodies=list(native_scene.WHOLE_BODIES),
        reproduced_subset_counts=counts, central_contact_footprint_corners_nwu_m=corners.tolist(),
        retained_plate_bounds_nwu_m={name: [low.tolist(), high.tolist()]
                                    for name, (low, high) in retained_bounds.items() if name in active | backing})
    return active_mapping, proof


def attach_native_scene(context, *, mapping_path):
    """Return a new passive context with this capture's registered static target.

    The original context, raw capture and parent polynomial are retained. A fixed
    zero carriage command supplies a declared static map pose, not measured scene
    motion. The caller still owns the eventual search and all execution gates.
    """
    from rm27_contact_physics.model import TargetState
    from rm27_non_rl.asm2_contact_control import Observation
    from rm27_non_rl.geometry import _compiled_contact_geometry
    from rm27_sim.simulation.asm2 import ContactScorer
    from rm27_sim.simulation.clearance import SceneClearance

    capture = context['capture']
    directory = Path(capture['directory']).resolve()
    hashes = capture['hashes']
    identity = dict(directory=str(directory), summary_sha256=hashes['summary.json'],
        model_sha256=hashes['model.json'], mission_sha256=hashes['mission/summary.json'],
        scene_sha256=hashes['scene.xml'])
    _require(context['provenance'].get('capture_identity') == identity,
             'planning state and scene belong to different captures')
    for filename, key in (('summary.json', 'summary'), ('model.json', 'model'),
                          ('mission/summary.json', 'mission')):
        original = read_json(_verified(directory/filename, hashes[filename]))
        _require(original == capture[key], 'capture metadata differs from original: ' + filename)
    recorded, summary, mission = capture['model'], capture['summary'], capture['mission']
    native = recorded.get('native_scene')
    _require(isinstance(native, dict), 'capture has no native target scene; flat scenes cannot acquire a target')
    _require(all(summary['evidence_sha256'][name] == hashes[name]
                 for name in ('model.json', 'mission/summary.json'))
             and recorded['scene_sha256'] == hashes['scene.xml'], 'capture scene/evidence identity mismatch')
    scene_path = _verified(directory/'scene.xml', hashes['scene.xml'])
    registration = context['reference_registration']
    _require(mission.get('reference', {}).get('registration') == registration,
             'saved-reference registration does not belong to native capture')
    mapping_path = _verified(mapping_path, native['target_mapping_sha256'])
    mapping = read_json(mapping_path)
    sources = {}
    for manifest in (recorded['source_sha256'], native['source_sha256']):
        _require(isinstance(manifest, dict) and bool(manifest), 'missing original source/asset manifest')
        for name, expected in manifest.items():
            path = str(Path(name).resolve())
            _require(path not in sources or sources[path] == expected, 'conflicting source manifests')
            sources[path] = expected
    for path, expected in sources.items():
        _verified(path, expected)
    field = str(Path(native['field_path']).resolve())
    _require(sources.get(field) == mapping['field_sha256'], 'target mapping belongs to another field')
    scene = ET.parse(scene_path).getroot()
    _require(not scene.findall('.//include'), 'native scene must contain its recorded expanded geometry')
    compiler = scene.find('compiler')
    for asset in scene.findall('asset/*'):
        if asset.get('file'):
            kind = 'meshdir' if asset.tag == 'mesh' else 'texturedir' if asset.tag == 'texture' else 'assetdir'
            subdir = compiler.get(kind, compiler.get('assetdir', '')) if compiler is not None else ''
            path = str((scene_path.parent/subdir/asset.get('file')).resolve())
            _require(path in sources, 'scene asset absent from original manifest: ' + path)
    registry = recorded['registry']
    metadata_paths = [Path(path) for path in sources if path.endswith('/'+registry['plant_metadata'])]
    _require(len(metadata_paths) == 1 and read_json(metadata_paths[0]) == context['metadata'],
             'planner aircraft metadata differs from captured model')
    asset_root = metadata_paths[0].parents[len(Path(registry['plant_metadata']).parts)-1]
    provenance_path = str((asset_root/registry['provenance']).resolve())
    aircraft_path = str((asset_root/registry['entries']['default']['path']).resolve())
    _require(provenance_path in sources and sources.get(aircraft_path) == registry['entries']['default']['sha256'],
             'captured aircraft source/provenance registration is incomplete')
    aircraft_provenance = read_json(provenance_path)
    _require(aircraft_provenance['payload_sha256'] == registry['archive_payload_sha256'],
             'captured aircraft payload identity mismatch')

    frame = native['frame_registration']
    local_from_world = _rotation(frame['rotation_nwu_to_ned'])
    local_origin = _array(frame['local_reference_ned_m'], (3,))
    world_origin = _array(frame['world_reference_nwu_m'], (3,))
    local_from_saved = _rotation(registration['saved_to_local_ned_rotation'])
    start = _array(context['candidate_start_position_saved_m'], (3,))
    hover = _array(registration['hover_goal_ned_m'], (3,))
    yaw = registration.get('initial_yaw_rad')
    if yaw is not None:
        _require(np.isfinite(yaw) and np.allclose(local_from_saved,
            Rotation.from_euler('z', yaw).as_matrix() @ np.diag([1., -1., -1.]), rtol=0., atol=1e-12),
            'saved world differs from original yaw registration')
    snapshot_frame = context['snapshot_frame']
    _require(snapshot_frame.source_body == 'FLU' and snapshot_frame.body_origin == 'COM'
             and np.allclose(snapshot_frame.rotation_ned_native, local_from_saved, rtol=0., atol=1e-12)
             and np.allclose(snapshot_frame.translation_ned_m, hover-local_from_saved@start, rtol=0., atol=1e-12),
             'native scene and original Snapshot use different saved/local registrations')
    rotation = local_from_saved.T @ local_from_world
    translation = start + local_from_saved.T @ (local_origin-local_from_world@world_origin-hover)
    _require(np.allclose(rotation @ [0., 0., 1.], [0., 0., 1.], rtol=0., atol=1e-9),
             'native-to-saved registration must preserve the planner gravity axis')
    _require(recorded['mujoco'] == mujoco.__version__, 'captured MuJoCo version unavailable')
    model = mujoco.MjModel.from_xml_path(str(scene_path))
    body = model.body(native['aircraft_body']).id
    aircraft_joint = model.joint(native['aircraft_joint']).id
    carriage = native['carriage']
    rail = model.joint(carriage['joint']).id
    _require(carriage['position_m'] == 0. and mapping['marker_motion']['default_position_m'] == 0.
             and carriage['joint'] == mapping['marker_motion']['joint']
             and carriage['body'] == mapping['marker_motion']['body']
             and carriage['actuator'] == mapping['marker_motion']['actuator'],
             'only the captured declared zero-carriage static map is supported')
    _require(model.jnt_type[rail] == mujoco.mjtJoint.mjJNT_SLIDE
             and model.jnt_bodyid[rail] == model.body(carriage['body']).id
             and model.actuator_trnid[model.actuator(carriage['actuator']).id, 0] == rail
             and model.jnt_type[aircraft_joint] == mujoco.mjtJoint.mjJNT_FREE
             and model.jnt_bodyid[aircraft_joint] == body
             and set(range(model.njnt)) == {aircraft_joint, rail} and model.nmocap == 0,
             'unregistered aircraft or moving scene degrees of freedom')
    enabled = (model.geom_contype | model.geom_conaffinity) != 0
    colliders = (model.geom_bodyid == body) & enabled
    _require(np.isclose(model.body_mass[body], context['metadata']['mass_kg'], rtol=0., atol=1e-12)
             and int(np.count_nonzero(colliders)) == registry['entries']['default']['collision_geoms'],
             'compiled aircraft differs from registered planning model')
    mapping, subset_proof = verify_native_target_subset(recorded, scene, model, mapping_path=mapping_path,
        backing_indices=context['config']['front_plate_backing_indices'])
    plate_names = set(mapping['registered_contact_geoms']) | set(subset_proof['backing_geoms'])
    plate_ids = {_fixed_collision(model, name) for name in plate_names}
    landmark = native['landmark']
    _require(landmark['name'] not in plate_names
             and mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, landmark['name']) >= 0
             and np.allclose(landmark['position_nwu_m'], mapping['marker_center_m'], rtol=0., atol=1e-12),
             'lamp identity is missing or mixed with the contact plate')
    for patch in context['metadata']['contact_patches']:
        geom = model.geom(patch['name']).id
        _require(colliders[geom], 'contact patch is not an enabled aircraft collider')
    for geom in plate_ids:
        _require(np.any((model.geom_contype[geom] & model.geom_conaffinity[colliders]) |
                        (model.geom_conaffinity[geom] & model.geom_contype[colliders])),
                 'registered plate cannot collide with this aircraft')
    mapped = deepcopy(mapping)
    for key in ('armor_surface_center_m', 'marker_center_m'):
        mapped[key] = (rotation @ _array(mapping[key], (3,)) + translation).tolist()
    for key in ('armor_normal', 'slope_axis', 'across_axis', 'marker_normal'):
        mapped[key] = (rotation @ _array(mapping[key], (3,))).tolist()
    plant = SimpleNamespace(model=model, body=body)
    scorer = ContactScorer(plant, mapped, deepcopy(context['metadata']), context['config'])
    geometry = _compiled_contact_geometry(plant, scorer)
    static_data = mujoco.MjData(model)
    static_data.qpos[int(model.jnt_qposadr[rail])] = carriage['position_m']
    clearance = SceneClearance(model, [model.geom(g).name for g in scorer.patch_ids], plate_names,
        aircraft_body=body, static_scene_data=static_data, query_world_from_source=(rotation, translation))
    vehicle = context['vehicle']
    _require(vehicle.timestamp == context['estimate']['state_time_s'], 'planning state clock mismatch')
    normal = np.asarray(mapped['armor_normal'])
    normal = normal / np.linalg.norm(normal)
    target = TargetState(np.asarray(mapped['armor_surface_center_m']), normal, None,
                         vehicle.timestamp, confidence=1., source='REGISTERED_STATIC_MAP')
    tracker = deepcopy(context['tracker'])
    tracker.normal_feedback_axis = normal.copy()
    provenance = deepcopy(context['provenance'])
    provenance['target_registration'] = 'SAME_CAPTURE_NATIVE_STATIC_MAP'
    provenance['scene'] = dict(
        capture_identity=identity, mapping_path=str(mapping_path), mapping_sha256=native['target_mapping_sha256'],
        source_sha256=sources, static_context=dict(clearance.static_context),
        registered_target_subset=subset_proof,
        plate_geometry=sorted(plate_names), lamp_geometry=landmark['name'],
        target_source='REGISTERED_STATIC_MAP', covariance='UNKNOWN_NOT_ZERO',
        confidence_semantics='MAP_AVAILABILITY_ONLY_NOT_MEASURED_ACCURACY',
        carriage_pose='DECLARED_ZERO_COMMAND_FROZEN_MAP_NOT_MEASURED_MOTION',
        aircraft_truth_used=False, physics_steps=0, control_authority='NOT_ESTABLISHED')
    return dict(context, mapping=mapped, observation=Observation(vehicle, target),
                geometry=geometry, clearance=clearance, tracker=tracker, provenance=provenance)
