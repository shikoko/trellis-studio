"""Blender-only support volumes and preservation of the original generated finger topology."""
from dataclasses import dataclass

import bmesh
import bpy
import numpy as np
from mathutils import Vector

from character_geometry import connected_labels, contours
from requad_blender import activate


def attribute(items, name, size=1, dtype='f'):
    data = np.empty((len(items), size), dtype)
    items.foreach_get(name, data.ravel())
    return data if size != 1 else data.ravel()


def geometry(name, p, f):
    """Build a dense, untextured support mesh from compact triangle arrays."""
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(len(p))
    mesh.vertices.foreach_set('co', np.asarray(p, 'f').ravel())
    mesh.loops.add(f.size)
    mesh.loops.foreach_set('vertex_index', np.asarray(f, 'i').ravel())
    mesh.polygons.add(len(f))
    mesh.polygons.foreach_set('loop_start', np.arange(0, f.size, 3, dtype='i'))
    mesh.update(calc_edges=True)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def discard(obj):
    m = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    if not m.users:
        bpy.data.meshes.remove(m)


def boundary(f):
    e = np.stack((f, np.roll(f, -1, axis=1)), axis=-1).reshape(-1, 2)
    _, idx, count = np.unique(np.sort(e, axis=1), return_index=True, return_counts=True, axis=0)
    if (count > 2).any():
        raise ValueError('A hand contains non-manifold edges. Disable finger protection or use Adaptive.')
    return contours(e[idx[count == 1]], 'Generated hand')


def paired_quads(f):
    """Recover a glTF triangle pair in either exporter diagonal convention."""
    pair = f.reshape(-1, 2, 3)
    same = pair[:, 0, :, None] == pair[:, 1, None, :]
    if not (same.sum((1, 2)) == 2).all():
        return None
    other = np.argmin(same.sum(1), axis=1)
    first = np.argmin(same.sum(2), axis=1)
    row = np.arange(len(pair))
    return np.column_stack((pair[row[:, None], 0, (first[:, None]+[2, 0, 1]) % 3], pair[row, 1, other]))


@dataclass
class Cage:
    side: str
    points: np.ndarray
    quads: np.ndarray
    rim: np.ndarray
    center: np.ndarray
    axis: np.ndarray
    radius: float


def separate_palms(src, p, f, target, settings):
    """Extract by material and prove the topology before substituting a short capped wrist."""
    m = attribute(src.data.polygons, 'material_index', dtype='i')
    materials = {mat.name: k for k, mat in enumerate(src.data.materials) if mat}
    selected = [s for s in ('Left', 'Right') if s+' hand' in materials and s+' wrist transition' in materials]
    if not selected or not settings['preserve_hands']:
        return p, f, [], False
    if sum(np.count_nonzero(m == materials[s+' hand']) for s in selected) > target*.84:
        return p, f, [], True
    keep = np.ones(len(f), bool)
    additions, faces, cages = [], [], []
    offset = len(p)
    for side in selected:
        which = m == materials[side+' hand']
        source = f[which]
        if len(source) < 80 or len(source) > 80000 or len(source)%2:
            raise ValueError('Unexpected hand data. Disable finger protection or choose Adaptive.')
        verts, local = np.unique(source, return_inverse=True)
        local = local.reshape(-1, 3)
        quads = paired_quads(local)
        loops = boundary(local)
        if quads is None or len(loops) != 1 or len(loops[0]) < 8 or len(loops[0]) > 1024:
            raise ValueError('Could not verify the hand cage. Disable finger protection or choose Adaptive.')
        rim = loops[0]
        points = p[verts]
        ring = points[rim]
        center = ring.mean(0)
        _, _, basis = np.linalg.svd(ring-center, full_matrices=False)
        axis = basis[-1]
        if (points.mean(0)-center) @ axis < 0:
            axis = -axis
        radius = float(np.linalg.norm(ring-center, axis=1).max())
        if radius <= 1.e-7 or (np.abs((ring-center) @ axis) > radius*.23).any():
            raise ValueError('The wrist is too irregular for finger protection. Choose Adaptive.')
        cages.append(Cage(side, points, quads, rim, center, axis, radius))
        # Continue past the intended cut to keep the solver away from the fingers.
        end = center + axis*radius*.96
        new = end + .76*(ring-center)
        a, b = verts[rim], np.arange(len(rim), dtype='i')+offset
        tip = np.full(len(a), offset+len(rim), 'i')
        faces.extend([np.column_stack((a, np.roll(a, -1), b)),
                      np.column_stack((b, np.roll(a, -1), np.roll(b, -1))),
                      np.column_stack((b, np.roll(b, -1), tip))])
        additions.extend([new, end[None, :]])
        offset += len(rim)+1
        keep[which] = False
    return np.vstack([p]+additions), np.vstack([f[keep]]+faces), cages, False


