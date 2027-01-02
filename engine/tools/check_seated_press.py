"""Blender offline checks on one or more seated press frames."""
import json,sys
from pathlib import Path
import numpy as np
from mathutils.bvhtree import BVHTree


def tree(p,f):
    return BVHTree.FromPolygons(p.tolist(),f,all_triangles=True)


def overlaps(obj,faces):
    return [(a,b) for a,b in obj.overlap(obj) if a<b and set(faces[a]).isdisjoint(faces[b])]


def audit(folder, selected):
    layout=json.loads((folder/'layout.json').read_text())
    sizes=[m['count'] for m in layout['meshes']]
    stops=np.cumsum([0]+sizes)
    faces=[np.fromfile(folder/f'idx{i}','<u4').reshape(-1,3) for i in range(len(sizes))]
    def load(i):
        raw=np.fromfile(folder/f'frame{i}','<f4')
        return [raw[6*k:6*k+3*n].reshape(n,3) for k,n in zip(stops,sizes)]
    ref=load(0)
    _,body_ids,inv=np.unique(np.vstack(ref[:2]),axis=0,return_index=True,return_inverse=True)
    body_faces=inv.ravel()[np.vstack([faces[0],faces[1]+sizes[0]])].tolist()
    _,cloth_ids,inv=np.unique(ref[2],axis=0,return_index=True,return_inverse=True)
    cloth_faces=inv.ravel()[faces[2]].tolist()
    bench_faces=np.vstack([f+k-stops[9] for f,k in zip(faces[9:],stops[9:])]).tolist() if len(sizes)>9 else []
    other=[f.tolist() for f in faces[3:9]]
    for i in selected or range(layout['frames']):
        v=load(i)
        p=np.vstack(v[:2])[body_ids]
        body=tree(p,body_faces)
        cloth=tree(v[2][cloth_ids],cloth_faces)
        bench=tree(np.vstack(v[9:]),bench_faces) if bench_faces else None
        equipment=[tree(points,f) for points,f in zip(v[3:9],other)]
        grip=[]
        for obj in equipment[2:]:
            hits=body.overlap(obj)
            grip.append(len(hits))
        print('PRESS_CHECK',json.dumps(dict(frame=i,self_hits=overlaps(body,body_faces),
              shorts_self=len(overlaps(cloth,cloth_faces)),shorts_body=len(body.overlap(cloth)),
              body_loads=grip,bench_hits=[len(bench.overlap(obj)) for obj in [body,cloth]+equipment] if bench else [])),
              flush=True)


if __name__=='__main__':
    folder,*frames=sys.argv[sys.argv.index('--')+1:]
    audit(Path(folder),list(map(int,frames)))
