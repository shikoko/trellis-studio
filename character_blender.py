"""Blender side of Character Workshop. Receives only a private, worker-owned staging area."""
import json
from pathlib import Path
import sys
import time

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from studio_import import validate_glb


def activate(obj):
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def material(stage, item):
    mat = bpy.data.materials.new(item['name'])
    mat.use_nodes = True
    mat.use_backface_culling = not item.get('double', False)
    tree = mat.node_tree
    bsdf = next(node for node in tree.nodes if node.type == 'BSDF_PRINCIPLED')
    bsdf.inputs['Roughness'].default_value = item['roughness']
    bsdf.inputs['Metallic'].default_value = item['metallic']
    connect = tree.links.new
    def node(name, x, y):
        n = tree.nodes.new('ShaderNode' + name)
        n.location = (x, y)
        return n

    def texture(role, y):
        n = node('TexImage', -1110, y)
        im = bpy.data.images.load(str(stage / item[role]), check_existing=True)
        im.colorspace_settings.name = 'sRGB' if role in ('albedo', 'emission') else 'Non-Color'
        n.image = im
        n.label = role
        return n

    tint = node('VertexColor', -720, 700)
    tint.layer_name = 'Tone'
    multiply = node('MixRGB', -410, 560)
    multiply.blend_type = 'MULTIPLY'
    multiply.inputs[0].default_value = 1.
    # Keep constant PBR factors in the same corner layer as textured tints.
    # The glTF exporter ignores a constant in a vertex-color multiply node.
    multiply.inputs[1].default_value = [1., 1., 1., 1.]
    if 'albedo' in item:
        image = texture('albedo', 520)
        connect(image.outputs['Color'], multiply.inputs[1])
        if item.get('alpha') in ('BLEND', 'MASK'):
            connect(image.outputs['Alpha'], bsdf.inputs['Alpha'])
    connect(tint.outputs['Color'], multiply.inputs[2])
    connect(multiply.outputs[0], bsdf.inputs['Base Color'])
    if 'orm' in item:
        separate = node('SeparateColor', -750, 160)
        connect(texture('orm', 160).outputs[0], separate.inputs[0])
        for channel, socket in [('Green', 'Roughness'), ('Blue', 'Metallic')]:
            value = separate.outputs[channel]
            if item[socket.lower()] != 1.:
                factor = node('Math', -505, 100 if channel == 'Green' else -75)
                factor.operation = 'MULTIPLY'
                factor.inputs[1].default_value = item[socket.lower()]
                connect(value, factor.inputs[0])
                value = factor.outputs[0]
            connect(value, bsdf.inputs[socket])
    if 'normal' in item:
        normals = node('NormalMap', -560, -280)
        normals.inputs['Strength'].default_value = item.get('normal_scale', 1.)
        connect(texture('normal', -260).outputs[0], normals.inputs['Color'])
        connect(normals.outputs[0], bsdf.inputs['Normal'])
    if 'ao' in item:
        group = bpy.data.node_groups.get('glTF Material Output')
        if group is None:
            group = bpy.data.node_groups.new('glTF Material Output', 'ShaderNodeTree')
            group.interface.new_socket(name='Occlusion', in_out='INPUT', socket_type='NodeSocketFloat')
        out = node('Group', -465, -580)
        out.node_tree = group
        separate = node('SeparateColor', -755, -640)
        connect(texture('ao', -625).outputs[0], separate.inputs[0])
        connect(separate.outputs['Red'], out.inputs['Occlusion'])
    if any(item.get('emissive', [])):
        bsdf.inputs['Emission Color'].default_value = [*item['emissive'], 1]
        bsdf.inputs['Emission Strength'].default_value = 1.
        if 'emission' in item:
            connect(texture('emission', -1050).outputs[0], bsdf.inputs['Emission Color'])
    return mat


def intersecting_pairs(points, triangles):
    from mathutils.bvhtree import BVHTree
    tree = BVHTree.FromPolygons(points.tolist(), triangles.tolist(), all_triangles=True)
    pairs = np.asarray([(i, j) for i, j in tree.overlap(tree) if i < j], 'i').reshape(-1, 2)
    adjacent = (triangles[pairs[:, 0], :, None] == triangles[pairs[:, 1], None, :]).any((1, 2))
    return pairs[~adjacent]


def contacts(points, faces):
    """Count intersections between disjoint triangles on one generated patch."""
    ids, local = np.unique(faces, return_inverse=True)
    return len(intersecting_pairs(points[ids], local.reshape(-1, 3)))


