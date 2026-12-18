"""Character Workshop v1. All points use Y-up glTF space, in body heights from the floor."""
from typing import Annotated, Literal
import struct

from pydantic import BaseModel, ConfigDict, Field

from studio_import import validate_glb

MAX_BYTES = 640 * 1024**2
MAX_TRIANGLES = 8_000_000
MAX_RECIPE = 64 * 1024
Number = Annotated[float, Field(ge=-3, le=3)]
Angle = Annotated[float, Field(ge=-360, le=360)]
Factor = Annotated[float, Field(ge=.6, le=1.5)]
Unit = Annotated[float, Field(ge=0, le=1)]
Point = Annotated[list[Number], Field(min_length=3, max_length=3)]
Rotation = Annotated[list[Angle], Field(min_length=3, max_length=3)]
Digest = Annotated[str, Field(pattern=r'^[a-f0-9]{64}$')]
Color = Annotated[str, Field(pattern=r'^#[a-fA-F0-9]{6}$')]


class Options(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)


class Ring(Options):
    center: Point
    rotation: Rotation = [0., 0., 0.]
    radius: float = Field(ge=.005, le=.45)
    aspect: float = Field(default=1, ge=.4, le=2)
    depth: float = Field(default=.25, ge=.01, le=.8)
    isolate: bool = True


class Head(Options):
    id: str = Field(pattern=r'^[a-f0-9]{32}$')
    sha256: Digest
    center: Point
    rotation: Rotation = [0., 0., 0.]
    size: float = Field(ge=.04, le=.6)
    neck: Ring
    donor: Ring


class Shape(Options):
    width: Factor = 1.
    thickness: Factor = 1.
    fingers: Factor = 1.
    girth: Factor = 1.
    wrist: Factor = 1.
    thumb: Factor = 1.
    curl: Unit = .25
    spread: Unit = .4
    lengths: list[Factor] = Field(default=[1.] * 5, min_length=5, max_length=5)


class Hand(Options):
    cut: Ring
    size: float = Field(default=.108, ge=.02, le=.35)
    offset: Point = [0., 0., 0.]
    rotation: Rotation = [0., 0., 0.]
    gap: float = Field(default=.005, ge=.0005, le=.05)
    shape: Shape = Shape()


class Brush(Options):
    part: Literal['body', 'head'] = 'body'
    center: Point
    radius: float = Field(ge=.001, le=.25)


class Skin(Options):
    reference: Literal['auto', 'head', 'body', 'custom', 'off'] = 'auto'
    color: Color = '#c78f71'
    body_sample: Point | None = None
    head_sample: Point | None = None
    strength: Unit = .8
    warmth_reduction: Unit = 0.
    body_uniformity: Unit = 0.
    blend: Unit = .85
    roughness: Unit = .57
    match_roughness: bool = True
    tolerance: Unit = .4
    local_only: bool = True
    clean_spots: bool = False


class Optimize(Options):
    method: Literal['adaptive', 'quadriflow', 'requad'] = 'adaptive'
    triangles: int = Field(default=150000, ge=3000, le=500000)
    face: Unit = .8
    hands: Unit = .9
    joints: Unit = .45
    reproject: Unit = .65
    preserve_hands: bool = True
    preserve_strands: bool = False
    preserve_accessories: bool = True
    bake: bool = False
    regional_atlases: bool = True
    resolution: Literal[1024, 2048, 4096, 8192] = 2048


class Project(Options):
    version: Literal[1] = 1
    body_sha256: Digest
    height_m: float = Field(ge=.1, le=20)
    head: Head | None = None
    left: Hand | None = None
    right: Hand | None = None
    protected: list[Brush] = Field(default=[], max_length=96)
    skin: Skin = Skin()
    smooth: Unit = .65
    clean_fragments: bool = True
    snap_cuts: bool = True
    optimize: Optimize | None = None

    def check_build(self):
        assembly = bool(self.head or self.left or self.right)
        if assembly == bool(self.optimize):
            raise ValueError('Build a master with a head or hands, then optimize the saved master separately.')
        if self.optimize and self.optimize.method == 'requad' and self.optimize.triangles > 200000:
            raise ValueError('Choose up to 200,000 triangles for ReQuad.')
        if not self.optimize and not self.head and self.skin.reference == 'head':
            raise ValueError('Choose a head or a different skin reference.')
        if self.optimize and self.optimize.method != 'adaptive':
            self.optimize.bake = True


