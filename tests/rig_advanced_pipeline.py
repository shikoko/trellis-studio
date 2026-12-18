"""Real Blender retarget and append checks, using installed Quaternius assets."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import copy
import json
import os
import runpy
import shutil
import struct
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from rig_joint_placement import landmark_anchors
from rig_profiles_blender import validate_profile_mapping, verified_landmark_body
from studio_import import validate_glb
import retarget_motions

fixture = runpy.run_path(str(ROOT/'tests'/'rig_profiles_blender.py'))['fixture']
retarget_motions.ROOT = Path(os.environ.get('TRELLIS_ANIMATION_ASSET_ROOT', ROOT))
for recipe in retarget_motions.BY_ID.values():
    if recipe['id'] in ('idle', 'climb_ledge_1m'):
        assert (retarget_motions.ROOT/recipe['source_model']).is_file(), 'Installed Quaternius assets are required.'


def run_worker(job, settings):
    (job/'settings.json').write_text(json.dumps(settings), encoding='utf-8')
    previous = sys.argv
    try:
        sys.argv = [str(ROOT/'standard_animations.py'), '--', str(job)]
        runpy.run_path(str(ROOT/'standard_animations.py'), run_name='__main__')
    finally:
        sys.argv = previous
    return json.loads((job/'result.json').read_text(encoding='utf-8'))


def verified_placement(arm, mapping, options):
    bones = list(arm.data.bones)
    anchors = {}
    landmarks = {}
    for key, index in landmark_anchors([b.name for b in bones], mapping).items():
        bone = bones[index // 2]
        assert index % 2 == 0
        point = arm.matrix_world @ bone.head_local
        anchors[key] = dict(bone=bone.name, endpoint='head', after=list(point))
        landmarks[key] = [point.x / 1.6, point.z / 1.6]
    options.update(landmarks=landmarks, height_m=1.6, offset_m=0.)
    report = dict(applied=True, mapping=mapping, anchors=anchors, landmarks=landmarks,
                  height_m=1.6, offset_m=0., final_rig_verification=dict(passed=True))
    assert verified_landmark_body(arm, options, report) == mapping
    partial = mapping.copy()
    del partial['left_toe']
    assert verified_landmark_body(arm, options, dict(report, mapping=partial)) is None
    stale = copy.deepcopy(report)
    stale['anchors']['left_wrist']['after'][0] += .02
    for invalid in (stale, dict(report, height_m=1.9), dict(report, final_rig_verification=dict(passed=False)),
                    dict(report, mapping=dict(mapping, left_hand=mapping['right_hand'])),
                    dict(report, mapping=dict(mapping, left_toe=mapping['right_toe'], right_toe=mapping['left_toe']))):
        try:
            verified_landmark_body(arm, options, invalid)
        except ValueError:
            continue
        raise AssertionError('Accepted unrelated or inconsistent landmark data')
    return report


def add_existing_names(path, names):
    raw = path.read_bytes()
    length = struct.unpack_from('<I', raw, 12)[0]
    data = json.loads(raw[20:20+length])
    for name in names:
        clip = copy.deepcopy(data['animations'][0])
        clip['name'] = name
        data['animations'].append(clip)
    descriptor = json.dumps(data, ensure_ascii=False).encode()
    descriptor += b' ' * (-len(descriptor)%4)
    tail = raw[20+length:]
    path.write_bytes(struct.pack('<4sIIII', b'glTF', 2, 20+len(descriptor)+len(tail),
                                len(descriptor), 0x4e4f534a)+descriptor+tail)


def narrow_pose(arm, mesh, mapping):
    """Rotate both sleeves and hands down, keeping a narrow shoulder span."""
    for side, sign in (('left', 1), ('right', -1)):
        upper = arm.data.edit_bones[mapping[side+'_arm']]
        shoulder = Vector((sign * .106, 0, 1.33))
        transform = (Matrix.Translation(shoulder) @ Matrix.Rotation(sign * 1.19, 4, 'Y')
                     @ Matrix.Translation(-upper.head))
        upper.parent.tail = shoulder
        for bone in [upper, *upper.children_recursive]:
            bone.head = transform @ bone.head
            bone.tail = transform @ bone.tail
        for vertex in mesh.data.vertices:
            if sign * vertex.co.x > .2:
                vertex.co = transform @ vertex.co


def check_workshop_hands():
    """Whole-arm rotations must not bend the fingers of an assembled hand."""
    from types import SimpleNamespace

    def digit(origin, tip):
        joint = SimpleNamespace(head_local=tip, children=[], length=1.)
        joint = SimpleNamespace(head_local=origin.lerp(tip, .5), children=[joint], length=1.)
        return SimpleNamespace(head_local=origin, children=[joint], length=1.)

    identity = SimpleNamespace(matrix_world=Matrix.Identity(4))
    hand = SimpleNamespace(head_local=Vector())
    turn = Quaternion((.6, .3, -.7), 1.65)
    roots, rotated = [], []
    for i, size in enumerate([.52, .94, 1., .9, .74]):
        base = Vector(((i - 2) * .22, size, -.19 if i == 0 else 0))
        end = base + Vector(((i - 2) * .07, size * .82, -.14))
        roots.append(digit(base, end))
        rotated.append(digit(turn @ base, turn @ end))
    indices = [4, 0, 3, 1, 2]
    fitted = [rotated[i] for i in indices]
    match, frame = retarget_motions.palm_alignment(identity, identity, hand, hand, fitted, roots)
    assert list(match) == indices and abs(frame.dot(turn)) > .99999
    fitted[0].children = []
    assert retarget_motions.palm_alignment(identity, identity, hand, hand, fitted, roots) is None
    finger, parent = 'left_finger_1_0', 'left_hand'
    rest = {finger: Quaternion((1, 0, 0), .3), parent: Quaternion((0, 1, 0), .4)}
    moved = {role: dict(rotation=turn @ q) for role, q in rest.items()}
    assert retarget_motions.finger_rotation(moved, rest, finger, parent, frame).angle < .001
    moved[finger]['rotation'] = turn @ Quaternion((1, 0, 0), 1.4) @ rest[finger]
    bend = retarget_motions.finger_rotation(moved, rest, finger, parent, frame)
    assert .1 < bend.angle <= .158 and bend.axis.dot(turn @ Vector((1, 0, 0))) > .9999
    moved[finger]['rotation'].negate()
    assert abs(bend.dot(retarget_motions.finger_rotation(moved, rest, finger, parent, frame))) > .99999


check_workshop_hands()
with TemporaryDirectory(prefix='trellis-advanced-pipeline-') as temporary:
    folder = Path(temporary)
    for articulated, count, narrow in ((False, 24, False), (True, 54, False), (True, 54, True),
                                       (False, 28, True), (True, 58, True)):
        bends = count in (28, 58)
        case = f'{count}-narrow' if narrow else str(count)
        arm, mesh, mapping, _ = fixture()
        bpy.context.view_layer.objects.active = arm
        bpy.ops.object.mode_set(mode='EDIT')
        arm.data.edit_bones.remove(arm.data.edit_bones['tool_joint'])
        if narrow:
            narrow_pose(arm, mesh, mapping)
        bpy.ops.object.mode_set(mode='OBJECT')
        # Include the character's full height in the mesh bounds used by inference.
        bounds_data = bpy.data.meshes.new('Height fixture')
        points = [(0, 0, 0), (.05, 0, 0), (0, 0, 1.6)]
        faces = [(0, 1, 2)]
        if bends:
            for x in (.12, -.12):
                faces.append(tuple(range(len(points), len(points) + 3)))
                points.extend([(x, .02, .54), (x, -.02, .54), (x, 0, .56)])
        bounds_data.from_pydata(points, [], faces)
        bounds_mesh = bpy.data.objects.new('Height fixture', bounds_data)
        bpy.context.collection.objects.link(bounds_mesh)
        bounds_mesh.parent = arm
        modifier = bounds_mesh.modifiers.new('Skin', 'ARMATURE')
        modifier.object = arm
        bounds_mesh.vertex_groups.new(name=mapping['root']).add([0, 1, 2], 1., 'REPLACE')
        if bends:
            for side, start in [('left', 3), ('right', 6)]:
                bounds_mesh.vertex_groups.new(name=mapping[side+'_shin']).add(list(range(start, start+3)), 1., 'REPLACE')
        source = folder/case
        (source/'rig-work').mkdir(parents=True)
        bpy.ops.export_scene.gltf(filepath=str(source/'rig-work'/'rigged.glb'), export_format='GLB')
        settings = dict(rig_options=dict(profile='advanced', articulated_fingers=articulated),
                        animation_clips=[dict(id='idle', duration=1.)])
        if bends:
            settings['rig_options']['bend_helpers'] = True
        if count == 58:
            report = verified_placement(arm, mapping, settings['rig_options'])
            (source/'rig-work'/'landmarks-report.json').write_text(json.dumps(report), encoding='utf-8')
            # The full set was verified after skinning. Re-identifying the body
            # from an adjusted pelvis can lose otherwise valid shoulder roles.
            with patch('humanoid_mapping.infer_with_warning', side_effect=AssertionError('repeated inference')):
                result = run_worker(source, settings)
            assert all(result['humanoid_mapping'][role] == name for role, name in mapping.items())
        else:
            result = run_worker(source, settings)
        assert len(result['rig_profile'].get('bends', {})) == (4 if bends else 0)
        first = validate_glb(source/'model.glb')
        assert len(first['skins'][0]['joints']) == result['rig_profile']['joint_count'] == count
        assert {clip['name'] for clip in first['animations']} == {'TS_idle_1.0s'}
        names = ['Generated_fixture_'+('long_'*14), 'Generated_'+('\u00e9'*40)]
        add_existing_names(source/'model.glb', names)
        append = folder/(case+'-append')
        (append/'rig-work').mkdir(parents=True)
        shutil.copy2(source/'model.glb', append/'rig-work'/'rigged.glb')
        settings.update(existing_rig_profile=result['rig_profile'],
                        existing_humanoid_mapping=result['humanoid_mapping'],
                        previous_animation_set=result['animation_set'],
                        animation_clips=[dict(id='idle', duration=1.), dict(id='climb_ledge_1m', duration=1.)],
                        regenerate_ids=['climb_ledge_1m'])
        updated = run_worker(append, settings)
        after = validate_glb(append/'model.glb')
        assert {clip['name'] for clip in after['animations']} == {'TS_idle_1.0s', 'TS_climb_ledge_1m_1.0s', *names}
        assert len(after['skins'][0]['joints']) == count
        assert updated['rig_profile'] == result['rig_profile']
        assert updated['humanoid_mapping'] == result['humanoid_mapping']
        assert updated['humanoid_mapping']['head'] == 'head_joint'
        assert set(names) <= {action.get('studio_original_clip_name') for action in bpy.data.actions}
        validate_profile_mapping(next(obj for obj in bpy.context.scene.objects if obj.type=='ARMATURE'),
                                 updated['humanoid_mapping'], 'advanced')
        helpers = {**updated['rig_profile']['twists'], **updated['rig_profile'].get('bends', {})}
        for name in helpers.values():
            node = next(i for i, node in enumerate(after['nodes']) if node.get('name')==name)
            for clip in after['animations']:
                assert any(channel['target']==dict(node=node,path='rotation') for channel in clip['channels'])
        if bends:
            imported = next(obj for obj in bpy.context.scene.objects if obj.type=='ARMATURE')
            rest = {b.name: b.matrix_local.to_quaternion() for b in imported.data.bones}
            weights = set()
            for obj in bpy.context.scene.objects:
                if obj.type != 'MESH' or not obj.vertex_groups:
                    continue
                for vert in obj.data.vertices:
                    active = [g for g in vert.groups if g.weight > 0]
                    assert len(active) <= 4 and abs(sum(g.weight for g in active) - 1.) < 1e-5
                    weights.update(obj.vertex_groups[g.group].name for g in active)
            bends_map = updated['rig_profile']['bends']
            assert set(bends_map.values()) <= weights
            for name in bends_map.values():
                parent = imported.pose.bones[name].parent
                parent.rotation_mode = 'QUATERNION'
                parent.rotation_quaternion = Quaternion((1, 0, 0), 1.4)
            retarget_motions.drive_bend_helpers(imported, updated['humanoid_mapping'], bends_map, rest)
            for name in bends_map.values():
                helper = imported.pose.bones[name]
                basis = rest[helper.parent.name].inverted() @ rest[name]
                motion = helper.parent.rotation_quaternion @ basis @ helper.rotation_quaternion @ basis.inverted()
                assert abs(motion.dot(Quaternion((1, 0, 0), .7))) > 1 - 1e-6
        assert (append/'model.blend').is_file()
        print(f'PASS: Advanced {case}, UAL1 idle, UAL2 traversal, preserved long/UTF-8 clips and helper channels', flush=True)
