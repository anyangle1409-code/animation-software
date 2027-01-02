"""Build a private GLB with separate named test actions and verify playback."""
import argparse
import copy
import json
import struct
import sys
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation as R
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from hgpt_engine.movement_lab import Rig, TRIALS, controls, pose, waist_weights

V12 = '6174930693b538abc856bf83b198da0e0eda8c8531ae8cda797d7c05824e7c41'
FRAMES = 120


def tracks(r,name):
    samples = [pose(r,**controls(name,i/FRAMES)) for i in range(FRAMES+1)]
    delta,points = map(np.stack,zip(*samples))
    world = delta @ r.bind[:,:3,:3]
    q = np.empty((*points.shape[:2],4))
    t = points.copy()
    for i in r.order:
        rotation = world[:,i]
        if i in r.parent:
            p = r.parent[i]
            inv = world[:,p].transpose(0,2,1)
            rotation = inv@rotation
            t[:,i] = (inv@(points[:,i]-points[:,p])[...,None])[...,0]
        quat = R.from_matrix(rotation).as_quat()
        signs = np.where(np.sum(quat[1:]*quat[:-1],axis=1)<0,-1,1)
        quat[1:] *= np.cumprod(signs)[:,None]
        q[:,i] = quat
    return t,q,points,world


def encode(r,names):
    doc = copy.deepcopy(r.doc)
    buf = bytearray(r.data)
    doc['scenes'] = [dict(nodes=[r.ids[r.order[0]],*r.meshes])]
    doc['scene'] = 0
    doc['animations'] = []
    if r.digest == V12:
        # Only touch the private derived buffer. New characters require refitting.
        original = r.data
        for mesh in doc['meshes'][:2]:
            for pr in mesh['primitives']:
                attrs = pr['attributes']
                pos,j,w = [r.array(attrs[k]) for k in ('POSITION','JOINTS_0','WEIGHTS_0')]
                joints,weights = waist_weights(r,pos,j,w)
                encoded = np.rint(weights*65535).astype('i')
                encoded[np.arange(len(w)),weights.argmax(1)] += 65535-encoded.sum(1)
                for key,values in [('JOINTS_0',joints),('WEIGHTS_0',encoded)]:
                    acc = doc['accessors'][attrs[key]]
                    view = doc['bufferViews'][acc['bufferView']]
                    off = view.get('byteOffset',0)+acc.get('byteOffset',0)
                    raw = values.astype('u1' if key=='JOINTS_0' else '<u2').tobytes()
                    if len(raw)!=view['byteLength'] or acc.get('byteOffset',0):
                        raise ValueError("Unexpected skin packing")
                    buf[off:off+len(raw)] = raw
        assert original == r.data

    def append(values,kind):
        data = values.astype('<f4').tobytes()
        acc = dict(bufferView=len(doc['bufferViews']),componentType=5126,
                   count=len(values),type=kind)
        if kind=='SCALAR':
            acc.update(min=[0],max=[4])
        doc['bufferViews'].append(dict(buffer=0,byteOffset=len(buf),byteLength=len(data)))
        doc['accessors'].append(acc)
        buf.extend(data)
        return len(doc['accessors'])-1

    time = append(np.arange(FRAMES+1)/30,'SCALAR')
    reference = {}
    for name in names:
        t,q,points,world = tracks(r,name)
        reference[name] = points,world
        anim = dict(name=name,samplers=[],channels=[])
        for i,node in enumerate(r.ids):
            n = doc['nodes'][node]
            if 'matrix' in n or not np.allclose(n.get('scale',[1]*3),1):
                raise ValueError("Expected rigid TRS nodes")
            for path,values,kind in [('rotation',q[:,i],'VEC4'),('translation',t[:,i],'VEC3')]:
                n[path] = values[0].tolist()
                if np.max(abs(values-values[0])) < 1e-7:
                    continue
                anim['channels'].append(dict(sampler=len(anim['samplers']),target=dict(node=node,path=path)))
                anim['samplers'].append(dict(input=time,output=append(values,kind),interpolation='LINEAR'))
        doc['animations'].append(anim)
    doc['buffers'][0]['byteLength'] = len(buf)
    # Some importers include detached equipment. Retain only skin and character.
    keep = sorted(r.ids+r.meshes)
    remap = {old:new for new,old in enumerate(keep)}
    doc['nodes'] = [doc['nodes'][i] for i in keep]
    for n in doc['nodes']:
        if 'children' in n:
            n['children'] = [remap[i] for i in n['children'] if i in remap]
            if not n['children']:
                del n['children']
    skin = doc['skins'][0]
    skin['joints'] = [remap[i] for i in r.ids]
    if 'skeleton' in skin:
        skin['skeleton'] = remap[skin['skeleton']]
    doc['scenes'][0]['nodes'] = [remap[i] for i in doc['scenes'][0]['nodes']]
    for anim in doc['animations']:
        for channel in anim['channels']:
            target = channel['target']
            target['node'] = remap[target['node']]
    head = json.dumps(doc,separators=(',',':'),allow_nan=False).encode()
    head += b' '*(-len(head)%4)
    return (struct.pack('<4sIII4s',b'glTF',2,28+len(head)+len(buf),len(head),b'JSON')+
            head+struct.pack('<I4s',len(buf),b'BIN\0')+buf),reference


