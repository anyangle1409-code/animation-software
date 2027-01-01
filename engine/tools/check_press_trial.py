"""Check the upper body of a private press trial in Blender. Writes JSON lines to stdout."""
import json
from pathlib import Path
import sys
import numpy as np
from mathutils.bvhtree import BVHTree


def audit(folder, selected):
    layout = json.loads((folder/'base/layout.json').read_text())
    body = layout['meshes'][0]['node']
    sizes = [item['count'] for item in layout['meshes'] if item['node']==body]
    starts = np.cumsum([0]+sizes)

    def surface(part, frame):
        a = np.fromfile(folder/part/f'frame{frame}', '<f4',count=int(starts[-1])*6)
        return np.vstack([a[i*6:i*6+3*(j-i)].reshape(-1,3)
                          for i,j in zip(starts,starts[1:])])

    _, first, inv = np.unique(surface('review',0),axis=0,return_index=True,return_inverse=True)
    faces = inv.ravel()[np.vstack([
        np.fromfile(folder/'base'/f'idx{i}','<u4').reshape(-1,3)+start
        for i,start in enumerate(starts[:-1])])]

    def hits(part, frame):
        p = surface(part,frame)[first]
        # Only triangles at or above the changed area, retaining original IDs.
        keep = np.flatnonzero(np.any(p[faces,1]>1.03,axis=1))
        f = faces[keep].tolist()
        tree = BVHTree.FromPolygons(p.tolist(), f, all_triangles=True)
        return {(int(keep[a]),int(keep[b])) for a,b in tree.overlap(tree)
                if a<b and set(f[a]).isdisjoint(f[b])}

    for i in selected or range(layout['frames']):
        if not 0<=i<layout['frames']:
            raise ValueError('Frame outside the clip')
        pairs = hits('review',i)
        prior = hits('base',i) if pairs else set()
        print('PRESS',json.dumps(dict(frame=i, inherited=sorted(pairs & prior),
                                     new=sorted(pairs-prior))),flush=True)


if __name__=='__main__':
    path,*frames=sys.argv[sys.argv.index('--')+1:]
    audit(Path(path),list(map(int,frames)))
