"""Conservative fallback for short-legged, large-headed UniRig bipeds.

Use only when the original Studio height-based mapping fails. Require a
complete symmetric 22-joint body with at most three extra spine/neck links.
Unrecognized branches, ambiguous topology, and non-upright poses are refused.
"""
import numpy as np


def infer_stylized(positions, parents, low, high):
    """Match Y-up joint heads. Limb lengths are relative to the body height."""
    if not 22 <= len(positions) <= 25:
        return {}
    height = float(high[1] - low[1])
    if not .05 < height < 100:
        return {}
    children = {name: [] for name in positions}
    roots = []
    points = {}
    for name, value in positions.items():
        p = np.asarray(value, dtype=float)
        if p.shape != (3,) or not np.isfinite(p).all():
            return {}
        points[name] = (p - low) / height
        parent = parents.get(name)
        if parent is None:
            roots.append(name)
        elif parent in children:
            children[parent].append(name)
        else:
            return {}
    if len(roots) != 1:
        return {}
    root = roots[0]
    hips = points[root]
    if len(children[root]) != 3 or not .23 < hips[1] < .66:
        return {}

    def chain(start):
        # A chain ends at a branch or terminal joint.
        path = [start]
        while len(children[path[-1]]) == 1:
            child = children[path[-1]][0]
            if child in path:
                return []
            path.append(child)
        return path

    def triplet(parent, spine):
        """One upright centre chain and two mirrored unbranched limbs."""
        cx = points[parent][0]
        branches = [chain(name) for name in children[parent]]
        if any(not branch for branch in branches):
            return None
        middle = [branch for branch in branches
                  if abs(points[branch[0]][0] - cx) < .045
                  and points[branch[0]][1] - points[parent][1] > .014]
        if len(middle) != 1:
            return None
        middle = middle[0]
        branches.remove(middle)
        if not (3 if spine else 2) <= len(middle) <= (5 if spine else 4):
            return None
        central = np.array([points[name] for name in [parent, *middle]])
        if (np.max(np.abs(central[:, 0] - hips[0])) > .09
                or np.ptp(central[:, 2]) > .12 or np.min(np.diff(central[:, 1])) < .009):
            return None
        if len(children[middle[-1]]) != (3 if spine else 0):
            return None
        if any(len(side) != 4 or children[side[-1]] for side in branches):
            return None
        left, right = sorted(branches, key=lambda side: -points[side[0]][0])
        a, b = [np.array([points[name] for name in side]) for side in (left, right)]
        if (np.min(a[:, 0] - cx) < .018 or np.min(cx - b[:, 0]) < .018
                or np.max(np.abs(a[:, 1] - b[:, 1])) > .085):
            return None
        spans = np.array([a[:, 0] - cx, cx - b[:, 0]])
        lengths = np.array([np.linalg.norm(np.diff(side, axis=0), axis=1) for side in (a, b)])
        for measures in (spans, lengths):
            if np.any(measures.min(0) < .46 * measures.max(0)):
                return None
        for limb in (a, b):
            step = np.diff(limb, axis=0)
            if spine:  # Both legs must descend in two steps to front-facing feet.
                if (abs(limb[0, 1] - hips[1]) > .07 or abs(limb[0, 0] - cx) > .16
                        or np.max(step[:2, 1]) >= -.07 or not -.025 < limb[2, 1] < .19
                        or step[2, 2] < .015 or abs(step[2, 1]) > .07):
                    return None
            else:  # Clavicle, upper arm, forearm, hand.
                if (abs(limb[1, 0] - cx) < .075 or not .48 < limb[1, 1] < .91
                        or abs(limb[1, 1] - points[parent][1]) > .13
                        or abs(limb[2, 0] - cx) < abs(limb[1, 0] - cx) + .035
                        or abs(limb[3, 0] - cx) < abs(limb[1, 0] - cx) + .04
                        or limb[3, 1] < hips[1] - .12):
                    return None
        if np.min(lengths[:, :2] if spine else lengths[:, 1:]) < .068:
            return None
        return middle, left, right

    below = triplet(root, True)
    if not below:
        return {}
    spine, left_leg, right_leg = below
    chest = spine[-1]
    if not .145 < points[chest][1] - hips[1] < .42:
        return {}
    above = triplet(chest, False)
    if not above:
        return {}
    neck, left_arm, right_arm = above
    if not .57 < points[neck[-1]][1] < .99:
        return {}
    if sum(map(len, (*below, *above))) + 1 != len(points):
        return {}
    mapping = dict(root=root, spine_1=spine[0], spine_2=spine[1], spine=chest,
                   neck=neck[-2], head=neck[-1])
    for side, arm, leg in (('left', left_arm, left_leg), ('right', right_arm, right_leg)):
        for role, name in zip(('clavicle', 'arm', 'forearm', 'hand', 'leg', 'shin', 'foot', 'toe'),
                              [*arm, *leg]):
            mapping[side + '_' + role] = name
    return mapping


def infer_blender(arm, low, high):
    def gltf(v):
        return np.array([v[0], v[2], -v[1]])
    points = {b.name: gltf(arm.matrix_world @ b.head_local) for b in arm.data.bones}
    parents = {b.name: b.parent.name if b.parent else None for b in arm.data.bones}
    return infer_stylized(points, parents, gltf(low), gltf(high))
