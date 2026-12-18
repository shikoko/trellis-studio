"""Regional PBR transfer for a character copy. Runs only inside background Blender."""
import math

import bmesh
import bpy
import numpy as np

from character_volume import attribute
from character_uv import separate_folds, texel_collisions
from game_bake_blender import _repair_baked_normals
from requad_blender import activate


def assignments(src, mesh, matched):
    """Vote on material regions using the nearest master triangles, before unwrapping."""
    tags = np.zeros(len(mesh.vertices), 'i')
    if src.data.materials:
        labels = []
        for mat in src.data.materials:
            name = mat.name.lower() if mat else ''
            labels.append(2 if name.startswith(('left hand', 'right hand', 'left wrist', 'right wrist'))
                          else int(name.startswith(('head ', 'neck transition'))))
        original = attribute(src.data.polygons, 'material_index', dtype='i')
        active = (matched >= 0) & (matched < len(original))
        tags[active] = np.asarray(labels)[original[matched[active]]]
    if not (tags == 1).any():
        # A regular imported, upright character has no Workshop region labels.
        points = attribute(mesh.vertices, 'co', 3)
        lower, upper = points.min(0), points.max(0)
        size = upper[2]-lower[2]
        portrait = (points[:, 2] > lower[2]+size*.835) & (np.abs(points[:, 0]-(upper[0]+lower[0])/2)<.132*size)
        tags[portrait & (tags == 0)] = 1
    corners = tags[attribute(mesh.loops, 'vertex_index', dtype='i')]
    starts = attribute(mesh.polygons, 'loop_start', dtype='i')
    votes = np.column_stack([np.add.reduceat(corners == k, starts) for k in range(3)])
    indices = votes.argmax(1).astype('i')
    # Avoid tiny, isolated extra texture sets. Keep the primary material first.
    for region in [1, 2]:
        if (indices == region).sum() < 64:
            indices[indices == region] = 0
    if not (indices == 0).any():
        indices[:] = 0
    return indices


def unwrap_region(mesh, index, info):
    """Prefer larger charts unless they put unrelated surfaces on the same texel."""
    resolution = info['resolution']
    margin = min(.0055, 9./resolution)
    best = None
    for angle in (55, 46, 36, 27):
        bpy.ops.object.mode_set(mode='EDIT')
        try:
            bpy.ops.mesh.select_mode(type='FACE')
            bpy.ops.mesh.select_all(action='DESELECT')
            bm = bmesh.from_edit_mesh(mesh)
            for face in bm.faces:
                if face.material_index == index:
                    face.select_set(True)
            bmesh.update_edit_mesh(mesh, loop_triangles=False, destructive=False)
            result = bpy.ops.uv.smart_project(angle_limit=math.radians(angle), island_margin=margin,
                                               area_weight=.45, correct_aspect=True,
                                               scale_to_bounds=False, margin_method='ADD')
            if 'FINISHED' not in result:
                raise ValueError('Blender could not unwrap the selected character region.')
            bpy.ops.mesh.select_all(action='DESELECT')
        finally:
            bpy.ops.object.mode_set(mode='OBJECT')
        mesh.calc_loop_triangles()
        region = attribute(mesh.loop_triangles, 'material_index', dtype='i') == index
        triangles = attribute(mesh.loop_triangles, 'loops', 3, 'i')[region]
        uv = attribute(mesh.uv_layers.active.uv, 'vector', 2)
        shared, late = texel_collisions(uv, triangles, resolution)
        if angle == 55:
            info['overlaps_before'] = shared
        detached = 0
        if 0 < len(late) <= 24 or (angle == 27 and shared):
            owners = attribute(mesh.loop_triangles, 'polygon_index', dtype='i')[region]
            starts = attribute(mesh.polygons, 'loop_start', dtype='i')
            sizes = attribute(mesh.polygons, 'loop_total', dtype='i')
            uv, shared, detached = separate_folds(uv, triangles, owners, starts, sizes, resolution, shared, late)
        if best is None or shared < best[0]:
            best = shared, angle, detached, uv
        if not shared:
            break
    shared, angle, detached, uv = best
    if shared > resolution**2*.0004:
        raise ValueError('Too many overlapping UVs on the '+info['region'].lower()+
                         ' atlas. Use a larger atlas or Adaptive with existing UVs.')
    mesh.uv_layers.active.uv.foreach_set('vector', uv.ravel())
    mesh.update()
    info.update(overlaps_after=shared, unwrap_angle=angle, isolated_faces=detached)


