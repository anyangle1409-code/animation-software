"""Verify both repetitions against the private starting grip and Blender logs."""
import json
from pathlib import Path
import sys
import numpy as np


def alignment_error(arm,grasp):
    # This line is a rig proxy. The wrist surface still requires visual review.
    den=np.linalg.norm(arm)*np.linalg.norm(grasp)
    if den<1e-10:
        raise ValueError('Degenerate arm or grip')
    return float(np.degrees(np.arctan2(np.linalg.norm(np.cross(arm,grasp)),arm@grasp)))


def verify(src,folder,logs):
    checks={}
    for log in logs:
        for line in log.read_text().splitlines():
            if line.startswith('PRESS_CHECK '):
                row=json.loads(line.split(' ',1)[1])
                if row['self_hits'] or row['shorts_body'] or row['shorts_self'] or any(row['body_loads']):
                    raise ValueError(f"Crossing on frame {row['frame']}")
                checks[row['frame']]=row
    if not set(range(41)).issubset(checks):
        raise ValueError('Missing Blender checks')
    def world(path):
        return np.fromfile(path,'<f8').reshape(-1,4,4).transpose(0,2,1)
    def body(path):
        return np.fromfile(path,'<f4',count=50584*3).reshape(-1,3).astype(float)
    w=world(src/'world0')
    b=body(src/'grip/frame0')
    peak=0
    angle=0
    def seams(path):
        raw=np.fromfile(path,'<f4',count=6*50584+3*46809)
        return raw[:3*50584].reshape(-1,3), raw[6*50584:].reshape(-1,3)
    one,two=seams(src/'grip/frame0')
    _,left,right=np.intersect1d(one.view('V12'),two.view('V12'),return_indices=True)
    if len(left)!=547:
        raise ValueError('Unexpected seam topology')
    for i in range(160):
        key=min(i%80,80-i%80)
        for prefix in ['frame','world']:
            path=folder/f'{prefix}{i}'
            if i!=key and path.read_bytes()!=(folder/f'{prefix}{key}').read_bytes():
                raise ValueError(f'Unexpected replay at {i}')
        a=world(folder/f'world{i}')
        v,other=seams(folder/f'frame{i}')
        if not np.array_equal(v[left],other[right]):
            raise ValueError(f'Open seam on {i}')
        v=v.astype(float)
        if not np.isfinite(a).all() or not np.isfinite(v).all():
            raise ValueError('Nonfinite sample')
        for k,d in [(7,87),(36,90)]:
            idx=np.linalg.norm(b-w[d,:3,3],axis=1)<.08
            local=(v[idx]-a[d,:3,3])@a[d,:3,:3]
            initial=(b[idx]-w[d,:3,3])@w[d,:3,:3]
            peak=max(peak,float(np.linalg.norm(local-initial,axis=1).max())*1000)
            def length(m):
                return np.linalg.norm(m[k+4,:3,3]-m[k+1,:3,3])
            arm=a[k+4,:3,3]-a[k+1,:3,3]
            grasp=a[d,:3,3]-a[k+4,:3,3]
            angle=max(angle,alignment_error(arm,grasp))
            if (abs(length(a)-length(w))>1e-6 or angle>.01 or
                    np.linalg.norm(a[k+1,:3,3]-w[k+1,:3,3])>1e-6):
                raise ValueError(f'Arm or handle mismatch on {i}')
    if peak>.001:
        raise ValueError(f'Grip drift {peak} mm')
    return dict(frames=160,distinct_checks=41,peak_grip_drift_mm=peak,peak_alignment_error_deg=angle,status='DRAFT')


if __name__=='__main__':
    src,folder,*logs=map(Path,sys.argv[1:])
    print(json.dumps(verify(src,folder,logs)))
