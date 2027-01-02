"""Offline seated press trial from the press_frames.mjs evaluation buffers."""
from pathlib import Path
import sys,json
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from hgpt_engine.seated_press import ChairPose
from hgpt_engine.press_bench import Bench, MATERIALS
from hgpt_engine.reference_fit import normals


def read_frame(path, meshes):
    raw=np.fromfile(path,'<f4')
    pos=0
    parts=[]
    for mesh in meshes:
        stop=pos+6*mesh['count']
        parts.append(raw[pos:stop].reshape(2,-1,3))
        pos=stop
    if pos!=len(raw) or not np.isfinite(raw).all():
        raise ValueError('Unexpected input buffer')
    return parts


def build(source, frames, recipe, destination):
    c=json.loads(recipe.read_text())
    with source.open('rb') as f:
        header=f.read(20)
        doc=json.loads(f.read(int.from_bytes(header[12:16],'little')))
    ids={node['name']:i for i,node in enumerate(doc['nodes'])}
    legs=[[ids[c[k][side]] for k in ('hips','knees','feet','toes','helpers')] for side in range(2)]
    meta=json.loads((frames/'layout.json').read_text())
    meshes=meta['meshes']
    if len(meshes)!=9 or meta['fps']!=20 or meta['frames']!=160:
        raise ValueError('Check the model layout before transferring to this rig')
    def world(i):
        return np.fromfile(frames/f'world{i}','<f8').reshape(-1,4,4).transpose(0,2,1)
    w=world(0)
    rest=read_frame(frames/'frame0',meshes)
    pose=ChairPose(w[np.array(legs)[:,0],:3,3],w[np.array(legs)[:,1],:3,3],
                   [rest[j][0,:,1].min() for j in c['shoes']],c['hip_height'])
    bench=Bench(c)
    destination.mkdir()
    faces=[]
    for j in range(len(meshes)):
        f=np.fromfile(frames/f'idx{j}','<u4').reshape(-1,3)
        f.tofile(destination/f'idx{j}')
        faces.append(f)
    extras=[]
    for j,(mat,p,n,f) in enumerate(bench.geometry(0),len(meshes)):
        f.tofile(destination/f'idx{j}')
        extras.append(dict(count=len(p),material=mat,colour=MATERIALS[mat]))
    (destination/'layout.json').write_text(json.dumps(dict(meta,meshes=meshes+extras),indent=2))
    checks=[]
    for i in range(meta['frames']):
        data=read_frame(frames/f'frame{i}',meshes)
        ws=pose.skeleton(world(i),legs)
        ws.transpose(0,2,1).astype('<f8').tofile(destination/f'world{i}')
        for j,(p,n) in enumerate(data):
            if j in c['body_parts']+[c['shorts']]:
                q=pose.apply(p)
                n+=normals(q,faces[j])-normals(p.astype(float),faces[j])
                n/=np.maximum(1e-12,np.linalg.norm(n,axis=1,keepdims=True))
                p[:]=q
            elif j in c['shoes']:
                p[:,1:]+=pose.step[c['shoes'].index(j)]
            elif j in c['dumbbells']:
                p[:,1]+=pose.shift
            else:
                raise ValueError('Unassigned mesh')
        points=np.vstack([data[j][0] for j in c['body_parts']])
        shift=bench.contact(points)
        with (destination/f'frame{i}').open('wb') as f:
            for m in data:
                m.tofile(f)
            for mat,p,n,triangles in bench.geometry(shift):
                p.astype('<f4').tofile(f)
                n.astype('<f4').tofile(f)
        checks.append(dict(frame=i, pad_compression_mm=float(shift*1000),
                           sole_heights_mm=[float(data[j][0,:,1].min()*1000) for j in c['shoes']],
                           shorts_seat_gap_mm=float((data[c['shorts']][0,:,1].min()-c['seat_height'])*1000),
                           load_bottom_mm=float(min(data[j][0,:,1].min() for j in c['dumbbells'])*1000)))
    (destination/'checks.json').write_text(json.dumps(dict(status='DRAFT',frames=checks),indent=2))


if __name__=='__main__':
    build(*map(Path,sys.argv[1:]))