def verify_layout(path, d):
    """Bound allocation sizes before parsing or handing a GLB to the preview and Blender."""
    def integer(value):
        if type(value) is not int or value < 0:
            raise ValueError('Invalid GLB index or size.')
        return value

    if len(d['buffers']) != 1 or len(d['bufferViews']) > 4096 or len(d['accessors']) > 4096:
        raise ValueError('Use one embedded GLB binary buffer and at most 4,096 views and accessors.')
    size = integer(d['buffers'][0]['byteLength'])
    with path.open('rb') as stream:
        stream.seek(12)
        length = struct.unpack('<I', stream.read(4))[0]
        stream.seek(20+length)
        header = stream.read(8)
    if len(header) != 8:
        raise ValueError('Missing GLB binary data.')
    actual, chunk = struct.unpack('<II', header)
    if chunk != 0x004e4942 or actual+28+length != path.stat().st_size or not size <= actual <= size+3:
        raise ValueError('The binary buffer does not match the model description.')
    for view in d['bufferViews']:
        start, length = integer(view.get('byteOffset', 0)), integer(view['byteLength'])
        if (integer(view['buffer']) != 0 or start+length > size or view.get('extensions')
                or not 1 <= integer(view.get('byteStride', 4)) <= 252):
            raise ValueError('Invalid or compressed GLB buffer view.')
    for val in d['accessors']:
        view = d['bufferViews'][integer(val['bufferView'])]
        width = {'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'SCALAR': 1}[val['type']]
        element = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}[val['componentType']]
        step = view.get('byteStride', width*element)
        count = integer(val['count'])
        if (val.get('sparse') or count > 3*MAX_TRIANGLES or step < width*element
                or integer(val.get('byteOffset', 0)) + (count-1)*step + width*element > view['byteLength']):
            raise ValueError('Invalid, sparse or oversized GLB accessor.')
    for item in d.get('images', []):
        if (integer(item['bufferView']) >= len(d['bufferViews']) or
                item['mimeType'] not in ('image/png','image/jpeg','image/webp')):
            raise ValueError('Use embedded PNG, JPEG or WebP textures.')
    # Do not let unreferenced scene resources, extension payloads or metadata
    # introduce URLs into an otherwise embedded character.
    pending = [d]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            if 'uri' in item:
                raise ValueError('Use a GLB with embedded binary buffers and textures.')
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)


def inspect_static(path):
    if path.stat().st_size > MAX_BYTES:
        raise ValueError('Choose a static GLB up to 640 MiB.')
    try:
        d = validate_glb(path)
        if d.get('skins') or d.get('animations') or len(d['nodes']) > 1024:
            raise ValueError('Choose a static, unrigged model without animations.')
        if len(d.get('materials', [])) > 128 or len(d.get('images', [])) > 256:
            raise ValueError('Too many materials or textures for Character Workshop.')
        verify_layout(path, d)
        count = vertices = primitives = 0
        for node in d['nodes']:
            if 'mesh' not in node:
                continue
            if (type(node['mesh']) is not int or node['mesh'] < 0 or 'skin' in node
                    or 'EXT_mesh_gpu_instancing' in node.get('extensions', {})):
                raise ValueError('Apply instances before using Character Workshop.')
            for p in d['meshes'][node['mesh']]['primitives']:
                if p.get('mode', 4) != 4 or p.get('targets') or p.get('extensions'):
                    raise ValueError('Use an uncompressed triangle mesh without shape keys.')
                attrs = p['attributes']
                if any(type(idx) is not int or idx < 0 for idx in attrs.values()):
                    raise ValueError('Invalid attribute index.')
                pos = d['accessors'][attrs['POSITION']]
                if any(d['accessors'][idx]['count'] != pos['count'] for idx in attrs.values()):
                    raise ValueError('The source has inconsistent vertex attributes.')
                if 'indices' in p:
                    idx = p['indices']
                    if (type(idx) is not int or idx < 0 or d['accessors'][idx]['type'] != 'SCALAR'
                            or d['accessors'][idx]['componentType'] not in (5121, 5123, 5125)):
                        raise ValueError('Invalid triangle indices.')
                n = d['accessors'][p['indices']]['count'] if 'indices' in p else pos['count']
                if (pos['type'] != 'VEC3' or pos['componentType'] != 5126 or type(n) is not int
                        or type(pos['count']) is not int or pos['count'] < 3 or n < 3 or n % 3):
                    raise ValueError('Invalid triangle or position data.')
                count += n // 3
                vertices += pos['count']
                primitives += 1
        if not 0 < count <= MAX_TRIANGLES or vertices > 12_000_000 or primitives > 256:
            raise ValueError('Choose a character with up to 8 million triangles and 256 mesh parts.')
    except (KeyError, TypeError, IndexError, AttributeError, RecursionError, struct.error) as exc:
        raise ValueError('Invalid GLB mesh description.') from exc
    return dict(triangles=count, vertices=vertices, parts=primitives)
