"""Run one private Character Workshop project. Originals are never opened by Blender."""
import gc
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import traceback

import psutil

from character_project import Project, inspect_static
from native_process import owned_process
from studio_import import find_blender, validate_glb
from studio_workspace import read, write

ROOT = Path(__file__).resolve().parent


def transfer_report(stage, bake):
    from baked_game_copy import primitive_coverage
    from glb_data import read as read_glb
    desc, blob = read_glb(stage / 'model.glb')
    primitives = [p for m in desc['meshes'] for p in m['primitives']]
    if len(primitives) != len(bake['atlases']):
        raise ValueError('The material layout changed during export. Check the texture settings.')
    texels = missing = area = occupied = 0
    for info in bake['atlases']:
        part = next((p for p in primitives if desc['materials'][p['material']]['name'] == info['material']), None)
        if part is None:
            raise ValueError('A baked character material is missing. Check the original materials.')
        hits = stage/(info['region']+'-hits.png')
        stats = primitive_coverage(desc, blob, part, hits, info['resolution'])
        info['coverage'] = stats
        if stats['interior_texels'] <= 0 or stats['bake_hit_percent'] < 75:
            raise ValueError('Too little texture coverage on the '+info['region'].lower()+
                             ' atlas. Check source alignment or try Adaptive with original UVs.')
        texels += stats['interior_texels']
        missing += stats['miss_texels']
        area += info['resolution']**2
        occupied += stats['uv_occupancy_percent'] * info['resolution']**2
    return dict(uv_occupancy_percent=round(occupied/area, 4), interior_texels=texels, miss_texels=missing,
                bake_hit_percent=round(100*(1.-missing/texels), 4), method='Weighted by UV interior texels.')


def run_blender(stage, progress):
    blender = find_blender()
    if not blender:
        raise ValueError('Install or configure Blender on the Studio host.')
    command = [str(blender), '--background', '--factory-startup', '--disable-autoexec',
               '--threads', str(min(6, max(1, (os.cpu_count() or 2) - 2))),
               '--python-exit-code', '1', '--python', str(ROOT/'character_blender.py'), '--', str(stage)]
    environment = os.environ.copy()
    environment.update(TMP=str(stage), TEMP=str(stage), TMPDIR=str(stage))
    last, started = None, time.monotonic()
    last_update = stage_start = started
    peak = 0
    # Keep the native solver (including every child) within a share of free RAM.
    # On Windows the OS enforces the aggregate commit limit before Blender starts.
    ram = psutil.virtual_memory()
    budget = int(min(ram.available*.78, ram.total*.58))
    reserve = min(3*1024**3, int(.1*ram.total))
    if budget < 2*1024**3:
        raise ValueError('Too little memory is available for Blender. Close other jobs and retry.')
    options = dict(memory_limit_bytes=budget, below_normal=True) if os.name == 'nt' else {}
    print(f'Blender working memory budget: {budget/1024**3:.1f} GiB.', flush=True)
    with owned_process(command, cwd=ROOT, env=environment, stdout=sys.stdout,
                       stderr=subprocess.STDOUT, **options) as child:
        while child.process.poll() is None:
            if time.monotonic() - started > 5400:
                raise ValueError('Blender timed out. Use a smaller mesh or a lower texture resolution.')
            try:
                root = psutil.Process(child.process.pid)
                used = sum(p.memory_info().rss for p in [root, *root.children(recursive=True)])
                peak = max(peak, used)
                if used > budget or psutil.virtual_memory().available < reserve:
                    raise ValueError('Stopped to keep memory available. Lower the budget, resolution or use Adaptive.')
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
            message = read(stage / 'blender-progress.json')
            now = time.monotonic()
            if message:
                if message != last:
                    progress(*message)
                    last, last_update, stage_start = message, now, now
                elif now-last_update >= 15:
                    # Long field solves have no fractional progress API. Keep
                    # elapsed time live without guessing a completion ratio.
                    minutes, seconds = divmod(int(now-stage_start), 60)
                    progress(f'{message[0]} · {minutes}m {seconds:02d}s', message[1])
                    last_update = now
            time.sleep(.5)
        if child.process.returncode:
            if (stage/'blender-error.json').is_file():
                raise ValueError((stage/'blender-error.json').read_text(encoding='utf-8'))
            raise ValueError('Blender could not finish. Check geometry, available memory and the job log.')
    report = read(stage/'blender-result.json')
    report['blender_sampled_peak_mib'] = round(peak/1024**2, 1)
    return report


