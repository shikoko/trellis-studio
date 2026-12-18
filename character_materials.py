"""Embedded PBR maps, local skin sampling and restrained low-frequency color transfer."""
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from glb_data import view_buffer


def srgb(a):
    a = np.clip(a, 0, 1)
    return np.where(a <= .0031308, 12.92*a, 1.055*np.power(a, 1/2.4)-.055)


def linear(a):
    a = np.clip(a, 0, 1)
    return np.where(a <= .04045, a/12.92, ((a+.055)/1.055)**2.4)


def hex_color(c):
    return '#' + bytes(np.rint(np.clip(c, 0, 1)*255).astype('u1')).hex()


def reduce_warm_cast(color, strength):
    """Optional sRGB correction for a strong yellow cast on the reference itself."""
    r, g, b = color
    influence = (np.clip((r-b-.27)/.26, 0, 1)*np.clip((g-b-.08)/.12, 0, 1)
                 *np.clip((r-g)/.15, 0, 1))
    # Keep luminance close to the sample. Low-chroma references are unchanged.
    amount = min(.26, max(0., .86*(g-b))) * strength * influence
    return np.clip(color + amount*np.array([-.37, .007, 1.], 'f'), 0, 1)


def skin_weight(pixel, base, tolerance, warm=False):
    # Compare chromaticity and lightness independently. A large brightness
    # difference is usually a separate material, shadow, hair or painted feature.
    delta = pixel - base
    light = delta.mean(-1)
    chroma = np.linalg.norm(delta - light[..., None], axis=-1)
    distance = np.hypot(chroma/(.048 + tolerance*.155), light/(.12 + tolerance*.32))
    weight = np.clip((1-distance)*2, 0, 1)
    weight = weight*weight*(3-2*weight)
    if warm:
        # A cast affects highlights and shadows too. Follow its hue while
        # reducing the correction in proportion to the local chroma.
        neutral = base-base.mean()
        chromatic = delta-light[..., None]+neutral
        gain = np.clip((chromatic*neutral).sum(-1)/max(1.e-6, neutral@neutral), 0, 1.18)
        error = np.linalg.norm(chromatic-gain[..., None]*neutral, axis=-1)
        blend = np.clip((1.-error/(.105+.185*tolerance))*1.65, 0, 1)
        expanded = blend*blend*(3.-2.*blend)*np.minimum(1., gain)
        weight += float(warm)*np.maximum(0., expanded-weight)
    return weight


def adjusted_color(pixels, base, delta, weights, uniformity):
    """Reduce color variation within the body selection while keeping local luma."""
    shift = delta
    if uniformity:
        residual = pixels-base
        shade = np.einsum('...i,i->...', residual, np.array([.2126, .7152, .0722], 'f'))
        shift = delta-uniformity*np.clip(residual-shade[..., None], -.16, .16)
    return pixels+weights[..., None]*shift


def similarity_sample(colors, manual):
    if not len(colors):
        return None
    if not manual:
        r, g, b = colors.T
        mask = ((r > g + .026) & (r > b + .044) & (g > b - .02) & (r > .16) &
                (g > .07) & (r-g < .55) & (g-b < .42) & (r < .999))
        if mask.sum() < min(20, max(2, len(colors)*.018)):
            return None
        colors = colors[mask]
    return np.median(colors, axis=0).astype('f')


