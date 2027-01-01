"""Run with blender -b --factory-startup --python-exit-code 1 -P tools/fit_references.py -- input.npz output.npz"""
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hgpt_engine.reference_fit import fit, limit_motion, register, apply, flipped


def clay(path):
    """Read one self-contained static GLB. Return world geometry in glTF axes."""
    import bpy
    import json
    import struct
    raw = path.read_bytes()
    magic, version, length, size, kind = struct.unpack_from('<4sIII4s', raw)
    if (magic,version,length,kind) != (b'glTF',2,len(raw),b'JSON'):
        raise ValueError('Expected GLB 2.0')
    doc = json.loads(raw[20:20+size])
    if (len(doc['buffers']) != 1 or 'uri' in doc['buffers'][0]
            or any(doc.get(k) for k in ('images','skins','animations','textures','extensionsRequired'))
            or any('targets' in p or p.get('mode',4) != 4
                   for m in doc['meshes'] for p in m['primitives'])):
        raise ValueError('Use static untextured triangle references')
    previous = set(bpy.data.objects)
    if 'FINISHED' not in bpy.ops.import_scene.gltf(filepath=str(path)):
        raise ValueError('Could not import reference')
    points, triangles, count = [], [], 0
    for obj in sorted(set(bpy.data.objects)-previous,key=lambda o:o.name):
        if obj.type != 'MESH':
            continue
        data = obj.data
        data.calc_loop_triangles()
        v = np.array([tuple(obj.matrix_world @ a.co) for a in data.vertices])
        f = np.array([tuple(a.vertices) for a in data.loop_triangles], dtype=int)
        if not len(f):
            continue
        if obj.matrix_world.to_3x3().determinant() < 0:
            f = f[:,::-1]
        points.append(v[:,[0,2,1]] * [1,1,-1])
        triangles.append(f + count)
        count += len(v)
    if not count:
        raise ValueError('Empty reference')
    return np.vstack(points), np.vstack(triangles)


def solve(job, folder=None):
    tolerance = float(job['max_alignment_m'])
    if not np.isfinite(tolerance) or tolerance < 0:
        raise ValueError('Invalid alignment tolerance')
    poses, faces, progress = (job[k] for k in ('poses','faces','progress'))
    keys = job['keys']
    if (keys.ndim != 1 or keys.dtype.kind not in 'iu' or len(keys)<2
            or keys.min()<0 or keys.max()>=len(poses)):
        raise ValueError('Expected at least two valid key indices')
    knots = progress[keys]
    fields, masks, errors = [], [], []
    for j, index in enumerate(keys):
        if f'points_{j}' in job:
            points, triangles = job[f'points_{j}'], job[f'triangles_{j}']
        else:
            points, triangles = clay(folder / f'reference_{j}.glb')
        q, err = register(points, job[f'anchors_{j}'], job[f'rig_{j}'])
        if err.max() > tolerance:
            raise ValueError(f'Key {j} alignment outside tolerance')
        d, valid = fit(poses[index], faces, q, triangles, job['weights'])
        fields.append(d)
        masks.append(valid)
        errors.append(err.max())
    bounded, gain = limit_motion(poses, faces, progress, knots, fields, check_contacts=True)
    for i, p in enumerate(poses):
        out = apply(p, faces, progress[i], knots, bounded).astype(np.float32)
        if len(flipped(p, out, faces)):
            raise ValueError(f'Face inversion after float32 conversion at pose {i}')
    return dict(knots=knots, offsets=bounded, gain=gain, accepted=np.array(masks),
                max_residual_m=np.array(errors), status='draft_requires_collision_review')


if __name__ == '__main__':
    source, destination = sys.argv[sys.argv.index('--')+1:]
    with np.load(source, allow_pickle=False) as job:
        result = solve(job, Path(source).resolve().parent)
    with open(destination,'xb') as out:
        np.savez_compressed(out, **result)
