"""Private Blender operations for anatomical reduction and PBR transfer on a separate copy."""
from tempfile import TemporaryDirectory

import bpy
import numpy as np
from mathutils import Matrix

from requad_blender import activate, remesh, source_mesh


from character_volume import attribute, discard, restore_details, support_volumes


def triangle_count(obj):
    return len(obj.data.loops) - 2*len(obj.data.polygons)


def clone(src):
    target = src.copy()
    target.data = src.data.copy()
    bpy.context.collection.objects.link(target)
    activate(target)
    return target


def priorities(obj, project):
    """Prefer semantic materials on Workshop outputs, falling back to an upright A/T pose."""
    opt = project['optimize']
    mesh = obj.data
    xyz = attribute(mesh.vertices, 'co', 3)
    lo, hi = xyz.min(0), xyz.max(0)
    height = max(1.e-6, hi[2]-lo[2])
    x, y, z = (xyz-(hi+lo)/2).T/height
    z += .5
    x = np.abs(x)
    face = np.clip((z-.81)/.065, 0, 1)*np.clip((.145-x)/.055, 0, 1)
    hand = np.maximum(np.clip((x-.335)/.045, 0, 1),
                      (np.abs(z-.461)<.081)*np.clip((x-.115)/.046, 0, 1))
    joints = np.maximum.reduce([np.exp(-((z-.254)/.047)**2), np.exp(-((z-.765)/.047)**2),
                                np.exp(-((z-.627)/.051)**2)*np.clip((x-.08)/.05, 0, 1)])
    weights = np.maximum.reduce([opt['face']*face, opt['hands']*hand, opt['joints']*joints])
    fixed = np.zeros(len(x), bool)
    m = attribute(mesh.polygons, 'material_index', dtype='i')
    f = attribute(mesh.loops, 'vertex_index', dtype='i').reshape(-1, 3)
    for k, mat in enumerate(mesh.materials):
        if not mat:
            continue
        name = mat.name.lower()
        if name.startswith('head '):
            idx = f[m == k]
            weights[idx] = np.maximum(weights[idx], opt['face'])
        if name in ('left hand', 'right hand'):
            idx = f[m == k]
            weights[idx] = np.maximum(weights[idx], opt['hands'])
            if opt['preserve_hands']:
                fixed[idx] = True
        if opt['preserve_accessories'] and any(n in name for n in ('glasses', 'eyewear', 'earring', 'accessory')):
            fixed[f[m == k]] = True
    for brush in project['protected']:
        if brush['part'] != 'body':
            continue
        cx, cy, cz = brush['center']
        center = (hi+lo)/2 + height*np.array([cx, -cz, cy-.5])
        fixed[np.linalg.norm(xyz-center, axis=1) < height*brush['radius']] = True
    # Leave room for the rest of the body at low target budgets.
    hard = int(fixed[f].all(1).sum())
    weights[fixed] = 1.
    soften = hard > .42*opt['triangles']
    if soften:
        fixed[:] = False
    return weights, fixed, dict(protected_vertices=int(fixed.sum()), protection_softened=soften,
                                high_priority_vertices=int((weights >= .7).sum()))


def reduce_mesh(obj, goal, weights=None, fixed=None):
    """Decimate on the derived mesh. The zero group locks vertices while the remaining costs vary."""
    source = triangle_count(obj)
    if goal >= source:
        return
    activate(obj)
    mod = obj.modifiers.new('Character detail', 'DECIMATE')
    mod.decimate_type = 'COLLAPSE'
    mod.use_collapse_triangulate = True
    mod.ratio = max(.0001, goal/source)
    group = None
    if weights is not None:
        group = obj.vertex_groups.new(name='Character density')
        values = np.maximum(1, np.rint(16*(1-.94*weights)).astype('i'))
        values[fixed] = 0
        for level in range(1, 17):
            indices = np.flatnonzero(values == level)
            if indices.size:
                group.add(indices.tolist(), level/16, 'REPLACE')
        mod.vertex_group = group.name
        mod.vertex_group_factor = .7
    if 'FINISHED' not in bpy.ops.object.modifier_apply(modifier=mod.name):
        raise ValueError('Blender could not simplify this mesh. Check for open or folded surfaces.')
    # Modifier application rebuilds the group collection in Blender 5.
    if weights is not None and (remaining := obj.vertex_groups.get('Character density')) is not None:
        obj.vertex_groups.remove(remaining)
    # Collapses at overlapping edges may produce duplicate faces. Validate before
    # calculating normals, UVs and the face count used by the glTF exporter.
    before = len(obj.data.polygons)
    if obj.data.validate(verbose=False, clean_customdata=False):
        print('Repaired collapsed geometry:', before-len(obj.data.polygons), 'duplicate faces', flush=True)
    if not len(obj.data.polygons) or len(obj.data.polygons) < before*.94:
        raise ValueError('Too many faces collapsed. Increase the budget or repair the high-detail surface.')
    obj.data.update()