def repair_collapsed_uv(mesh, selected, locked):
    """Recover isolated tiny triangles mapped entirely to the texture origin.

    A missing chart often samples a corner belonging to a different garment.
    Take one sample just inside a textured face across a shared edge. Never
    interpolate between charts or repaint the shared origin of the texture.
    The caller restricts selected faces to one material.
    """
    if locked is not None:
        selected = selected[~locked[mesh.f[selected]].any(1)]
    missing = (mesh.uv[selected] == 0).all((1, 2))
    if not missing.any() or missing.all():
        return 0
    bad = selected[missing]
    points = mesh.p[mesh.f[bad]]
    delta = points - np.roll(points, -1, axis=1)
    lengths = np.einsum('ijk,ijk->ij', delta, delta)
    small = lengths.max(1) <= .004**2
    bad, lengths = bad[small], lengths[small]
    if not len(bad):
        return 0
    # Only gather edges near a possible hole. Keep the lookup bounded even
    # on a multi-million face head.
    n = len(mesh.p)
    near = np.zeros(n, bool)
    near[mesh.f[bad]] = True
    good = selected[~missing]
    good = good[near[mesh.f[good]].sum(1) >= 2]
    charts = mesh.uv[good]
    u, v = charts[:, 1] - charts[:, 0], charts[:, 2] - charts[:, 0]
    good = good[np.abs(u[:, 0]*v[:, 1] - u[:, 1]*v[:, 0]) > 1.e-12]
    if not len(good):
        return 0

    def edges(faces):
        a = mesh.f[faces].astype('i8')
        b = np.roll(a, -1, axis=1)
        return np.minimum(a, b)*n + np.maximum(a, b)

    keys = edges(good).ravel()
    order = np.argsort(keys)
    keys = keys[order]
    targets = edges(bad)
    slot = np.searchsorted(keys, targets)
    # A non-manifold edge can carry two very different colors. Skip it.
    usable = np.searchsorted(keys, targets, side='right') == slot+1
    keep = np.flatnonzero(usable.any(1))
    if not len(keep):
        return 0
    longest = np.where(usable, lengths, -1).argmax(1)
    donor = order[slot[keep, longest[keep]]]
    face, start = good[donor // 3], donor % 3
    uv = (.42 * (mesh.uv[face, start] + mesh.uv[face, (start+1) % 3])
          + .16 * mesh.uv[face, (start+2) % 3])
    mesh.uv[bad[keep]] = uv[:, None, :]
    return len(keep)


def repair_spots(rgba, mask, base, factor, tolerance):
    """Replace only very dark outliers surrounded by at least six skin texels."""
    rgb = rgba[:, :, :3]
    h, w = mask.shape
    repaired = 0
    offsets = np.array([(y, x) for y in (-1, 0, 1) for x in (-1, 0, 1) if x or y])
    for top in range(1, h-1, 128):
        end = min(top+128, h-1)
        inside = rgb[top:end, 1:-1]
        # A first cheap comparison keeps the full neighborhood test sparse.
        eligible = (mask[top:end, 1:-1] > 28) & (inside.sum(2) < 225)
        ys, xs = np.nonzero(eligible)
        for start in range(0, len(xs), 30000):
            y, x = ys[start:start+30000]+top, xs[start:start+30000]+1
            neighbors = rgb[y[:, None]+offsets[:, 0], x[:, None]+offsets[:, 1]]
            contrast = neighbors.sum(2) > 2.45*rgb[y, x].sum(1)[:, None]+18.
            ids = contrast.sum(1) >= 6
            if not ids.any():
                continue
            y, x, patch = y[ids], x[ids], neighbors[ids]
            close = skin_weight(srgb(linear(patch.astype('f')/255)*factor), base, tolerance, warm=True)
            apply = (close > .18).sum(1) >= 6
            if apply.any():
                rgb[y[apply], x[apply]] = np.rint(np.median(patch[apply], axis=1)).astype('u1')
                repaired += int(apply.sum())
    return repaired


def hand_textures(roughness=None):
    """Produce the same procedural detail in the viewer and the master."""
    y, x = (np.indices((1024, 1024), dtype='f')+.5)/1024
    random = np.random.default_rng(411)
    noise = np.zeros_like(y)
    for grid, amplitude in ((42, .009), (153, .007), (1024, .006)):
        pixels = random.normal(0., amplitude, (grid, grid)).astype('f')
        noise += np.asarray(Image.fromarray(pixels).resize((1024, 1024), Image.Resampling.BICUBIC))
    # A crease is narrower on the dorsal side. Offset each phalanx
    # slightly to avoid straight, matching bands across all digits.
    i = np.minimum((x*5).astype('i'), 4)
    t = (y-.497)/.47
    u = (x-.2*i-.008)/.184 - np.where(i == 4, .125, 1.5/14.)
    a = 2*np.pi*u
    palm = .5-.5*np.cos(a)
    phase = .009*np.sin(a*2+i*.42)+.003*np.cos(a*4+i)
    line = np.zeros_like(y)
    for crease in (.42, .716):
        r = t-crease-phase
        line += (.031+.092*palm**3)*np.exp(-(r/.009)**2)
        line += (.036-.018*palm)*np.exp(-((np.abs(r)-.025)/.006)**2)
        line += .035*palm*np.exp(-(r/.056)**2)
    line += .065*np.exp(-((t-.05-phase)/.07)**2)*np.sin(a)**4
    # A broad cuticle and a narrow distal band follow the rounded
    # nail plate. Keep the two edges continuous across the UV seam.
    side = np.sin(a)
    front = (np.cos(a)>0) & (y>.49)
    along = (t-.881-.012*side**2)/.094
    shape = ((side/(.69+.043*along.clip(-1, 1)))**4+along**4)**.25
    nail = np.clip(12.*(1.05-shape), 0., 1.)*front
    rim = np.exp(-((shape-1.035)/.064)**2)*front
    line += .19*rim+.053*np.exp(-((shape-1.15)/.13)**2)*front
    line += .046*np.exp(-((t-.770-.024*side**2)/.008)**2)*np.maximum(0., np.cos(a))**5
    line += .034*np.exp(-((t-.921)/.036)**2)*nail
    line += .054*np.clip((.951-t)/.009, 0, 1)*nail
    line += .011*np.sin(a*31)*nail
    # The larger proximal chart contains the wrist and palmar creases.
    angle = 2*np.pi*((x-.012)/.976-6/32)
    z, h = np.sin(angle), (y-.012)/.46
    inner = np.maximum(0., -np.cos(angle))**2
    folds = (.084*np.exp(-((h-.784-.057*z-.019*z*z)/.011)**2)
             +.059*np.exp(-((h-.670+.047*z-.057*z*z)/.012)**2)
             +.069*np.exp(-((z-.045-(h-.505)**2*4.)/.031)**2)*np.exp(-((h-.52)/.22)**2)
             +.049*np.exp(-((h-.147-.034*z*z)/.009)**2))
    back = np.maximum(0., np.cos(angle))**2
    knuckles = np.exp(-((h-.95)/.102)**2)*np.cos(4*np.pi*(x-.012)/.366)**2
    crease = np.where(y<.485, inner*folds+.038*back*knuckles, line)
    fade = np.clip(h*4, 0, 1)
    level = np.clip(1.-fade*(.016+crease-noise), .7, 1.)
    tint = np.stack([level-.049*nail, level-crease*.18, level-crease*.12+.028*nail], axis=2)
    np.clip(tint, 0, 1, out=tint)
    detail = Image.fromarray(np.rint(tint*255).astype('u1'))
    if roughness is None:
        return detail, None
    surface = np.zeros((1024, 1024, 3), 'u1')
    surface[:, :, 0] = 255
    rough = roughness + 1.5*noise + .25*crease - .165*nail
    surface[:, :, 1] = np.rint(255*np.clip(rough, 0, 1)).astype('u1')
    return detail, Image.fromarray(surface)


class MaterialBook:
    def __init__(self, stage, skin):
        self.stage, self.skin = Path(stage), skin
        self.entries, self.images, self.keys, self.thumbs = [], {}, {}, {}
        self.total_pixels = 0
        self.repaired_spots = 0
        self.repaired_faces = 0

    def import_part(self, label, data, binary, index):
        key = label, index
        if key in self.keys:
            return self.keys[key]
        source = data['materials'][index] if index is not None else {}
        pbr = source.get('pbrMetallicRoughness', {})
        # Retain an accessory hint for Adaptive without propagating arbitrary source names.
        original_name = str(source.get('name', '')).lower()
        accessory = any(tag in original_name for tag in ('glasses', 'eyewear', 'earring', 'accessory'))
        name = f'{label} {len(self.entries)+1}' + (' accessory' if accessory else '')
        item = dict(name=name, color=pbr.get('baseColorFactor', [1., 1., 1., 1.]),
                    metallic=pbr.get('metallicFactor', 1. if source else 0.), roughness=pbr.get('roughnessFactor', 1.),
                    normal_scale=source.get('normalTexture', {}).get('scale', 1.),
                    double=bool(source.get('doubleSided')), alpha=source.get('alphaMode', 'OPAQUE'),
                    emissive=source.get('emissiveFactor', [0., 0., 0.]))
        for role, tex in [('albedo', pbr.get('baseColorTexture')), ('orm', pbr.get('metallicRoughnessTexture')),
                          ('normal', source.get('normalTexture')), ('ao', source.get('occlusionTexture')),
                          ('emission', source.get('emissiveTexture'))]:
            if tex is None:
                continue
            if tex.get('texCoord', 0) != 0 or tex.get('extensions', {}).get('KHR_texture_transform'):
                raise ValueError('Apply texture transforms and use the first UV map before assembly.')
            texture = data['textures'][tex['index']]
            image_id = texture['source']
            if (label, image_id) not in self.images:
                image = data['images'][image_id]
                view = data['bufferViews'][image['bufferView']]
                start = view.get('byteOffset', 0)
                raw = memoryview(view_buffer(data, binary, view))[start:start + view['byteLength']]
                ext = {'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp'}.get(image['mimeType'])
                if not ext:
                    raise ValueError('Use embedded PNG, JPEG or WebP textures.')
                name = f'map-{len(self.images)}.{ext}'
                (self.stage / name).write_bytes(raw)
                with Image.open(self.stage / name) as im:
                    self.total_pixels += im.width * im.height
                    if max(im.size) > 8192 or self.total_pixels > 600_000_000:
                        raise ValueError('Reduce the texture size or number of material maps before assembly.')
                    if im.format not in ('PNG', 'JPEG', 'WEBP'):
                        raise ValueError('Unsupported image encoding.')
                self.images[label, image_id] = name
            item[role] = self.images[label, image_id]
        self.keys[key] = len(self.entries)
        self.entries.append(item)
        return len(self.entries) - 1

    def solid(self, name):
        self.entries.append(dict(name=name, color=[1., 1., 1., 1.], metallic=0.,
                                 roughness=self.skin.roughness, double=False))
        return len(self.entries) - 1

    def hand(self, name):
        """A neutral modulation atlas following the palm and five finger UV charts.

        The base skin tone remains per vertex, independent of this shared detail.
        No anatomical texture, photo or external asset is required.
        """
        index = self.solid(name)
        albedo, orm = 'palm-detail.png', 'palm-surface.png'
        if not (self.stage/albedo).exists():
            detail, surface = hand_textures(self.skin.roughness)
            detail.save(self.stage/albedo, compress_level=2)
            surface.save(self.stage/orm, compress_level=2)
        self.entries[index].update(albedo=albedo, orm=orm, roughness=1.)
        return index

    def samples(self, mesh, faces, corners):
        values = mesh.colors[faces, corners].copy()
        ids = mesh.material[faces]
        for k in np.unique(ids):
            info = self.entries[k]
            selected = ids == k
            values[selected] *= np.asarray(info['color'], 'f')
            if not info.get('albedo'):
                continue
            name = info['albedo']
            if name not in self.thumbs:
                with Image.open(self.stage / name) as im:
                    im.thumbnail((2048, 2048))
                    self.thumbs[name] = np.asarray(im.convert('RGB'))
            image = self.thumbs[name]
            uv = mesh.uv[faces[selected], corners[selected]] % 1.
            x, y = (uv * [image.shape[1], image.shape[0]]).astype('i').T
            values[selected, :3] *= linear(image[y, x].astype('f')/255)
        return np.clip(values, 0, 1)

    def boundary(self, mesh, rim):
        lookup = np.zeros(len(mesh.p), bool)
        lookup[rim] = True
        faces, corner = np.nonzero(lookup[mesh.f])
        v = mesh.f[faces, corner]
        colors = np.zeros((len(mesh.p), 4), 'f')
        np.add.at(colors, v, self.samples(mesh, faces, corner))
        counts = np.bincount(v, minlength=len(mesh.p))
        colors[rim] /= np.maximum(1, counts[rim, None])
        colors[rim, 3] = 1
        return colors

    def sample_zone(self, mesh, label, project):
        if mesh is None:
            return None
        point = getattr(self.skin, label + '_sample')
        if point is not None:
            delta = mesh.p - np.asarray(point, 'f')
            dist = np.einsum('ij,ij->i', delta, delta)
            select = dist <= dist.min() + .003**2
        else:
            if label == 'head':
                from character_geometry import rotation
                p = (mesh.p - np.array(project.head.center, 'f')) @ rotation(project.head.rotation) / project.head.size
                x, y, z = p.T
                select = (np.abs(x) < .213) & (np.abs(x) > .086) & (y > -.123) & (y < -.012) & (z > 0)
            else:
                x, y, z = mesh.p.T
                select = (np.abs(x) < .038) & (np.abs(x) > .012) & (y > .904) & (y < .928) & (z > -.025)
            if select.any():
                # Only one frontmost sample per screen cell, so dense inner
                # shells, hair on the back of the head and UV splits cannot vote twice.
                visible = np.flatnonzero(select)
                cells = np.floor(np.column_stack((x[visible], y[visible])) *
                                 (195 if label == 'head' else 710)).astype('i')
                order = np.argsort(-z[visible])
                _, first = np.unique(cells[order], axis=0, return_index=True)
                select[:] = False
                select[visible[order[first]]] = True
        faces, corners = np.nonzero(select[mesh.f])
        step = max(1, len(faces)//18000)
        pixels = srgb(self.samples(mesh, faces[::step], corners[::step])[:, :3])
        sample = similarity_sample(pixels, point is not None)
        if label == 'body' and point is None and project.head and sample is not None:
            # The removed cheeks can have a different pigment or lighting
            # from the retained throat. Prefer skin just below the actual cut
            # when it agrees with the cheeks. Avoid voting for a high collar.
            from character_geometry import rotation
            ring = project.head.neck
            u, h, v = ((mesh.p-np.asarray(ring.center, 'f')) @ rotation(ring.rotation)).T
            area = (np.abs(u)<.015) & (h>-.018) & (h<-.003) & (v>.01) & (v<.053)
            if area.sum() >= 24:
                faces, corners = np.nonzero(area[mesh.f])
                pixels = srgb(self.samples(mesh, faces, corners)[:, :3])
                matched = skin_weight(pixels, sample, .5) > .3
                if matched.mean() >= .65:
                    sample = np.median(pixels[matched], axis=0)
        return sample

    @staticmethod
    def exclude_regions(mask, mesh, faces, locked):
        """Conservatively protect an entire chart cell, including neighboring filter taps.

        Include every touched triangle even when the color estimator subsamples
        an HD mesh. Overlapping UVs inherit the most restrictive protection.
        """
        affected = faces[locked[mesh.f[faces]].any(1)]
        if not len(affected):
            return mask
        n = mask.width
        counts = np.zeros((n+1, n+1), 'i')
        for start in range(0, len(affected), 100000):
            uv = mesh.uv[affected[start:start+100000]]
            lo, hi = uv.min(1), uv.max(1)
            tile = np.floor(lo)
            cross = hi-tile > 1.
            x0, y0 = np.where(cross, 0, np.maximum(0, ((lo-tile)*n).astype('i')-2)).T
            x1, y1 = np.where(cross, n, np.minimum(n, ((hi-tile)*n).astype('i')+3)).T
            for x, y, sign in ((x0, y0, 1), (x1, y0, -1), (x0, y1, -1), (x1, y1, 1)):
                np.add.at(counts, (y, x), sign)
        coverage = counts.cumsum(0).cumsum(1)[:-1, :-1]
        out = np.array(mask)
        out[coverage > 0] = 0
        return Image.fromarray(out)

    def mask_atlas(self, mesh, faces, locked, base, warm=False):
        # Rasterize a soft mask from sampled surface colors. Keep black ink,
        # seam details and user-protected areas outside the affected texels.
        ids = np.repeat(faces, 3)
        corners = np.tile(np.arange(3, dtype='i'), len(faces))
        uv = mesh.uv[ids, corners] % 1.
        samples = srgb(self.samples(mesh, ids, corners)[:, :3])
        weights = skin_weight(samples, base, self.skin.tolerance, warm)
        if locked is not None:
            weights[locked[mesh.f[ids, corners]]] = 0
        # Paint broad regions first. Exact color similarity is rechecked per texel.
        pixels = np.zeros((512, 512), 'u1')
        x, y = (uv * 512).astype('i').T
        np.maximum.at(pixels, (y, x), (np.minimum(1., weights*4)*255).astype('u1'))
        mask = Image.fromarray(pixels).filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(2))
        return mask, weights.reshape(-1, 3)

    def skin_regions(self, mesh, project, base):
        """Find continuous areas of likely skin starting near the face and cuts.

        A jacket can share the exact color of the sample. Reject disconnected
        regions, including a sleeve separated from skin by a contrasting cuff.
        Disabling the spatial limit allows color selection across the body.
        """
        from character_geometry import connected_labels, rotation
        if not self.skin.local_only or len(mesh.f) < 4000:
            return None
        p = mesh.p
        corners = np.zeros(len(p), 'i')
        corners[mesh.f.ravel()] = np.arange(mesh.f.size, dtype='i')
        weights = np.zeros(len(p), 'f')
        for start in range(0, len(p), 200000):
            ids = corners[start:start+200000]
            rgb = srgb(self.samples(mesh, ids//3, ids%3)[:, :3])
            weights[start:start+len(ids)] = skin_weight(rgb, base, self.skin.tolerance)
        region = np.zeros(len(p), bool)
        seed = region.copy()
        for ring, neck in [(project.head.neck if project.head else None, True),
                           (project.left.cut if project.left else None, False),
                           (project.right.cut if project.right else None, False)]:
            if not ring:
                continue
            q = (p-np.asarray(ring.center, 'f')) @ rotation(ring.rotation)
            u, h, v = q.T
            r = np.hypot(u, v)
            if neck:
                # The throat can lead onto exposed skin below a V-shaped collar.
                zone = (np.abs(u)<.061) & (v>-.053) & (v<.116) & (h>-.145) & (h<.04)
                zone &= (r<.06) | ((v>.01) & (np.abs(u)<.045))
                seed |= zone & (r<.043) & (np.abs(h)<.014) & (v>-.009)
            else:
                band = (np.abs(h)<.005) & (r<min(.067, ring.radius))
                if band.sum() > 25 and np.median(r[band]) > .024:
                    continue
                zone = (r < .024+.20*np.clip(h, 0, .16)) & (h>-.019) & (h<.26)
                seed |= zone & (r<.023) & (np.abs(h)<.015)
            region |= zone
        if self.skin.body_sample is not None:
            seed |= np.linalg.norm(p-self.skin.body_sample, axis=1)<.006
        candidate = (weights>.08) & region
        inside = mesh.f[candidate[mesh.f].all(1)]
        if not len(inside):
            return region
        labels = connected_labels(len(p), inside)
        groups = np.bincount(labels[seed & (weights > .48)], minlength=len(p))
        selected = groups[labels] >= 5
        if selected.sum() < 30:
            return region
        # Include adjacent filter samples and small shaded gaps in the mask.
        for _ in range(2):
            selected[mesh.f[selected[mesh.f].any(1)]] = True
        return selected & region

    @staticmethod
    def limit_uv(mask, mesh, faces, size):
        """Constrain the color mask to the selected UV triangles, even on densely packed atlases."""
        from cpu_raster import _raster
        n = min(max(size), 2048)
        inside = np.zeros((n, n), bool)
        for start in range(0, len(faces), 180000):
            coordinates = mesh.uv[faces[start:start+180000]]
            uv = coordinates-np.floor(coordinates.min(1, keepdims=True))
            # Do not let a repeating or corrupt UV range dominate the mask.
            area = np.ptp(uv, axis=1)
            valid = (uv.max((1, 2)) <= 1.) & (area[:, 0]*area[:, 1]<.04)
            flat = uv[valid].reshape(-1, 2)
            if not len(flat):
                continue
            pts = np.ones((len(flat), 3), 'f')
            pts[:, :2] = flat*n-.5
            f = np.arange(len(pts), dtype='i').reshape(-1, 3)
            if np.prod(area[valid], axis=1).sum() > 28.:
                x, y = np.clip((flat*n).astype('i'), 0, n-1).T
                inside[y, x] = True
            else:
                z, _ = _raster(pts, f, np.empty((len(pts), 0), 'f'), (n, n), False)
                inside |= np.isfinite(z)
        accurate = Image.fromarray(inside.astype('u1')*255).filter(ImageFilter.MaxFilter(3))
        broad = mask.resize((n, n), Image.Resampling.BILINEAR)
        return Image.fromarray(np.minimum(np.asarray(accurate), np.asarray(broad)))

    def transfer(self, mesh, label, project, base, target, warm=False):
        if base is None or self.skin.strength == 0:
            return 0
        delta = np.clip(target-base, -.26, .26) * self.skin.strength
        uniformity = self.skin.body_uniformity*self.skin.strength if label == 'body' else 0.
        warm = max(float(warm), self.skin.body_uniformity if label == 'body' else 0.)
        locked = None
        for brush in project.protected:
            if brush.part != label:
                continue
            if locked is None:
                locked = np.zeros(len(mesh.p), bool)
            offset = mesh.p - np.asarray(brush.center, 'f')
            locked |= np.einsum('ij,ij->i', offset, offset) <= brush.radius**2
        # A collapsed chart is a geometry defect on cloth and hair too.
        # Repair it before using the texture for connected skin selection.
        if self.skin.clean_spots:
            for index in np.unique(mesh.material):
                if self.entries[index].get('albedo'):
                    self.repaired_faces += repair_collapsed_uv(
                        mesh, np.flatnonzero(mesh.material == index), locked)
        regions = self.skin_regions(mesh, project, base) if label == 'body' else None
        total = 0
        for index in np.unique(mesh.material):
            info = self.entries[index]
            selected = np.flatnonzero(mesh.material == index)
            if regions is not None and info.get('albedo'):
                selected = selected[regions[mesh.f[selected]].any(1)]
                if not len(selected):
                    continue
            # Bound memory on HD masters. Do not lose manual masks on untextured meshes.
            step = max(1, len(selected)//220000) if info.get('albedo') else 1
            mask, weights = self.mask_atlas(mesh, selected[::step], locked, base, warm)
            if regions is not None and not info.get('albedo'):
                weights[~regions[mesh.f[selected]]] = 0.
            if not (weights > .1).any():
                continue
            total += int(np.count_nonzero(weights > .1))
            if locked is not None:
                mask = self.exclude_regions(mask, mesh, np.flatnonzero(mesh.material == index), locked)
            if info.get('albedo'):
                with Image.open(self.stage / info['albedo']) as original:
                    result = np.array(original.convert('RGBA'))
                    if regions is not None:
                        mask = self.limit_uv(mask, mesh, selected, original.size)
                factor = np.asarray(info['color'][:3], dtype='f')
                alpha = np.array(mask.resize((result.shape[1], result.shape[0]), Image.Resampling.BILINEAR))
                if self.skin.clean_spots:
                    self.repaired_spots += repair_spots(result, alpha, base, factor, self.skin.tolerance)
                for start in range(0, len(result), 192):
                    tile = result[start:start+192, :, :3]
                    p = srgb(linear(tile.astype('f')/255) * factor)
                    w = skin_weight(p, base, self.skin.tolerance, warm) * alpha[start:start+192]/255
                    out = linear(adjusted_color(p, base, delta, w, uniformity))/np.maximum(factor, .00001)
                    target_rgb = np.rint(255*srgb(out)).astype('u1')
                    np.copyto(tile, target_rgb, where=(w > 0)[..., None])
                    alpha[start:start+192] = np.rint(w*255).astype('u1')
                name = f'skin-{index}.png'
                Image.fromarray(result).save(self.stage / name, compress_level=2)
                info['albedo'] = name
                # The ORM map uses the same per-texel exclusions as the base color.
                mask = Image.fromarray(alpha)
                del result, alpha
            else:
                factor = np.asarray(info['color'][:3], 'f')
                rgb = srgb(mesh.colors[selected, :, :3] * factor)
                mesh.colors[selected, :, :3] = linear(adjusted_color(rgb, base, delta, weights, uniformity))
                info['color'][:3] = [1., 1., 1.]
            if self.skin.match_roughness and info.get('orm'):
                with Image.open(self.stage / info['orm']) as original:
                    orm = np.array(original.convert('RGB'))
                alpha = np.asarray(mask.resize((orm.shape[1], orm.shape[0])), dtype='f')/255
                w = self.skin.strength * alpha * .65
                goal = self.skin.roughness / max(info['roughness'], .001)
                orm[:, :, 1] = np.rint((1-w)*orm[:, :, 1] + w*min(1., goal)*255).astype('u1')
                name = f'skin-orm-{index}.png'
                Image.fromarray(orm).save(self.stage / name, compress_level=2)
                if info.get('ao') == info['orm']:
                    info['ao'] = name
                info['orm'] = name
            elif self.skin.match_roughness and locked is None and (weights > .5).mean() > .9:
                info['roughness'] += self.skin.strength*(self.skin.roughness-info['roughness'])
        return total

    def harmonize(self, body, head, project):
        profile = self.skin
        custom = np.frombuffer(bytes.fromhex(profile.color[1:]), dtype='u1').astype('f') / 255
        body_color = self.sample_zone(body, 'body', project)
        head_color = self.sample_zone(head, 'head', project)
        candidates = {'head': head_color, 'body': body_color, 'custom': custom}
        want = profile.reference
        if want in ('head', 'body') and candidates[want] is None:
            raise ValueError('Pick a skin sample on the selected reference, or choose Auto or Custom.')
        chosen = next((k for k in ('head', 'body', 'custom') if candidates[k] is not None), 'custom')
        if want != 'auto':
            chosen = 'custom' if want == 'off' else want
        target = candidates[chosen]
        if chosen != 'custom' and profile.warmth_reduction:
            target = reduce_warm_cast(target, profile.warmth_reduction)
        report = dict(reference=chosen if want != 'off' else 'off', color=hex_color(target),
                      samples={k: hex_color(c) if c is not None else None for k, c in candidates.items()})
        for label, mesh in [('body', body), ('head', head)]:
            if mesh is not None and want != 'off' and (label != chosen or self.skin.clean_spots
                    or (label == 'body' and profile.body_uniformity) or not np.array_equal(candidates[label], target)):
                report[label + '_matched_samples'] = self.transfer(
                    mesh, label, project, candidates[label], target,
                    warm=label == chosen and bool(profile.warmth_reduction))
        if profile.clean_spots:
            report['repaired_texels'] = self.repaired_spots
            report['repaired_uv_faces'] = self.repaired_faces
        return linear(target), report

    def save(self):
        (self.stage / 'materials.json').write_text(json.dumps(self.entries, allow_nan=False), encoding='utf-8')
