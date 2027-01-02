"""V12 local triangle sweep in Blender. Reads an exported GLB directly."""
import sys
import json
from pathlib import Path
import numpy as np
from mathutils.bvhtree import BVHTree
from scipy.spatial.transform import Rotation
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from hgpt_engine.movement_lab import Rig


def region(r,mesh):
    pr = r.doc['meshes'][mesh]['primitives'][0]
    p,j,w = [r.array(pr['attributes'][k]) for k in ('POSITION','JOINTS_0','WEIGHTS_0')]
    faces = r.array(pr['indices']).reshape(-1,3)
    local = (p[:,1]>.65)&(p[:,1]<1.17)&(abs(p[:,0])<.25)
    faces = faces[local[faces].any(1)]
    keep,inv = np.unique(faces.ravel(),return_inverse=True)
    faces = inv.reshape(-1,3).tolist()
    points = np.column_stack([p[keep],np.ones(len(keep))])
    ids = j[keep]
    weighted = points[:,None,:]*w[keep,:,None]
    def evaluate(skin):
        vertices = np.einsum('vjab,vjb->va',skin[ids],weighted)
        return BVHTree.FromPolygons(vertices.tolist(),faces,all_triangles=True)
    return evaluate


def sweep(r,anim,body,shorts):
    props = {}
    for path in ('translation','rotation'):
        props[path] = np.tile([r.doc['nodes'][n][path] for n in r.ids],(121,1,1))
    for ch in anim['channels']:
        target = ch['target']
        s = anim['samplers'][ch['sampler']]
        props[target['path']][:,r.ids.index(target['node'])] = r.array(s['output'])
    world = np.tile(np.eye(4),(121,len(r.ids),1,1))
    world[:,:,:3,3] = props['translation']
    world[:,:,:3,:3] = Rotation.from_quat(props['rotation'].reshape(-1,4)).as_matrix().reshape(121,-1,3,3)
    for i in r.order[1:]:
        world[:,i] = world[:,r.parent[i]]@world[:,i]
    cache = {}
    counts = []
    for skin in (world@r.inverse)[:,:,:3]:
        key = skin.tobytes()
        if key not in cache:
            cache[key] = len(body(skin).overlap(shorts(skin)))
        counts.append(cache[key])
    return counts


if __name__=='__main__':
    folder = Path(sys.argv[sys.argv.index('--')+1])
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from build_movement_lab import V12
    if json.loads((folder/'checks.json').read_text())['source_sha256']!=V12:
        raise ValueError('Recalibrate the local mesh regions for a different character')
    r = Rig(folder/'MovementLab.glb')
    body,shorts = region(r,0),region(r,1)
    result = {}
    for anim in r.doc['animations']:
        if anim['name'] in ('hinge','squat'):
            counts = sweep(r,anim,body,shorts)
            result[anim['name']] = counts
            print(anim['name'],len(counts),max(counts),flush=True)
    if not result:
        raise ValueError("No hinge or squat clip")
    (folder/'hip_sweep.json').write_text(json.dumps(result))
    if any(max(v) for v in result.values()):
        raise ValueError("Review hip crossings")
