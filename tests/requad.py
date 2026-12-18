"""Desktop capability, isolated API jobs and optional real ReQuad/Blender round trip."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from _support import isolated_workspace
from builtin_multiview_profile import request
from requad_runtime import VERSION, available, engine_paths, platform_tag, trusted_native
from requad_worker import inspect_source
from studio_import import copy_version, find_blender
from studio_workspace import write


def runtime_fixture(directory):
    directory.mkdir()
    manifest = f'id="requad"\nversion="{VERSION}"\nplatforms=["{platform_tag()}"]\n'
    (directory / 'blender_manifest.toml').write_text(manifest)
    for name in ('__init__.py', 'common.py', 'operator.py', 'engine/config/main_config/flow_virtual_simple.json',
                 'engine/config/satsuma/lemon.json'):
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    for path in engine_paths(directory):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        path.chmod(0o755)
    return manifest


def descriptor(path, **fields):
    data = dict(asset={'version': '2.0'}, meshes=[{'primitives': [{'attributes': {'POSITION': 0}}]}],
                accessors=[dict(count=12)], **fields)
    raw = json.dumps(data).encode()
    raw += b' ' * (-len(raw) % 4)
    path.write_bytes(struct.pack('<4sIIII', b'glTF', 2, 20 + len(raw), len(raw), 0x4e4f534a) + raw)


def blender(mode, folder):
    subprocess.run([str(find_blender()), '--background', '--factory-startup', '--disable-autoexec',
                    '--python-exit-code', '1', '--python', str(ROOT / 'tests/requad_blender.py'),
                    '--', mode, str(folder)], check=True, timeout=120)


def integration(root):
    assert available(), 'Set TRELLIS_REQUAD_DIR and TRELLIS_BLENDER to run the optional integration test.'
    from target_export import export_asset
    job = root / 'real'
    job.mkdir()
    blender('fixture', job)
    write(job / 'settings.json', dict(name='Fixture', source_kind='requad', asset_type='imported',
                                      preparation=dict(target_quads=800, clean_shells=True)))
    write(job / 'metadata.json', {})
    subprocess.run([sys.executable, '-B', str(ROOT / 'requad_worker.py'), str(job)], check=True, timeout=240)
    result = json.loads((job / 'result.json').read_text())
    assert result['topology']['degenerate_faces'] == 0
    assert result['welded_vertices'] > 0 and result['uv_transferred']
    assert trusted_native(job / 'model.blend')
    blender('verify', job)
    destination = root / 'blender'
    export_asset(job, destination, 'blender')
    assert json.loads((destination / 'conversion-report.json').read_text())['quads'] == result['quads']
    with (job / 'model.blend').open('ab') as stream:
        stream.write(b'modified')
    assert not trusted_native(job / 'model.blend')
    print('Real ReQuad, shell removal, textures, native edges, skin transfer and Blender export passed.')


async def main():
    with isolated_workspace('requad') as temp, patch('gpu_runtime.select_gpu'), patch('gpu_runtime.forward_gpu_to_wsl'):
        root = temp.resolve()
        import app
        job = root / 'outputs' / ('a' * 32)
        job.mkdir()
        source = job / 'model.glb'
        write(job / 'settings.json', dict(name='Example', asset_type='imported', created=1))
        write(job / 'metadata.json', dict(display_name='Example'))
        write(job / 'status.json', dict(state='done', stage='Ready', progress=100, result={}))
        route = f'/api/jobs/{job.name}/requad'
        with patch.dict(os.environ, TRELLIS_REQUAD_DIR=''), patch.object(app, 'launch_worker') as launch, \
                patch('requad_runtime.find_blender', return_value=Path('blender')), \
                patch('requad_worker.find_blender', return_value=Path('blender')):
            assert not available() and (await request(app, 'GET', route))[0] == 404
            assert app.status()['requad'] is False
            extension = root / 'extension'
            os.environ['TRELLIS_REQUAD_DIR'] = str(extension)
            assert not available()
            manifest = runtime_fixture(extension)
            assert available() and app.status()['requad'] is True
            with patch.object(app, 'WORKSPACE_CONFIG', {'server': True}):
                assert (await request(app, 'GET', route))[0] == 404
                assert (await request(app, 'POST', route, dict(target_quads=800)))[0] == 404
            (extension / 'blender_manifest.toml').write_text(manifest.replace(VERSION, '0.0.0'))
            assert not available()
            (extension / 'blender_manifest.toml').write_text(manifest)
            descriptor(source, skins=[{'joints': [0]}])
            code, info = await request(app, 'GET', route)
            assert code == 200 and not info['supported']
            assert (await request(app, 'POST', route, dict(target_quads=800)))[0] == 400
            descriptor(source)
            digest = hashlib.sha256(source.read_bytes()).digest()
            assert inspect_source(source)['source_triangles'] == 4
            for body in ({}, {'target_quads': True}, {'target_quads': 99}, {'target_quads': 100001},
                         {'target_quads': 800, 'clean_shells': 1}, {'target_quads': 800, 'path': 'external'}):
                assert (await request(app, 'POST', route, body))[0] == 400
            launch.assert_not_called()
            code, data = await request(app, 'POST', route, dict(target_quads=800, clean_shells=False))
            assert code == 202, data
            target = root / 'outputs' / data['id']
            launch.assert_called_once_with(target, 'requad_worker.py')
            assert json.loads((target / 'settings.json').read_text())['preparation']['clean_shells'] is False
            assert hashlib.sha256((target / 'source.glb').read_bytes()).digest() == digest
            assert hashlib.sha256(source.read_bytes()).digest() == digest
            untrusted = target / 'model.blend'
            untrusted.write_bytes(b'BLENDER-untrusted')
            assert not trusted_native(untrusted)
            descriptor(target / 'model.glb')
            write(target / 'result.json', dict(quad_edges=3))
            write(target / 'status.json', dict(state='done', stage='Ready', progress=100, result={'quad_edges': 3}))
            (target / 'requad-edges.bin').write_bytes(bytes(72))
            assert (await request(app, 'GET', f"/api/jobs/{data['id']}/requad"))[0] == 200
            assert app.requad_edges(data['id']).path == target / 'requad-edges.bin'
            copied = root / 'version'
            copied.mkdir()
            copy_version(target, copied)
            assert (copied / 'requad-edges.bin').stat().st_size == 72
            (target / 'requad-edges.bin').write_bytes(b'truncated')
            assert (await request(app, 'GET', f"/api/jobs/{data['id']}/requad/edges"))[0] == 404
            engine_paths(extension)[0].unlink()
            assert not available()
        print('ReQuad capability, Server default denial, API validation, version copy and original isolation passed.')
        if '--blender' in sys.argv:
            integration(root)


if __name__ == '__main__':
    asyncio.run(main())