def project_detail(src, low, strength):
    """Bound displacements, reject reversed normals and undo moves that invert a triangle."""
    mesh = low.data
    mesh.calc_loop_triangles()
    faces = attribute(mesh.loop_triangles, 'vertices', 3, 'i')
    points = attribute(mesh.vertices, 'co', 3)
    before = points.copy()
    scale = max(1.e-7, float(np.ptp(points, axis=0).max()))
    limit = scale*.004
    offsets = []
    matched = np.full(len(points), -1, 'i')
    for i, v in enumerate(mesh.vertices):
        ok, hit, normal, face_index = src.closest_point_on_mesh(v.co, distance=limit)
        if ok:
            matched[i] = face_index
        if ok and normal.dot(v.normal) > .3:
            delta = np.asarray(hit) - points[i]
            offsets.append(np.linalg.norm(delta))
            points[i] += strength*delta
    def normal(p):
        a, b, c = p[faces].transpose(1, 0, 2)
        return np.cross(b-a, c-a)
    original = normal(before)
    for _ in range(6):
        new = normal(points)
        bad = np.einsum('ij,ij->i', original, new) < .15*np.einsum('ij,ij->i', original, original)
        if not bad.any():
            break
        points[faces[bad]] = before[faces[bad]]
    else:
        points = before
    mesh.vertices.foreach_set('co', points.ravel())
    mesh.update()
    errors = np.asarray(offsets, dtype=float)
    return dict(matched_vertices=len(offsets), moved_vertices=int(np.any(points != before, axis=1).sum()),
                max_distance_m=limit, p95_before_m=float(np.percentile(errors, 95)) if len(errors) else None), matched


def repair_patch(obj, touching, protected, score, inspect):
    """Try local repairs on a scratch mesh when relaxation cannot unfold a few cells."""
    import bmesh
    from character_volume import repair_openings, split_junctions
    mesh = obj.data
    span = float(np.ptp(attribute(mesh.vertices, 'co', 3), axis=0).max())
    if not len(touching) or len(touching) > min(110, len(mesh.vertices)*.005):
        return score, 0
    # Keep every change small. A solver pinch can be a tiny collapsed
    # edge, or a fold requiring a new cap on a very short boundary.
    for radius in (0., .00014, .00044):
        bm = bmesh.new()
        trial = bpy.data.meshes.new('Check local repair')
        try:
            bm.from_mesh(mesh)
            bm.verts.ensure_lookup_table()
            core = [bm.verts[i] for i in touching]
            region = {v for point in core for f in point.link_faces for v in f.verts}
            if protected is not None and any(protected[v.index] for v in region):
                break
            if radius:
                # Only collapse adjacent short edges. Merging nearby but
                # separate surfaces would create a new junction.
                edges = {e for v in core for e in v.link_edges if e.calc_length() < radius*span}
                if not edges:
                    continue
                bmesh.ops.dissolve_degenerate(bm, dist=radius*span, edges=list(edges))
            else:
                star = {f for v in core for f in v.link_faces}
                if len(star) > min(150, len(bm.faces)*.003):
                    continue
                if any(e.calc_length() > .009*span for f in star for e in f.edges):
                    continue
                bmesh.ops.delete(bm, geom=list(star), context='FACES')
                try:
                    repair_openings(bm, 'Local repair')
                    split_junctions(bm)
                except ValueError:
                    continue
            removed = len(mesh.vertices)-len(bm.verts)
            if removed <= 0 or removed > len(region):
                continue
            if any(not v.is_manifold for v in bm.verts) or any(not e.is_manifold for e in bm.edges):
                continue
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
            if any(not e.is_contiguous for e in bm.edges):
                continue
            bm.to_mesh(trial)
            trial.update()
            trial.calc_loop_triangles()
            p = attribute(trial.vertices, 'co', 3)
            f = attribute(trial.loop_triangles, 'vertices', 3, 'i')
            test, _ = inspect(p, f)
            if test[0] == 0 and test[1] < score[1]:
                bm.to_mesh(mesh)
                mesh.polygons.foreach_set('use_smooth', np.ones(len(mesh.polygons), bool))
                mesh.update()
                mesh.calc_loop_triangles()
                return test, removed
        finally:
            bm.free()
            bpy.data.meshes.remove(trial)
    return score, 0