class HeadDensity:
    """An invertible change of sampling scale around the head and the neck."""
    def __init__(self, p, strength):
        lo, hi = p.min(0), p.max(0)
        self.center = (lo[:2]+hi[:2])*.5
        self.height = float(hi[2]-lo[2])
        self.base = lo[2]
        self.z = np.linspace(-1., 2., 8193)
        # A smooth scale and its exact integral leave the lower body unchanged.
        t = np.clip((self.z-.781)/.103, 0, 1)
        self.scale = 1+strength*t*t*(3-2*t)
        self.expanded = self.z+strength*(.103*(t**3-.5*t**4)+np.maximum(0, self.z-.884))

    def apply(self, p, inverse=False):
        z = (p[:, 2]-self.base)/self.height
        u = np.interp(z, self.expanded, self.z) if inverse else z
        factor = np.interp(u, self.z, self.scale)
        p[:, :2] = self.center+(p[:, :2]-self.center)*(1/factor if inverse else factor)[:, None]
        p[:, 2] = self.base+self.height*(u if inverse else np.interp(z, self.z, self.expanded))


def compact(p, f):
    seen = np.zeros(len(p), bool)
    seen[f] = True
    return p[seen], (np.cumsum(seen, dtype='i')-1)[f]


def voxelize(p, f, size):
    support = geometry('Remesh support', p, f)
    activate(support)
    support.data.remesh_voxel_size = size
    support.data.use_remesh_preserve_volume = False
    support.data.use_remesh_fix_poles = False
    if 'FINISHED' not in bpy.ops.object.voxel_remesh():
        raise ValueError('Blender could not create a closed remeshing support. Try Adaptive.')
    mesh = support.data
    mesh.calc_loop_triangles()
    v = attribute(mesh.vertices, 'co', 3)
    t = attribute(mesh.loop_triangles, 'vertices', 3, 'i')
    discard(support)
    if not len(t):
        raise ValueError('The working volume was empty. Try Adaptive with the original UVs.')
    return v, t


def parts(p, f, high):
    """Split disconnected shells before solving and exclude inverted interior linings."""
    labels = connected_labels(len(p), f)[f[:, 0]]
    counts = np.bincount(labels)
    order = np.argsort(counts)[::-1]
    result = []
    for key in order[:16]:
        if counts[key] < max(64 if high else 4, len(f)*(.0008 if high else .0001)):
            break
        v, t = compact(p, f[labels == key])
        a, b, c = v[t].transpose(1, 0, 2)
        volume = np.einsum('ij,ij->', a, np.cross(b, c))/6.
        if volume < 0 and high:
            continue
        if volume < 0:
            t = t[:, ::-1]
        area = np.linalg.norm(np.cross(b-a, c-a), axis=1).sum()*.5
        if area > 0:
            result.append((float(area), v, t))
    if not result:
        raise ValueError('No exterior volume found. Check the original mesh normals.')
    result.sort(key=lambda i: -i[0])
    return result, int((counts > 0).sum()-len(result))


def support_volumes(src, project, report, progress):
    opts = project['optimize']
    target = opts['triangles']//2
    p = attribute(src.data.vertices, 'co', 3)
    f = attribute(src.data.loops, 'vertex_index', dtype='i').reshape(-1, 3)
    p, f, cages, softened = separate_palms(src, p, f, target, opts)
    target -= sum(len(hand.quads)+64 for hand in cages)
    p, f = compact(p, f)
    high = len(f) > 160000
    if not high:
        e = attribute(src.data.loops, 'edge_index', dtype='i')
        high = bool((np.bincount(e, minlength=len(src.data.edges)) != 2).any())
    # ReQuad works in the original proportions and takes a painted density
    # map. Enlarging the portrait twice fragments small features such as curls.
    z = HeadDensity(p, 1.15*opts['face'] if opts['method'] == 'quadriflow' else 0.)
    z.apply(p)
    report['density'] = dict(protection_softened=softened, hand_cages=len(cages),
                             protected_vertices=sum(len(c.points) for c in cages))
    if high:
        # Keep small joints but strip coincident inner skins and generation noise
        # on an untextured support. The original source stays intact for projection.
        progress('Closing the working volume and isolating exterior surfaces', 17)
        steps = np.clip(int(430+np.sqrt(target)*.68), 440, 680)
        step = z.height/steps
        if max(np.ptp(p, axis=0))/step > 1750:
            raise ValueError('Place the source upright before using volumetric retopology.')
        p, f = voxelize(p, f, step)
        report['volume_step'] = float(step)
        report['portrait_step'] = float(step/z.scale.max())
    islands, dropped = parts(p, f, high)
    total = sum(item[0] for item in islands)
    out = []
    for area, v, t in islands:
        budget = int(round(target*area/total))
        if budget < 64 and out:
            dropped += 1
            continue
        mesh = geometry('Remeshing island', v, t)
        activate(mesh)
        if high:
            mod = mesh.modifiers.new('Support relaxation', 'SMOOTH')
            mod.factor = .57
            mod.iterations = 4
            bpy.ops.object.modifier_apply(modifier=mod.name)
        out.append((mesh, max(100, budget)))
    report.update(support_islands=len(out), omitted_shells=dropped,
                  support_triangles=sum(len(obj.data.polygons) for obj, _ in out))
    print('Character volume:', report, flush=True)
    return out, z, cages


