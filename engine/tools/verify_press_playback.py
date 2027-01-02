"""Compare press_frames.mjs output to a build_press_trial offline review."""
import json
import sys
from pathlib import Path
import numpy as np


def compare(play, ref):
    meta = json.loads((play/'layout.json').read_text())
    if meta != json.loads((ref/'rig/layout.json').read_text()):
        raise ValueError('Layout mismatch')
    peak = np.zeros(3)
    for i in range(meta['frames']):
        a = np.fromfile(play/f'frame{i}','<f4')
        b = np.fromfile(ref/'review'/f'frame{i}','<f4')
        w = np.fromfile(play/f'world{i}','<f8')
        v = np.fromfile(ref/'rig'/f'world{i}','<f8')
        if not len(a) or len(a)!=len(b) or w.shape!=v.shape or not np.isfinite(a).all():
            raise ValueError(f'Malformed frame {i}')
        k = 0
        for mesh in meta['meshes']:
            end = k+6*mesh['count']
            diff = (a[k:end]-b[k:end]).reshape(2,-1,3)
            peak[:2] = np.maximum(peak[:2],np.sqrt((diff*diff).sum(2).max(1)))
            k=end
        if k != len(a):
            raise ValueError('Unexpected buffer length')
        peak[2] = np.maximum(peak[2],np.max(abs(w-v)))
    print(meta['frames'],'frames. Peak position mm, normal and matrix error:',peak*[1000,1,1])
    if not np.isfinite(peak).all() or np.any(peak>[1e-6,1e-5,1e-9]):
        raise ValueError('Playback differs from offline review')


if __name__=='__main__':
    compare(*map(Path,sys.argv[1:]))
