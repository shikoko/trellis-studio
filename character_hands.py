"""Parametric five-finger surface. One wrist boundary, connected webs, no overlapping finger solids."""
import math
import numpy as np


def unit(v):
    return v / max(1.e-10, np.linalg.norm(v))


def refine(points, faces, uv, tones):
    """Catmull-Clark on a quad cage, interpolating face-varying chart coordinates separately."""
    p = np.column_stack((points, tones))
    q = np.asarray(faces, dtype=np.int32)
    edges = np.stack((q, np.roll(q, -1, axis=1)), axis=-1).reshape(-1, 2)
    pairs, inverse, count = np.unique(np.sort(edges, axis=1), return_inverse=True, return_counts=True, axis=0)
    inverse = inverse.ravel()
    centers = p[q].mean(1)
    mid = p[pairs].mean(1)
    edge_points = np.zeros_like(mid)
    np.add.at(edge_points, inverse, np.repeat(centers, 4, axis=0))
    edge_points = (edge_points + 2 * mid) / 4
    edge_points[count == 1] = mid[count == 1]
    n = np.bincount(q.ravel(), minlength=len(p))[:, None]
    update = np.zeros_like(p)
    np.add.at(update, q.ravel(), np.repeat(centers, 4, axis=0) + 2 * mid[inverse])
    vertices = ((n - 3) * p + update / n) / n
    # Keep the opening planar. Its actual shape is fitted to the arm during assembly.
    rim = pairs[count == 1].ravel()
    vertices[rim] = p[rim]
    v = np.concatenate((vertices, edge_points, centers))
    e = inverse.reshape(-1, 4) + len(p)
    c = np.arange(len(q))[:, None] + len(p) + len(pairs)
    child = np.stack((q, e, np.broadcast_to(c, e.shape), np.roll(e, 1, axis=1)), axis=2).reshape(-1, 4)
    t = np.asarray(uv)
    mid = (t + np.roll(t, -1, axis=1)) * .5
    sub = np.stack((t, mid, np.broadcast_to(t.mean(1, keepdims=True), t.shape),
                    np.roll(mid, 1, axis=1)), axis=2).reshape(-1, 4, 2)
    return v[:, :3], child, sub, v[:, 3:]


