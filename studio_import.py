"""Local model import; original files are retained beside a portable GLB."""
from pathlib import Path
import json, os, re, shutil, struct, sys

FORMATS = ('.glb', '.fbx', '.obj', '.stl', '.ply')
MAX_BYTES = 500 * 1024 * 1024

def animation_recipe(name):
    if not isinstance(name, str):
        return None
    match = re.fullmatch(r'TS_([a-z0-9_]{1,80})_(\d+(?:\.\d+)?)s', name)
    if match:
        duration = float(match[2])
        if 2 <= duration <= 5:
            return dict(id=match[1], duration=duration)
    return None


def animation_recipes(data):
    return [recipe for clip in data.get('animations', []) if (recipe := animation_recipe(clip.get('name')))]

def find_blender():
    configured = os.environ.get('TRELLIS_BLENDER')
    if configured:
        path = Path(configured)
        return path if path.is_file() else None
    runtime = Path(__file__).resolve().parent / 'config' / 'runtime.json'
    try:
        settings = json.loads(runtime.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        settings = {}
    configured = settings.get('blender_path') if isinstance(settings, dict) else None
    if isinstance(configured, str) and configured:
        path = Path(configured)
        return path if path.is_absolute() and path.is_file() else None
    on_path = shutil.which('blender.exe' if os.name == 'nt' else 'blender')
    if on_path:
        return Path(on_path)
    if sys.platform == 'darwin':
        for directory in (Path('/Applications'), Path.home() / 'Applications'):
            blender = directory / 'Blender.app/Contents/MacOS/Blender'
            if blender.is_file() and os.access(blender, os.X_OK):
                return blender
    if os.name != 'nt':
        bundled = runtime.parent.parent / '.tools/blender/blender'
        return bundled if bundled.is_file() else None
    program_files = os.environ.get('ProgramW6432') or os.environ.get('PROGRAMFILES', 'C:/Program Files')
    candidates = sorted(Path(program_files).glob('Blender Foundation/Blender */blender.exe'), reverse=True)
    if candidates:
        return candidates[0]
    for version in ('5.2.5', '5.2.2'):
        bundled = runtime.parent.parent / f'.tools/blender-{version}/blender.exe'
        if bundled.is_file():
            return bundled
    return None

def validate_glb(path):
    """Reject incomplete containers and external references before opening them."""
    size = path.stat().st_size
    with path.open('rb') as stream:
        header = stream.read(20)
        if len(header) != 20: raise ValueError('Incomplete GLB file.')
        magic, version, length, json_size, kind = struct.unpack('<4sIIII', header)
        if magic != b'glTF' or version != 2 or length != size or kind != 0x4e4f534a or json_size > min(size-20, 32*1024*1024):
            raise ValueError('Invalid GLB 2.0 container.')
        try: data = json.loads(stream.read(json_size))
        except (ValueError, UnicodeError): raise ValueError('Unreadable GLB description.')
    if not isinstance(data, dict) or not data.get('meshes'): raise ValueError('The GLB contains no mesh.')
    for item in data.get('buffers', []) + data.get('images', []):
        uri = item.get('uri', '')
        if uri and not uri.startswith('data:'):
            raise ValueError('The GLB references an external file. Export a GLB with embedded resources.')
    return data

REDUCE_MAX_TRIANGLES = 16_000_000
REDUCE_MAX_VERTICES = 16_000_000
REDUCE_MAX_BYTES = 768 * 1024**2
REDUCE_MIN_TARGET = 100

def reduction_mesh_info(path):
    # Read the GLB descriptors, not its heavy vertex/texture payload, at admission.
    if path.stat().st_size > REDUCE_MAX_BYTES:
        raise ValueError('Reduce Mesh supports source GLBs up to 768 MiB.')
    d = validate_glb(path)
    try:
        meshes, nodes, accessors = d['meshes'], d['nodes'], d['accessors']
        if (len(meshes) != 1 or len(meshes[0]['primitives']) != 1
                or sum('mesh' in n for n in nodes) != 1 or any(n.get('mesh', 0) != 0 for n in nodes)
                or d.get('skins') or d.get('animations')):
            raise ValueError('Reduce Mesh needs a single static mesh without a rig or animation.')
        p = meshes[0]['primitives'][0]
        if p.get('mode', 4) != 4 or p.get('targets') or p.get('extensions'):
            raise ValueError('Use an uncompressed indexed triangle surface without morph targets.')
        idx, pos = accessors[p['indices']], accessors[p['attributes']['POSITION']]
        i, v = idx['count'], pos['count']
        if (idx['type'] != 'SCALAR' or idx['componentType'] not in (5121, 5123, 5125)
                or pos['type'] != 'VEC3' or type(i) is not int or type(v) is not int
                or i % 3 or not 1 <= i // 3 <= REDUCE_MAX_TRIANGLES or not 3 <= v <= REDUCE_MAX_VERTICES):
            raise ValueError('Reduce Mesh supports valid sources up to 16 million triangles and 16 million vertices.')
        material = d['materials'][p['material']] if 'material' in p else {}
        maps = {key for key, value in material.get('pbrMetallicRoughness', {}).items()
                if key in ('baseColorTexture','metallicRoughnessTexture') and isinstance(value, dict)}
        maps.update(key for key in ('normalTexture','occlusionTexture','emissiveTexture') if key in material)
        return dict(triangles=i//3, vertices=v, bytes=path.stat().st_size,
                    uv0='TEXCOORD_0' in p['attributes'], texture_maps=sorted(maps))
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError('Use a valid static indexed GLB with embedded resources.') from error


def copy_version(source, destination):
    """A new version of an imported model preserves its source, rig and clips."""
    for filename in ('model.glb', 'model.blend', 'requad-source.blend', 'requad-edges.bin', 'character.json', 'model.stl', 'print-report.json', 'input.png', 'result.json', 'physics.json', 'lod-manifest.json', 'motion-report.json', 'presentation.json'):
        if (source/filename).is_file(): shutil.copy2(source/filename, destination/filename)
    for dirname in ('LODs', 'Collisions', 'Presentation'):
        if (source/dirname).is_dir(): shutil.copytree(source/dirname, destination/dirname)
    for path in source.glob('original.*'):
        if path.suffix in FORMATS: shutil.copy2(path, destination/path.name)


def rewrite_animation_names(source, destination, names):
    """Change clip names only; preserve all binary chunks byte for byte."""
    data = validate_glb(source)
    for clip in data.get('animations', []):
        if clip.get('name') in names:
            clip['name'] = names[clip['name']]
    descriptor = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    descriptor += b' ' * (-len(descriptor) % 4)
    raw = source.read_bytes()
    old_length = struct.unpack_from('<I', raw, 12)[0]
    tail = raw[20 + old_length:]
    destination.write_bytes(struct.pack('<4sIIII', b'glTF', 2, 20 + len(descriptor) + len(tail),
                                      len(descriptor), 0x4e4f534a) + descriptor + tail)


def blender_animation_source(source, destination):
    """Use collision-free short names for imported clips Blender would truncate.

    Blender reserves bytes in action names. Keep original names outside Blender
    and restore them on the exported GLB, including older generated motions.
    """
    data = validate_glb(source)
    occupied = {clip.get('name') for clip in data.get('animations', [])}
    aliases = {}
    for index, clip in enumerate(data.get('animations', [])):
        name = clip.get('name')
        if not isinstance(name, str) or len(name.encode('utf-8')) <= 58:
            continue
        if animation_recipe(name):
            continue  # Authored recipe names must remain recognizable during replacement.
        alias = '__TS_preserved_' + str(index)
        while alias in occupied:
            alias += '_'
        occupied.add(alias)
        aliases[alias] = name
    rewrite_animation_names(source, destination, {name: alias for alias, name in aliases.items()})
    return aliases


def latest_workshop_glb(directory):
    """Offer one local GLB from an explicitly configured output directory."""
    if not directory or not Path(directory).is_absolute():
        return None
    import hashlib
    import stat

    newest = None
    try:
        for path in Path(directory).iterdir():
            if path.name.startswith('.') or path.suffix.lower() != '.glb':
                continue
            try:
                info = path.lstat()
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode) and 20 < info.st_size <= MAX_BYTES:
                item = (info.st_mtime_ns, path, info)
                if newest is None or item[:2] > newest[:2]:
                    newest = item
    except OSError:
        return None
    if newest is None:
        return None
    _, path, info = newest
    key = (str(path), info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
    return path, hashlib.sha256(repr(key).encode()).hexdigest(), info
