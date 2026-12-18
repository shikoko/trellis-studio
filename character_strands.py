"""Recover thin, elongated portrait details that fall outside the working volume."""
import numpy as np
from character_geometry import connected_labels


def smooth(samples):
    values = samples.copy()
    values[1:-1] = (2*samples[1:-1]+samples[:-2]+samples[2:])*.25
    return values


def measured_curve(points, height):
    """Estimate cross sections of an isolated strand. Reject sheets and forks."""
    centered = points-points.mean(0)
    axis = np.linalg.svd(centered, full_matrices=False)[2][0]
    if axis[2] > 0:
        axis *= -1
    position = centered @ axis
    length = float(np.ptp(position))
    if length < .014*height or length > .18*height:
        return None
    n = max(10, round(length/(.00125*height)))
    cells = np.minimum(n-1, ((position-position.min())*n/length).astype('i'))
    centers, widths = [], []
    for i in range(n):
        cluster = points[cells == i]
        if len(cluster) < 2:
            return None
        center = np.median(cluster, axis=0)
        centers.append(center)
        delta = cluster-center
        widths.append(np.percentile(np.linalg.norm(delta-np.outer(delta@axis, axis), axis=1), 75))
    centers = smooth(smooth(np.asarray(centers)))
    widths = smooth(np.array(widths))
    median, upper = np.percentile(widths, [50, 90])
    travel = np.linalg.norm(np.diff(centers, axis=0), axis=1)
    if (median < height*.00018 or median > height*.0014 or upper > height*.0023 or
            length < 13*median or travel.max() > height*.0048 or travel.sum() > length*1.65):
        return None
    # Wider sections can contain oblique cuts or an adjacent lock.
    return centers, np.clip(widths*.8, median*.3, median*1.19)


def unit(x):
    return x/max(1.e-12, np.linalg.norm(x))


def sweep(points, radii, sides=8):
    """Rotation-minimizing frame, quad rings and a closed tip on both sides."""
    ring, u = [], None
    a = np.arange(sides)[:, None]*(2*np.pi/sides)
    for i, (p, r) in enumerate(zip(points, radii)):
        tangent = unit(points[min(i+1, len(points)-1)]-points[max(0, i-1)])
        if u is None:
            u = np.eye(3)[np.argmin(np.abs(tangent))]
        u = unit(u-tangent*(u@tangent))
        v = np.cross(tangent, u)
        ring.append(p+r*(np.cos(a)*u+np.sin(a)*v))
    x = np.arange(len(points)*sides).reshape(-1, sides)
    y = np.roll(x, -1, axis=1)
    faces = np.stack((x[:-1], y[:-1], y[1:], x[1:]), -1).reshape(-1, 4)
    start, end = x.size, x.size+1
    caps = np.concatenate((np.stack((y[0],x[0],np.full(sides,start)),axis=1),
                           np.stack((x[-1],y[-1],np.full(sides,end)),axis=1)))
    vertices = np.vstack([*ring, points[0], points[-1]]).astype('f')
    return vertices, faces, caps


def attach(curve, height, tree):
    """Terminate the independent closed strand just outside the supporting mesh."""
    points, radii = curve
    anchored = False
    for _ in range(2):
        hit, normal, _, distance = tree.find_nearest(points[0])
        tangent = unit(points[0]-points[1])
        if distance < .004*height and tangent@unit(np.array(hit)-points[0]) > -.15:
            r = radii[0]
            direct = unit(np.array(hit)-points[0])
            first = np.array(hit)+np.array(normal)*(.000015*height+.17*r)
            middle = (.5*(first+points[0])-.32*r*tangent) if direct@tangent < .7 else .5*(first+points[0])
            points = np.vstack([first,middle,points])
            radii = np.r_[r*.16,r*.63,radii]
            anchored = True
        else:
            radii[:3] *= [.10,.51,.84]
        points, radii = points[::-1], radii[::-1]
    return (points, radii) if anchored else None