def atlas_targets(src, low, opts, matched):
    mesh, size = low.data, opts['resolution']
    selected = (assignments(src, mesh, matched) if opts['regional_atlases']
                else np.zeros(len(mesh.polygons), 'i'))
    mesh.materials.clear()
    while mesh.color_attributes:
        mesh.color_attributes.remove(mesh.color_attributes[0])
    while mesh.uv_layers:
        mesh.uv_layers.remove(mesh.uv_layers[0])
    mesh.uv_layers.new(name='Character atlas')
    mesh.polygons.foreach_set('use_smooth', np.ones(len(mesh.polygons), bool))
    targets = []
    slots = np.zeros(len(mesh.polygons), 'i')
    for key, (name, pixels) in enumerate([('Body', size), ('Portrait', min(4096, size)),
                                         ('Hands', min(2048, max(1024, size//2)))]):
        group = selected == key
        if not group.any():
            continue
        slots[group] = len(targets)
        material = bpy.data.materials.new('Character · '+name)
        material.use_nodes = True
        mesh.materials.append(material)
        info = dict(region=name, resolution=pixels, material=material.name, faces=int(group.sum()))
        targets.append((info, material.node_tree, {}))
    mesh.polygons.foreach_set('material_index', slots)
    mesh.update()
    activate(low)
    for index, (info, _, _) in enumerate(targets):
        unwrap_region(mesh, index, info)
    uv = attribute(mesh.uv_layers.active.uv, 'vector', 2)
    owners = np.repeat(attribute(mesh.polygons, 'material_index', dtype='i'),
                       attribute(mesh.polygons, 'loop_total', dtype='i'))
    for i, (info, _, _) in enumerate(targets):
        patch = uv[owners == i]
        if (not len(patch) or not np.isfinite(patch).all() or np.ptp(patch, axis=0).min()<.05
                or patch.min() < -.0001 or patch.max() > 1.0001):
            raise ValueError('Incomplete UVs on the '+info['region'].lower()+' atlas. Try one shared atlas.')
    return targets


def donor_materials(src):
    if not src.data.materials:
        src.data.materials.append(bpy.data.materials.new('Original surface'))
    for mat in set(src.data.materials):
        if not mat:
            raise ValueError('Some source faces have no material. Choose Adaptive with original UVs.')
        mat.use_nodes = True
        nodes, links = mat.node_tree.nodes, mat.node_tree.links
        bsdf = next((n for n in nodes if n.type == 'BSDF_PRINCIPLED'), None)
        output = next((n for n in nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output), None)
        if not bsdf or not output:
            raise ValueError('Use PBR materials for the new texture atlas.')
        combine = nodes.new('ShaderNodeCombineColor')
        combine.mode = 'RGB'
        combine.inputs['Red'].default_value = 1
        for key, channel in [('Roughness', 'Green'), ('Metallic', 'Blue')]:
            source = bsdf.inputs[key]
            if source.is_linked:
                links.new(source.links[0].from_socket, combine.inputs[channel])
            else:
                combine.inputs[channel].default_value = source.default_value
        occlusion = next((n.inputs['Occlusion'] for n in nodes if n.type=='GROUP'
                          and 'Occlusion' in n.inputs and n.inputs['Occlusion'].is_linked), None)
        if occlusion is not None:
            links.new(occlusion.links[0].from_socket, combine.inputs['Red'])
        yield links, bsdf, combine, nodes.new('ShaderNodeEmission'), output, occlusion is not None


def channel_inputs(donors, channel):
    for links, bsdf, combine, emit, output, _ in donors:
        inp = emit.inputs['Color']
        for link in list(inp.links):
            links.remove(link)
        if channel == 'albedo':
            color = bsdf.inputs['Base Color']
            if color.is_linked:
                links.new(color.links[0].from_socket, inp)
            else:
                inp.default_value = color.default_value
        elif channel == 'orm':
            links.new(combine.outputs['Color'], inp)
        else:
            inp.default_value = (1, 1, 1, 1)
        surface = bsdf.outputs[0] if channel == 'normal' else emit.outputs[0]
        links.new(surface, output.inputs['Surface'])


def connect_maps(tree, maps, ao):
    nodes, links = tree.nodes, tree.links
    bsdf = next(node for node in nodes if node.type == 'BSDF_PRINCIPLED')
    links.new(maps['albedo'].outputs[0], bsdf.inputs['Base Color'])
    separate = nodes.new('ShaderNodeSeparateColor')
    separate.location = (-475, 0)
    links.new(maps['orm'].outputs[0], separate.inputs[0])
    links.new(separate.outputs['Green'], bsdf.inputs['Roughness'])
    links.new(separate.outputs['Blue'], bsdf.inputs['Metallic'])
    if ao:
        group = bpy.data.node_groups.get('glTF Material Output')
        if group is None:
            group = bpy.data.node_groups.new('glTF Material Output', 'ShaderNodeTree')
            group.interface.new_socket(name='Occlusion', in_out='INPUT', socket_type='NodeSocketFloat')
        node = nodes.new('ShaderNodeGroup')
        node.node_tree = group
        node.location = (-260, 420)
        links.new(separate.outputs['Red'], node.inputs['Occlusion'])
    normal = nodes.new('ShaderNodeNormalMap')
    normal.location = (-470, -305)
    links.new(maps['normal'].outputs[0], normal.inputs[0])
    links.new(normal.outputs[0], bsdf.inputs['Normal'])


def bake_maps(src, low, opts, matched, stage, progress):
    """Bake the donor's full base-color network, including vertex colors, on the new UVs."""
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 1
    scene.render.threads_mode = 'FIXED'
    scene.render.threads = 4
    progress('Unwrapping the character atlases', 54)
    targets = atlas_targets(src, low, opts, matched)
    donors = list(donor_materials(src))
    extent = max(src.dimensions)
    # A heavily decimated body can sit well inside the master between
    # landmarks. Remeshed volumes are closer and need shorter rays near the eyes.
    extrusion = extent*(.007 if opts['method'] == 'adaptive' else .0019)
    repaired = 0
    for step, (channel, label) in enumerate([('albedo', 'skin and base colors'), ('orm', 'metal and roughness'),
                                              ('normal', 'tangent normals'), ('hits', 'transfer coverage')]):
        progress('Baking ' + label, 58+step*6)
        for info, tree, maps in targets:
            size = info['resolution']
            image = bpy.data.images.new(info['region']+' '+channel, width=size, height=size,
                                        alpha=True, float_buffer=False)
            image.colorspace_settings.name = 'sRGB' if channel == 'albedo' else 'Non-Color'
            image.generated_color = (.5, .5, 1, 1) if channel == 'normal' else (0, 0, 0, 0)
            node = tree.nodes.new('ShaderNodeTexImage')
            node.image = image
            node.location = (-880, 425 - step*390)
            tree.nodes.active = node
            maps[channel] = node
        channel_inputs(donors, channel)
        activate(low)
        src.select_set(True)
        done = bpy.ops.object.bake(type='NORMAL' if channel == 'normal' else 'EMIT',
                                   use_selected_to_active=True, normal_space='TANGENT',
                                   normal_r='POS_X', normal_g='POS_Y', normal_b='POS_Z', use_clear=False,
                                   cage_extrusion=extrusion, max_ray_distance=extent*.026,
                                   margin=0 if channel == 'hits' else 8, margin_type='EXTEND')
        if 'FINISHED' not in done:
            raise ValueError('Blender could not bake the selected atlas. Lower the resolution and retry.')
        for info, tree, maps in targets:
            node = maps[channel]
            image = node.image
            if channel == 'normal':
                info['normal_repairs'] = _repair_baked_normals(image)
                repaired += info['normal_repairs']
            image.file_format = 'PNG'
            image.filepath_raw = str(stage/(info['region']+'-'+channel+'.png'))
            image.save()
            if channel == 'hits':
                tree.nodes.remove(node)
                bpy.data.images.remove(image)
                maps.pop(channel)
    for info, tree, maps in targets:
        connect_maps(tree, maps, any(d[-1] for d in donors))
    return dict(resolution=opts['resolution'], engine='Cycles CPU', normal_repairs=repaired,
                channels=['albedo', 'orm', 'normal'], atlases=[info for info, _, _ in targets])