def attach_cage(bm, cage):
    """Bisect only the temporary wrist extension, remove its cap and bridge the original palm."""
    radius, axis, center = cage.radius, Vector(cage.axis), Vector(cage.center)
    plane = center - axis*(radius*.29)
    region = [v for v in bm.verts if (v.co-center).length < 3.2*radius]
    edges = {e for v in region for e in v.link_edges}
    faces = {f for e in edges for f in e.link_faces}
    if not faces:
        raise ValueError('The solver lost a wrist. Increase the target or use Adaptive.')
    result = bmesh.ops.bisect_plane(bm, geom=[*region, *edges, *faces], dist=radius*.001,
                plane_co=plane, plane_no=axis, clear_inner=False, clear_outer=False)
    cuts = {e for e in result['geom_cut'] if isinstance(e, bmesh.types.BMEdge) and e.is_valid}
    tip = center + axis*(radius*.96)
    nearby = [f for f in bm.faces if (f.calc_center_median()-tip).length < .9*radius]
    if not nearby:
        raise ValueError('Could not locate the wrist cap. Increase the target or use Adaptive.')
    start = min(nearby, key=lambda f: (f.calc_center_median()-tip).length)
    stack, remove, rim = [start], {start}, set()
    while stack:
        face = stack.pop()
        if (face.calc_center_median()-center).length > 2.85*radius:
            raise ValueError('The wrist meets another part. Move the cut or use Adaptive.')
        for e in face.edges:
            if e in cuts:
                rim.add(e)
                continue
            for other in e.link_faces:
                if other not in remove:
                    remove.add(other)
                    stack.append(other)
    if len(rim) < 6:
        raise ValueError('Too few wrist edges after remeshing. Increase the target or use Adaptive.')
    bmesh.ops.delete(bm, geom=list(remove), context='FACES')
    if not all(e.is_valid and e.is_boundary for e in rim):
        raise ValueError('The new wrist has a broken boundary. Choose Adaptive.')
    # Collapse very small remnants of intersected quads before bridging.
    bmesh.ops.remove_doubles(bm, verts=list({v for e in rim for v in e.verts}), dist=radius*.026)
    rim = {e for e in bm.edges if e.is_boundary and all(abs((v.co-plane).dot(axis)) < radius*.006
           and (v.co-center).length < radius*2.85 for v in e.verts)}
    if len(rim) < 6 or len({v for e in rim for v in e.verts}) != len(rim):
        raise ValueError('The wrist has multiple intersecting contours. Move its cut or choose Adaptive.')
    created = [bm.verts.new(p) for p in cage.points]
    for q in cage.quads:
        bm.faces.new([created[i] for i in q])
    hand = [bm.edges.get((created[i], created[j])) for i, j in zip(cage.rim, np.roll(cage.rim, -1))]
    if not all(e and e.is_boundary for e in hand):
        raise ValueError('Could not reconstruct the finger loops.')
    bridge = bmesh.ops.bridge_loops(bm, edges=[*rim, *hand], use_pairs=True)
    if not bridge['faces'] or any(not e.is_manifold for e in [*rim, *hand]):
        raise ValueError('The protected hand could not be welded. Try Adaptive.')
    return created, len(bridge['faces'])