def hand_surface(shape):
    """Wrist at zero, +Y to fingertips, +X towards thumb, +Z on dorsum. Units are hand lengths."""
    points, faces, uv, tones = [], [], [], []
    def add(p, color=(1., 1., 1.)):
        points.append(p)
        tones.append(color)
        return len(points) - 1

    def strip(a, b, low, high, column=0, skip_thumb=False):
        n = len(a)
        def tex(i, h):
            if not column:
                return (.012 + .976 * i / n, .012 + .46 * h)
            return (.2 * (column - 1) + .008 + .184 * i / n, .497 + .47 * h)
        for i in range(n):
            if skip_thumb and 12 <= i < 16:
                continue
            j = (i + 1) % n
            faces.append([a[i], a[j], b[j], b[i]])
            uv.append([tex(i, low), tex(i + 1, low), tex(i + 1, high), tex(i, high)])

    # Arc lengths across the palm are independent of its depth. The last row
    # supplies three dorsal and three palmar edges to each long finger.
    rows = [(0., .150, .116, 0.), (.042, .151, .115, .04), (.093, .163, .111, .17),
            (.156, .18, .112, .31), (.211, .197, .111, .48), (.267, .211, .109, .65),
            (.321, .218, .103, .78), (.375, .221, .095, .89), (.426, .224, .088, .96),
            (.475, .224, .078, 1.), (.516, .222, .068, 1.), (.553, .218, .058, 1.)]
    palm = []
    for r, (h, width, depth, mix) in enumerate(rows):
        ring = []
        for j in range(32):
            a = (j - 6) * math.pi / 16
            u, w = math.sin(a), math.cos(a)
            if j <= 12 or 16 <= j <= 28:
                x = ((j if j <= 12 else 28 - j) - 6) / 6
                flat_x = .943 * x
                flat_z = (1 - .24 * x ** 4) * (1 if j <= 12 else -1)
            else:
                k = j - 12 if j < 16 else j - 28
                flat_x = (.943 + .057 * math.sin(k * math.pi / 4)) * (1 if j < 16 else -1)
                flat_z = .76 * (1 - k * .5) * (1 if j < 16 else -1)
            x, z = (1-mix)*u + mix*flat_x, (1-mix)*w + mix*flat_z
            spread = shape.wrist * (1-mix) + shape.width * mix
            # Arched knuckles, thenar pad and a shallow cup on the palm side.
            px = width * spread * x - .012 * mix
            py = h - h**4 * (.42*x*x - .19*x)
            pz = depth * (shape.wrist*(1-mix) + mix*shape.thickness) * z
            pz -= mix * (.023*x*x + .015*max(0, -x)**2)
            if z < 0:
                pz -= .036 * math.exp(-((h-.259)/.14)**2 - ((x-.55)/.43)**2)
                pz += .019 * math.exp(-((h-.39)/.14)**2 - (x/.47)**2)
            elif r >= 6:
                pz += .006 * math.cos((j - 1.5) * math.tau / 3)
            tone = 1 + .095 * max(0, -z) * mix
            ring.append(add([px, py, pz], [tone, tone*.99, tone*.982]))
        if palm:
            strip(palm[-1], ring, (r-1)/11, r/11, skip_thumb=4 <= r <= 7)
        palm.append(ring)

    # Fused webs share edges between adjacent outlets. The thumb uses a window
    # in the radial wall instead of a separate intersecting cylinder.
    top = palm[-1]
    rails = [[top[j] for j in (0, 31, 30, 29, 28)]]
    for j in (3, 6, 9):
        a, b = np.array(points[top[j]]), np.array(points[top[28-j]])
        rail = [top[j]]
        for k in (1, 2, 3):
            p = a + (b-a) * (k/4)
            p[1] -= .018 * math.sin(math.pi*k/4)
            rail.append(add(p))
        rails.append(rail + [top[28-j]])
    rails.append(top[12:17])
    roots = []
    for i in range(4):
        k = 3*i
        roots.append(top[k:k+3] + rails[i+1][:-1] + top[25-k:28-k] + rails[i][:0:-1])
    roots.append(palm[3][12:16] + [palm[r][16] for r in range(3, 7)]
                 + palm[7][16:12:-1] + [palm[r][12] for r in range(7, 3, -1)])

    # Joint rings flank each flexion crease. Narrow terminal rings and a quad
    # fan round the distal pad. All charts include the corresponding web.
    levels = (0., .062, .135, .245, .337, .392, .435, .478, .55, .646,
              .683, .727, .761, .812, .882, .935, .971, .992)
    radii = (1., 1., 1.01, .969, .955, 1.02, 1.04, .968, .91, .891,
             .933, .961, .913, .87, .85, .777, .59, .31)
    for i, root in enumerate(roots):
        thumb = i == 4
        origin = np.mean([points[j] for j in root], axis=0)
        length = (.338, .411, .446, .41, .32)[i] * shape.fingers * shape.lengths[4-i]
        girth = (.040, .046, .049, .048, .058)[i] * shape.girth
        if thumb:
            length *= shape.thumb
            origin[0] = max(points[j][0] for j in root)+.002*shape.width
            origin[2] -= .011
        ring, center = root, origin.copy()
        for row, t in enumerate(levels[1:], 1):
            if thumb:
                # Leave the radial wall perpendicularly before turning towards
                # the index. A fixed oblique first ring folds into the web.
                turn = min(1., (t-.03)/max(.34, 1.77*girth/length))
                angle = .042 + (1.13-.36*shape.spread)*turn + .26*t
                direction = np.array([math.cos(angle), math.sin(angle),
                                      -.065 - (.25+.14*shape.curl)*turn - .17*shape.curl*t])
                lateral = np.array([0., .03, -1.])
            else:
                slope = (i-1.6) * (.043 + .165*shape.spread)
                bend = shape.curl * (.22 + .7*(t > .41) + .47*(t > .71)) * (1.13-.088*i)
                direction = np.array([slope * (1-.32*t), math.cos(bend), -math.sin(bend)])
                lateral = np.array([1., 0., 0.])
            axis = unit(direction)
            outward = unit(np.cross(lateral, axis))
            lateral = np.cross(axis, outward)
            center += length * (t - levels[row-1]) * axis
            following = []
            for j in range(len(root)):
                angle = math.tau * (j - (2 if thumb else 1.5)) / len(root)
                u, w = math.sin(angle), math.cos(angle)
                r = girth * radii[row]
                nail = t > .77 and w > .62
                relief = .95 if w > 0 else (1 + .135*math.exp(-((t-.895)/.13)**2))
                if nail:
                    relief *= 1.07
                p = center + r * (lateral*u + outward*w*relief)
                if row == 1:
                    p = .70*p + .30*(np.asarray(points[root[j]]) + axis*length*t)
                tone = [1.32, 1.19, 1.21] if nail else [1.024, .936 if t > .78 else .98, .957]
                following.append(add(p, tone))
            strip(ring, following, levels[row-1], t, i+1)
            ring = following
        tip = add(center + axis * length * .009)
        for k in range(0, len(ring), 2):
            faces.append([ring[k], ring[k+1], ring[(k+2) % len(ring)], tip])
            u = .2*i + .008 + .184 * k / len(ring)
            du = .184 / len(ring)
            uv.append([(u, .97), (u+du, .968), (u+2*du, .97), (u+du, .994)])

    # The window has unused interior control points.
    used, remap = np.unique(np.asarray(faces), return_inverse=True)
    p, q, t, c = refine(np.asarray(points)[used], remap.reshape(-1, 4), uv, np.asarray(tones)[used])
    split = [0, 1, 2, 0, 2, 3]
    return (p.astype('f'), q[:, split].reshape(-1, 3).astype('i'),
            t[:, split].reshape(-1, 3, 2).astype('f'), c.astype('f'), q.astype('i'))
