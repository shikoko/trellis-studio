"""Server-owned ReQuad package. Only a pinned release can reach the Blender worker."""
import hashlib
import io
import os
from pathlib import Path
from zipfile import ZipFile

from requad_runtime import VERSION, engine_paths, platform_tag
from studio_import import find_blender
from studio_workspace import read, write


ARCHIVES = {
    'windows-x64': 'e27772ec0ef82259c1f66c64f9f224ca4f99a336730e5905661e55d615acae75',
    'linux-x64': 'fa5f63eb1e109869308ebb2c27b21b0e3f245a8146fdc28aeec5a9256b70c5cb',
    'macos-arm64': 'e5002ff8ad69649a792386c91aab43d2ecf36224b9955896cd645f30d55dc4c7',
}
ARCHIVE_ENV = 'TRELLIS_SERVER_REQUAD_ARCHIVE'
MAX_PACKAGE = 64 * 1024**2


def archive_name():
    return f"requad-{VERSION}-{platform_tag().replace('-', '_')}.zip"


def verified_bytes(path):
    if path.name != archive_name() or not path.is_absolute() or path.resolve() != path or not path.is_file():
        raise ValueError(f'Place {archive_name()} in the extensions folder of the Server data directory.')
    with path.open('rb') as stream:
        package = stream.read(MAX_PACKAGE + 1)
    if len(package) > MAX_PACKAGE or hashlib.sha256(package).hexdigest() != ARCHIVES[platform_tag()]:
        raise ValueError('ReQuad package verification failed. Replace the archive with the official release.')
    return package


def prepare_worker(directory):
    """Called only inside a dedicated child. Extract exactly the bytes we hashed."""
    archive = os.environ.pop(ARCHIVE_ENV, '')
    if not archive:
        raise ValueError('This task has no Server authorization for ReQuad.')
    package = verified_bytes(Path(archive))
    directory.mkdir()
    with ZipFile(io.BytesIO(package)) as release:
        release.extractall(directory)
    for engine in engine_paths(directory):
        engine.chmod(0o700)
    os.environ['TRELLIS_REQUAD_DIR'] = str(directory)


def requested(script, folder):
    if script == 'requad_worker.py':
        return True
    if script != 'character_worker.py':
        return False
    # A missing or damaged recipe must not stall other users' queue entries.
    # Without a grant the worker cannot load ReQuad and validates the recipe
    # itself before starting Blender.
    try:
        recipe = read(folder/'character.json', {})
    except (OSError, ValueError):
        return False
    options = recipe.get('optimize') if isinstance(recipe, dict) else None
    return isinstance(options, dict) and options.get('method') == 'requad'


def administrator(user):
    return (user.get('role') == 'admin' and user.get('status') == 'active'
            and user.get('totp_enabled') and not user.get('password_change_required'))


class ServerReQuad:
    def __init__(self, data):
        self.data = Path(data).resolve()
        self.control = self.data/'requad-control.json'
        self._verified = None
        try:
            self.enabled = read(self.control, {}).get('enabled') is True
        except (ValueError, AttributeError, OSError):
            self.enabled = False

    def archive(self, *, probe=False):
        path = self.data/'extensions'/archive_name()
        # Studio polls status frequently. Reuse an unchanged successful probe
        # only for display. Activation, dispatch and extraction read the bytes.
        fingerprint = None
        if path.is_file() and path.resolve() == path:
            st = path.stat()
            fingerprint = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
        if not probe or fingerprint is None or self._verified != fingerprint:
            verified_bytes(path)
            self._verified = fingerprint
        if not find_blender():
            raise ValueError('Install or configure Blender on the Server host.')
        return path

    def status(self):
        try:
            self.archive()
            reason = ''
        except ValueError as exc:
            reason = str(exc)
        except (RuntimeError, OSError):
            reason = 'Cannot read the ReQuad package on this host.'
        return dict(version=VERSION, enabled=self.enabled, available=not reason, reason=reason)

    def set_enabled(self, enabled):
        if type(enabled) is not bool:
            raise ValueError('Choose whether to enable ReQuad.')
        if enabled:
            self.archive()
        write(self.control, dict(enabled=enabled))
        self.enabled = enabled
        return self.status()

    def grant(self, user, *, probe=False):
        if self.enabled and administrator(user):
            try:
                return self.archive(probe=probe)
            except (ValueError, RuntimeError, OSError):
                pass
        return None
