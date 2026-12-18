"""Count shared pixel centres on an unwrapped atlas without a second texture bake."""
import numpy as np


def texel_collisions(uv, triangles, resolution):
    """Scan horizontal spans, returning excess hits and the later triangle per overlap.

    Shared borders carry no area. Inset the projected span by a fraction of a
    pixel to avoid flagging the same edge from two adjacent triangles.
    """
    t = np.asarray(uv[triangles], dtype=np.float64)*resolution-.5
    if not np.isfinite(t).all() or t.min() < -1 or t.max() > resolution+1:
        raise ValueError('The projected UVs lie outside the character atlas.')
    low = np.ceil(t[:, :, 1].min(1)+1.e-6).astype('i')
    high = np.floor(t[:, :, 1].max(1)-1.e-6).astype('i')
    count = np.maximum(0, high-low+1)
    if count.sum() > 12_000_000:
        raise ValueError('This atlas has too many long overlapping projections. Reduce the texture size.')
    index = np.repeat(np.arange(len(t), dtype='i'), count)
    if not len(index):
        return 0, np.empty(0, 'i')
    y = np.arange(len(index), dtype='i')-np.repeat(np.cumsum(count, dtype='i')-count-low, count)
    left = np.full(len(y), np.inf)
    right = -left
    for i in range(3):
        a = t[:, i]
        delta = t[:, i-1]-a
        dy = delta[:, 1]
        slope = np.divide(delta[:, 0], dy, out=np.zeros_like(dy), where=dy != 0)
        step = y-a[index, 1]
        valid = (step*(step-dy[index]) <= 0.) & (dy[index] != 0)
        x = a[index, 0]+step*slope[index]
        np.minimum(left, x, out=left, where=valid)
        np.maximum(right, x, out=right, where=valid)
    left = np.ceil(left+1.e-5)
    right = np.floor(right-1.e-5)
    valid = left <= right
    # Flatten the rows so a prefix maximum gives the running end of the union.
    origin = y[valid].astype(np.int64)*(resolution+4)
    start = origin+left[valid].astype(np.int64)
    end = origin+right[valid].astype(np.int64)
    order = np.argsort(start, kind='stable')
    overlap = np.minimum(end[order[1:]], np.maximum.accumulate(end[order])[:-1])-start[order[1:]]+1
    bad = overlap > 0
    return int(overlap[bad].sum()), np.unique(index[valid][order[1:][bad]])


def separate_folds(uv, triangles, owners, starts, sizes, resolution, collisions, late):
    """Move a few folded cells to the unused border of a slightly smaller layout.

    Keep entire polygons together. Never change unrelated material coordinates,
    mesh connectivity or the corner order used by Blender's tangent bake.
    """
    sides = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], 'f')
    loops = np.unique(triangles.ravel())
    moved = np.empty(0, 'i')
    tile = min(72, max(24, int(1.7*resolution/np.sqrt(len(triangles)))))
    per_row = resolution//tile
    for _ in range(3):
        moved = np.union1d(moved, owners[late])
        rows = (len(moved)+per_row-1)//per_row
        if rows*tile > resolution*.14 or not np.isin(sizes[moved], (3, 4)).all():
            break
        candidate = uv.copy()
        margin = rows*tile/resolution
        candidate[loops] *= 1.-margin
        candidate[loops, 1] += margin
        for i, face in enumerate(moved):
            first, count = starts[face], sizes[face]
            bottom = np.array([i % per_row, i//per_row])*tile
            pad = min(6, tile//5)
            candidate[first:first+count] = (bottom+pad+sides[:count]*(tile-2*pad))/resolution
        after, late = texel_collisions(candidate, triangles, resolution)
        if not after:
            return candidate, 0, len(moved)
    return uv, collisions, 0