def run(job):
    started = time.monotonic()
    settings = read(job / 'settings.json')
    kind = settings['source_kind']
    def status(state, label, progress, **details):
        write(job/'status.json', dict(state=state, stage=label, progress=progress, operation=kind,
              elapsed=round(time.monotonic()-started, 1), **details))

    def progress(label, value):
        status('running', label, value)

    try:
        progress('Checking source fingerprints', 3)
        project = Project.model_validate(read(job/'character.json'))
        project.check_build()
        if project.optimize and project.optimize.method == 'requad' and settings.get('server_workspace'):
            raise ValueError('ReQuad requires the configured Desktop extension.')
        if kind != ('character_copy' if project.optimize else 'character_master'):
            raise ValueError('Character recipe and job type do not match.')
        parts = [('source.glb', project.body_sha256)]
        if project.head:
            parts.append(('head.glb', project.head.sha256))
        with TemporaryDirectory(prefix='.character-', dir=job) as temp:
            stage = Path(temp)
            write(stage/'character.json', project.model_dump())
            for name, digest in parts:
                source = job/name
                if not source.is_file() or source.resolve() != source:
                    raise ValueError('A source snapshot is missing.')
                source.replace(stage/name)
                with (stage/name).open('rb') as stream:
                    if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
                        raise ValueError('A snapshot changed. Reopen the original in Character Workshop.')
                inspect_static(stage/name)
            report = {}
            if not project.optimize:
                from character_geometry import assemble
                report = assemble(stage, project, progress)
                gc.collect()
            report.update(run_blender(stage, progress))
            progress('Checking embedded textures and output files', 97)
            validate_glb(stage / 'model.glb')
            if report.get('bake'):
                report['bake']['coverage'] = transfer_report(stage, report['bake'])
            if project.optimize:
                progress('Comparing eight silhouettes and visible portrait depth', 98)
                try:
                    from character_quality import compare_glbs
                    report['silhouettes'] = compare_glbs(stage/'source.glb', stage/'model.glb')
                except (RuntimeError, ImportError, MemoryError) as exc:
                    print('Optional outline check unavailable:', exc, flush=True)
            if not (stage/'model.blend').stat().st_size or not report.get('triangles'):
                raise ValueError('The editable mesh or GLB is incomplete.')
            if report.get('quad_edges') and not settings.get('server_workspace'):
                from requad_runtime import record_native
                record_native(stage/'model.blend')
            for name in ('model.blend', 'requad-edges.bin', 'model.glb'):
                if (stage/name).is_file():
                    (stage/name).replace(job/name)
            report['revision'] = time.time_ns()
            report['elapsed_s'] = round(time.monotonic()-started, 2)
            settings.update({key: report[key] for key in ('triangles', 'height_m', 'texture_size', 'quads')})
            write(job/'settings.json', settings)
            write(job/'result.json', report)
        label = 'Character game copy ready' if project.optimize else 'Character master ready'
        status('done', label, 100, result=report)
        return True
    except Exception as exc:
        traceback.print_exc()
        error = str(exc) if type(exc) is ValueError else 'Check the Character Workshop job log.'
        status('error', 'Character build interrupted', 0, error=error[:360])
        return False
    finally:
        for name in ('source.glb', 'head.glb'):
            (job/name).unlink(missing_ok=True)


if __name__ == '__main__':
    sys.exit(0 if run(Path(sys.argv[1]).resolve()) else 1)
