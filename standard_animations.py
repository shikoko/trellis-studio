"""Authored humanoid library retargeting in a private Blender process.

Geometric bone mapping is deliberately conservative. A non-humanoid keeps its
UniRig skeleton, without attaching inappropriate walk/run/crouch clips.
"""
from pathlib import Path
import bpy, json, math, sys
from mathutils import Vector, Quaternion
sys.path.insert(0,str(Path(__file__).resolve().parent))
from humanoid_mapping import infer_with_warning
from retarget_motions import author as author_natural_motions
from studio_import import blender_animation_source, rewrite_animation_names

def export_result(job, arm, meshes, preserved_names, result, *, save_blender=True):
    # Restore native vertices before each GLB export to avoid accumulating
    # bind-pose roundoff with every added motion.
    native = job / 'requad-source.blend'
    if native.is_file():
        from requad_restore import restore_quads
        result['quads'] = restore_quads(bpy.context.scene, native)
    bpy.ops.object.select_all(action='DESELECT')
    for obj in [arm, *meshes]:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = arm
    output = job / 'model.glb'
    args = dict(filepath=str(output), export_format='GLB', use_selection=True,
                export_animations=True, export_skins=True, export_animation_mode='ACTIONS',
                export_force_sampling=True, export_frame_range=False,
                export_anim_single_armature=True, export_rest_position_armature=True,
                export_yup=True)
    supported = bpy.ops.export_scene.gltf.get_rna_type().properties.keys()
    if 'FINISHED' not in bpy.ops.export_scene.gltf(**{k:v for k,v in args.items() if k in supported}):
        raise ValueError('Exporting the animated model failed.')
    rewrite_animation_names(output, output, preserved_names)
    for action in bpy.data.actions:
        if action.name in preserved_names:
            action['studio_original_clip_name'] = preserved_names[action.name]
    if save_blender:
        bpy.ops.file.pack_all()
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(job / 'model.blend'))
    (job / 'result.json').write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
    print('ANIMATION_SET', json.dumps(result, ensure_ascii=False), flush=True)


job=Path(sys.argv[sys.argv.index('--')+1]);work=job/'rig-work'
settings=json.loads((job/'settings.json').read_text(encoding='utf-8'))
options = settings.get('rig_options') or {}
creature = options.get('mode') == 'creature'
bpy.ops.wm.read_factory_settings(use_empty=True)
import_source = work/'blender-input.glb'
preserved_names = blender_animation_source(work/'rigged.glb', import_source)
import_args = dict(filepath=str(import_source))
if creature and 'disable_bone_shape' in bpy.ops.import_scene.gltf.get_rna_type().properties.keys():
    import_args['disable_bone_shape'] = True
bpy.ops.import_scene.gltf(**import_args)
scene=bpy.context.scene;scene.render.fps=24;scene.frame_start=0
arms=[o for o in scene.objects if o.type=='ARMATURE']
if len(arms)!=1: raise ValueError('This tool requires one skeleton per model.')
arm=arms[0];bones=list(arm.data.bones)
meshes=[o for o in scene.objects if o.type=='MESH']
arm.data.pose_position='REST';bpy.context.view_layer.update()
if creature:
    display_shapes = {bone.custom_shape for bone in arm.pose.bones if bone.custom_shape}
    for obj in display_shapes.intersection(meshes):
        meshes.remove(obj)
        bpy.data.objects.remove(obj, do_unlink=True)
else:
    for obj in list(meshes):
        if obj.name.startswith('Icosphere') and len(obj.data.vertices)==42 and not any(m.type=='ARMATURE' for m in obj.modifiers):
            meshes.remove(obj);bpy.data.objects.remove(obj,do_unlink=True)
if not meshes:
    raise ValueError('The rig contains no skinned mesh.')
points=[o.matrix_world@Vector(c) for o in meshes for c in o.bound_box]
low=Vector(tuple(min(p[i] for p in points) for i in range(3)))
high=Vector(tuple(max(p[i] for p in points) for i in range(3)));height=high.z-low.z
arm.data.pose_position='POSE';bpy.context.view_layer.update()
if height<=0 and not creature: raise ValueError('The character height is invalid.')
if creature:
    from creature_motion import author_creature_motion
    from creature_rig import GLB_CREATURE_MOTIONS

    recipe = json.loads((job / 'creature-edit.json').read_text(encoding='utf-8'))
    fit_motion_after_skin = recipe['motion'] in GLB_CREATURE_MOTIONS
    if fit_motion_after_skin:
        recipe = dict(recipe, motion='none')
    clips, motion = author_creature_motion(scene, arm, recipe)
    result = dict(
        bones=len(arm.data.bones), vertices=sum(len(o.data.vertices) for o in meshes),
        triangles=sum(len(p.vertices)-2 for o in meshes for p in o.data.polygons),
        height_m=height, animation_set=clips, humanoid_mapping={},
        animation_warning=motion['warning'], creature_motion=motion, rigged=True,
        limitations='Procedural creature motion previews. Review deformation and contacts for the intended animation.',
    )
    export_result(job, arm, meshes, preserved_names, result, save_blender=not fit_motion_after_skin)
    sys.exit(0)

