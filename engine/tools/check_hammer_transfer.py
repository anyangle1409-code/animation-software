"""Compare two evaluated curl caches. Check for unchanged arm paths and zero hammer roll."""
from pathlib import Path
import json,sys
import numpy as np


def compare(standard,hammer):
    def read(folder,i):
        return np.fromfile(folder/f'world{i}','<f8').reshape(-1,4,4).transpose(0,2,1)
    peak=turn=0.
    start=read(hammer,0)
    for i in range(160):
        a,b=read(standard,i),read(hammer,i)
        if not np.isfinite(a).all() or not np.isfinite(b).all():
            raise ValueError('Nonfinite matrix')
        for k,d in [(7,87),(36,90)]:
            ids=[k,k+1,k+4,d]
            peak=max(peak,float(np.linalg.norm(a[ids,:3,3]-b[ids,:3,3],axis=1).max()))
            def local(w):
                return w[k+1,:3,:3].T@w[d,:3,2]
            if i==0:
                np.testing.assert_allclose(local(a),local(b),atol=1e-6)
            if i%80==40 and abs(local(a)@local(b))>.05:
                raise ValueError('Expected different handle orientations at peak')
            turn=max(turn,float(np.linalg.norm(local(b)-local(start))))
    if peak>1e-6 or turn>1e-6:
        raise ValueError('Arm path changed or hammer grip rolled')
    return dict(frames=160,max_path_change_mm=peak*1000,max_handle_vector_change=turn)


if __name__=='__main__':
    print(json.dumps(compare(*map(Path,sys.argv[1:]))))
