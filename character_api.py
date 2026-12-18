"""Private, immutable Character Workshop jobs shared by Desktop and Server."""
import asyncio
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
import time
import uuid

import numpy as np
from fastapi import HTTPException, Request, Response
from pydantic import ValidationError

from character_project import MAX_RECIPE, MAX_TRIANGLES, Project, Shape, inspect_static
from requad_runtime import available as requad_available
from studio_import import find_blender
from studio_workspace import ID, read, write


def clear_interrupted_inputs(output, identifier):
    """Release only private worker snapshots after the process tree has exited."""
    if not identifier or not ID.fullmatch(identifier):
        return
    folder = output / identifier
    if (folder.resolve() != folder or not folder.is_dir() or
            read(folder/'settings.json', {}).get('source_kind') not in ('character_master', 'character_copy')):
        return
    for path in folder.iterdir():
        if path.resolve() != path:
            continue
        if path.name in ('source.glb', 'head.glb') and path.is_file():
            path.unlink(missing_ok=True)
        if re.fullmatch(r'\.character-[a-z0-9_]{8}', path.name) and path.is_dir():
            shutil.rmtree(path, ignore_errors=True)


def install(ns):
    app, studio = ns['app'], ns['STUDIO']
    output = Path(ns['OUTPUT']).resolve()
    documented = not ns.get('WORKSPACE_CONFIG') or bool(ns['WORKSPACE_CONFIG'].get('character_access'))
    # Keep manual streaming admission and still expose the complete model in Swagger.
    body_schema = {'requestBody': {'required': True, 'content': {'application/json': {
        'schema': {'$ref': '#/components/schemas/Project'}}}}}

    def allowed():
        server = ns.get('WORKSPACE_CONFIG')
        if server and not server.get('character_access'):
            raise HTTPException(404)

    def source(identifier):
        if not ID.fullmatch(identifier):
            raise HTTPException(404)
        folder, record = studio.available(identifier)
        path = folder / 'model.glb'
        if folder.parent != output or folder.resolve() != folder or path.resolve() != path or not path.is_file():
            raise HTTPException(409, 'Choose a completed static model in this library.')
        return path, record

    @app.get('/api/v1/character/schema', tags=['Models'], include_in_schema=documented,
             summary='Get the JSON Schema for Character Workshop settings')
    def schema():
        allowed()
        return Project.model_json_schema()

    @lru_cache(maxsize=1)
    def hand_detail():
        from character_materials import hand_textures
        image, _ = hand_textures()
        stream = BytesIO()
        image.save(stream, format='PNG', compress_level=2)
        return stream.getvalue()

    @app.get('/api/v1/character/hand/detail.png', tags=['Models'], response_class=Response,
             include_in_schema=documented, summary='Preview the procedural hand texture')
    def detail():
        allowed()
        return Response(hand_detail(), media_type='image/png', headers={'Cache-Control': 'private, max-age=3600'})

    @app.get('/api/v1/character/hand', tags=['Models'], response_class=Response, include_in_schema=documented,
             summary='Preview a parametric hand in wrist coordinates')
    def hand(shape: str = '{}', charts: bool = False):
        allowed()
        if len(shape) > 1024:
            raise HTTPException(400, 'Invalid hand shape.')
        from character_hands import hand_surface
        try:
            params = Shape.model_validate_json(shape)
        except ValidationError:
            raise HTTPException(400, 'Invalid hand shape.') from None
        p, triangles, uv, colors, _ = hand_surface(params)
        data = np.column_stack((p, colors)).astype('<f4')
        payload = np.array([len(p)], '<u4').tobytes() + data.tobytes() + triangles.astype('<u4').tobytes()
        if charts:
            payload += uv.astype('<f4', copy=False).tobytes()
        return Response(payload,
                        media_type='application/octet-stream',
                        headers={'Cache-Control': 'private, max-age=600', 'X-Character-UV': '1' if charts else '0'})

    @app.get('/api/v1/models/{identifier}/character', tags=['Models'], include_in_schema=documented,
             summary='Check an unrigged character part and read its source fingerprint')
    def inspect(identifier: str):
        allowed()
        path, record = source(identifier)
        try:
            info = inspect_static(path)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise HTTPException(400, str(exc) if isinstance(exc, ValueError) else 'Invalid model.') from exc
        recipe = None
        project = path.parent / 'character.json'
        if (record['settings'].get('source_kind') in ('character_master', 'character_copy')
                and project.is_file() and project.resolve() == project and project.stat().st_size <= MAX_RECIPE):
            try:
                recipe = Project.model_validate(read(project)).model_dump()
            except ValidationError:
                pass
        return dict(**info, sha256=ns['rig_digest'](path), blender=bool(find_blender()),
                    requad=requad_available(ns.get('WORKSPACE_CONFIG')), recipe=recipe,
                    model_url=f'/api/v1/models/{identifier}/files/model.glb')

    async def decode(request):
        allowed()
        raw = bytearray()
        async for part in request.stream():
            if len(raw) + len(part) > MAX_RECIPE:
                raise HTTPException(413, 'Character settings exceed 64 KiB.')
            raw.extend(part)
        try:
            return Project.model_validate_json(raw)
        except ValidationError as exc:
            key = '.'.join(map(str, exc.errors(include_input=False)[0]['loc']))[:100]
            raise HTTPException(400, 'Check character settings' + (f' ({key}).' if key else '.')) from None

    @app.post('/api/v1/character/validate', tags=['Models'], summary='Validate an editable character draft',
              response_model=Project, openapi_extra=body_schema, include_in_schema=documented)
    async def validate(request: Request):
        return await decode(request)

    @app.post('/api/v1/models/{identifier}/character', tags=['Models'], status_code=202,
              openapi_extra=body_schema, include_in_schema=documented,
              summary='Build a new character master or optimize a saved character')
    async def create(identifier: str, request: Request):
        project = await decode(request)
        if not find_blender():
            raise HTTPException(409, 'Character Workshop needs Blender on the Studio host.')
        try:
            project.check_build()
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if project.head and project.head.id == identifier:
            raise HTTPException(400, 'Choose a separate head model.')
        server = bool(ns.get('WORKSPACE_CONFIG'))
        if project.optimize and project.optimize.method == 'requad' and not requad_available(ns.get('WORKSPACE_CONFIG')):
            raise HTTPException(409, 'Enable the verified ReQuad extension on this host first.')
        async with ns['LOCK']:
            if not server:
                ns['require_idle']()
            body, record = source(identifier)
            parts = [(body, 'source.glb', project.body_sha256)]
            if project.head:
                parts.append((source(project.head.id)[0], 'head.glb', project.head.sha256))
            try:
                counts = [await asyncio.to_thread(inspect_static, path) for path, _, _ in parts]
            except (TypeError, AttributeError, KeyError, ValueError) as exc:
                raise HTTPException(400, str(exc) if isinstance(exc, ValueError) else 'Invalid model.') from exc
            if sum(c['triangles'] for c in counts) > MAX_TRIANGLES:
                raise HTTPException(400, 'Use up to 8 million triangles across all parts.')
            if shutil.disk_usage(output).free < (512 << 20) + 5 * sum(p.stat().st_size for p, _, _ in parts):
                raise HTTPException(507, 'Free disk space for the character and Blender working files.')
            target = output / uuid.uuid4().hex
            kind, label = ('character_copy', 'Game copy') if project.optimize else ('character_master', 'Master HD')
            name = record['settings'].get('name') or 'Character'
            display = record['metadata'].get('display_name') or name
            with TemporaryDirectory(prefix='.character-', dir=output) as temp:
                stage = Path(temp) / target.name
                stage.mkdir()
                for path, dest, sha in parts:
                    await asyncio.to_thread(shutil.copyfile, path, stage / dest)
                    if await asyncio.to_thread(ns['rig_digest'], stage / dest) != sha:
                        raise HTTPException(409, 'A source changed. Reopen Character Workshop.')
                original = body.parent / 'input.png'
                if original.is_file() and original.resolve() == original:
                    await asyncio.to_thread(shutil.copyfile, original, stage / 'input.png')
                write(stage / 'character.json', project.model_dump())
                write(stage / 'metadata.json', dict(display_name=display[:62].rstrip() + ' · ' + label,
                                                    favorite=False, review_state='review', tags=['Character']))
                write(stage / 'settings.json', dict(name=name[:48] + '-' + kind, parent_id=identifier,
                      source_kind=kind, asset_type='imported', height_m=project.height_m, created=time.time(),
                      server_workspace=server,
                      head_id=project.head.id if project.head else None, animation_clips=[], texture_size=0))
                write(stage / 'status.json', dict(state='queued', stage='Waiting for Character Workshop',
                                                   progress=0, operation=kind))
                stage.rename(target)
            try:
                ns['launch_worker'](target, 'character_worker.py')
            except OSError as exc:
                write(target / 'status.json', dict(state='error', stage='Character launch failed', progress=0))
                for _, dest, _ in parts:
                    (target / dest).unlink(missing_ok=True)
                raise HTTPException(503, 'Could not start Character Workshop.') from exc
            return dict(id=target.name, parent_id=identifier, state='queued', status_url=f'/api/v1/jobs/{target.name}')
