"""Build corrected offline review buffers from an existing press and a grip recipe."""
from pathlib import Path
import json
import subprocess
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from hgpt_engine.press_transfer import arm_mask, transfer
from hgpt_engine.reference_fit import normals, flipped
from press_variant import build


def world(folder, frame):
    return np.fromfile(folder/f'world{frame}','<f8').reshape(-1,4,4).transpose(0,2,1)


def bake(base, rig, destination, nodes, recipe):
    meta = json.loads((base/'layout.json').read_text())
    if json.loads((rig/'layout.json').read_text()) != meta:
        raise ValueError('Layout changed')
    destination.mkdir()
    parts = meta['meshes']
    chains = [tuple(nodes[arm[k]] for k in ('upper','fore','hand')) for arm in recipe['arms']]
    loads = [nodes[arm['load']] for arm in recipe['arms']]
    body = parts[0]['node']
    counts = [part['count'] for part in parts if part['node']==body]
    if any(part['node'] != body for part in parts[:len(counts)]):
        raise ValueError('Expected contiguous body primitives first')
    boundaries = np.cumsum([0]+counts)
    def read(path):
        raw = np.fromfile(path,'<f4')
        parts = [raw[6*a:6*b].reshape(2,b-a,3) for a,b in zip(boundaries,boundaries[1:])]
        return raw,np.concatenate(parts,axis=1)
    _,start = read(base/'frame0')
    rest, first, inv = np.unique(start[0],axis=0,return_index=True,return_inverse=True)
    inv = inv.ravel()
    faces = inv[np.vstack([np.fromfile(base/f'idx{i}','<u4').reshape(-1,3)+offset
                            for i,offset in enumerate(boundaries[:-1])])]
    initial = world(base,0)
    masks = np.array([arm_mask(rest,*initial[list(chain),:3,3]) for chain in chains])
    checks = []
    for i in range(meta['frames']):
        _,src = read(base/f'frame{i}')
        raw,parts_out = read(rig/f'frame{i}')
        before, after = world(base,i),world(rig,i)
        p = src[0,first].astype(float)
        out = transfer(p,masks,before,after,chains)
        parts_out[0] = out[inv]
        parts_out[1] = src[1]+(normals(out,faces)-normals(p,faces))[inv]
        parts_out[1] /= np.maximum(np.linalg.norm(parts_out[1],axis=1,keepdims=True),1e-10)
        for a,b in zip(boundaries,boundaries[1:]):
            raw[6*a:6*b] = parts_out[:,a:b].flatten()
        if not np.isfinite(raw).all():
            raise ValueError(f'Nonfinite frame {i}')
        drift = []
        for load in loads:
            near = np.linalg.norm(src[0]-before[load,:3,3],axis=1)<.09
            old = (src[0,near]-before[load,:3,3]) @ before[load,:3,:3]
            new = (parts_out[0,near]-after[load,:3,3]) @ after[load,:3,:3]
            drift.append(float(np.linalg.norm(old-new,axis=1).max())*1000)
        checks.append(dict(frame=i, reversed_faces=len(flipped(p,parts_out[0,first],faces)),
                           grip_region_drift_mm=drift))
        raw.tofile(destination/f'frame{i}')
    report = dict(status='DRAFT_REQUIRES_COLLISION_AND_VISUAL_REVIEW',frames=checks)
    (destination/'checks.json').write_text(json.dumps(report,indent=2))


def main(source,config,output):
    recipe = json.loads(config.read_text())
    data = source.read_bytes()
    packed = build(data,recipe)
    j = json.loads(data[20:20+int.from_bytes(data[12:16],'little')])
    nodes = {node['name']:i for i,node in enumerate(j['nodes'])}
    output.mkdir()
    raw = output/'intermediate_only.glb'
    raw.write_bytes(packed)
    for path,name in [(source,'base'),(raw,'rig')]:
        subprocess.run(['node',HERE/'press_frames.mjs',path,output/name],check=True)
    bake(output/'base',output/'rig',output/'review',nodes,recipe)


if __name__ == '__main__':
    main(*map(Path,sys.argv[1:]))
