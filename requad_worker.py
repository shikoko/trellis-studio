"""Queued ReQuad jobs. GLB previews accompany native Blender meshes."""
from pathlib import Path
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import traceback

from studio_import import find_blender, validate_glb
from studio_workspace import write
from requad_runtime import extension_directory

ROOT = Path(__file__).resolve().parent
MIN_QUADS, MAX_QUADS = 100, 100000


def inspect_source(path, *, check_extension=True):
    if not find_blender():
        raise ValueError('Install or configure Blender before using ReQuad.')
    if check_extension:
        extension_directory()
    data = validate_glb(path)
    if data.get('skins') or data.get('animations'):
        raise ValueError('Select the original unrigged model. Remesh it before rigging.')
    count = 0
    for mesh in data['meshes']:
        for p in mesh['primitives']:
            if p.get('mode',4) != 4 or p.get('targets'):
                raise ValueError('ReQuad needs a static triangle surface without shape keys.')
            try:
                ref = p.get('indices', p['attributes']['POSITION'])
                if type(ref) is not int or ref < 0:
                    raise ValueError('Invalid triangle accessor.')
                size = data['accessors'][ref]['count']
                if type(size) is not int or size < 3 or size % 3:
                    raise ValueError('Invalid triangle count.')
            except (TypeError, KeyError, IndexError) as error:
                raise ValueError('Invalid triangle accessor.') from error
            count += size // 3
    if not count:
        raise ValueError('ReQuad needs a surface with faces.')
    return dict(supported=True, source_triangles=count, min_target=MIN_QUADS,
                max_target=MAX_QUADS, default_target=5000)


def run(job):
    from native_process import owned_process
    start = time.monotonic()
    def state(status, label, progress, **details):
        write(job/'status.json',dict(state=status,stage=label,progress=progress,
              elapsed=round(time.monotonic()-start,1),operation='requad',**details))
    try:
        state('running', 'Preparing mesh for ReQuad', 8)
        settings=json.loads((job/'settings.json').read_text())
        command = [str(find_blender()), '--background', '--factory-startup', '--disable-autoexec',
                   '--python-exit-code','1','--python',str(ROOT/'requad_blender.py'),'--',str(job)]
        with TemporaryDirectory(prefix='.rq-', dir=job) as temp:
            if settings.get('server_workspace'):
                from server_requad import prepare_worker
                prepare_worker(Path(temp)/'extension')
            info=inspect_source(job/'source.glb')
            state('running', 'ReQuad · rebuilding topology', 30)
            with owned_process(command, cwd=ROOT, stdout=sys.stdout, stderr=subprocess.STDOUT) as child:
                code=child.process.wait(timeout=2400)
        if code:
            reason=job/'requad-error.json'
            if reason.is_file():
                raise ValueError(json.loads(reason.read_text())['message'])
            raise ValueError('ReQuad could not complete this surface. Try a different quad count or repair non-manifold areas.')
        state('running','Checking quad mesh and Blender file',95)
        result=json.loads((job/'result.json').read_text())
        validate_glb(job/'model.glb')
        if not (job/'model.blend').stat().st_size or not result.get('quads'):
            raise ValueError('No editable quad mesh was produced.')
        result.update(source_triangles=info['source_triangles'], topology_engine='ReQuad')
        settings.update({key:result[key] for key in ('height_m','triangles','texture_size','quads') if key in result})
        write(job/'settings.json',settings)
        write(job/'result.json',result)
        if settings.get('server_workspace'):
            (job/'source.glb').unlink(missing_ok=True)
        state('done',f"ReQuad · {result['quads']:,} quads",100,result=result)
    except Exception as exc:
        traceback.print_exc()
        error = ('ReQuad timed out. Try a smaller target.' if isinstance(exc,subprocess.TimeoutExpired)
                 else str(exc) if isinstance(exc,ValueError) else 'See the ReQuad job log for details.')
        state('error','ReQuad interrupted',0,error=error)
        sys.exit(1)


if __name__ == '__main__':
    run(Path(sys.argv[1]).resolve())