def repair_pinches(obj, protected, score, inspect):
    """Treat neighboring contacts together, skipping an unrepairable cluster safely."""
    mesh = obj.data
    if score == (0, 0) or sum(score) > 160:
        return score, 0
    def keys(p):
        return np.ascontiguousarray(p).view('V12').ravel()
    pinned = keys(attribute(mesh.vertices, 'co', 3)[protected]) if protected is not None else None
    removed = trials = 0
    while score != (0, 0) and trials < 8:
        f = attribute(mesh.loop_triangles, 'vertices', 3, 'i')
        p = attribute(mesh.vertices, 'co', 3)
        patches = inspect(p, f, clusters=True)
        locked = np.isin(keys(p), pinned) if pinned is not None else None
        previous = score
        for region in sorted(patches, key=len, reverse=True):
            trials += 1
            test, count = repair_patch(obj, sorted(region), locked, score, inspect)
            if count:
                score = test
                removed += count
                break
            if trials >= 8:
                break
        if score == previous or removed > len(p)*.003:
            break
    return score, removed


def check_surface(obj, protected=None):
    """Detect tiny solver cells and non-adjacent contacts after projection.

    Relax their one-ring neighborhoods on a copy. Accept an iteration only
    when the number of collapsed triangles or intersections improves.
    """
    from mathutils.bvhtree import BVHTree
    mesh = obj.data
    mesh.calc_loop_triangles()
    f = attribute(mesh.loop_triangles, 'vertices', 3, 'i')
    p = attribute(mesh.vertices, 'co', 3)
    span = float(np.ptp(p, axis=0).max())
    edges = attribute(mesh.edges, 'vertices', 2, 'i')
    x, y = edges.ravel(), edges[:, ::-1].ravel()
    degree = np.maximum(1, np.bincount(x, minlength=len(p)))
    def inspect(v, tris, clusters=False):
        a, b, c = v[tris].transpose(1, 0, 2)
        areas = np.linalg.norm(np.cross(b-a, c-a), axis=1)
        small = areas < span*span*1.e-12
        if len(tris) < len(f)//2:
            ids, local = np.unique(tris, return_inverse=True)
            tree = BVHTree.FromPolygons(v[ids].tolist(), local.reshape(-1, 3).tolist(), all_triangles=True)
        else:
            tree = BVHTree.FromPolygons(v.tolist(), tris.tolist(), all_triangles=True)
        pairs = np.array([(i, j) for i, j in tree.overlap(tree) if i<j], 'i').reshape(-1, 2)
        unrelated = ~(tris[pairs[:, 0], :, None] == tris[pairs[:, 1], None, :]).any((1, 2))
        pairs = pairs[unrelated]
        if clusters:
            groups = []
            cells = [*tris[small], *tris[pairs].reshape(-1, 6)]
            for cell in cells:
                patch = set(cell)
                for other in groups[:]:
                    if not other.isdisjoint(patch):
                        patch.update(other)
                        groups.remove(other)
                groups.append(patch)
            return groups
        touched = np.unique(np.r_[tris[small].ravel(), tris[pairs].ravel()])
        return (int(small.sum()), len(pairs)), touched

    initial, touching = inspect(p, f)
    score, best = initial, p
    # Search small neighborhoods and then verify the entire tessellated
    # surface. A trial can never win on the local triangle count alone.
    for attempt in range(3):
        if not len(touching) or len(touching) > len(p)*.08:
            break
        near = np.zeros(len(p), bool)
        near[touching] = True
        for _ in range(6):
            near[x[near[y]]] = True
        zone = f[near[f].any(1)]
        current = candidate = best
        trial = score
        for iteration in range(18):
            if not len(touching):
                break
            w = np.zeros(len(p), dtype='f')
            w[touching] = 1.
            for _ in range(1+attempt+iteration//10):
                np.maximum.at(w, x, w[y]*.48)
            w[~near] = 0.
            if protected is not None:
                w[protected] = 0.
            mean = np.stack([np.bincount(x, weights=current[y, k], minlength=len(p))/degree for k in range(3)], axis=1)
            delta = current-p+.54*w[:, None]*(mean-current)
            bound = span*(.0024+attempt*.00155)
            factor = np.minimum(1., bound/np.maximum(np.linalg.norm(delta, axis=1), 1.e-12))
            current = (p+factor[:, None]*delta).astype('f')
            test, touching = inspect(current, zone)
            if test < trial:
                candidate, trial = current, test
        mesh.vertices.foreach_set('co', candidate.ravel())
        mesh.update()
        mesh.calc_loop_triangles()
        tessellation = attribute(mesh.loop_triangles, 'vertices', 3, 'i')
        test, touching = inspect(candidate, tessellation)
        if test < score:
            best, score, f = candidate, test, tessellation
        else:
            _, touching = inspect(best, f)
    mesh.vertices.foreach_set('co', best.ravel())
    mesh.update()
    mesh.calc_loop_triangles()
    score, removed = repair_pinches(obj, protected, score, inspect)
    if (attribute(mesh.loop_triangles, 'area') <= 0).any():
        raise ValueError('The solver left collapsed triangles. Try a different budget or Adaptive.')
    return dict(tiny_before=initial[0], tiny_after=score[0], contacts_before=initial[1], contacts_after=score[1],
                adjusted_vertices=int(np.any(p!=best, axis=1).sum()), repaired_vertices=removed,
                max_correction_m=float(np.linalg.norm(p-best, axis=1).max()))


def surface_distances(source, target, samples=24000):
    """Area-weighted, repeatable samples against actual target triangles in metres."""
    mesh = source.data
    mesh.calc_loop_triangles()
    areas = attribute(mesh.loop_triangles, 'area')
    cumulative = np.cumsum(areas, dtype=np.float64)
    if not np.isfinite(cumulative[-1]) or cumulative[-1] <= 0:
        raise ValueError('The source has no usable surface area.')
    random = np.random.default_rng(746)
    picks = np.searchsorted(cumulative, random.random(samples)*cumulative[-1])
    del cumulative, areas
    faces = attribute(mesh.loop_triangles, 'vertices', 3, 'i')[picks]
    points = attribute(mesh.vertices, 'co', 3)
    a, b, c = points[faces].transpose(1, 0, 2)
    u, v = random.random((2, samples, 1))
    t = np.sqrt(u)
    positions = (1-t)*a + t*((1-v)*b+v*c)
    offsets = []
    for p in positions:
        ok, hit, _, _ = target.closest_point_on_mesh(p)
        if not ok:
            raise ValueError('Could not measure the retopologized surface.')
        offsets.append(hit)
    distance = 1000*np.linalg.norm(np.asarray(offsets)-positions, axis=1)
    def summary(d):
        return dict(samples=len(d), median_mm=round(float(np.median(d)), 4),
                    p95_mm=round(float(np.percentile(d, 95)), 4), max_mm=round(float(d.max()), 4))
    result = summary(distance)
    if mesh.materials:
        materials = attribute(mesh.loop_triangles, 'material_index', dtype='i')[picks]
        for region, prefix in [('portrait', ('head ',)), ('hands', ('left hand', 'right hand'))]:
            labels = [i for i, mat in enumerate(mesh.materials) if mat and mat.name.lower().startswith(prefix)]
            group = distance[np.isin(materials, labels)]
            if len(group) >= 48:
                result[region] = summary(group)
    return result


def quad_mesh(src, stage, project, report, progress):
    opts = project['optimize']
    progress('Preparing the arms and the finger cages', 14)
    volumes, warp, palms = support_volumes(src, project, report, progress)
    surfaces = []
    for i, (proxy, target) in enumerate(volumes):
        activate(proxy)
        label = f' · island {i+1}/{len(volumes)}'
        value = 24+int(i/len(volumes)*21)
        # Both solvers use absolute tolerances. Work in a normalized solver space
        # so a small prop or a two-metre body gets identical numeric precision.
        size = float(np.ptp(attribute(proxy.data.vertices, 'co', 3), axis=0).max())
        factor = 1500./max(1.e-7, size)
        proxy.data.transform(Matrix.Scale(factor, 4))
        proxy.data.update()
        if opts['method'] == 'quadriflow':
            progress('QuadriFlow · solving the surface field'+label, value)
            reduce_mesh(proxy, max(32000, 4*target))
            original = proxy.data
            original_count = len(original.polygons)
            status = bpy.ops.object.quadriflow_remesh(mode='FACES', target_faces=target, use_mesh_symmetry=False,
                                                       use_preserve_sharp=False, use_preserve_boundary=False, seed=8)
            if 'FINISHED' not in status or (proxy.data == original and len(proxy.data.polygons) == original_count):
                raise ValueError('QuadriFlow could not remesh this volume. Use Adaptive or repair the master.')
            low = proxy
        else:
            progress('ReQuad · preparing the density field'+label, value)
            reduce_mesh(proxy, max(30000, 2*target))
            w, _, _ = priorities(proxy, project)
            layer = proxy.data.color_attributes.new(name='Remesh priority', type='FLOAT_COLOR', domain='POINT')
            colors = np.ones((len(w), 4), dtype='f')
            colors[:, 1:3] -= w[:, None]
            layer.data.foreach_set('color', colors.ravel())
            proxy.data.color_attributes.active_color = layer
            progress('ReQuad · solving the surface field'+label, value+3)
            with TemporaryDirectory(prefix='engine-', dir=stage) as scratch:
                from pathlib import Path
                low = remesh(proxy, target, Path(scratch), paint_density=True)
            discard(proxy)
        low.data.transform(Matrix.Scale(1./factor, 4) @ low.matrix_world)
        low.matrix_world = Matrix.Identity(4)
        low.data.update()
        if not len(low.data.polygons) or (attribute(low.data.polygons, 'loop_total', dtype='i') == 4).mean() < .8:
            raise ValueError('The solver did not return a quad mesh. Try Adaptive or repair the source.')
        surfaces.append(low)
    low = surfaces[0]
    activate(low)
    if len(surfaces) > 1:
        for obj in surfaces[1:]:
            obj.select_set(True)
        if 'FINISHED' not in bpy.ops.object.join():
            raise ValueError('Blender could not join the remeshed surfaces.')
    progress('Restoring proportions and welding protected wrists', 47)
    restore_details(low, warp, palms, report)
    low.data.polygons.foreach_set('use_smooth', np.ones(len(low.data.polygons), bool))
    low.data.update()
    return low


def optimize(stage, project, progress):
    opts = project['optimize']
    progress('Welding UV duplicates on the working copy', 9)
    src, report = source_mesh(stage/'source.glb', clean_shells=False)
    src.name = 'High detail donor'
    report['target_triangles'] = opts['triangles']
    report['topology_engine'] = dict(adaptive='Adaptive', quadriflow='QuadriFlow', requad='ReQuad')[opts['method']]
    if opts['method'] == 'adaptive':
        progress('Mapping the face, fingers and joints', 18)
        weights, fixed, report['density'] = priorities(src, project)
        low = clone(src)
        progress('Reducing the mesh around protected regions', 27)
        reduce_mesh(low, opts['triangles'], weights, fixed)
    else:
        low = quad_mesh(src, stage, project, report, progress)
    low.name = 'Character game copy'
    activate(low)
    bpy.context.view_layer.update()
    donor = attribute(src.data.vertices, 'co', 3)
    points = attribute(low.data.vertices, 'co', 3)
    if not len(points) or not np.isfinite(points).all():
        raise ValueError('Empty or invalid topology. Increase the triangle budget.')
    bounds = np.array([points.min(0), points.max(0)])
    reference = np.array([donor.min(0), donor.max(0)])
    report['bounds_error'] = float(np.abs(bounds-reference).max()/max(1.e-8, np.ptp(donor, axis=0).max()))
    if report['bounds_error'] > .095:
        raise ValueError('Retopology lost a large part of the silhouette. Use a higher budget or Adaptive.')
    progress('Reprojecting details with normal and fold checks', 50)
    report['projection'], matched = project_detail(src, low, opts['reproject'])
    if opts['method'] != 'adaptive':
        progress('Checking folds and collapsed faces', 52)
        locked = None
        if report.get('restored_hands'):
            labels = [i for i, mat in enumerate(src.data.materials) if mat and mat.name.lower() in ('left hand', 'right hand')]
            idx = attribute(src.data.polygons, 'material_index', dtype='i')
            locked = (matched >= 0) & np.isin(idx[matched], labels)
        report['surface_check'] = check_surface(low, locked)
        added = 0
        if opts.get('preserve_strands'):
            from character_strands import restore_strands
            progress('Checking fine strands against the original head', 52)
            report['strands'] = restore_strands(src, low, opts['triangles'])
            added = report['strands']['components']
        if report['surface_check']['repaired_vertices'] or added:
            bpy.context.view_layer.update()
            _, matched = project_detail(src, low, 0.)
        print('Surface check:', report['surface_check'], flush=True)
    progress('Measuring surface differences in both directions', 53)
    report['distance'] = dict(master_to_copy=surface_distances(src, low), copy_to_master=surface_distances(low, src))
    print('Surface distances:', report['distance'], flush=True)
    if opts['bake'] or opts['method'] != 'adaptive':
        from character_bake import bake_maps
        report['bake'] = bake_maps(src, low, opts, matched, stage, progress)
    bpy.data.objects.remove(src, do_unlink=True)
    bpy.data.orphans_purge(do_recursive=True)
    return low, report
