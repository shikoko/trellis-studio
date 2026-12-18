"""Opt-in ReQuad capability. Only Blender imports the external extension."""
import hashlib
import os
from pathlib import Path
import platform
import tomllib

from studio_import import find_blender

VERSION = '0.11.3'


def platform_tag():
    machine = platform.machine().lower()
    if platform.system() == 'Darwin' and machine in ('arm64', 'aarch64'):
        return 'macos-arm64'
    if machine in ('x86_64', 'amd64'):
        if platform.system() == 'Linux':
            return 'linux-x64'
        if platform.system() == 'Windows':
            return 'windows-x64'
    raise ValueError('No supported ReQuad release for this platform.')


def engine_paths(directory):
    tag = platform_tag()
    extension = '.exe' if tag == 'windows-x64' else ''
    return tuple(directory / 'engine' / tag / (name + extension)
                 for name in ('quadwild', 'quad_from_patches'))


def extension_directory():
    directory = Path(os.environ.get('TRELLIS_REQUAD_DIR', ''))
    if not directory.is_absolute():
        raise ValueError('Set TRELLIS_REQUAD_DIR to the extracted ReQuad directory.')
    try:
        manifest = tomllib.loads((directory / 'blender_manifest.toml').read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise ValueError('ReQuad extension manifest is missing or invalid.') from exc
    if (manifest.get('id') != 'requad' or manifest.get('version') != VERSION
            or not isinstance(manifest.get('platforms'), list)
            or platform_tag() not in manifest['platforms']):
        raise ValueError(f'Use the ReQuad {VERSION} release for this platform.')
    if not all((directory / name).is_file() for name in (
            '__init__.py', 'common.py', 'operator.py', 'engine/config/main_config/flow_virtual_simple.json',
            'engine/config/satsuma/lemon.json')):
        raise ValueError('ReQuad extension files are missing.')
    if not all(path.is_file() and os.access(path, os.X_OK) for path in engine_paths(directory)):
        raise ValueError('The ReQuad engine files are missing or not executable.')
    return directory


def available(workspace=None):
    if workspace:
        check = workspace.get('requad_allowed')
        return bool(workspace.get('character_access') and callable(check) and check())
    if not os.environ.get('TRELLIS_REQUAD_DIR'):
        return False
    try:
        extension_directory()
        return bool(find_blender())
    except (OSError, ValueError):
        return False


def _receipt(path, state=None):
    # Library archives may carry arbitrary .blend files and job metadata.
    # Keep receipts outside model folders, scoped to the current workspace.
    root = Path(__file__).resolve().parent
    output = Path(os.environ.get('TRELLIS_OUTPUT_DIR', root / 'outputs')).resolve()
    default = root / 'config/studio-state' if output == root / 'outputs' else output.with_name(output.name + '-state')
    state = Path(state or os.environ.get('TRELLIS_STATE_DIR', default))
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    return state / 'requad-native' / digest


def record_native(path):
    receipt = _receipt(path)
    receipt.parent.mkdir(parents=True, exist_ok=True)
    receipt.touch()


def trusted_native(path, state=None):
    if path.is_symlink() or not path.is_file():
        return False
    try:
        return _receipt(path, state).is_file()
    except OSError:
        return False
