"""Stream Review 03 buffers to an offline renderer. No private assets included."""
from argparse import ArgumentParser
from functools import lru_cache
import json
from pathlib import Path
import sys
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from hgpt_engine.review_series import EXERCISES, BARE, evaluate
from hgpt_engine.secondary_motion import influence


def masks_from_glb(source):
    raw=source.read_bytes()
    if raw[:4]!=b'glTF' or raw[16:20]!=b'JSON':
        raise ValueError('V12 GLB required')
    length=int.from_bytes(raw[12:16],'little')
    doc=json.loads(raw[20:20+length])
    joints=np.asarray(doc['skins'][0]['joints'])
    def attribute(index):
        acc=doc['accessors'][index]
        view=doc['bufferViews'][acc['bufferView']]
        if 'sparse' in acc or acc['type']!='VEC4':
            raise ValueError('Expected packed skin attributes')
        offset=28+length+view.get('byteOffset',0)+acc.get('byteOffset',0)
        dtype={5121:'u1',5123:'<u2',5126:'<f4'}[acc['componentType']]
        if view.get('byteStride',4*np.dtype(dtype).itemsize)!=4*np.dtype(dtype).itemsize:
            raise ValueError('Interleaved attributes are not supported')
        return np.frombuffer(raw,dtype,acc['count']*4,offset).reshape(-1,4)
    masks=[]
    for primitive in doc['meshes'][0]['primitives']:
        a=primitive['attributes']
        masks.append(influence(joints[attribute(a['JOINTS_0'])],attribute(a['WEIGHTS_0'])))
    if [len(m) for m in masks]!=[50584,46809]:
        raise ValueError('Unexpected body topology')
    return masks


def series(source,layout,folder,number,indices):
    masks=masks_from_glb(source)
    sizes=[m['count'] for m in json.loads(layout.read_text())['meshes']]
    if sizes[:9]!=[50584,46809,9406,14014,14015,13194,1034,13194,1034]:
        raise ValueError('Review 02 mesh order required')
    stops=np.cumsum([0]+sizes)*6
    def split(buf):
        return [buf[a:b].reshape(2,-1,3) for a,b in zip(stops,stops[1:])]
    @lru_cache(maxsize=8)
    def read(i):
        buf=np.fromfile(folder/f'frame{i}','<f4')
        if len(buf)!=stops[-1] or not np.isfinite(buf).all():
            raise ValueError(f'Invalid frame {i}')
        return buf
    for i in indices:
        if i not in range(180):
            raise ValueError('Frame index must be 0 to 179')
        buf=evaluate(number,i,read,split,masks)
        yield buf[:stops[5]] if number in BARE else buf


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('layout',type=Path)
    parser.add_argument('folder',type=Path)
    parser.add_argument('number',choices=EXERCISES)
    parser.add_argument('indices',nargs='*',type=int)
    args=parser.parse_args()
    for buf in series(args.source,args.layout,args.folder,args.number,args.indices or range(180)):
        sys.stdout.buffer.write(buf.tobytes())