def repair_junctions(bm):
    """Rebuild only the one-ring around a few singular edges on a solver result.

    An edge with several incident sheets does not define a unique surface.
    Remove its local star before filling small boundary cycles. Keep the
    failing mesh out of the gallery if the damage is extensive.
    """
    wires = [e for e in bm.edges if e.is_wire]
    if wires:
        bmesh.ops.delete(bm, geom=wires, context='EDGES')
    isolated = [v for v in bm.verts if not v.link_edges]
    if isolated:
        bmesh.ops.delete(bm, geom=isolated, context='VERTS')
    singular = [e for e in bm.edges if len(e.link_faces) > 2]
    if not singular:
        return 0
    affected = {v for e in singular for v in e.verts}
    faces = {f for v in affected for f in v.link_faces}
    if len(singular) > 8 or len(faces) > min(120, max(24, len(bm.faces)//250)):
        raise ValueError('Too many intersecting sheets to restore. Try a different budget or Adaptive.')
    print(f'Repairing {len(singular)} singular edges over {len(faces)} solver faces.', flush=True)
    bmesh.ops.delete(bm, geom=list(faces), context='FACES')
    return len(singular)


def repair_openings(bm, label):
    """Seal small solver pinholes only on the derivative, never on a source."""
    borders = [e for e in bm.edges if e.is_boundary]
    defects = sum(not e.is_manifold and not e.is_boundary for e in bm.edges)
    if borders or defects:
        print(f'{label}: {len(borders)} boundary and {defects} multiple or loose edges.', flush=True)
    if not borders:
        return 0
    if len(borders) > 160:
        raise ValueError('Too many edges were left open by the solver. Try Adaptive.')
    added = bmesh.ops.holes_fill(bm, edges=borders, sides=18)['faces']
    if any(len(face.verts) > 4 for face in added):
        bmesh.ops.triangulate(bm, faces=[f for f in added if len(f.verts)>4])
    count = len(added)
    residual = {e for e in borders if e.is_valid and e.is_boundary}
    # A pinched boundary can contain several small cycles sharing one
    # vertex. Blender's hole fill leaves these alone. Split the walks at
    # repeated vertices and cap each short cycle independently.
    while residual:
        start = next(iter(residual))
        path, seen = [], {}
        v = start.verts[0]
        while v not in seen:
            seen[v] = len(path)
            path.append(v)
            edge = next((e for e in v.link_edges if e in residual), None)
            if edge is None:
                raise ValueError('The solver left an incomplete boundary. Try another budget or Adaptive.')
            residual.remove(edge)
            v = edge.other_vert(v)
        i = seen[v]
        cycle = path[i:]
        residual.update(bm.edges.get((path[j], path[j+1])) for j in range(i))
        if not 3 <= len(cycle) <= 18:
            raise ValueError('The working volume has a large hole. Check the original or choose Adaptive.')
        mid = sum((x.co for x in cycle), Vector())/len(cycle)
        hub = bm.verts.new(mid)
        for a, b in zip(cycle, cycle[1:]+cycle[:1]):
            bm.faces.new([a, b, hub])
        count += 1
    return count


def split_junctions(bm):
    """Split disconnected face fans that share only a vertex after closing holes."""
    nodes = [v for v in bm.verts if not v.is_manifold]
    if len(nodes) > 24:
        raise ValueError('Too many pinched vertices. Choose a different budget or Adaptive.')
    split = 0
    for v in nodes:
        if not v.is_valid or v.is_manifold:
            continue
        if any(not e.is_manifold for e in v.link_edges):
            continue
        todo = set(v.link_faces)
        fans = []
        while todo:
            pending = [min(todo, key=lambda face: face.index)]
            current = []
            while pending:
                face = pending.pop()
                if face not in todo:
                    continue
                todo.remove(face)
                current.append(face)
                for edge in face.edges:
                    if v in edge.verts:
                        pending.extend(f for f in edge.link_faces if f in todo)
            fans.append(current)
        fans.sort(key=len, reverse=True)
        for fan in fans[1:]:
            neighbors = {e.other_vert(v) for f in fan for e in f.edges if v in e.verts}
            mean = sum((x.co for x in neighbors), Vector())/len(neighbors)
            other = bm.verts.new(v.co.lerp(mean, .16))
            for f in fan:
                fresh = bm.faces.new([other if x == v else x for x in f.verts])
                fresh.material_index = f.material_index
                fresh.smooth = f.smooth
            bmesh.ops.delete(bm, geom=fan, context='FACES')
            split += 1
    return split


def restore_details(obj, warp, cages, report):
    mesh = obj.data
    points = attribute(mesh.vertices, 'co', 3)
    warp.apply(points, inverse=True)
    mesh.vertices.foreach_set('co', points.ravel())
    mesh.update()
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        report['repaired_junctions'] = repair_junctions(bm)
        report['closed_pinholes'] = repair_openings(bm, 'Quad solver')
        metadata = {}
        for cage in cages:
            vertices, faces = attach_cage(bm, cage)
            metadata[cage.side.lower()] = dict(vertices=len(vertices), quads=len(cage.quads), joined_faces=faces)
        report['closed_pinholes'] += repair_openings(bm, 'Wrist assembly')
        report['split_junctions'] = split_junctions(bm)
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        bm.normal_update()
        count = sum(not e.is_manifold or not e.is_contiguous for e in bm.edges)
        vertices = sum(not v.is_manifold for v in bm.verts)
        print('Remaining defects:', count, 'edges,', vertices, 'vertices', flush=True)
        if count or vertices:
            raise ValueError(f'The remesh has {count} invalid edges and {vertices} pinched vertices. Try another budget or Adaptive.')
        bm.to_mesh(mesh)
        report['restored_hands'] = metadata
    finally:
        bm.free()
    mesh.update()
