"""Camera-based checks on the two exported GLBs, independent of the Blender working mesh."""
import numpy as np

from character_geometry import primitives
from cpu_raster import _raster
from glb_data import accessor, read


def surfaces(path):
    data, buffer = read(path)
    parts = []
    for transform, part in primitives(data):
        p = accessor(data, buffer, part['attributes']['POSITION']).astype('f')
        p = p @ transform[:3, :3].astype('f').T + transform[:3, 3].astype('f')
        indices = accessor(data, buffer, part['indices']) if 'indices' in part else np.arange(len(p))
        if (not len(p) or not np.isfinite(p).all() or indices.dtype.kind not in 'ui' or not indices.size
                or indices.min() < 0 or indices.max() >= len(p)):
            raise ValueError('Invalid surface coordinates or triangle indices.')
        mat = data['materials'][part['material']] if 'material' in part else {}
        portrait = str(mat.get('name', '')).lower().startswith('head ')
        parts.append((p, indices.reshape(-1, 3).astype('i'), portrait))
    return parts


def depth_map(parts, center, factor, yaw, size, label=False):
    """Orthographic frontmost layer. Use a common scale and preserve any positional error."""
    a = np.radians(yaw)
    c, s = np.cos(a), np.sin(a)
    rotation = np.array([[c*factor, 0, s], [0, -factor, 0], [-s*factor, 0, c]], 'f')
    depth = np.full((size, size), -np.inf, 'f')
    portrait = np.zeros(depth.shape, bool) if label else None
    workload = 0
    for p, f, is_head in parts:
        pos = (p-center) @ rotation
        pos[:, :2] += (size-1)/2.
        # Bound pixel work on a pathological input with many overlapping
        # full-frame triangles. This optional diagnostic can be skipped.
        for start in range(0, len(f), 100000):
            bounds = pos[f[start:start+100000], :2]
            spans = np.ptp(bounds, axis=1)+1
            workload += (spans[:, 0]*spans[:, 1]).sum(dtype=float)
            if workload > 180_000_000:
                raise RuntimeError('The triangles overlap too heavily for an outline check.')
        z, _ = _raster(pos, f, np.empty((len(p), 0), 'f'), (size, size), False)
        if label:
            portrait[z > depth] = is_head
        np.maximum(depth, z, out=depth)
    return depth, portrait


def compare_glbs(master, result, size=1024):
    a, b = surfaces(master), surfaces(result)
    lo = np.min([p.min(0) for p, _, _ in a+b], axis=0)
    hi = np.max([p.max(0) for p, _, _ in a+b], axis=0)
    center = (hi+lo)/2.
    extent = hi-lo
    span = max(extent[1], np.hypot(extent[0], extent[2]))
    if span < 1.e-7 or not np.isfinite(span):
        raise ValueError('The model bounds do not define a character.')
    factor = .95*size/span
    # Opposite orthographic views give mirrored silhouettes, hence a half turn.
    views = []
    summary = dict(size=size, views=views)
    for k in range(8):
        yaw = k*22.5
        original, portrait = depth_map(a, center, factor, yaw, size, label=k == 0)
        reduced, _ = depth_map(b, center, factor, yaw, size)
        left, right = np.isfinite(original), np.isfinite(reduced)
        union = int((left | right).sum())
        if not union:
            raise RuntimeError('This view has no projected area.')
        shared = left & right
        value = round(100.*int(shared.sum())/union, 4)
        views.append(dict(yaw_deg=yaw, iou_percent=value))
        if k == 0 and portrait.sum() >= 128:
            both = portrait & shared
            d = np.abs(original[both]-reduced[both])*1000
            if len(d):
                summary['portrait_front'] = dict(
                    pixels=len(d), overlap_percent=round(100.*len(d)/int(portrait.sum()), 4),
                    median_mm=round(float(np.median(d)), 4), p95_mm=round(float(np.percentile(d, 95)), 4))
    values = [i['iou_percent'] for i in views]
    summary.update(min_percent=min(values), mean_percent=round(sum(values)/8, 4), max_percent=max(values))
    return summary
