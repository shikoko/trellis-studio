"""Read-only checks on Blender's final GLB for automatic UniRig jobs."""
import json
import logging

import numpy as np

from creature_verification import node_transforms
from glb_data import accessor, read


def _check_geometry(data, binary):
    nodes = data['nodes']
    skins = data['skins']
    peaks = np.zeros(len(nodes), dtype=float)
    joints = set()
    vertex_count = primitive_count = 0
    worst_sum = 0.
    for node in nodes:
        if 'mesh' not in node:
            continue
        mesh = data['meshes'][node['mesh']]
        skin_id = node.get('skin')
        if type(skin_id) is not int or not 0 <= skin_id < len(skins):
            if any(p.get('mode', 4) in (4, 5, 6) for p in mesh['primitives']):
                raise ValueError('A mesh was exported without its rig.')
            continue
        skin = skins[skin_id]
        ids = skin.get('joints', [])
        if (not ids or any(type(i) is not int or not 0 <= i < len(nodes) for i in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError('The rig has invalid skin joints.')
        joints.update(ids)
        if 'inverseBindMatrices' in skin:
            inverse = accessor(data, binary, skin['inverseBindMatrices'])
            if (inverse.shape != (len(ids), 16) or not np.isfinite(inverse).all()
                    or np.any(np.linalg.det(inverse.reshape(-1, 4, 4)[:, :3, :3]) == 0)):
                raise ValueError('The rig has invalid inverse bind matrices.')
        palette = np.asarray(ids)
        for primitive in mesh['primitives']:
            attrs = primitive['attributes']
            points = accessor(data, binary, attrs['POSITION'])
            if not len(points) or points.shape[1] != 3 or not np.isfinite(points).all():
                raise ValueError('The rig has invalid vertex positions.')
            if 'indices' in primitive:
                indices = accessor(data, binary, primitive['indices'])
                if indices.dtype.kind != 'u' or np.any(indices >= len(points)):
                    raise ValueError('The rig has invalid mesh indices.')
            sets = {key[7:] for key in attrs if key.startswith('JOINTS_')}
            if '0' not in sets or sets != {key[8:] for key in attrs if key.startswith('WEIGHTS_')}:
                raise ValueError('The rig is missing joint assignments or weights.')
            total = np.zeros(len(points))
            for suffix in sets:
                assignment = accessor(data, binary, attrs['JOINTS_' + suffix])
                weights = accessor(data, binary, attrs['WEIGHTS_' + suffix])
                if (assignment.shape != (len(points), 4) or assignment.dtype.kind != 'u'
                        or assignment.dtype.itemsize > 2 or np.any(assignment >= len(ids))):
                    raise ValueError('The rig has an invalid joint index.')
                if (weights.shape != assignment.shape or not np.isfinite(weights).all()
                        or np.any(weights < 0) or np.any(weights > 1.001)):
                    raise ValueError('The rig has invalid skin weights.')
                total += weights.sum(1)
                np.maximum.at(peaks, palette[assignment], weights)
            worst_sum = max(worst_sum, float(np.max(np.abs(total - 1))))
            if worst_sum > .001:
                raise ValueError('The rig contains unweighted vertices or skin weights that do not sum to one.')
            vertex_count += len(points)
            primitive_count += 1
    if not vertex_count:
        raise ValueError('The exported rig has no skinned vertices.')
    report = dict(vertices_checked=vertex_count, primitives_checked=primitive_count,
                  joint_count=len(joints), max_weight_sum_error=worst_sum)
    return joints, peaks, report


def _check_skeleton(data, joints, preview):
    nodes = data['nodes']
    parents, matrix = node_transforms(data)
    # Evaluate first so cycles cannot trap the ancestor search below.
    heads = {i: matrix(i)[:3, 3] for i in joints}
    links = {}
    for i in joints:
        parent = parents.get(i)
        while parent is not None and parent not in joints:
            parent = parents.get(parent)
        links[i] = parent
    if sum(value is None for value in links.values()) != 1:
        raise ValueError('The rig must have a single connected skeleton.')
    if not preview or preview.get('aligned_to_model') is not True:
        return None
    bones = preview['bones']
    by_name = {nodes[i].get('name'): i for i in joints}
    if (len(by_name) != len(joints) or len(bones) != len(joints)
            or set(by_name) != {b['name'] for b in bones}):
        raise ValueError('The exported joints differ from the predicted skeleton.')
    target = np.asarray([b['head'] for b in bones], dtype=float)
    tolerance = max(2e-5, float(np.ptp(target, axis=0).max()) * .003,
                    float(np.abs(target).max()) * 2e-6)
    errors = []
    for bone, position in zip(bones, target):
        index = by_name[bone['name']]
        parent = links[index]
        if bone['parent'] != (nodes[parent]['name'] if parent is not None else None):
            raise ValueError('The exported joint hierarchy differs from the predicted skeleton.')
        errors.append(np.linalg.norm(heads[index] - position))
    if not np.isfinite(errors).all() or max(errors) > tolerance:
        raise ValueError('The exported joint positions differ from the predicted skeleton.')
    return float(max(errors))


def check_automatic(job, result):
    """Return additional result fields without modifying the GLB or the job."""
    data, binary = read(job / 'model.glb')
    preview_path = job / 'rig-preview.json'
    preview = json.loads(preview_path.read_text(encoding='utf-8')) if preview_path.is_file() else None
    joints, peaks, report = _check_geometry(data, binary)
    report['max_joint_error_m'] = _check_skeleton(data, joints, preview)
    mapping = result.get('humanoid_mapping') or {}
    fields = {'rig_verification': report}
    if not mapping:
        from creature_rig_detection import detect_creature_glb
        try:
            family = detect_creature_glb(data)
        except (ValueError, ArithmeticError, np.linalg.LinAlgError) as error:
            # Motion recognition has stricter transform requirements than skinning.
            logging.info('Creature recognition unavailable: %s', error)
        else:
            if family.get('status') == 'detected':
                fields['creature_family'] = family
                fields['animation_warning'] = ''

    # A helper or fingertip can have no direct vertex influences. Warn only
    # about major body parts or widespread gaps, without rejecting the rig.
    strength = {data['nodes'][i].get('name', str(i)): peaks[i] for i in sorted(joints)}
    empty = [name for name, peak in strength.items() if not peak]
    report['unweighted_bones'] = empty
    major = {'head', 'spine', 'arm', 'forearm', 'hand', 'leg', 'shin', 'foot'}
    weak = [role.replace('_', ' ') for role, name in mapping.items()
            if role.split('_')[-1] in major and strength.get(name, 0.) < .02]
    if weak:
        fields['rig_warning'] = 'Check deformation around the ' + ', '.join(weak) + '. Some skin weights are weak or missing.'
    elif len(empty) >= max(2, len(joints) * .15) or len(joints) - len(empty) < 2:
        fields['rig_warning'] = f'{len(empty)} of {len(joints)} bones have no direct vertex weights. Review the rig in pose mode.'
    return fields