def verify(r,ref):
    results = {}
    for anim in r.doc['animations']:
        name = anim['name']
        points,world = ref[name]
        props = {}
        for path in ('rotation','translation'):
            v = [r.doc['nodes'][i][path] for i in r.ids]
            props[path] = np.tile(np.array(v,dtype=float),(len(points),1,1))
        for ch in anim['channels']:
            s = anim['samplers'][ch['sampler']]
            target = ch['target']
            if not np.allclose(r.array(s['input']).ravel(),np.arange(FRAMES+1)/30):
                raise ValueError('Timing mismatch')
            props[target['path']][:,r.ids.index(target['node'])] = r.array(s['output'])
        p = props['translation']
        q = props['rotation']
        if not np.allclose(np.linalg.norm(q,axis=2),1,atol=1e-6):
            raise ValueError('Invalid quaternion')
        mats = R.from_quat(q.reshape(-1,4)).as_matrix().reshape(world.shape)
        lengths = np.linalg.norm(p,axis=2)
        lengths[:,r.index['pelvis']] = 0
        for i in r.order[1:]:
            parent = r.parent[i]
            p[:,i] = (mats[:,parent]@p[:,i,:,None])[...,0]+p[:,parent]
            mats[:,i] = mats[:,parent]@mats[:,i]
        anchors = [r.index[k+'_'+s] for k in ('foot','toe') for s in ('l','r')]
        def mm(x):
            return float(1000*np.max(np.linalg.norm(x,axis=-1)))
        metrics = dict(joint_error_mm=mm(p-points),anchor_drift_mm=mm(p[:,anchors]-r.p[anchors]),
                       seam_mm=mm(p[0]-p[-1]),length_drift_mm=float(np.ptp(lengths,axis=0).max()*1000))
        if not all(0<=x<.01 for x in metrics.values()) or not np.allclose(mats,world,atol=1e-5):
            raise ValueError((name,metrics))
        if mm(p-p[0])<.5 or not np.allclose(mats[0],mats[-1],atol=1e-5):
            raise ValueError('Empty action or rotation seam')
        metrics['peak_joint_step_mm'] = mm(np.diff(p,axis=0))
        results[name] = metrics
    if set(results)!=set(ref):
        raise ValueError('Missing action')
    return results


def build(source,folder,names):
    rig = Rig(source)
    raw,ref = encode(rig,names)
    folder.mkdir(parents=True,exist_ok=False)
    target = folder/'MovementLab.glb'
    target.write_bytes(raw)
    result = verify(Rig(target),ref)
    report = dict(source_sha256=rig.digest,v12_waist=rig.digest==V12,status='DRAFT',
                  fps=30,frames_per_action=FRAMES,tests=result,
                  unchecked=['skin collisions','anatomical approval','device performance'])
    (folder/'checks.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    return result


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('new_folder',type=Path)
    parser.add_argument('--only',nargs='+',choices=TRIALS)
    args = parser.parse_args()
    print(json.dumps(build(args.source,args.new_folder,list(dict.fromkeys(args.only or TRIALS))),indent=2))