world={b.name:(arm.matrix_world@b.head_local,arm.matrix_world@b.tail_local) for b in bones}
profile = settings.get('existing_rig_profile')
if profile is not None:
    from rig_profiles_blender import validate_profile_mapping
    if not isinstance(profile, dict) or profile.get('profile') != 'advanced':
        raise ValueError('The stored rig profile is unsupported.')
    mapping = validate_profile_mapping(arm, settings.get('existing_humanoid_mapping'), profile['profile'])
    twists = {side: mapping[side + '_forearm_twist'] for side in ('left', 'right')}
    if (profile.get('joint_count') != len(mapping) or profile.get('twists') != twists
            or type(profile.get('articulated_fingers')) is not bool
            or profile['articulated_fingers'] != ('left_finger_0_0' in mapping)
            or profile.get('bends', {}) != {k: v for k, v in mapping.items() if k.endswith('_bend')}
            or profile.get('max_influences') != 4):
        raise ValueError('The stored rig profile does not match the model skeleton.')
    warning = ''
elif options.get('profile', 'auto') != 'auto':
    from rig_profiles_blender import apply_profile, verified_landmark_body
    try:
        mapping = None
        report_path = work / 'landmarks-report.json'
        if options.get('landmarks') and report_path.is_file():
            report = json.loads(report_path.read_text(encoding='utf-8'))
            mapping = verified_landmark_body(arm, options, report)
        if mapping is None:
            mapping, _ = infer_with_warning(arm, low, high)
        mapping, profile = apply_profile(arm, meshes, mapping, options['profile'],
                                         options.get('articulated_fingers', False), bend_helpers=options.get('bend_helpers', False))
    except ValueError as error:
        (work/'rig-profile-error.json').write_text(json.dumps({'message': str(error)}), encoding='utf-8')
        raise
    warning = ''
else:
    mapping, warning = infer_with_warning(arm, low, high)
    if not mapping:
        from stylized_humanoid import infer_blender
        mapping = infer_blender(arm, low, high)
        if mapping:
            warning = ''

rest={p.name:(p.location.copy(),p.rotation_quaternion.copy(),p.scale.copy()) for p in arm.pose.bones}
for p in arm.pose.bones:p.rotation_mode='QUATERNION'
def reset():
    for p in arm.pose.bones:p.location=Vector();p.rotation_quaternion=Quaternion();p.scale=Vector((1,1,1))
def rotate(name,axis,degrees):
    p=arm.pose.bones[name];basis=arm.matrix_world.to_3x3()@p.bone.matrix_local.to_3x3()
    return Quaternion((basis.inverted()@Vector(axis)).normalized(),math.radians(degrees))
def apply(name,axis,degrees):arm.pose.bones[name].rotation_quaternion=rotate(name,axis,degrees)@arm.pose.bones[name].rotation_quaternion
def drop_arm(name,sign):
    b=arm.data.bones[name];h,t=world[name];direction=(t-h).normalized()
    target=Vector((sign*.22,0,-.98)).normalized();q=direction.rotation_difference(target)
    basis=(arm.matrix_world.to_3x3()@b.matrix_local.to_3x3()).to_quaternion()
    arm.pose.bones[name].rotation_quaternion=basis.inverted()@q@basis

requests=settings.get('animation_clips',[])
if 'regenerate_ids' in settings:requests=[r for r in requests if r['id'] in settings['regenerate_ids']]
authored=[]
if mapping and requests:
    authored=author_natural_motions(scene,arm,mapping,requests,height,profile=profile,
                                   workshop_hands=settings.get('workshop_hands', ()))
elif not mapping:
    warning+=' Humanoid joints could not be identified confidently.'
if 'previous_animation_set' in settings:
    replaced={r['id'] for r in requests};authored=[r for r in settings['previous_animation_set'] if r['id'] not in replaced]+authored
result=dict(bones=len(arm.data.bones),vertices=sum(len(o.data.vertices) for o in meshes),triangles=sum(len(p.vertices)-2 for o in meshes for p in o.data.polygons),
            height_m=height,animation_set=authored,humanoid_mapping=mapping,animation_warning=warning,
            limitations='Authored humanoid motions retargeted to this rig. Review contacts, proportions, clothing and transitions on each character.',rigged=True)
if profile is not None:
    result['rig_profile'] = profile
    result['rig_skipped_clips'] = settings.get('rig_skipped_clips', [])
export_result(job, arm, meshes, preserved_names, result)
