"""Deterministic geometry + admission checks. Optional background Blender round trip without GPU or downloads."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from _support import isolated_workspace
from builtin_multiview_profile import request
from character_geometry import Surface, cut, load_mesh, rotation, assemble
from character_hands import hand_surface
from character_materials import MaterialBook, linear, srgb, repair_spots, reduce_warm_cast
from character_project import Brush, Hand, Head, Project, Ring, Shape, Skin, Optimize, inspect_static
from studio_workspace import read, write


def tube(rows, x, n):
    profiles = np.array(rows)
    steps = np.linspace(0, np.pi*2, n, endpoint=False)
    circles = np.stack((np.cos(steps)*profiles[:, 1:2]+x,
                        np.broadcast_to(profiles[:, 0:1], (len(rows), n)),
                        np.sin(steps)*profiles[:, 2:3]), axis=-1).reshape(-1, 3)
    p = np.vstack((circles, [x, profiles[0, 0], 0], [x, profiles[-1, 0], 0]))
    faces = []
    for r in range(len(rows)-1):
        for i in range(n):
            a, b = r*n+i, r*n+(i+1) % n
            faces += [[a, a+n, b+n], [a, b+n, b]]
    for i in range(n):
        a, b = len(circles)-n+i, len(circles)-n+(i+1) % n
        faces += [[len(circles), i, (i+1) % n], [len(circles)+1, b, a]]
    return p, np.array(faces, dtype='i')


def fixture(path, head=False):
    """An original stylized figure with a separate donor, dissimilar contours and arbitrary scene scale."""
    if head:
        parts = [tube([(0, .165, .16), (.18, .18, .18), (.32, .29, .32), (.56, .31, .35),
                       (.8, .26, .31), (.94, .17, .18), (1, .05, .06)], 0., 53)]
    else:
        body = tube([(0, .09, .052), (.34, .095, .08), (.55, .077, .062), (.76, .13, .084),
                     (.82, .041, .042), (.86, .032, .036), (.895, .052, .06), (.973, .045, .05),
                     (1, .012, .012)], 0., 67)
        parts = [body] + [tube([(.424, .015, .019), (.49, .022, .018), (.552, .016, .014),
                                (.65, .021, .026), (.77, .027, .028)], s*.16, 29) for s in (-1, 1)]
    p, f, count = [], [], 0
    for v, t in parts:
        p.append(v)
        f.append(t + count)
        count += len(v)
    v = np.concatenate(p).astype('<f4')
    f = np.concatenate(f).astype('<u4')
    payload = v.tobytes() + f.tobytes()
    data = dict(asset=dict(version='2.0'), scene=0, scenes=[dict(nodes=[0])],
                nodes=[dict(children=[1], scale=[1.83]*3, translation=[.2, -.25, -.04]), dict(mesh=0)],
                meshes=[dict(primitives=[dict(indices=1, attributes=dict(POSITION=0), material=0)])],
                materials=[dict(pbrMetallicRoughness=dict(baseColorFactor=[.6, .32, .21, 1], metallicFactor=0))],
                accessors=[dict(componentType=5126, count=len(v), type='VEC3', bufferView=0,
                                min=v.min(0).tolist(), max=v.max(0).tolist()),
                           dict(componentType=5125, count=f.size, type='SCALAR', bufferView=1)],
                buffers=[dict(byteLength=len(payload))],
                bufferViews=[dict(buffer=0, byteLength=v.nbytes),dict(buffer=0,byteOffset=v.nbytes,byteLength=f.nbytes)])
    desc = json.dumps(data).encode()
    desc += b' '*(-len(desc)%4)
    path.write_bytes(struct.pack('<4sIIII', b'glTF', 2, 28+len(desc)+len(payload), len(desc), 0x4e4f534a)
                     + desc + struct.pack('<II', len(payload), 0x004e4942) + payload)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def example(root):
    root.mkdir(exist_ok=True, parents=True)
    a, b = root/'source.glb', root/'head.glb'
    fixture(a)
    fixture(b, True)
    project = Project(body_sha256=digest(a), height_m=1.83, left=Hand(cut=Ring(center=[.16,.52,0],radius=.039)),
                      right=Hand(cut=Ring(center=[-.16,.52,0],radius=.039)),
                      head=Head(id='b'*32,sha256=digest(b),center=[0,.923,0],size=.154,
                                neck=Ring(center=[0,.845,0],radius=.09), donor=Ring(center=[0,.865,0],radius=.08)))
    write(root/'character.json', project.model_dump())
    write(root/'settings.json', dict(name='Fixture', source_kind='character_master', asset_type='imported'))
    return project


def test_uv_and_strands():
    from character_uv import texel_collisions, separate_folds
    from character_strands import measured_curve, sweep
    # Two charts project to exactly the same pixels. A shared diagonal in
    # either chart should never be flagged as an overlap.
    uv = np.tile(np.array([[0, 0], [1, 0], [1, 1], [0, 1]], 'f'), (2, 1))
    triangles = np.array([[0,1,2], [0,2,3], [4,5,6], [4,6,7]], 'i')
    assert texel_collisions(uv, triangles[:2], 128)[0] == 0
    count, indices = texel_collisions(uv, triangles, 1024)
    assert count > 900000 and len(indices) == 2
    fixed, remaining, cells = separate_folds(uv, triangles, np.array([0,0,1,1]), [0,4], np.array([4,4]),
                                             1024, count, indices)
    assert remaining == 0 and cells == 1
    assert texel_collisions(fixed, triangles, 1024)[0] == 0
    assert fixed.min() >= 0 and fixed.max() <= 1
    t = np.linspace(0, .057, 64)
    path = np.column_stack((.003*np.cos(t*50.), t, .002*np.sin(t*60.)))
    p, q, caps = sweep(path, np.full(len(t), .001))
    curve = measured_curve(p, 1.7)
    assert curve is not None and len(curve[0]) > 12
    assert measured_curve(p*.01, 1.7) is None
    edges = np.vstack([np.column_stack((f.ravel(), np.roll(f, -1, axis=1).ravel())) for f in (q, caps)])
    _, multiplicity = np.unique(np.sort(edges, axis=1), return_counts=True, axis=0)
    assert (multiplicity == 2).all() and len(np.unique(edges, axis=0)) == len(edges)


def test_geometry(root):
    # A short, much denser detached collar grazes the cut. Only the original
    # head reaches deep inside the volume and must disappear on both meshes.
    for density in (24, 768):
        body, bf = tube([(.76,.029,.03),(.846,.028,.03),(.87,.03,.032),(.96,.05,.06)],0.,31)
        trim, tf = tube([(.81,.048,.045),(.853,.044,.042)],0.,density)
        points,faces=np.vstack((body,trim)),np.vstack((bf,tf+len(body)))
        m=Surface(points,faces,np.zeros((len(faces),3,2)),np.ones((len(faces),3,4)),np.zeros(len(faces),'i'))
        loop,=cut(m,Ring(center=[0,.85,0],radius=.115),1,'Neck')
        assert np.allclose(m.p[loop,1],.85)
        assert np.ptp(m.p[loop,0])<.062
        assert m.p[m.f,1].max()<=.85301
        assert np.isin(np.arange(len(body),len(points)),m.f).all()
    for shape in (Shape(), Shape(curl=.75, thickness=1.15, width=1.2, fingers=.96, spread=.7)):
        p, f, uv, colors, q = hand_surface(shape)
        edges = np.stack((f, np.roll(f,-1,axis=1)), axis=2).reshape(-1,2)
        e, ids, n = np.unique(np.sort(edges,axis=1),axis=0,return_inverse=True,return_counts=True)
        assert len(p)-len(e)+len(f) == 1 and n.max()==2
        assert (n==1).sum()==64 and not p[e[n==1],1].any()
        assert not np.bincount(ids.ravel(),weights=np.sign(edges[:,1]-edges[:,0]))[n==2].any()
        assert len(q)*2==len(f) and uv.shape==(len(f),3,2) and 0<=uv.min()<uv.max()<=1
        assert np.isfinite(p).all() and np.isfinite(colors).all()
    assert np.allclose(srgb(linear(np.linspace(0,1,16))),np.linspace(0,1,16))
    assert np.allclose(rotation([0,0,90]) @ [0,-1,0],[1,0,0])
    project=example(root)
    mesh=load_mesh(root/'source.glb','Body',MaterialBook(root,Skin()))
    assert np.allclose(mesh.p[:,1].min(),0,atol=1.e-6)
    assert np.isclose(mesh.p[:,1].max(),1)
    try:
        cut(mesh,Ring(center=[1,1,0],radius=.01),1,'No hit')
        raise AssertionError('Off-body cuts must not be accepted')
    except ValueError as exc:
        assert 'misses' in str(exc)
    report=assemble(root,project,lambda *args:None)
    assert len(report['seams'])==3 and all(s['checked_edges']>0 for s in report['seams'])
    with np.load(root/'surface.npz') as data:
        f=data['faces']
        e=np.stack((f,np.roll(f,-1,axis=1)),axis=2).reshape(-1,2)
        edges,idx,count=np.unique(np.sort(e,axis=1),axis=0,return_counts=True,return_inverse=True)
        assert (count==2).all() and not np.bincount(idx.ravel(),weights=np.sign(e[:,1]-e[:,0])).any()
        assert len(data['points'])==len(np.unique(f))
        assert np.isfinite(data['points']).all() and np.isfinite(data['uv']).all()


def test_skin(root):
    """Two disconnected surfaces share one UV chart with a protected area."""
    from PIL import Image
    from character_materials import adjusted_color, repair_collapsed_uv
    samples = np.array([[.7,.48,.23],[.69,.41,.26],[.55,.33,.13]], 'f')
    adjusted = adjusted_color(samples, samples[0], np.zeros(3), np.array([1., 1., 0.]), .85)
    luma = [.2126, .7152, .0722]
    np.testing.assert_allclose(samples@luma, adjusted@luma, atol=1e-6)
    assert np.array_equal(adjusted[-1], samples[-1])
    assert np.linalg.norm(np.diff(adjusted[:2], axis=1)[0]-np.diff(adjusted[:2], axis=1)[1]) < .02
    settings = Skin(strength=1., roughness=.39)
    book = MaterialBook(root, settings)
    slot = book.solid('Body')
    book.entries[slot].update(albedo='color.png', orm='orm.png', roughness=1.)
    rgb = np.array([185, 116, 87], 'u1')
    Image.new('RGB', (512, 512), tuple(map(int, rgb))).save(root/'color.png')
    Image.new('RGB', (512, 512), (87, 206, 12)).save(root/'orm.png')
    pts = np.array([[x+dx, y, 0] for x in (0., .1, .2) for dx,y in [(0,0),(.01,0),(0,.01)]], 'f')
    uv = np.array([[[x,.3],[x+.05,.3],[x,.34]] for x in (.25, .25, .75)], 'f')
    mesh = Surface(pts, np.arange(9).reshape(3,3), uv, np.ones((3,3,4), 'f'), np.zeros(3,'i'))
    project = Project(height_m=1., body_sha256='0'*64, skin=settings,
                      protected=[Brush(center=[0.,0.,0.], radius=.033)])
    base = rgb.astype('f')/255
    assert book.transfer(mesh, 'body', project, base, base+.16)
    albedo = np.array(Image.open(root/book.entries[slot]['albedo']))
    orm = np.array(Image.open(root/book.entries[slot]['orm']))
    for k in (128, 153):
        assert np.array_equal(albedo[153,k,:3], rgb)
        assert orm[153,k].tolist()==[87,206,12]
    assert (albedo[153,384,:3] > rgb).all() and orm[153,384,1] < 206
    assert (orm[:,:,0] == 87).all() and (orm[:,:,2] == 12).all()
    # Protect a second isolated speck and preserve a connected dark line.
    rgba = np.full((24,24,4), 255, 'u1')
    rgba[:,:,:3] = rgb
    rgba[4,4,:3] = rgba[4,14,:3] = rgba[12:15,2:20,:3] = 8
    mask = np.full((24,24), 255, 'u1')
    mask[4,14] = 0
    assert repair_spots(rgba, mask, base, np.ones(3), .45) == 1
    assert np.array_equal(rgba[4,4,:3], rgb) and (rgba[4,14,:3] == 8).all()
    assert (rgba[12:15,2:20,:3] == 8).all() and (rgba[:,:,3] == 255).all()
    assert settings.local_only and not settings.clean_spots
    # Missing UVs on an isolated triangle must not cause a material-wide
    # change to the top-left texel. Require a valid shared donor edge.
    points = np.array([[0,0,0],[1,0,0],[0,1,0],[1,1,0],[1,0,1]], 'f')*.001
    faces = np.array([[0,1,2],[2,1,3],[2,1,4]], 'i')
    donor = np.array([[.25,.25],[.5,.25],[.25,.5]], 'f')
    mesh = Surface(points, faces, np.stack((donor, donor*0, donor+.1)), np.ones((3,3,4),'f'), np.zeros(3,'i'))
    assert not repair_collapsed_uv(mesh, np.array([1]), None)
    assert not repair_collapsed_uv(mesh, np.arange(3), None)  # ambiguous donors
    assert not repair_collapsed_uv(mesh, np.arange(2), np.arange(len(points)) == 3)
    mesh.p[3] *= 10
    assert not repair_collapsed_uv(mesh, np.arange(2), None)
    mesh.p[3] /= 10
    assert repair_collapsed_uv(mesh, np.arange(2), None) == 1
    assert np.array_equal(mesh.uv[0], donor) and np.array_equal(mesh.uv[2], donor+.1)
    assert np.allclose(mesh.uv[1], (.355,.355))
    assert not repair_collapsed_uv(mesh, np.arange(2), None)
    orange = np.array([.78, .43, .14])
    assert np.allclose(reduce_warm_cast(orange, 0), orange)
    assert reduce_warm_cast(orange, .7)[2] > orange[2]
    neutral = np.array([.4, .44, .48])
    assert np.allclose(reduce_warm_cast(neutral, 1.), neutral)


async def test_routes():
    with isolated_workspace('character') as test, patch('gpu_runtime.select_gpu'), patch('gpu_runtime.forward_gpu_to_wsl'):
        import app
        project=example(test/'input')
        for name,part in [('a','source'),('b','head')]:
            folder=test/'outputs'/(name*32)
            folder.mkdir()
            shutil.copyfile(test/'input'/(part+'.glb'), folder/'model.glb')
            write(folder/'settings.json',dict(name='Demo',created=1,asset_type='imported'))
            write(folder/'metadata.json',{})
            write(folder/'status.json',dict(state='done',stage='Ready',result={},progress=100))
        route='/api/v1/models/'+'a'*32+'/character'
        data=project.model_dump()
        with patch.object(app,'launch_worker') as launch,patch('character_api.find_blender',return_value='Blender'):
            spec = app.app.openapi()
            operation = spec['paths']['/api/v1/models/{identifier}/character']['post']
            ref = operation['requestBody']['content']['application/json']['schema']['$ref']
            assert 'head' in spec['components']['schemas'][ref.split('/')[-1]]['properties']
            assert 'skin' in (await request(app,'GET','/api/v1/character/schema'))[1]['properties']
            hand = next(r.endpoint for r in app.app.routes if getattr(r,'path',None)=='/api/v1/character/hand')
            detail = next(r.endpoint for r in app.app.routes if getattr(r,'path',None)=='/api/v1/character/hand/detail.png')
            raw, textured = hand(), hand(charts=True)
            p, f, uv, _, _ = hand_surface(Shape())
            assert len(raw.body) == 4+len(p)*24+len(f)*12
            assert textured.body == raw.body+uv.astype('<f4').tobytes()
            assert textured.headers['X-Character-UV']=='1'
            assert detail().body.startswith(b'\x89PNG')
            assert (await request(app,'GET',route))[1]['sha256']==project.body_sha256
            assert (await request(app,'POST','/api/v1/character/validate',data))[1]['version']==1
            invalid=({},dict(data,path='x'),dict(data,height_m=True),dict(data,height_m=float('nan')),
                     dict(data,head=dict(data['head'],id='../outside')),dict(data,left={'size':.11}),
                     dict(data,optimize={'method':'adaptive'}),dict(data,protected=[{}]*100))
            for bad in invalid:
                assert (await request(app,'POST',route,bad))[0]==400
            assert (await request(app,'POST',route,dict(data,body_sha256='0'*64)))[0]==409
            assert (await request(app,'POST',route,dict(data,head=dict(data['head'],id='a'*32))))[0]==400
            assert (await request(app,'POST',route,dict(data,head=dict(data['head'],id='f'*32))))[0]==404
            launch.assert_not_called()
            code,job=await request(app,'POST',route,data)
            assert code==202,job
            target=test.resolve()/'outputs'/job['id']
            launch.assert_called_once_with(target,'character_worker.py')
            assert read(target/'settings.json')['parent_id']=='a'*32
            assert digest(target/'source.glb')==project.body_sha256
            assert digest(target/'head.glb')==project.head.sha256
            assert not (target/'source.glb').samefile(test/'outputs'/('a'*32)/'model.glb')
            assert not (target/'model.glb').exists()
            from character_api import clear_interrupted_inputs
            work = target/'.character-test0001'
            work.mkdir()
            (target/'head.glb').replace(work/'head.glb')
            safe = target/'.character-user-files'
            safe.mkdir()
            clear_interrupted_inputs(target.parent, target.name)
            assert not work.exists() and not (target/'source.glb').exists()
            assert safe.exists() and (target/'character.json').is_file()
            assert digest(test/'outputs'/('a'*32)/'model.glb') == project.body_sha256
            # Only a generated side can opt in to palm-relative animation.
            with patch.object(app,'components',return_value={'unirig':{'ready':True},'blender':True}), \
                    patch.object(app,'find_blender',return_value='Blender'):
                for n,(kind,result,expected) in enumerate([
                    ('character_master', {'patch_contacts':{'Left hand':0}}, ['left']),
                    ('character_copy', {'restored_hands':{'right':{'quads':6384}}}, ['right']),
                    ('character_copy', {'topology_engine':'Adaptive'}, None),
                    ('import', {'patch_contacts':{'Left hand':0}}, None),
                ]):
                    folder=test/'outputs'/(str(n+1)*32)
                    folder.mkdir()
                    shutil.copyfile(test/'input'/'source.glb',folder/'model.glb')
                    write(folder/'settings.json',dict(name='Demo',created=1,asset_type='imported',source_kind=kind))
                    write(folder/'metadata.json',{})
                    write(folder/'status.json',dict(state='done',stage='Ready',result=result,progress=100))
                    code,rig=await request(app,'POST','/api/v1/models/'+folder.name+'/rig',
                                           dict(profile='advanced',articulated_fingers=True,height_m=1.7))
                    assert code==202,rig
                    saved=read(test/'outputs'/rig['id']/'settings.json')
                    assert saved.get('workshop_hands')==expected


def server_integration(root, with_requad=False):
    """Run on real, isolated HTTP and Server queue instances. No GPU or personal workspace."""
    from server_lan import serve, call, account, login, totp, PASSWORD
    from server_store import Store
    import time
    data = root/'http'
    data.mkdir()
    store = Store(data/'server.sqlite3')
    def profile(name):
        return {key: value for key, value in account(name).items() if key != 'password'}
    owner = store.bootstrap_admin(profile('owner'), PASSWORD)
    guest = store.register(profile('guest'), PASSWORD)
    store.update_user(owner['id'], guest['id'], dict(status='active', disk_limit_bytes=512*1024**2))
    write(data/'queue-control.json', dict(paused=True))
    project = example(root/'parts')
    with patch('collection_preview.CollectionPreviews.start'), patch('gpu_runtime.select_gpu'), \
            patch('gpu_runtime.configure_interactive_process'), serve(data) as (base, state):
        admin, _ = login(base, 'owner')
        secret = call(base,'POST','/server/api/mfa/setup',client=admin,json={'password':PASSWORD}).json()['secret']
        codes = call(base,'POST','/server/api/mfa/enable',client=admin,json={'code':totp(secret)}).json()['recovery_codes']
        admin, _ = login(base, 'owner', codes[0])
        other, _ = login(base, 'guest')
        for client in (admin, other):
            call(base, 'GET', '/api/jobs', client=client)
        workspace = state.runtime.workspaces[owner['id']]
        for key, name in [('a', 'source'), ('b', 'head')]:
            folder = workspace.outputs/(key*32)
            folder.mkdir()
            shutil.copyfile(root/'parts'/(name+'.glb'), folder/'model.glb')
            write(folder/'settings.json', dict(name='Original', asset_type='imported', created=1))
            write(folder/'metadata.json', {})
            write(folder/'status.json', dict(state='done', stage='Ready', progress=100, result={}))
        route = f"/api/v1/models/{'a'*32}/character"
        call(base, 'GET', route, 401)
        call(base, 'GET', route, 404, other)
        call(base, 'POST', route, 404, other, json=project.model_dump())
        call(base, 'GET', '/api/v1/character/hand', 404, other)
        call(base, 'GET', '/api/v1/character/hand/detail.png', 404, other)
        options = call(base, 'GET', route, client=admin).json()
        assert options['sha256'] == project.body_sha256 and not options['requad']
        r = Project(body_sha256=project.body_sha256, height_m=1.83, optimize=Optimize(method='requad'))
        call(base, 'POST', route, 409, admin, json=r.model_dump())
        from server_requad import archive_name
        control = '/server/api/admin/requad'
        call(base, 'GET', control, 401)
        call(base, 'GET', control, 403, other)
        call(base, 'PATCH', control, 403, other, json={'enabled': True})
        call(base, 'PATCH', control, 400, admin, json={'enabled': 1})
        call(base, 'PATCH', control, 400, admin, json={'enabled': True, 'path': 'unexpected'})
        unavailable = call(base, 'GET', control, client=admin).json()
        assert not unavailable['enabled'] and not unavailable['available']
        call(base, 'PATCH', control, 409, admin, json={'enabled': True})
        archive = data/'extensions'/archive_name()
        archive.parent.mkdir()
        archive.write_bytes(b'wrong version')
        call(base, 'PATCH', control, 409, admin, json={'enabled': True})
        def enqueue():
            return call(base, 'POST', route, 202, admin, json=project.model_dump()).json()
        first = enqueue()
        child = workspace.outputs/first['id']
        assert (child/'source.glb').is_file() and (child/'head.glb').is_file()
        assert read(child/'server-work.json')['script'] == 'character_worker.py'
        row = next(item for item in store.jobs(owner['id']) if item['id']==child.name)
        assert not row['credit_cost'] and row['reserve_bytes']>128*1024**2
        call(base, 'GET', first['status_url'], 404, other)
        call(base, 'POST', first['status_url']+'/cancel', client=admin)
        assert not (child/'source.glb').exists() and not (child/'head.glb').exists()
        assert (child/'character.json').is_file()
        second = enqueue()
        state.runtime.set_paused(False)
        for _ in range(360):
            status = call(base, 'GET', second['status_url'], client=admin).json()
            if status['state'] in ('done', 'cancelled', 'error'):
                break
            time.sleep(.25)
        assert status['state']=='done', status
        path = f"/api/v1/models/{second['id']}"
        call(base, 'GET', path+'/files/model.glb', 404, other)
        assert call(base, 'GET', path+'/files/model.glb', client=admin).content[:4] == b'glTF'
        assert call(base, 'GET', path+'/character', client=admin).json()['recipe']==project.model_dump()
        assert digest(workspace.outputs/('a'*32)/'model.glb') == project.body_sha256
        assert digest(workspace.outputs/('b'*32)/'model.glb') == project.head.sha256
        print('Authenticated Server isolation, admission, cancellation and real Blender queue passed.')
        if with_requad:
            server_requad_roundtrip(base, state, admin, other, workspace, archive, second['id'])


def server_requad_roundtrip(base, state, admin, other, workspace, archive, master):
    import time
    import zipfile
    from server_lan import call
    from server_requad import ServerReQuad, ARCHIVE_ENV
    from requad_runtime import trusted_native

    def wait(job, expected='done'):
        deadline = time.monotonic() + 420
        while time.monotonic() < deadline:
            record = call(base, 'GET', '/api/jobs/'+job, client=admin).json()
            if record['state'] in ('done', 'cancelled', 'error'):
                break
            time.sleep(.5)
        assert record['state'] == expected, str(record)[:500]
        return workspace.outputs/job

    def submit(path, payload):
        return call(base, 'POST', path, 202, admin, json=payload).json()['id']

    control = '/server/api/admin/requad'
    route = f'/api/jobs/{master}/requad'
    character = f'/api/v1/models/{master}/character'
    request = dict(target_quads=1600, clean_shells=True)
    original = workspace.outputs/master/'model.glb'
    sha = digest(original)
    recipe = Project(body_sha256=sha, height_m=1.83,
                     optimize=Optimize(method='requad', triangles=65000, resolution=1024)).model_dump()
    shutil.copyfile(os.environ['TEST_REQUAD_ARCHIVE'], archive)
    assert call(base, 'GET', control, client=admin).json()['available']
    call(base, 'GET', route, 404, admin)
    call(base, 'POST', route, 404, admin, json=request)
    assert call(base, 'PATCH', control, client=admin, json={'enabled': True}).json()['enabled']
    assert ServerReQuad(state.runtime.data).enabled
    assert call(base, 'GET', '/api/status', client=admin).json()['requad']
    assert not call(base, 'GET', '/api/status', client=other).json()['requad']
    assert call(base, 'GET', route, client=admin).json()['supported']
    assert call(base, 'GET', character, client=admin).json()['requad']
    call(base, 'GET', route, 404, other)
    call(base, 'POST', route, 404, other, json=request)
    call(base, 'POST', character, 404, other, json=recipe)
    call(base, 'POST', route, 400, admin, json=dict(request, extension_dir='unexpected'))
    env = workspace.studio.worker_environment()
    assert ARCHIVE_ENV not in env and 'TRELLIS_REQUAD_DIR' not in env
    state.runtime.set_paused(True)
    denied = [submit(route, request), submit(character, recipe)]
    for key in denied:
        row = next(item for item in state.runtime.store.jobs(workspace.user_id) if item['id']==key)
        assert row['state']=='reserved' and not row['credit_cost'] and row['reserve_bytes']>128*1024**2
    call(base, 'PATCH', control, client=admin, json={'enabled': False})
    state.runtime.set_paused(False)
    for key in denied:
        failed = wait(key, 'error')
        assert not (failed/'generation.log').exists()
        assert not (failed/'source.glb').exists()
    call(base, 'PATCH', control, client=admin, json={'enabled': True})
    archive.write_bytes(b'changed after approval')
    assert not call(base, 'GET', '/api/status', client=admin).json()['requad']
    call(base, 'POST', route, 404, admin, json=request)
    call(base, 'POST', character, 409, admin, json=recipe)
    shutil.copyfile(os.environ['TEST_REQUAD_ARCHIVE'], archive)
    first = submit(route, request)
    second = submit(character, recipe)
    counts = []
    for job in (first, second):
        folder = wait(job)
        report = read(folder/'result.json')
        assert report['topology_engine']=='ReQuad' and report['quads']>0
        counts.append(report['quads'])
        assert trusted_native(folder/'model.blend', workspace.state)
        assert not trusted_native(folder/'model.blend', state.runtime.data/'other-state')
        assert not (folder/'source.glb').exists() and not list(folder.glob('.rq-*'))
        edges = f'/api/jobs/{job}/requad/edges'
        assert len(call(base, 'GET', edges, client=admin).content)==24*report['quad_edges']
        call(base, 'GET', edges, 404, other)
        call(base, 'GET', f'/api/jobs/{job}/files/model.glb', 404, other)
        print('ReQuad Server', read(folder/'settings.json')['source_kind'], report['quads'], 'quads', flush=True)
    assert report['bake']['coverage']['bake_hit_percent']>90 and len(report['restored_hands'])==2
    assert digest(original)==sha
    call(base, 'PATCH', control, client=admin, json={'enabled': False})
    assert not ServerReQuad(state.runtime.data).enabled
    assert not call(base, 'GET', '/api/status', client=admin).json()['requad']
    call(base, 'GET', edges, client=admin)
    # Disabling the solver leaves prior, locally attested Blender scenes usable.
    export = submit('/api/exports', dict(ids=[first, second], target='blender'))
    for _ in range(240):
        result = call(base, 'GET', '/api/exports/'+export, client=admin).json()
        if result['state'] in ('done', 'cancelled', 'error'):
            break
        time.sleep(.5)
    assert result['state'] == 'done', str(result)[:500]
    with zipfile.ZipFile(workspace.exports/export/'package.zip') as package:
        converted = [json.loads(package.read(key))['quads'] for key in package.namelist()
                     if key.endswith('/conversion-report.json')]
        assert sorted(converted) == sorted(counts), converted
    assert not state.runtime.store.get_user(workspace.user_id)['storage_reserved_bytes']
    print('Administrator-only ReQuad settings, queue and both real Blender workflows passed.')


def integration(root, quad_methods=()):
    master = root/'master'
    example(master)
    def run(folder):
        subprocess.run([sys.executable,'-B',str(ROOT/'character_worker.py'),str(folder)],check=True,timeout=900)
        assert read(folder/'status.json')['state']=='done'
        assert (folder/'model.blend').stat().st_size>10000 and not (folder/'source.glb').exists()
        assert inspect_static(folder/'model.glb')['triangles']==read(folder/'result.json')['triangles']
    run(master)
    master_report = read(master/'result.json')
    assert master_report['quads'] == 2*len(hand_surface(Shape())[-1])
    assert all(not n for n in master_report['patch_contacts'].values())
    assert max(master_report['topology'].values()) == 0
    assert all(seam['smoothed_vertices'] for seam in master_report['seams'])
    game=root/'game'
    game.mkdir()
    shutil.copyfile(master/'model.glb',game/'source.glb')
    write(game/'settings.json',dict(name='Fixture',source_kind='character_copy',asset_type='imported'))
    opts=Optimize(triangles=12000,bake=True,resolution=1024)
    write(game/'character.json',Project(height_m=1.83,body_sha256=digest(master/'model.glb'),optimize=opts).model_dump())
    run(game)
    report=read(game/'result.json')
    assert report['triangles']<report['source_triangles']
    assert report['distance']['master_to_copy']['hands']['samples']>=48
    assert report['distance']['copy_to_master']['samples']==24000
    assert len(report['silhouettes']['views']) == 8
    assert 85 < report['silhouettes']['min_percent'] <= 100
    assert report['silhouettes']['portrait_front']['pixels'] > 128
    assert report['blender_sampled_peak_mib'] > 0
    assert report['bake']['coverage']['bake_hit_percent']>85, report
    assert {a['region'] for a in report['bake']['atlases']} == {'Body', 'Portrait', 'Hands'}
    coverage = {a['region']:a['coverage']['bake_hit_percent'] for a in report['bake']['atlases']}
    print('Regional transfer coverage', coverage, flush=True)
    assert min(coverage.values())>85, coverage
    for method in quad_methods:
        from requad_runtime import trusted_native
        out = root/method
        out.mkdir()
        shutil.copyfile(master/'model.glb', out/'source.glb')
        write(out/'settings.json', dict(name='Quad test', source_kind='character_copy', asset_type='imported'))
        write(out/'metadata.json', {})
        opts = Optimize(method=method, triangles=65000, resolution=1024)
        write(out/'character.json', Project(height_m=1.83, body_sha256=digest(master/'model.glb'),
                                             optimize=opts).model_dump())
        with patch.dict(os.environ, {'TRELLIS_STATE_DIR': str(root/'state')}):
            run(out)
            result = read(out/'result.json')
            assert result['bake']['coverage']['bake_hit_percent'] > 90, result
            assert all(a['overlaps_after'] <= a['overlaps_before'] for a in result['bake']['atlases'])
            assert result['quads'] > .85 * result['faces'] and max(result['topology'].values()) == 0
            assert len(result['restored_hands']) == 2 and result['density']['hand_cages'] == 2
            assert (out/'requad-edges.bin').stat().st_size == 24*result['quad_edges']
            assert trusted_native(out/'model.blend')
            from target_export import export_asset
            destination = root/(method+'-export')
            export_asset(out, destination, 'blender')
            assert read(destination/'conversion-report.json')['quads'] == result['quads']
            print(method, result['triangles'], result['quads'], 'native export verified', flush=True)


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as temp:
        test_uv_and_strands()
        test_geometry(Path(temp))
        test_skin(Path(temp))
        asyncio.run(test_routes())
        methods = [m for m in ('quadriflow', 'requad') if '--'+m in sys.argv]
        if '--blender' in sys.argv or methods:
            integration(Path(temp), methods)
        if '--server' in sys.argv or '--server-requad' in sys.argv:
            server_integration(Path(temp), '--server-requad' in sys.argv)
    print('Character Workshop geometry, source protection and admission checks passed.')