def relax_transition(points, faces):
    """Untangle folds on an irregular contour. Keep both original rims fixed."""
    ids, local = np.unique(faces, return_inverse=True)
    f = local.reshape(-1, 3)
    p = points[ids]
    pairs = intersecting_pairs(p, f)
    initial = best = len(pairs)
    if not initial or initial > len(f)*.12:
        return initial, best
    edges = np.stack((f, np.roll(f, -1, axis=1)), 2).reshape(-1, 2)
    edges, counts = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
    fixed = np.zeros(len(p), bool)
    fixed[edges[counts != 2]] = True
    x, y = edges.ravel(), edges[:, ::-1].ravel()
    degree = np.maximum(1, np.bincount(x, minlength=len(p)))
    span = float(np.ptp(p, axis=0).max())
    q = candidate = p.copy()
    for iteration in range(36):
        weight = np.zeros(len(q), 'f')
        weight[f[pairs]] = 1.
        for _ in range(2+iteration//12):
            np.maximum.at(weight, x, weight[y]*.59)
        weight[fixed] = 0.
        mean = np.stack([np.bincount(x, weights=q[y, k], minlength=len(p))/degree for k in range(3)], axis=1)
        delta = q-p+.7*weight[:, None]*(mean-q)
        limit = np.minimum(1., span*.037/np.maximum(np.linalg.norm(delta, axis=1), 1.e-12))
        q = (p+delta*limit[:, None]).astype('f')
        pairs = intersecting_pairs(q, f)
        if len(pairs) < best:
            a, b, c = q[f].transpose(1, 0, 2)
            if np.linalg.norm(np.cross(b-a, c-a), axis=1).min() > span**2*1.e-13:
                candidate, best = q.copy(), len(pairs)
        if not len(pairs):
            break
    if best < initial:
        points[ids] = candidate
    return initial, best


def assemble(stage, report):
    mesh = bpy.data.meshes.new('Welded character')
    obj = bpy.data.objects.new('Character Master HD', mesh)
    bpy.context.collection.objects.link(obj)
    entries = json.loads((stage / 'materials.json').read_text(encoding='utf-8'))
    for item in entries:
        mesh.materials.append(material(stage, item))
    with np.load(stage / 'surface.npz', allow_pickle=False) as data:
        p = data['points'][:, [0, 2, 1]]
        p[:, 1] *= -1
        f = data['faces']
        materials = data['materials']
        # Restore the original generated hand quads in the editable master.
        # A GLB can only carry their triangulation, including split UV corners.
        keep = np.ones(len(f), bool)
        corners = np.ones(f.size, bool)
        report['patch_contacts'] = {}
        for index, item in enumerate(entries):
            name = item['name']
            if name.endswith(' transition'):
                initial, count = relax_transition(p, f[materials == index])
                report['patch_contacts'][name] = count
                if initial != count:
                    report.setdefault('patch_corrections', {})[name] = initial-count
            elif name in ('Left hand', 'Right hand'):
                count = contacts(p, f[materials == index])
                report['patch_contacts'][name] = count
                if count:
                    raise ValueError(f'{name} has touching fingers. Increase spread, narrow them or adjust the curl.')
            if item['name'] not in ('Left hand', 'Right hand'):
                continue
            pairs = np.flatnonzero(materials == index).reshape(-1, 2)
            a, b = pairs.T
            if (not (a+1 == b).all() or not (f[a, 0] == f[b, 0]).all() or not (f[a, 2] == f[b, 1]).all()):
                raise ValueError('The generated hand topology has changed.')
            keep[b] = False
            corners[3*b] = corners[3*b+1] = False
        starts = np.arange(0, f.size, 3, dtype='i') - 2*np.cumsum(~keep, dtype='i')
        mesh.vertices.add(len(p))
        mesh.vertices.foreach_set('co', p.ravel())
        mesh.loops.add(int(corners.sum()))
        mesh.loops.foreach_set('vertex_index', f.ravel()[corners])
        mesh.polygons.add(int(keep.sum()))
        mesh.polygons.foreach_set('loop_start', starts[keep])
        mesh.polygons.foreach_set('material_index', materials[keep])
        mesh.polygons.foreach_set('use_smooth', np.ones(len(mesh.polygons), bool))
        mesh.update(calc_edges=True)
        uv = data['uv']
        uv[:, :, 1] = 1 - uv[:, :, 1]
        mesh.uv_layers.new(name='UVMap').uv.foreach_set('vector', uv.reshape(-1, 2)[corners].ravel())
        del uv
        layer = mesh.color_attributes.new(name='Tone', type='BYTE_COLOR', domain='CORNER')
        colors = data['colors']
        # Retain factors for both constant and textured materials.
        for index, item in enumerate(entries):
            if item['color'] != [1, 1, 1, 1]:
                colors[materials == index] *= np.asarray(item['color'], 'f')
        layer.data.foreach_set('color', colors.reshape(-1, 4)[corners].ravel())
        mesh.color_attributes.active_color = layer
    if mesh.validate(verbose=False, clean_customdata=False):
        raise ValueError('Blender found invalid geometry. Adjust the cutting rings and retry.')
    mesh.update()
    activate(obj)
    return obj


def statistics(obj):
    mesh = obj.data
    xyz = np.empty((len(mesh.vertices), 3), 'f')
    mesh.vertices.foreach_get('co', xyz.ravel())
    if not len(xyz) or not np.isfinite(xyz).all() or not len(mesh.polygons):
        raise ValueError('Blender produced no usable surface.')
    edge_ids = np.empty(len(mesh.loops), 'i')
    mesh.loops.foreach_get('edge_index', edge_ids)
    count = np.bincount(edge_ids, minlength=len(mesh.edges))
    sides = np.empty(len(mesh.polygons), 'i')
    mesh.polygons.foreach_get('loop_total', sides)
    area = np.empty(len(mesh.polygons), 'f')
    mesh.polygons.foreach_get('area', area)
    limits = np.ptp(xyz, axis=0)
    return dict(vertices=len(xyz), triangles=int((sides-2).sum()), faces=len(sides),
                quads=int((sides == 4).sum()), materials=len(mesh.materials), bones=0, animations=0,
                height_m=float(limits[2]), dimensions_m=limits.tolist(), uv_transferred=bool(mesh.uv_layers),
                topology=dict(boundary_edges=int((count == 1).sum()), non_manifold_edges=int((count > 2).sum()),
                              degenerate_faces=int((area <= 0).sum())))


def publish(obj, stage, report, progress):
    activate(obj)
    bpy.context.view_layer.update()
    report.update(statistics(obj))
    images = [i for i in bpy.data.images if i.type == 'IMAGE' and i.users and i.size[0]]
    report['texture_size'] = max((max(im.size) for im in images), default=0)
    for im in images:
        if not im.packed_file:
            im.pack()
        im.filepath_raw = '//textures/' + Path(im.name).name
    progress('Saving the editable Blender mesh', 82)
    if 'FINISHED' not in bpy.ops.wm.save_as_mainfile(filepath=str(stage/'model.blend'), compress=True):
        raise ValueError('Blender could not save the editable character.')
    progress('Exporting the textured character to Studio', 91)
    params = dict(filepath=str(stage/'model.glb'), export_format='GLB', use_selection=True,
                  export_animations=False, export_normals=True, export_materials='EXPORT',
                  export_texcoords=True, export_yup=True, export_cameras=False, export_lights=False)
    if 'export_vertex_color' in bpy.ops.export_scene.gltf.get_rna_type().properties:
        params.update(export_vertex_color='ACTIVE', export_all_vertex_colors=False)
    if 'FINISHED' not in bpy.ops.export_scene.gltf(**params):
        raise ValueError('Blender could not export the character GLB.')
    d = validate_glb(stage / 'model.glb')
    parts = [p for mesh in d['meshes'] for p in mesh['primitives']]
    exported = sum(d['accessors'][p['indices']]['count'] for p in parts)//3
    if exported != report['triangles']:
        raise ValueError(f"GLB triangulation changed the face count from {report['triangles']} to {exported}.")
    if obj.data.uv_layers and not all('TEXCOORD_0' in p['attributes'] for p in parts):
        raise ValueError('The export lost the UV coordinates.')
    if obj.data.color_attributes and not all('COLOR_0' in p['attributes'] for p in parts):
        raise ValueError('The export lost the character colors.')
    if report.get('quads') and report.get('topology_engine') in ('ReQuad', 'QuadriFlow'):
        p = np.empty((len(obj.data.vertices), 3), '<f4')
        e = np.empty((len(obj.data.edges), 2), 'i')
        obj.data.vertices.foreach_get('co', p.ravel())
        obj.data.edges.foreach_get('vertices', e.ravel())
        p = p[:, [0, 2, 1]]
        p[:, 2] *= -1
        p[e].tofile(stage / 'requad-edges.bin')
        report['quad_edges'] = len(e)
    (stage/'blender-result.json').write_text(json.dumps(report, allow_nan=False), encoding='utf-8')


def run(stage):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.use_scripts_auto_execute = False
    bpy.context.preferences.filepaths.save_version = 0
    if hasattr(bpy.context.preferences.filepaths, 'file_preview_type'):
        bpy.context.preferences.filepaths.file_preview_type = 'NONE'
    bpy.context.scene.unit_settings.system = 'METRIC'
    project = json.loads((stage/'character.json').read_text(encoding='utf-8'))
    def progress(label, value):
        print(f'Character Workshop {value}% · {label}', flush=True)
        path = stage / 'blender-progress.json'
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps([label, value]), encoding='utf-8')
        for _ in range(10):
            try:
                temp.replace(path)
                break
            except PermissionError:
                time.sleep(.025)
    if project.get('optimize'):
        from character_retopology import optimize
        obj, report = optimize(stage, project, progress)
    else:
        progress('Constructing a continuous mesh and PBR materials', 66)
        report = dict(topology_engine='Character Workshop')
        obj = assemble(stage, report)
    publish(obj, stage, report, progress)


if __name__ == '__main__':
    folder = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
    try:
        run(folder)
    except ValueError as exc:
        (folder/'blender-error.json').write_text(str(exc)[:350], encoding='utf-8')
        raise
