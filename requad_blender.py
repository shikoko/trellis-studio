"""ReQuad 0.11.3 worker for a private TRELLIS Workshop preparation job.

Run with Blender --background --factory-startup --disable-autoexec
--python-exit-code 1 --python requad_blender.py -- JOB
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import importlib.util
import json
import shutil
import sys
import time

import bmesh
import bpy
import numpy as np
from mathutils import Matrix

ROOT = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
from studio_import import validate_glb
from requad_runtime import extension_directory, engine_paths, record_native


def bounds(mesh):
    points = np.empty((len(mesh.vertices), 3), dtype=np.float32)
    mesh.vertices.foreach_get('co', points.ravel())
    if not len(points) or not np.isfinite(points).all() or np.ptp(points, axis=0).max() <= 0:
        raise ValueError('ReQuad needs finite mesh coordinates with nonzero dimensions.')
    return np.array([points.min(axis=0), points.max(axis=0)], dtype=np.float64)


def activate(obj):
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def source_mesh(path, clean_shells=True):
    data = validate_glb(path)
    if data.get('skins') or data.get('animations') or any(
            p.get('targets') for m in data['meshes'] for p in m['primitives']):
        raise ValueError('ReQuad needs a static mesh without a skeleton, animation or morph targets. Use the original before rigging.')
    if 'FINISHED' not in bpy.ops.import_scene.gltf(filepath=str(path), merge_vertices=False):
        raise RuntimeError('Blender could not import the source GLB.')
    bpy.context.view_layer.update()
    scene = bpy.context.scene
    if any(o.type == 'ARMATURE' for o in scene.objects):
        raise ValueError('Choose an unrigged source model.')
    meshes = [o for o in scene.objects if o.type == 'MESH' and o.data.polygons]
    if not meshes:
        raise ValueError('The source has no mesh faces.')
    # Snapshot all transforms before detaching children. Bake into one world-space
    # surface so the native quad mesh and GLB use identical coordinates.
    transforms = [ob.matrix_world.copy() for ob in meshes]
    for obj, transform in zip(meshes, transforms):
        if obj.data.users > 1:
            obj.data = obj.data.copy()
        obj.parent = None
        obj.matrix_world = Matrix.Identity(4)
        obj.data.transform(transform)
        if transform.to_3x3().determinant() < 0:
            obj.data.flip_normals()
    src = meshes[0]
    activate(src)
    if len(meshes) > 1:
        for obj in meshes:
            obj.select_set(True)
        if 'FINISHED' not in bpy.ops.object.join():
            raise RuntimeError('Blender could not join the source surfaces.')
    for obj in list(scene.objects):
        if obj != src:
            bpy.data.objects.remove(obj, do_unlink=True)
    mesh = src.data
    source_triangles = len(mesh.loops) - 2 * len(mesh.polygons)
    source_vertices = len(mesh.vertices)
    limits = bounds(mesh)
    tolerance = float((limits[1] - limits[0]).max()) * 1e-7
    # GLB splits vertices at UV/normal/material seams. Welding via BMesh keeps
    # the distinct UVs on each face corner instead of crossing atlas islands.
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=tolerance)
        loose = [v for v in bm.verts if not v.link_faces]
        if loose:
            bmesh.ops.delete(bm, geom=loose, context='VERTS')
        if not bm.faces:
            raise ValueError('The input has no usable faces after seam welding.')
        welded = source_vertices - len(bm.verts)
        removed = 0
        if clean_shells:
            from requad_shell import strip_inner_shell
            removed = strip_inner_shell(bm)
        bm.to_mesh(mesh)
    finally:
        bm.free()
    mesh.update()
    bpy.context.view_layer.update()
    print(f'ReQuad source: {source_triangles} triangles, {source_vertices} vertices, '
          f'{len(mesh.vertices)} after welding.', flush=True)
    return src, dict(source_vertices=source_vertices, source_triangles=source_triangles,
                     welded_vertices=welded, removed_inner_triangles=removed)


def remesh(src, target, scratch, *, paint_density=False):
    # The upstream engine normally uses Blender's persistent extension storage.
    # Its custom-engine mode can use the installed binaries without writing to
    # the user's Blender profile or installing an add-on in the running editor.
    directory = extension_directory()
    spec = importlib.util.spec_from_file_location('requad', directory / '__init__.py')
    requad = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = requad
    spec.loader.exec_module(requad)
    # Use a private custom-engine layout. Windows does not require symlink
    # privileges, and multiple jobs never write inside the extension directory.
    binaries = scratch / 'build/Build/bin'
    binaries.mkdir(parents=True)
    for executable in engine_paths(directory):
        shutil.copy2(executable, binaries / executable.name)
    shutil.copytree(directory / 'engine/config', scratch / 'config')
    requad.register()
    entry = bpy.context.preferences.addons.new()
    entry.module = requad.__package__
    try:
        entry.preferences.custom_engine_dir = str(scratch)
        if not requad.resolve_engine(entry.preferences):
            raise RuntimeError('The ReQuad executables are unavailable for this platform.')
        settings = bpy.context.scene.requad
        settings.preset = 'ORGANIC'
        if paint_density:
            settings.use_paint_density = True
        settings.target_count = target
        settings.count_mode = 'QUADS'
        settings.guide_sharp = False
        settings.guide_seams = False
        settings.pre_remesh = True
        settings.keep_materials = True
        settings.transfer_uvs = bool(src.data.uv_layers)
        settings.hide_original = False
        activate(src)
        before = set(bpy.context.scene.objects)
        print(f'ReQuad Organic: targeting {target} quads.', flush=True)
        status = bpy.ops.requad.remesh()
        created = [obj for obj in bpy.context.scene.objects if obj.type == 'MESH' and obj not in before]
        if 'FINISHED' not in status or len(created) != 1 or created[0].data == src.data:
            raise RuntimeError('ReQuad did not return a new quadrangulated surface.')
        return created[0]
    finally:
        bpy.context.preferences.addons.remove(entry)
        requad.unregister()


def repair_seams(src, target):
    """Keep faces crossing a UV cut on the chart nearest their center.

    ReQuad uses nearest-surface interpolation per corner. At an atlas seam
    adjacent corners can land on opposite sides of the image. Only replace
    those outliers using the local UV gradient of the central source triangle.
    """
    source, mesh = src.data, target.data
    if not source.uv_layers or not mesh.uv_layers:
        return 0
    if len(source.loops) != 3 * len(source.polygons):
        return 0

    def attribute(collection, prop, width, dtype=np.float32):
        values = np.empty((len(collection), width), dtype=dtype)
        collection.foreach_get(prop, values.ravel())
        return values

    centers = [src.closest_point_on_mesh(p.center)[3] for p in mesh.polygons]
    if min(centers) < 0:
        return 0
    idx = np.array(centers, dtype=np.int32)
    donor_indices = attribute(source.loops, 'vertex_index', 1, np.int32).reshape(-1, 3)[idx]
    triangles = attribute(source.vertices, 'co', 3)[donor_indices].astype(np.float64)
    inverse = np.linalg.pinv(triangles[:, 1:] - triangles[:, :1], rcond=1e-6)
    points = attribute(mesh.vertices, 'co', 3)[attribute(mesh.loops, 'vertex_index', 1, np.int32).ravel()]
    starts = attribute(mesh.polygons, 'loop_start', 1, np.int32).ravel()
    face = np.repeat(np.arange(len(starts)), np.diff(np.append(starts, len(points))))
    weights = np.einsum('ij,ijk->ik', points - triangles[face, 0], inverse[face])
    repaired = np.zeros(len(starts), dtype=bool)
    for donor, layer in zip(source.uv_layers, mesh.uv_layers):
        original = attribute(donor.uv, 'vector', 2)
        coords = original.reshape(-1, 3, 2)[idx].astype(np.float64)
        projected = coords[face, 0] + np.einsum('ij,ijk->ik', weights, (coords[:, 1:] - coords[:, :1])[face])
        uv = attribute(layer.uv, 'vector', 2)
        span = np.maximum.reduceat(projected, starts) - np.minimum.reduceat(projected, starts)
        error = np.abs(projected - uv)
        outliers = (error > np.maximum(.005, span[face] * 1.4)).any(axis=1)
        if outliers.any():
            uv[outliers] = projected[outliers].clip(original.min(0), original.max(0))
            layer.uv.foreach_set('vector', uv.ravel())
            repaired[face[outliers]] = True
    mesh.update()
    return int(repaired.sum())


def validate_output(obj, src):
    mesh = obj.data
    obj.data.transform(obj.matrix_world)
    obj.matrix_world = Matrix.Identity(4)
    mesh.update()
    if mesh.validate(verbose=True, clean_customdata=False):
        raise ValueError('ReQuad produced invalid mesh data. Try another target count.')
    quads = sum(len(p.vertices) == 4 for p in mesh.polygons)
    if not quads or quads < .8 * len(mesh.polygons):
        raise ValueError('ReQuad failed to produce a predominantly quad mesh. Check for holes or overlapping surfaces.')
    limits, original = bounds(mesh), bounds(src.data)
    if np.max(np.abs(limits - original)) > .10 * (original[1] - original[0]).max():
        raise ValueError('ReQuad changed the model bounds substantially. Check detached pieces or increase the target count.')
    if src.data.materials and list(mesh.materials) != list(src.data.materials):
        raise ValueError('ReQuad did not retain the source material slots.')
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        quality = dict(
            boundary_edges=sum(e.is_boundary for e in bm.edges),
            non_manifold_edges=sum(not e.is_manifold and not e.is_boundary for e in bm.edges),
            valence_four=sum(len(v.link_edges) == 4 for v in bm.verts),
            degenerate_faces=sum(f.calc_area() <= 0 for f in bm.faces))
    finally:
        bm.free()
    if quality['degenerate_faces']:
        raise ValueError('ReQuad produced zero-area faces. Try a different budget or repair the input surface.')
    corrected = repair_seams(src, obj)
    if src.data.uv_layers:
        if not mesh.uv_layers:
            raise ValueError('Could not project the original UVs onto the new surface.')
        for layer in mesh.uv_layers:
            uv = np.empty((len(mesh.loops), 2), dtype=np.float32)
            layer.uv.foreach_get('vector', uv.ravel())
            if not np.isfinite(uv).all() or not np.any(np.ptp(uv, axis=0)):
                raise ValueError('UV projection produced invalid texture coordinates.')
    mesh.calc_loop_triangles()
    size = limits[1] - limits[0]
    return dict(vertices=len(mesh.vertices), triangles=len(mesh.loop_triangles),
                quads=quads, faces=len(mesh.polygons), topology=quality, height_m=float(size[2]),
                dimensions_m=size.tolist(), materials=len(mesh.materials), bones=0,
                animations=0, uv_seam_faces_corrected=corrected, uv_transferred=bool(src.data.uv_layers and mesh.uv_layers))


def export(obj, stage, report):
    activate(obj)
    bpy.context.view_layer.update()
    images = [i for i in bpy.data.images if i.type == 'IMAGE' and i.users and i.size[0]]
    bpy.ops.file.pack_all()
    if any(i.source == 'FILE' and not i.packed_file for i in images):
        raise RuntimeError('Blender could not embed all source images.')
    report['texture_size'] = max((max(i.size) for i in images), default=0)
    report['packed_images'] = sum(bool(i.packed_file) for i in images)
    # glTF tessellates polygons on export. Saving the native scene first keeps
    # editable quads, distinct face-corner UVs and the original packed textures.
    if 'FINISHED' not in bpy.ops.wm.save_as_mainfile(filepath=str(stage / 'model.blend'), compress=True):
        raise RuntimeError('Blender failed to save the quad scene.')
    path = stage / 'model.glb'
    if 'FINISHED' not in bpy.ops.export_scene.gltf(
            filepath=str(path), export_format='GLB', use_selection=True, export_animations=False,
            export_yup=True, export_texcoords=True, export_normals=True, export_materials='EXPORT',
            export_cameras=False, export_lights=False, export_draco_mesh_compression_enable=False):
        raise RuntimeError('Blender failed to export the GLB.')
    glb = validate_glb(path)
    primitives = [p for m in glb['meshes'] for p in m['primitives']]
    if not primitives or any(p.get('mode', 4) != 4 for p in primitives):
        raise ValueError('The GLB contains non-triangular geometry.')
    count = sum(glb['accessors'][p['indices']]['count'] for p in primitives)
    if count != 3 * report['triangles']:
        raise ValueError('The GLB triangle count does not match the Blender mesh.')
    if report['uv_transferred'] and not any('TEXCOORD_0' in p['attributes'] for p in primitives):
        raise ValueError('The exported GLB lost its UVs.')
    if images and not glb.get('images'):
        raise ValueError('The exported GLB lost its textures.')


def run(job):
    settings = json.loads((job / 'settings.json').read_text(encoding='utf-8'))
    target = settings['preparation']['target_quads']
    if type(target) is not int or not 100 <= target <= 100_000:
        raise ValueError('Choose a target between 100 and 100,000 quads.')
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.use_scripts_auto_execute = False
    bpy.context.preferences.filepaths.save_version = 0
    bpy.context.scene.unit_settings.system = 'METRIC'
    src, report = source_mesh(job / 'source.glb', settings['preparation'].get('clean_shells', True))
    with TemporaryDirectory(prefix='.requad-', dir=job) as temporary:
        stage = Path(temporary)
        out = remesh(src, target, stage)
        report.update(validate_output(out, src))
        bpy.data.objects.remove(src, do_unlink=True)
        bpy.data.orphans_purge(do_recursive=True)
        out.name = out.data.name = 'ReQuad'
        report.update(engine='ReQuad 0.11.3', target_quads=target, revision=time.time_ns())
        # GLB triangulation introduces diagonals. Save native edges for
        # Workshop's topology view in glTF coordinates, independent of UV splits.
        xyz = np.empty((len(out.data.vertices),3),dtype='<f4')
        edges = np.empty((len(out.data.edges),2),dtype=np.int32)
        out.data.vertices.foreach_get('co',xyz.ravel())
        out.data.edges.foreach_get('vertices',edges.ravel())
        xyz = xyz[:,[0,2,1]]
        xyz[:,2] *= -1
        xyz[edges].astype('<f4').tofile(stage/'requad-edges.bin')
        report['quad_edges'] = len(edges)
        export(out, stage, report)
        record_native(stage / 'model.blend')
        print('ReQuad verified:', json.dumps(report), flush=True)
        (stage / 'result.json').write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')
        for filename in ('model.blend', 'model.glb', 'result.json', 'requad-edges.bin'):
            (stage / filename).replace(job / filename)


if __name__ == '__main__':
    job = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
    error_file = job / 'requad-error.json'
    error_file.unlink(missing_ok=True)
    try:
        run(job)
    except ValueError as exc:
        error_file.write_text(json.dumps({'message': str(exc)}), encoding='utf-8')
        raise
