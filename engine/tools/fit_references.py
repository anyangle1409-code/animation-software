"""Run with blender -b --factory-startup --python-exit-code 1 -P tools/fit_references.py -- input.npz output.npz"""
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hgpt_engine.region_fit import regional_fit, skin_regions
from hgpt_engine.surface_guides import guide_shift, combine, matched_guides
from hgpt_engine.reference_fit import normals, fit, limit_motion, register, apply, flipped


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
    regions = job.get('regions')
    if 'joint_groups' in job:
        if regions is not None:
            raise ValueError('Supply either joint groups or explicit regions')
        ids = job['joint_groups']
        if ids.ndim != 2 or ids.dtype.kind not in 'iu' or np.any(ids < -1):
            raise ValueError('Expected a joint group table with optional -1 padding')
        groups = [row[row >= 0] for row in ids]
        regions = skin_regions(job['skin_joints'], job['skin_weights'], groups)

    if regions is not None and (regions.ndim != 2 or regions.shape[1] != poses.shape[1]):
        raise ValueError('Region weights must match the welded surface')
    shared = job.get('shared_reference', False)
    if np.ndim(shared) or np.asarray(shared).dtype.kind != 'b':
        raise ValueError('Use a scalar boolean for shared_reference')
    if shared and regions is None:
        raise ValueError('Shared mode needs regions or joint groups')

    def geometry(tag):
        if f'points_{tag}' in job:
            points, triangles = job[f'points_{tag}'], job[f'triangles_{tag}']
        else:
            points, triangles = clay(folder / f'reference_{tag}.glb')
        return points, triangles

    def patch(tag, common=None):
        points, triangles = geometry(tag) if common is None else common
        return points, triangles, job[f'anchors_{tag}'], job[f'rig_{tag}']

    manual = {'guide_indices','guide_targets'}
    auto = {'guide_rest','guide_zones','guides_per_zone','aligned_keys','aligned_faces'}
    fields_present = set(job) & (manual | auto | {'guide_width_m'})
    guided = bool(fields_present)
    if guided:
        fields_present.discard('guide_width_m')
        if 'guide_width_m' not in job or fields_present not in (manual, auto):
            raise ValueError('Incomplete or conflicting surface guide settings')
        if fields_present == auto:
            ids, targets = matched_guides(
                job['guide_rest'], faces, job['guide_zones'],
                job['guides_per_zone'].item(), job['aligned_keys'], job['aligned_faces'])
        else:
            ids, targets = job['guide_indices'], job['guide_targets']
        if ids.ndim != 1 or targets.shape != (len(keys), len(ids), 3):
            raise ValueError('Supply one set of corresponding points per key')
    for j, index in enumerate(keys):
        surface = poses[index].astype(float)
        if guided:
            guide = guide_shift(surface, job['weights'], ids,
                                targets[j], float(job['guide_width_m']))
            surface += guide
        if regions is None:
            points, triangles, anchors, rig = patch(j)
            q, err = register(points, anchors, rig)
            if err.max() > tolerance:
                raise ValueError(f'Key {j} alignment outside tolerance')
            d, valid = fit(surface, faces, q, triangles, job['weights'])
            errors.append(err.max())
        else:
            common = geometry(j) if shared else None
            patches = [patch(f'{j}_{r}', common) for r in range(len(regions))]
            d, valid, residuals = regional_fit(
                surface, faces, job['weights'], regions, patches, tolerance,
                shared=common is not None)
            errors.append(residuals)
        if guided:
            d = combine(guide, d, normals(surface, faces), job['weights'])
        fields.append(d)
        masks.append(valid)
    bounded, gain = limit_motion(poses, faces, progress, knots, fields, check_contacts=True)
    for i, p in enumerate(poses):
        out = apply(p, faces, progress[i], knots, bounded).astype(np.float32)
        if len(flipped(p, out, faces)):
            raise ValueError(f'Face inversion after float32 conversion at pose {i}')
    support = job['weights'] if regions is None else regions * job['weights']
    fractions = (np.array(masks)*support).sum(axis=-1)/support.sum(axis=-1)
    details = {}
    if guided:
        details['guide_indices'] = ids
        details['guide_error_m'] = np.linalg.norm(
            poses[keys][:,ids] + bounded[:,ids] - targets, axis=2)
    return dict(**details, knots=knots, offsets=bounded, gain=gain, accepted=np.array(masks),
                coverage=fractions,
                max_residual_m=np.array(errors), status='draft_requires_collision_review')


if __name__ == '__main__':
    source, destination = sys.argv[sys.argv.index('--')+1:]
    with np.load(source, allow_pickle=False) as job:
        result = solve(job, Path(source).resolve().parent)
    with open(destination,'xb') as out:
        np.savez_compressed(out, **result)
