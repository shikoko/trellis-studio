"""Automatic rig regressions with temporary GLBs and no inference or Blender."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import os
import runpy
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from automatic_rig import check_automatic
from generated_motion import append_access, write_glb
from humanoid_mapping import infer_positions
from rig_landmarks import validate_rig_options

fixtures = runpy.run_path(str(ROOT / 'tests' / 'creature_rig_detection.py'))


def biped():
    """Short legs, low shoulders and two complete mirrored limb chains."""
    bones = []
    def add(name, parent, x, y, z=0.):
        bones.append(dict(name=name, parent=parent, head=[x, y, z]))
    parent = None
    for name, height in zip(('pelvis', 'a', 'b', 'chest', 'neck', 'head'), (.29, .36, .44, .53, .59, .66)):
        add(name, parent, 0., height)
        parent = name
    for side, sign in [('l', 1), ('r', -1)]:
        add(side+'hip', 'pelvis', sign*.065, .29)
        add(side+'knee', side+'hip', sign*.09, .17)
        add(side+'foot', side+'knee', sign*.10, .05)
        add(side+'toe', side+'foot', sign*.10, .025, .09)
        add(side+'collar', 'chest', sign*.05, .55)
        add(side+'arm', side+'collar', sign*.13, .55)
        add(side+'elbow', side+'arm', sign*.22, .43)
        add(side+'hand', side+'elbow', sign*.29, .33)
    return bones


def model(job, bones, *, factor=1., invalid=False, unweighted=False):
    data = fixtures['as_document'](bones)
    data.update(asset={'version': '2.0'}, scene=0, buffers=[{}], bufferViews=[],
                accessors=[], materials=[{}, {}], meshes=[])
    binary = bytearray()
    count = ((len(bones) + 2) // 3) * 3
    ids = np.zeros((count, 4), dtype='<u2')
    ids[:, 0] = np.arange(count) % len(bones)
    if invalid:
        ids[-1, 0] = len(bones)
    if unweighted:
        ids[5, 0] = 0
    data['bufferViews'].append(dict(buffer=0, byteLength=ids.nbytes))
    data['accessors'].append(dict(bufferView=0, componentType=5123, count=count, type='VEC4'))
    binary.extend(ids.tobytes())
    points = [bones[i % len(bones)]['head'] for i in range(count)]
    attrs = dict(POSITION=append_access(data, binary, points, 'VEC3'), JOINTS_0=0,
                 WEIGHTS_0=append_access(data, binary, [[1., 0, 0, 0]]*count, 'VEC4'))
    for i in range(2):
        data['scenes'][0]['nodes'].append(len(data['nodes']))
        data['nodes'].append(dict(mesh=i, skin=0))
        data['meshes'].append(dict(primitives=[dict(attributes=attrs, material=i)]))
    if factor != 1.:
        data['meshes'][-1]['primitives'][0]['attributes'] = dict(
            attrs, WEIGHTS_0=append_access(data, binary, [[factor, 0, 0, 0]]*count, 'VEC4'))
    write_glb(job/'model.glb', data, binary)
    (job/'rig-preview.json').write_text(json.dumps(dict(aligned_to_model=True, bones=bones)))


class AutomaticRig(unittest.TestCase):
    def setUp(self):
        session = TemporaryDirectory()
        self.addCleanup(session.cleanup)
        self.job = Path(session.name).resolve()

    def test_setup(self):
        self.assertEqual(validate_rig_options({'automatic': True}), {'automatic': True})
        self.assertEqual(validate_rig_options({})['height_m'], 1.7)
        for settings in ({'automatic': 1}, {'automatic': True, 'mode': 'creature'},
                         {'automatic': True, 'profile': 'advanced'}):
            with self.assertRaises(ValueError):
                validate_rig_options(settings)

    def test_stylized_mapping_requires_complete_upright_pairs(self):
        bones = biped()
        points = {b['name']: b['head'] for b in bones}
        parents = {b['name']: b['parent'] for b in bones}
        def fit(p, links):
            return infer_positions(p, links, (-.4, 0., -.2), (.4, 1., .2))
        mapping = fit(points, parents)
        self.assertEqual(len(mapping), 22)
        self.assertEqual(mapping['right_hand'], 'rhand')
        self.assertFalse(infer_positions(points, parents, (-.4, 0., -.2), (.4, 1., .2), narrow_only=True))
        self.assertFalse(fit(points, dict(parents, rknee='chest')))
        self.assertFalse(fit(dict(points, ltoe=[.1,.025,-.09]), parents))
        self.assertFalse(fit(dict(points, relbow=[-.13,.40,0.]), parents))
        self.assertFalse(fit(dict(points, tail=[0.,.29,-.25]), dict(parents, tail='pelvis')))

    def test_multiple_meshes_and_coverage(self):
        model(self.job, biped(), unweighted=True)
        result = check_automatic(self.job, {'humanoid_mapping': {'head': 'head'}})
        self.assertIn('head', result['rig_warning'])
        self.assertEqual(result['rig_verification']['vertices_checked'], 48)
        self.assertEqual(result['rig_verification']['primitives_checked'], 2)
        self.assertEqual(result['rig_verification']['max_joint_error_m'], 0.)

    def test_invalid_export(self):
        for options in ({'invalid': True}, {'factor': .5}):
            model(self.job, biped(), **options)
            with self.assertRaises(ValueError):
                check_automatic(self.job, {})
        for key, value in [('head', [0., .9, 0.]), ('parent', 'pelvis')]:
            bones = biped()
            model(self.job, bones)
            bones[-1][key] = value
            (self.job/'rig-preview.json').write_text(json.dumps(dict(aligned_to_model=True, bones=bones)))
            with self.assertRaises(ValueError):
                check_automatic(self.job, {})

    def test_creature_detection(self):
        bones, _ = fixtures['stand']()
        model(self.job, bones)
        fields = check_automatic(self.job, {})
        self.assertEqual(fields['creature_family']['family'], 'quadruped')
        self.assertNotIn('rig_warning', fields)

    def test_worker_skips_preparation_and_preserves_source(self):
        bones = biped()
        job = self.job
        source = job/'source.glb'
        runpy.run_path(str(ROOT/'tests'/'creature_core.py'))['fixture'](source)
        original = source.read_bytes()
        (job/'settings.json').write_text(json.dumps(dict(rig_options={'automatic': True})))
        commands = []
        def run(command, **kwargs):
            commands.append(command)
            if '--python' in command:
                self.assertIn('standard_animations.py', command[command.index('--python')+1])
                model(job, bones)
                (job/'result.json').write_text(json.dumps(dict(rigged=True, humanoid_mapping={'head':'head'})))
        with (patch('studio_import.find_blender', return_value=Path('fixture-blender')),
              patch('subprocess.check_output', return_value='/fixture'),
              patch('subprocess.run', side_effect=run),
              # Exercise the WSL/Linux dispatch without requiring a local inference runtime.
              patch.object(sys, 'platform', 'win32' if os.name == 'nt' else 'linux'),
              patch.object(sys, 'argv', ['rig_worker.py', str(job)])):
            runpy.run_path(str(ROOT/'rig_worker.py'), run_name='__main__')
        self.assertEqual(len(commands), 2)
        self.assertIn('setsid', commands[0])
        status = json.loads((job/'status.json').read_text())
        self.assertEqual(status['state'], 'done')
        self.assertIn('rig_verification', status['result'])
        self.assertEqual(source.read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
