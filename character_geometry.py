"""Character Workshop. Exact triangle intersections, independent UV corners and welded transition strips."""
from dataclasses import dataclass
import math

import numpy as np

from character_hands import hand_surface


def rotation(angles):
    """Three.js Euler XYZ in degrees."""
    a, b, c = np.radians(angles)
    x, y, z = np.sin([a, b, c])
    u, v, w = np.cos([a, b, c])
    return np.array([[v*w, -v*z, y], [u*z+x*y*w, u*w-x*y*z, -x*v],
                     [x*z-u*y*w, x*w+u*y*z, u*v]], dtype='f')


def node_matrix(node):
    if 'matrix' in node:
        matrix = np.asarray(node['matrix'], dtype=float).reshape(4, 4).T
    else:
        matrix = np.eye(4)
        x, y, z, w = node.get('rotation', [0, 0, 0, 1])
        matrix[:3, :3] = np.array([
            [1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
            [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
            [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]]) * node.get('scale', [1, 1, 1])
        matrix[:3, 3] = node.get('translation', [0, 0, 0])
    if not np.isfinite(matrix).all() or not np.allclose(matrix[3], [0, 0, 0, 1]):
        raise ValueError('Invalid placement in the static model.')
    return matrix


def primitives(data):
    roots = data['scenes'][data.get('scene', 0)]['nodes']
    pending, seen = [(i, np.eye(4)) for i in roots], set()
    while pending:
        i, transform = pending.pop()
        if type(i) is not int or i < 0 or i in seen:
            raise ValueError('Invalid or repeated node in the GLB hierarchy.')
        seen.add(i)
        node = data['nodes'][i]
        matrix = transform @ node_matrix(node)
        pending.extend((child, matrix) for child in node.get('children', []))
        if 'mesh' in node:
            for part in data['meshes'][node['mesh']]['primitives']:
                yield matrix, part


@dataclass
class Surface:
    p: np.ndarray
    f: np.ndarray
    uv: np.ndarray
    colors: np.ndarray
    material: np.ndarray

    def compact(self):
        keep = np.zeros(len(self.p), bool)
        keep[self.f] = True
        self.p = self.p[keep]
        self.f = (np.cumsum(keep, dtype='i') - 1)[self.f]

    def append(self, other):
        start = len(self.p)
        self.p = np.concatenate((self.p, other.p))
        self.extend(other.f + start, other.uv, other.colors, other.material)
        return start

    def extend(self, f, uv, colors, material):
        self.f = np.concatenate((self.f, f))
        self.uv = np.concatenate((self.uv, uv))
        self.colors = np.concatenate((self.colors, colors))
        self.material = np.concatenate((self.material, material))


def load_mesh(path, label, materials, head=None):
    """Apply nested scene transforms and weld position duplicates without merging UV charts."""
    from glb_data import read, accessor
    data, binary = read(path)
    positions, indices, charts, colors, ids = [], [], [], [], []
    offset = 0
    for matrix, part in primitives(data):
        attr = part['attributes']
        p = accessor(data, binary, attr['POSITION']).astype('f')
        if not np.isfinite(p).all():
            raise ValueError('Invalid character coordinates.')
        p = p @ matrix[:3, :3].astype('f').T + matrix[:3, 3].astype('f')
        idx = accessor(data, binary, part['indices']) if 'indices' in part else np.arange(len(p))
        if idx.dtype.kind not in 'ui' or idx.min() < 0 or idx.max() >= len(p):
            raise ValueError('Invalid triangle indices.')
        f = idx.reshape(-1, 3).astype('i')
        if np.linalg.det(matrix[:3, :3]) < 0:
            f = f[:, ::-1]
        uv = np.zeros((len(p), 2), 'f')
        if 'TEXCOORD_0' in attr:
            uv[:] = accessor(data, binary, attr['TEXCOORD_0'])
        color = np.ones((len(p), 4), 'f')
        if 'COLOR_0' in attr:
            c = accessor(data, binary, attr['COLOR_0'])
            color[:, :c.shape[1]] = c
        if not np.isfinite(uv).all() or not np.isfinite(color).all():
            raise ValueError('Invalid UVs or colors in the source.')
        positions.append(p)
        indices.append(f + offset)
        charts.append(uv[f])
        colors.append(color[f])
        ids.append(np.full(len(f), materials.import_part(label, data, binary, part.get('material')), 'i'))
        offset += len(p)
    if not positions:
        raise ValueError('The active scene contains no visible mesh.')
    p = np.concatenate(positions)
    lo, hi = p.min(0), p.max(0)
    if not np.isfinite(p).all() or hi[1]-lo[1] < 1.e-7 or (hi-lo).max() > 10*(hi[1]-lo[1]):
        raise ValueError('Use Orientation & ground to place the character upright first.')
    key = np.ascontiguousarray(p + np.float32(0)).view('V12').ravel()
    _, unique, inverse = np.unique(key, return_index=True, return_inverse=True)
    p = (p[unique] - (hi+lo)/2) / (hi[1]-lo[1])
    if head:
        p = p @ rotation(head.rotation).T * head.size + np.asarray(head.center, 'f')
    else:
        p[:, 1] += .5
    # Stable keys on the glTF seam, independent of how each texture duplicated its vertices.
    f = inverse.ravel().astype('i')[np.concatenate(indices)]
    sorted_faces = np.sort(f, axis=1)
    ok = np.flatnonzero((sorted_faces[:, 0] != sorted_faces[:, 1]) & (sorted_faces[:, 1] != sorted_faces[:, 2]))
    _, first = np.unique(np.ascontiguousarray(sorted_faces[ok]).view('V12'), return_index=True)
    ok = np.sort(ok[first])
    return Surface(p, f[ok], np.concatenate(charts)[ok], np.concatenate(colors)[ok],
                   np.concatenate(ids)[ok])


def connected_labels(size, faces):
    """Connectivity over positions (including UV duplicates), using bounded array storage."""
    roots = np.arange(size, dtype='i')
    a, b = faces[:, [0, 0]].ravel(), faces[:, 1:].ravel()
    while len(a):
        x, y = roots[a], roots[b]
        active = x != y
        if not active.any():
            break
        a, b = a[active], b[active]
        np.minimum.at(roots, np.maximum(x, y), np.minimum(x, y))
        for _ in range(4):
            roots = roots[roots]
    return roots


def isolate_field(surface, field, ring, sign):
    """Do not cut an independent hip, collar or hair strand that enters a wrist/neck volume."""
    p, f = surface.p, surface.f
    active = field > 0
    hit = active[f]
    inside = hit.all(1)
    if not inside.any():
        return
    touch = hit.any(1) & ~inside
    # Include partial faces without connecting components through the retained side.
    tri = f[touch]
    first = tri[np.arange(len(tri)), active[tri].argmax(1)]
    links = np.where(active[tri], tri, first[:, None])
    labels = connected_labels(len(p), np.concatenate((f[inside], links)))
    # Vote by length of the actual crossing segment. Dense triangulation
    # on a collar must not outweigh a coarser neck inside it.
    e, k = np.nonzero(active[tri] != np.roll(active[tri], -1, axis=1))
    a, b = tri[e, k], tri[e, (k+1)%3]
    fraction = field[a]/(field[a]-field[b])
    ends = (p[a] + (p[b]-p[a])*fraction[:, None]).reshape(-1, 2, 3)
    length = np.linalg.norm(ends[:, 1]-ends[:, 0], axis=1)
    local = (ends.mean(1) - ring.center) @ rotation(ring.rotation)
    near = np.abs(local[:, 1]) < min(.012, ring.radius*.28)
    if not near.any():
        return
    radial = np.hypot(local[:, 0], local[:, 2]/ring.aspect)
    candidates = labels[first[near]]
    weights = length[near]*np.maximum(0., 1 - radial[near]/ring.radius)**2
    if weights.sum() < 1.e-8:
        return
    votes = np.bincount(candidates, weights=weights)
    if np.count_nonzero(votes) > 1:
        # A dense cuff or collar can put more edges on the plane than the
        # part itself. Reward components that actually continue into the
        # selection, without privileging an unrelated, far-away surface.
        axial = (p[active]-np.asarray(ring.center, 'f')) @ rotation(ring.rotation)[:, 1]*sign
        reach = np.zeros(len(p), 'f')
        np.maximum.at(reach, labels[active], axial)
        depth = min(ring.depth*.31, ring.radius*.57)
        votes *= .08+.92*np.minimum(1., reach[:len(votes)]/depth)
    chosen = votes.argmax()
    # Keep disconnected parts outside the main removal, unless fully inside:
    # e.g. detached eyeballs on the old head must go with it.
    connected = np.zeros(len(p), bool)
    connected[labels[first]] = True
    field[active & connected[labels] & (labels != chosen)] = -1.


def cut_field(points, ring, sign, protected):
    # A finite, gently flared elliptical volume. Keep this formula in sync with the viewer.
    q = (points - np.asarray(ring.center, 'f')) @ rotation(ring.rotation)
    axial = q[:, 1] * sign
    radial = np.hypot(q[:, 0], q[:, 2]/ring.aspect)
    value = np.minimum(np.minimum(axial, ring.depth - axial), ring.radius + .32*axial - radial)
    for brush in protected:
        delta = points - np.asarray(brush.center, 'f')
        value = np.minimum(value, np.sqrt(np.einsum('ij,ij->i', delta, delta)) - brush.radius)
    # Ensure no vertex lies exactly on both sides of the cut.
    value[np.abs(value) < 1.e-7] = -1.e-7
    return value


def contours(edges, label):
    """Directed, simple closed boundaries only. Never silently bridge across a tear."""
    if len(edges) > 32000:
        raise ValueError(f'{label} intersects too many edges. Narrow the ring or simplify the source.')
    next_vertex = dict(edges.tolist())
    if len(next_vertex) != len(edges) or set(next_vertex) != set(next_vertex.values()):
        raise ValueError(f'{label} crosses an opening or a non-manifold area. Move the ring to intact skin.')
    loops = []
    while next_vertex:
        j = next(iter(next_vertex))
        loop = []
        while j in next_vertex:
            loop.append(j)
            j = next_vertex.pop(j)
        if len(loop) < 3 or len(loop) > 12000:
            raise ValueError(f'{label} needs a simpler closed contour.')
        loops.append(np.array(loop, dtype='i'))
    return loops


def cut(surface, ring, sign, label, protected=()):
    """Clip in two vectorized passes. One shared intersection per undirected source edge."""
    p, f = surface.p, surface.f
    field = cut_field(p, ring, sign, protected)
    if ring.isolate:
        isolate_field(surface, field, ring, sign)
    removed = field > 0
    counts = removed[f].sum(1)
    keep = counts == 0
    selected = np.flatnonzero((counts == 1) | (counts == 2))
    if not len(selected) or not keep.any():
        raise ValueError(f'{label} misses its surface. Adjust the ring position and radius.')
    tri = f[selected]
    one = counts[selected] == 1
    # Rotate each triangle so index zero is the vertex alone on its side.
    first = np.argmax(removed[tri] == one[:, None], axis=1)
    order = (first[:, None] + np.arange(3)) % 3
    rows = np.arange(len(tri))[:, None]
    tri = tri[rows, order]
    edge = np.stack((tri[:, [0, 0]], tri[:, 1:]), -1).reshape(-1, 2)
    pairs, inverse = np.unique(np.sort(edge, axis=1), return_inverse=True, axis=0)
    a, b = pairs.T
    axis = rotation(ring.rotation)[:, 1]*sign
    # A coarse triangle can span the ring and the side wall. Interpolate the
    # actual plane, not the min of the volume distances at the endpoints.
    plane = (p-np.asarray(ring.center, 'f')) @ axis
    plane[np.abs(plane) < 1.e-7] = -1.e-7
    def fractions(i, j):
        x, y = field[i], field[j]
        u, v = plane[i], plane[j]
        crosses = (u>0) != (v>0)
        return np.where(crosses, u / np.where(crosses, u-v, 1.), x/(x-y))
    t = fractions(a, b)
    intersections = p[a] + (p[b] - p[a])*t[:, None]
    new = inverse.reshape(-1, 2).astype('i') + len(p)
    oriented = new.copy()
    oriented[one] = new[one, ::-1]
    loops = contours(oriented, label)
    surface.p = np.concatenate((p, intersections))
    lengths = [np.linalg.norm(surface.p[x] - surface.p[np.roll(x, 1)], axis=1).sum() for x in loops]
    normal = rotation(ring.rotation)[:, 1]*sign
    def area(loop):
        local = surface.p[loop] - ring.center
        return -np.cross(local, np.roll(local, -1, axis=0)).sum(0) @ normal
    loops.sort(key=area, reverse=True)
    loop = loops[0]
    if area(loop) <= 1.e-9:
        raise ValueError(f'{label} has no outward-facing contour. Check the source normals and placement.')
    q = (surface.p[loop] - ring.center) @ rotation(ring.rotation)
    if np.percentile(np.abs(q[:, 1]), 95) > max(.00015, ring.radius*.025):
        raise ValueError(f'{label} cuts through the side of the selection. Enlarge the ring or extend its depth.')
    if len(loops) > 64 or sum(sorted(lengths)[:-1]) > max(lengths) * 1.15:
        raise ValueError(f'{label} catches several large surfaces. Move the ring away from clothing or hair.')
    factors = fractions(tri[:, :1], tri[:, 1:])
    # Cases: [old0, A, B] or [A, old1, old2] + [A, old2, B].
    def remap(corners):
        source = corners[selected][rows, order]
        extra = source[:, :1] + (source[:, 1:] - source[:, :1]) * factors[:, :, None]
        first = np.stack((source[:, 0], extra[:, 0], extra[:, 1]), axis=1)
        first[one] = np.stack((extra[one, 0], source[one, 1], source[one, 2]), axis=1)
        second = np.stack((extra[one, 0], source[one, 2], extra[one, 1]), axis=1)
        return np.concatenate((corners[keep], first, second))
    first = np.column_stack((tri[:, 0], new))
    first[one] = np.column_stack((new[one, 0], tri[one, 1:]))
    second = np.column_stack((new[one, 0], tri[one, 2], new[one, 1]))
    surface.f = np.concatenate((f[keep], first, second))
    surface.uv = remap(surface.uv)
    surface.colors = remap(surface.colors)
    m = surface.material
    surface.material = np.concatenate((m[keep], m[selected], m[selected[one]]))
    return loops


def contour_reversal(points, ring):
    """Fraction of signed area that travels backwards around the rim centre."""
    q = (points-ring.center) @ rotation(ring.rotation)
    x, z = (q-(q.max(0)+q.min(0))*.5)[:, ::2].T
    cross = x*np.roll(z, -1) - z*np.roll(x, -1)
    area = abs(cross.sum())
    return max(0., float((np.abs(cross).sum()/max(area, 1.e-12)-1)*.5))


def fitted_cut(mesh, ring, sign, label, mask, project, shifts, max_inward):
    """Prefer the exact plane. An optional, bounded search avoids tiny source tears.

    Never enlarge the removal area laterally or move any protected point.
    Record changes in millimetres for reproducible review in the editor.
    """
    errors = []
    normal = rotation(ring.rotation)[:, 1]*sign
    limit = min(.006/project.height_m, ring.radius*.09)
    step = limit/6
    fallback = None
    for k in ([0, -1, 1, -2, 2, -3, 3, -4, 4, -5, 5, -6, 6] if project.snap_cuts else [0]):
        amount = k*step
        if amount > max_inward:
            continue
        candidate = ring.model_copy(deep=True)
        candidate.center = (np.array(ring.center) + amount*normal).tolist()
        # cut replaces arrays. Work with a shallow snapshot until every check has passed.
        trial = Surface(**vars(mesh))
        try:
            loops = cut(trial, candidate, sign, label, mask)
        except ValueError as exc:
            if not fallback and not any(key in str(exc) for key in ('opening', 'closed contour', 'several large surfaces')):
                if not errors:
                    raise
            errors.append(exc)
            continue
        # A tangential cut at a hood can double back over the neck. Prefer
        # the closest clean plane. Keep the requested contour if moving it
        # brings no clear benefit or the search is disabled.
        score = contour_reversal(trial.p[loops[0]], candidate)
        if not fallback or score < fallback[0]*.67:
            fallback = score, trial, loops, candidate, amount
        if score < .04 or not project.snap_cuts:
            break
        del trial
    if not fallback:
        raise errors[0]
    score, trial, loops, candidate, amount = fallback
    mesh.p, mesh.f, mesh.uv = trial.p, trial.f, trial.uv
    mesh.colors, mesh.material = trial.colors, trial.material
    if amount:
        shifts.append(dict(region=label, center=candidate.center, shift_mm=round(
            float(amount*sign*project.height_m*1000), 3)))
    return loops


def clean_clipped_fragments(mesh, groups, protected):
    """Only remove small separate remnants that acquired a secondary cut edge.

    An intact accessory, a protected point or a fragment attached to the main
    silhouette must survive. Keep the vertex indices stable until all joins.
    """
    secondary = [loop for loops, _ in groups for loop in loops[1:]]
    if not secondary:
        return 0
    labels = connected_labels(len(mesh.p), mesh.f)
    needed = {labels[loops[0][0]] for loops, _ in groups}
    sizes = np.bincount(labels)
    remove = set()
    for loops, ring in groups:
        for loop in loops[1:]:
            key = labels[loop[0]]
            if key in needed or key in remove or sizes[key] > 6000:
                continue
            p = mesh.p[labels == key]
            local = (p-ring.center) @ rotation(ring.rotation)
            if (np.max(np.abs(local[:, 1])) > min(.03, ring.radius*.6)
                    or np.max(np.hypot(local[:, 0], local[:, 2]/ring.aspect)) > ring.radius
                    or np.linalg.norm(np.ptp(p, axis=0)) > min(.04, ring.radius*.58)):
                continue
            if any(np.linalg.norm(p-b.center, axis=1).min() <= b.radius for b in protected):
                continue
            remove.add(key)
    if remove:
        keep = ~np.isin(labels[mesh.f[:, 0]], list(remove))
        mesh.f, mesh.uv = mesh.f[keep], mesh.uv[keep]
        mesh.colors, mesh.material = mesh.colors[keep], mesh.material[keep]
        for loops, _ in groups:
            loops[:] = [loop for loop in loops if labels[loop[0]] not in remove]
    return len(remove)


def hand_mesh(hand, side, material, skin):
    p, f, uv, colors, _ = hand_surface(hand.shape)
    # Canonical lateral, distal, dorsal axes. Mirror handedness once.
    axes = np.array([[0, 0, side], [0, -1, 0], [1, 0, 0]], 'f')
    frame = rotation(hand.cut.rotation)
    root = np.asarray(hand.cut.center, 'f') + np.asarray(hand.offset, 'f') - frame[:, 1]*hand.gap
    p = (p * hand.size) @ (frame @ rotation(hand.rotation) @ axes).T + root
    if side == -1:
        # Reverse each quad while retaining its paired [012, 023] split.
        pair = np.arange(len(f)) ^ 1
        f, uv = f[pair][:, [0, 2, 1]], uv[pair][:, [0, 2, 1]]
    color = np.ones((len(p), 4), 'f')
    color[:, :3] = np.minimum(colors * skin, 1)
    nail = np.clip((colors[:, :1]-1.12)/.2, 0, 1)
    color[:, :3] += .28*nail*(np.array([.78, .50, .43])-color[:, :3])
    # Catmull-Clark inserts one midpoint per wrist edge, after the control vertices.
    rim = np.flatnonzero(np.abs((p-root) @ (frame @ rotation(hand.rotation))[:, 1]) < 1.e-6)
    if len(rim) != 64:
        raise ValueError('The wrist opening could not be located.')
    mask = np.zeros(len(p), bool)
    mask[rim] = True
    e = np.stack((f, np.roll(f, -1, axis=1)), axis=-1).reshape(-1, 2)
    boundary = contours(e[mask[e].all(1)], 'Wrist')[0]
    return Surface(p, f, uv, color[f], np.full(len(f), material, 'i')), boundary


def circle_parameters(points):
    steps = np.linalg.norm(np.roll(points, -1, axis=0) - points, axis=1)
    if not np.isfinite(steps).all() or steps.sum() < 1.e-6:
        raise ValueError('A contour collapsed. Move its cut away from a tip or a crease.')
    return np.concatenate(([0.], np.cumsum(steps, dtype=float))) / steps.sum(dtype=float)


def periodic_samples(values, times, samples):
    return np.column_stack([np.interp(samples, times, np.r_[v, v[0]]) for v in values.T])


def smooth_ring(values, passes):
    a = values
    for _ in range(passes):
        a = (2*a + np.roll(a, -1, axis=0) + np.roll(a, 1, axis=0)) * .25
    return a


def join_strips(a, b, ta, tb, low, high):
    """Advance the closest perimeter midpoint on unequal loops, including a UV seam at 1."""
    steps = np.concatenate(((ta[1:]+ta[:-1])/2, (tb[1:]+tb[:-1])/2))
    first = np.argsort(steps, kind='stable') < len(a)
    i = np.cumsum(first, dtype='i') - first
    j = np.cumsum(~first, dtype='i') - ~first
    k, m = i + first, j + ~first
    faces = np.column_stack((a[i % len(a)], b[j % len(b)], np.where(first, a[k % len(a)], b[m % len(b)])))
    uv = np.empty((len(faces), 3, 2), 'f')
    uv[:, 0, 0], uv[:, 1, 0], uv[:, 2, 0] = ta[i], tb[j], np.where(first, ta[k], tb[m])
    uv[:, 0, 1], uv[:, 1, 1], uv[:, 2, 1] = low, high, np.where(first, low, high)
    return faces, uv


def verify_seam(surface, vertices, label):
    """Every incident edge must have two opposing faces, after positional welding."""
    mask = np.zeros(len(surface.p), bool)
    mask[vertices] = True
    f = surface.f[mask[surface.f].any(1)]
    e = np.stack((f, np.roll(f, -1, axis=1)), axis=-1).reshape(-1, 2)
    e = e[mask[e].any(1)]
    _, inverse, count = np.unique(np.sort(e, axis=1), return_inverse=True, return_counts=True, axis=0)
    if (count != 2).any() or np.bincount(inverse.ravel(), weights=np.sign(e[:, 0]-e[:, 1])).any():
        raise ValueError(f'{label} has an open edge or an overlap. Move the cut onto a continuous surface.')
    return len(count)


def seal_liners(mesh, loops, palette, materials, name):
    """Close secondary contours (hollow sources and small detached details) independently."""
    if not loops:
        return
    additions, faces, uvs, colors = [], [], [], []
    for loop in loops:
        v = mesh.p[loop]
        center = len(mesh.p) + len(additions)
        additions.append(v.mean(0))
        faces.append(np.column_stack((np.roll(loop, -1), loop, np.full(len(v), center, 'i'))))
        t = 2*np.pi*circle_parameters(v)[:-1]
        uv = np.column_stack((np.cos(t), np.sin(t)))*.46 + .5
        uvs.append(np.stack((np.roll(uv, -1, axis=0), uv, np.full_like(uv, .5)), axis=1))
        c = palette[loop]
        colors.append(np.stack((np.roll(c, -1, axis=0), c, np.broadcast_to(c.mean(0), c.shape)), axis=1))
    mesh.p = np.concatenate((mesh.p, np.array(additions, 'f')))
    faces = np.concatenate(faces)
    material = materials.solid(name + ' lining')
    mesh.extend(faces, np.concatenate(uvs).astype('f'), np.concatenate(colors).astype('f'),
                np.full(len(faces), material, 'i'))
    verify_seam(mesh, np.concatenate(loops), name)


def fair_seam(mesh, seam, settings, scale):
    """Relax a narrow geodesic neighborhood, fading out before fine detail.

    Limit displacement in body units and back off if any incident triangle
    would flip. A nearby sleeve, hip or lock of hair is not a neighbor.
    """
    strength = settings.smooth
    if not strength:
        return 0
    points = mesh.p
    zone = np.zeros(len(points), bool)
    pad = min(.012, scale*.2)
    lo, hi = points[seam].min(0)-pad, points[seam].max(0)+pad
    in_box = np.all((points >= lo) & (points <= hi), axis=1)
    local = mesh.f[in_box[mesh.f].any(1)]
    if len(local) > 400000:
        local = mesh.f[np.isin(mesh.f, seam).any(1)]
        in_box[:] = False
        in_box[seam] = True
    ids, inv = np.unique(local, return_inverse=True)
    faces = inv.reshape(-1, 3)
    p = points[ids].astype(float)
    x, y = faces.ravel(), np.roll(faces, -1, axis=1).ravel()
    distance = np.full(len(p), np.inf)
    zone[seam] = True
    distance[zone[ids]] = 0.
    length = np.linalg.norm(p[x]-p[y], axis=1)
    for _ in range(10):
        np.minimum.at(distance, x, distance[y]+length)
        np.minimum.at(distance, y, distance[x]+length)
    t = np.clip(1.-distance/pad, 0, 1)
    weight = strength * (t*t*(3.-2.*t)) * in_box[ids]
    for brush in settings.protected:
        weight[np.linalg.norm(p-brush.center, axis=1) <= brush.radius] = 0
    count = np.maximum(1, np.bincount(x, minlength=len(p)))
    weight[count < 3] = 0
    # Per-corner neighbor average on oriented triangles. Keep motion small
    # even where a very coarse arm meets a finely sampled hand.
    q = p.copy()
    bound = min(.0022, scale*.037)
    for _ in range(12):
        avg = np.stack([np.bincount(x, weights=q[y, k], minlength=len(p)) for k in range(3)], axis=1)
        step = q-p + (avg/count[:, None]-q)*(.57*weight[:, None])
        limit = bound*weight / np.maximum(1.e-10, np.linalg.norm(step, axis=1))
        q = p + step*np.minimum(1, limit[:, None])
    def normal(v):
        a, b, c = v[faces].transpose(1, 0, 2)
        return np.cross(b-a, c-a)
    ref = normal(p)
    floor = np.einsum('ij,ij->i', ref, ref)*.075
    for iteration in range(30):
        bad = np.einsum('ij,ij->i', ref, normal(q.astype('f').astype(float))) < floor
        if not bad.any():
            points[ids] = q
            return int(np.count_nonzero(np.any(q.astype('f') != p, axis=1)))
        v = faces[bad]
        q[v] = p[v]+(.43 if iteration < 8 else 0.)*(q[v]-p[v])
    return 0


def blend_wrist(palm, rim, arm, loop, hand, materials, skin, settings):
    """Fit the wrist to a skin-like contour. A large cuff keeps its own shape and color."""
    from character_materials import srgb, hex_color
    reference = materials.boundary(arm, loop)[loop, :3]
    local = np.median(reference, axis=0)
    frame = rotation(hand.cut.rotation) @ rotation(hand.rotation)
    a = arm.p[loop] @ frame
    b = palm.p[rim] @ frame
    center = (b.min(0)+b.max(0))/2
    ratio = np.ptp(a[:, ::2], axis=0)/np.maximum(1.e-6, np.ptp(b[:, ::2], axis=0))
    delta = srgb(local)-srgb(skin)
    bare = bool(ratio.max() < 1.56 and ratio.min() > .58 and
                abs(delta.mean()) < .23 and np.linalg.norm(delta-delta.mean()) < .143)
    if bare:
        p = palm.p @ frame - center
        # A smooth transition to the measured wrist width leaves the palm and digits intact.
        u = np.clip(1. + p[:, 1]/(.235*hand.size), 0, 1)
        weight = (1.-(1.-settings.smooth)**2)*(u*u*(3-2*u))[:, None]
        p[:, ::2] *= 1 + np.clip(ratio-1, -.25, .36)*weight
        # Absorb small offsets between the actual arm and the ring centre.
        # Leave deliberately translated hands in place.
        if np.linalg.norm(hand.offset) < hand.size*.03:
            shift = (a.min(0)+a.max(0))*.5-center
            p[:, ::2] += np.clip(shift[::2], -.015*hand.size, .015*hand.size)*weight
        palm.p = ((p+center) @ frame.T).astype('f')
        if settings.skin.reference != 'off':
            profile = settings.skin
            u = np.clip(1. + p[:, 1]/(.48*hand.size), 0, 1)
            weight = (u*u*(3-2*u)*profile.blend)[palm.f]
            palm.colors[:, :, :3] += weight[:, :, None]*(local-skin)
    return dict(sample=hex_color(srgb(local)), exposed_skin=bare)


def neck_transition(mesh, a, b, axis, project):
    """Smooth the radial profile across both source rims as well as the new strip.

    A field in (height, angle) keeps hair, the chin and loose clothing out of
    the average. Normalize the sampling density before filtering along the neck
    so an HD face cannot dominate a more sparsely sampled body.
    """
    if not project.smooth:
        return
    ca, cb = [(mesh.p[q].min(0)+mesh.p[q].max(0))*.5 for q in (a, b)]
    ra, rb = [float(np.median(np.linalg.norm(mesh.p[q]-c, axis=1))) for q, c in ((a, ca), (b, cb))]
    radius = min(ra, rb)
    gap = float((cb-ca) @ axis)
    if radius < .003 or max(ra, rb) > radius*1.85 or gap > radius:
        return
    center = (ca+cb)*.5
    basis = np.cross(axis, np.eye(3)[np.argmin(np.abs(axis))])
    basis /= np.linalg.norm(basis)
    extent = .91*radius+gap*.5
    live = np.zeros(len(mesh.p), bool)
    live[mesh.f] = True
    ids = np.flatnonzero(live & (np.abs((mesh.p-center) @ axis) < extent))
    delta = mesh.p[ids]-center
    h = delta @ axis
    radial = delta-h[:, None]*axis
    r = np.linalg.norm(radial, axis=1)
    expected = ra+(rb-ra)*np.clip(.5+h/gap, 0., 1.)
    near = np.abs(r-expected) < .7*radius
    # Keep separate shells out of the filter. A donor can contain a
    # second inward-facing skin millimetres below its visible surface.
    live[:] = False
    live[ids[near]] = True
    band = mesh.f[live[mesh.f].all(1)]
    labels = connected_labels(len(mesh.p), band)
    near &= np.isin(labels[ids], np.unique(labels[np.r_[a, b]]))
    if near.sum() < 384:
        return
    ids, h, radial, r, expected = (v[near] for v in (ids, h, radial, r, expected))
    angle = np.arctan2(radial @ np.cross(axis, basis), radial @ basis)
    n = 72
    u, v = (n-1)*(.5+.5*h/extent), (angle/(2*np.pi)+.5)*n
    ij = np.rint(u).astype('i'), np.rint(v).astype('i') % n
    masses = np.zeros((n, n))
    field = np.zeros_like(masses)
    weight = np.exp(-.5*((r-expected)/(.265*radius))**2)
    np.add.at(masses, ij, weight)
    np.add.at(field, ij, weight*r)
    field /= np.maximum(1., masses)
    masses = np.minimum(1., masses)
    # A wider axial filter removes the abrupt change in slope at the two
    # planes. The angular support deliberately stays narrow.
    d = np.abs(np.subtract.outer(np.arange(n), np.arange(n)))
    lateral = np.exp(-.5*(np.minimum(d, n-d)/1.44)**2)
    axial = np.exp(-.5*(d*(2*extent/(n-1))/(radius*.38))**2)
    den = axial @ masses @ lateral
    field = (axial @ field @ lateral) / np.maximum(1.e-9, den)
    i = np.clip(np.floor(u).astype('i'), 0, n-2)
    j = np.floor(v).astype('i')
    def column(k):
        return field[k, j % n]*(1-v+j)+field[k, (j+1) % n]*(v-j)
    target = column(i)*(1-u+i)+column(i+1)*(u-i)
    edge = np.maximum(0., np.abs(h)-gap*.5)
    t = np.clip(1.-edge/(radius*.85), 0, 1)
    distance = np.clip((.61-np.abs(r-target)/radius)/.36, 0, 1)
    distance *= np.clip((.7-np.abs(r-expected)/radius)/.19, 0, 1)
    fade = t*t*(3-2*t)*distance*distance*(3-2*distance)
    for mark in project.protected:
        d = np.linalg.norm(mesh.p[ids]-mark.center, axis=1)
        fade *= np.clip((d-mark.radius)/max(.001, radius*.16), 0, 1)
    shift = np.clip(target-r, -.205*radius, .205*radius)*fade*(1.-(1.-project.smooth)**1.55)
    mesh.p[ids] += (shift/np.maximum(1.e-9, r))[:, None]*radial


def cuff_profile(alpha):
    t = min(1., alpha/.84)
    return t*t*(3-2*t)


def bridge(mesh, loops_a, loops_b, materials, project, label, axis, cuff=False):
    """Pair loops by their winding and normalized arc length, never by anatomical vertex IDs."""
    a, b = loops_a[0], loops_b[0][::-1]
    if np.intersect1d(a, b).size:
        raise ValueError('Two cut regions overlap.')
    va, vb = mesh.p[a], mesh.p[b]
    ca, cb = (va.min(0) + va.max(0))/2, (vb.min(0) + vb.max(0))/2
    gap = (cb-ca) @ axis
    width = max(np.ptp(va, axis=0).max(), np.ptp(vb, axis=0).max())
    if gap < .0001 or gap > width * 1.4 or np.linalg.norm(cb - ca - gap*axis) > width * .75:
        raise ValueError(f'{label} rings are misaligned. Leave a small positive gap towards the new part.')
    # The nearest relative direction, not nearest world position, avoids twisting when offset.
    start = np.argmax(np.linalg.norm(va-ca, axis=1))
    a = np.roll(a, -start)
    radial = vb-cb
    match = np.argmax((radial @ (mesh.p[a[0]]-ca)) / np.maximum(1.e-8, np.linalg.norm(radial, axis=1)))
    b = np.roll(b, -match)
    ta, tb = circle_parameters(mesh.p[a]), circle_parameters(mesh.p[b])
    bins = max(24, min(1024, round((len(a) + len(b))*.5)))
    t = np.linspace(0, 1, bins+1)
    left = periodic_samples(mesh.p[a], ta, t[:-1])
    right = periodic_samples(mesh.p[b], tb, t[:-1])
    # Use circular correlation to refine the phase on irregular contours.
    def phase(v):
        return np.fft.rfft(v-v.mean(0), axis=0)
    lag = np.argmax(np.fft.irfft((phase(left).conj()*phase(right)).sum(1), n=bins))
    b = np.roll(b, -int(np.argmin(np.abs(tb[:-1]-lag/bins))))
    tb = circle_parameters(mesh.p[b])
    right = periodic_samples(mesh.p[b], tb, t[:-1])
    if np.percentile((right-left) @ axis, 5) <= 0:
        raise ValueError(f'{label} cut planes cross. Increase the gap or align their angles.')
    palette = materials.boundary(mesh, np.concatenate(loops_a + loops_b))
    seal_liners(mesh, loops_a[1:] + loops_b[1:], palette, materials, label)
    c0 = periodic_samples(palette[a], ta, t[:-1])
    c1 = periodic_samples(palette[b], tb, t[:-1])
    rows = min(14, max(3, round(gap*bins / (math.pi*width))))
    edge = len(mesh.p)
    previous, old_t = a, ta
    positions, indices, charts, tones = [], [], [], []
    for r in range(1, rows+1):
        alpha = r / rows
        if r < rows:
            step = project.smooth * math.sin(alpha*math.pi)
            # Avoid stretching a jacket color over the entire new wrist.
            u = cuff_profile(alpha) if cuff else alpha+project.smooth*alpha*(1-alpha)*(2*alpha-1)
            curve = (1-u)*left + u*right
            curve += (alpha-u) * ((right-left) @ axis)[:, None]*axis
            positions.append(curve + step*(smooth_ring(curve, min(48, bins//7))-curve))
            blend = project.skin.blend
            mix = np.clip((alpha-.49)*3.2, 0., 1.) if cuff else alpha*alpha*(3-2*alpha)
            color = (1-mix)*c0 + mix*c1
            tones.append(color + blend*math.sin(alpha*math.pi)*(smooth_ring(color, 10)-color))
            current, now = np.arange(bins, dtype='i') + edge + (r-1)*bins, t
        else:
            current, now = b, tb
        f, uv = join_strips(previous, current, old_t, now, (r-1)/rows, alpha)
        indices.append(f)
        charts.append(uv)
        previous, old_t = current, now
    mesh.p = np.concatenate((mesh.p, np.concatenate(positions).astype('f')))
    triangles = np.concatenate(indices)
    # Liner center vertices were inserted between the sampled rim and the strip.
    padding = np.ones((edge-len(palette), 4), 'f')
    colors = np.concatenate((palette, padding, np.concatenate(tones).astype('f')))[triangles]
    material = materials.solid(label + ' transition')
    mesh.extend(triangles, np.concatenate(charts), colors, np.full(len(triangles), material, 'i'))
    seam = np.r_[a, b, np.arange(edge, len(mesh.p))]
    if label == 'Neck':
        neck_transition(mesh, a, b, axis, project)
    softened = fair_seam(mesh, seam, project, width)
    verified = verify_seam(mesh, seam, label)
    return dict(region=label, contours=[len(a), len(b)], sealed_linings=len(loops_a)+len(loops_b)-2,
                triangles=len(triangles), checked_edges=verified, smoothed_vertices=softened,
                gap_mm=round(float(gap)*project.height_m*1000, 2))


def assemble(stage, project, progress):
    from character_materials import MaterialBook
    materials = MaterialBook(stage, project.skin)
    progress('Reading the body and its materials', 8)
    body = load_mesh(stage / 'source.glb', 'Body', materials)
    body_mask = [s for s in project.protected if s.part == 'body']
    head = None
    if project.head:
        progress('Aligning the independent head', 16)
        head = load_mesh(stage / 'head.glb', 'Head', materials, project.head)
    source_faces = len(body.f) + (len(head.f) if head else 0)
    progress('Sampling skin and matching materials', 22)
    skin, skin_report = materials.harmonize(body, head, project)
    parts, body_cuts, removed, shifts = [], [], 0, []
    if head:
        progress('Cutting the two neck contours', 30)
        clearance = max(0., float((np.asarray(project.head.donor.center)-project.head.neck.center)
                                  @ rotation(project.head.neck.rotation)[:, 1])*.35)
        lower = fitted_cut(body, project.head.neck, 1, 'Body neck', body_mask, project, shifts, clearance)
        head_mask = [s for s in project.protected if s.part == 'head']
        upper = fitted_cut(head, project.head.donor, -1, 'Head base', head_mask, project, shifts, clearance)
        body_cuts.append((lower, project.head.neck))
        if project.clean_fragments:
            removed += clean_clipped_fragments(head, [(upper, project.head.donor)], head_mask)
        parts.append(('Neck', lower, head, upper, rotation(project.head.neck.rotation)[:, 1]))
    for side, hand, label in ((1, project.left, 'Left'), (-1, project.right, 'Right')):
        if not hand:
            continue
        progress(f'Building the {label.lower()} palm, thumb and fingers', 36 if side == 1 else 41)
        arm = fitted_cut(body, hand.cut, -1, label + ' wrist', body_mask, project, shifts, hand.gap*.5)
        body_cuts.append((arm, hand.cut))
        palm, rim = hand_mesh(hand, side, materials.hand(label + ' hand'), skin)
        skin_report[label.lower()] = blend_wrist(palm, rim, body, arm[0], hand, materials, skin, project)
        parts.append((label + ' wrist', arm, palm, [rim], -rotation(hand.cut.rotation)[:, 1]))
    if project.clean_fragments:
        removed += clean_clipped_fragments(body, body_cuts, body_mask)
    progress('Joining surfaces and checking every seam edge', 47)
    checks = []
    for name, first, other, last, axis in parts:
        offset = body.append(other)
        cuff = not skin_report.get(name.split()[0].lower(), {}).get('exposed_skin', True)
        checks.append(bridge(body, first, [loop + offset for loop in last], materials, project, name, axis, cuff))
    body.compact()
    if not np.isfinite(body.p).all() or not np.isfinite(body.colors).all():
        raise ValueError('Invalid surface after fitting. Check the ring placement.')
    progress('Passing the welded surface to Blender', 58)
    np.savez(stage / 'surface.npz', points=body.p*project.height_m, faces=body.f, uv=body.uv,
             colors=np.clip(body.colors, 0, 1), materials=body.material)
    materials.save()
    return dict(seams=checks, source_triangles=source_faces, skin=skin_report,
                removed_fragments=removed, adjusted_cuts=shifts)