def recover(p, f, height, tree, max_faces):
    """Only consider signed exterior regions missing from the actual remeshed copy."""
    from mathutils.bvhtree import BVHTree
    from mathutils import Vector
    far = np.zeros(len(p), bool)
    for i, v in enumerate(p):
        point = Vector(v)
        hit, normal, _, distance = tree.find_nearest(point)
        if hit is not None and distance > .00155*height and (point-hit).dot(normal) > 0:
            far[i] = True
    outer = f[far[f].all(1)]
    if not len(outer):
        return []
    labels = connected_labels(len(p), outer)
    counts = np.bincount(labels)
    order = np.argsort(counts)[::-1]
    selected = []
    trees = []
    for label in order[:64]:
        if counts[label] < 64 or len(selected) >= 24:
            break
        if counts[label] > 40000:
            continue
        members = np.flatnonzero(labels == label)
        curve = measured_curve(p[members], height)
        if curve is None:
            continue
        result = attach(curve, height, tree)
        if result is None:
            continue
        path, radii = result
        for shrink in (1., .72, .5):
            vertices, quads, caps = sweep(path, radii*shrink)
            tris = np.vstack((quads[:, [0,1,2]],quads[:, [0,2,3]],caps))
            if len(tris) > max_faces:
                break
            bvh = BVHTree.FromPolygons(vertices.tolist(), tris.tolist(), all_triangles=True)
            if bvh.overlap(tree) or any(t.overlap(bvh) for t in trees):
                continue
            if any(not set(tris[i]).intersection(tris[j]) for i, j in bvh.overlap(bvh) if i < j):
                continue
            selected.append((vertices, quads, caps))
            trees.append(bvh)
            max_faces -= len(tris)
            break
    return selected



def restore_strands(src, low, target):
    """Add independent closed loops only where a labeled donor has lost narrow strands."""
    import bmesh
    import bpy
    from mathutils.bvhtree import BVHTree
    from character_volume import attribute
    from requad_blender import activate

    empty = dict(components=0, triangles=0)
    labels = [i for i, mat in enumerate(src.data.materials) if mat and mat.name.lower().startswith('head ')]
    if not labels or target < 80000:
        return empty
    high = src.data
    selected = np.isin(attribute(high.polygons, 'material_index', dtype='i'), labels)
    if not selected.any():
        return empty
    original = attribute(high.vertices, 'co', 3)
    height = float(np.ptp(original[:, 2]))
    faces = attribute(high.loops, 'vertex_index', dtype='i').reshape(-1, 3)
    indices, local = np.unique(faces[selected], return_inverse=True)
    mesh = low.data
    mesh.calc_loop_triangles()
    tree = BVHTree.FromPolygons(attribute(mesh.vertices, 'co', 3).tolist(),
                                attribute(mesh.loop_triangles, 'vertices', 3, 'i').tolist(), all_triangles=True)
    additions = recover(original[indices], local.reshape(-1, 3), height, tree, target//20)
    if not additions:
        return empty
    # Use Blender's actual quad diagonals for a final contact test. The donor
    # and the repaired copy stay unchanged if a single added surface fails.
    bm = bmesh.new()
    trial = bpy.data.meshes.new('Recovered strands')
    try:
        for points, quads, caps in additions:
            verts = [bm.verts.new(point) for point in points]
            for cells in (quads, caps):
                for cell in cells:
                    bm.faces.new([verts[j] for j in cell]).smooth = True
        if any(not e.is_contiguous or not e.is_manifold for e in bm.edges):
            return empty
        bm.normal_update()
        bm.to_mesh(trial)
        trial.update()
        trial.calc_loop_triangles()
        p = attribute(trial.vertices, 'co', 3)
        f = attribute(trial.loop_triangles, 'vertices', 3, 'i')
        a, b, c = p[f].transpose(1, 0, 2)
        if np.any(np.linalg.norm(np.cross(b-a, c-a), axis=1) < height*height*1.e-12):
            return empty
        test = BVHTree.FromPolygons(p.tolist(), f.tolist(), all_triangles=True)
        if test.overlap(tree) or any(not set(f[i]).intersection(f[j]) for i, j in test.overlap(test) if i < j):
            return empty
        obj = bpy.data.objects.new('Recovered strands', trial)
        bpy.context.collection.objects.link(obj)
        activate(low)
        obj.select_set(True)
        if 'FINISHED' not in bpy.ops.object.join():
            raise ValueError('Blender could not attach the recovered strands. Disable strand recovery and retry.')
        return dict(components=len(additions), triangles=len(f))
    finally:
        bm.free()
        if bpy.data.meshes.get('Recovered strands') == trial and not trial.users:
            bpy.data.meshes.remove(trial)
