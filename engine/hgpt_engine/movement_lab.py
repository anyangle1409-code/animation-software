"""Offline movement diagnostics for one Y-up, metre-scale glTF skin."""
import json
import struct
import hashlib
import numpy as np
from scipy.spatial.transform import Rotation as R

I = np.eye(3)


def unit(v):
    length = np.linalg.norm(v)
    if not np.isfinite(length) or length < 1e-9:
        raise ValueError("Degenerate axis or bone")
    return v / length


def align(a, b):
    a, b = unit(a), unit(b)
    if a @ b < -.999999:
        raise ValueError("Ambiguous half turn")
    return R.from_quat([*np.cross(a, b), 1 + a @ b]).as_matrix()


def knee_target(hip, ankle, pole, upper, lower):
    """Solve the intersection of two bone-length spheres in a pole plane."""
    axis = unit(ankle - hip)
    d = np.linalg.norm(ankle - hip)
    if not abs(upper - lower) < d <= upper + lower + 1e-9:
        raise ValueError("Foot target unreachable")
    x = (upper**2 - lower**2 + d*d) / (2*d)
    return hip + axis*x + unit(pole - axis*(pole @ axis))*np.sqrt(max(0, upper**2-x*x))


class Rig:
    def __init__(self, path):
        raw = path.read_bytes()
        self.digest = hashlib.sha256(raw).hexdigest()
        magic, version, size, length, tag = struct.unpack_from('<4sIII4s', raw)
        if (magic,version,size,tag) != (b'glTF',2,len(raw),b'JSON'):
            raise ValueError("Expected GLB 2.0")
        self.doc = d = json.loads(raw[20:20+length])
        self.data = raw[28+length:]
        if len(d['skins']) != 1 or len(d['buffers']) != 1 or 'uri' in d['buffers'][0]:
            raise ValueError("Supply one embedded skin and buffer")
        skin = d['skins'][0]
        self.ids = skin['joints']
        self.names = [d['nodes'][i]['name'] for i in self.ids]
        self.index = {n:i for i,n in enumerate(self.names)}
        if len(self.index) != len(self.ids):
            raise ValueError("Duplicate joint names")
        self.inverse = self.array(skin['inverseBindMatrices']).reshape(-1,4,4).transpose(0,2,1)
        self.bind = np.linalg.inv(self.inverse.astype(float))
        self.p = self.bind[:,:3,3]
        self.parent = {}
        for i,node in enumerate(self.ids):
            for c in d['nodes'][node].get('children',[]):
                if c in self.ids:
                    self.parent[self.ids.index(c)] = i
        root = self.index['root']
        self.order = [root]
        for i in self.order:
            for c,p in self.parent.items():
                if p == i:
                    if c in self.order:
                        raise ValueError("Cyclic hierarchy")
                    self.order.append(c)
        if len(self.order)!=len(self.ids) or root in self.parent:
            raise ValueError("Expected connected joint hierarchy")
        if not np.isfinite(self.bind).all() or not .55 < self.p[self.index['pelvis'],1] < 1.4:
            raise ValueError("Check scale and axes")
        self.meshes = [i for i,n in enumerate(d['nodes']) if n.get('skin')==0 and 'mesh' in n]

        self.validate_profile()

    def validate_profile(self):
        chains = [('root','pelvis','spine_01','spine_02','spine_03','neck','head')]
        for side in ('_r','_l'):
            chains.append(('pelvis',*[(k+side) for k in ('thigh','shin','foot','toe')]))
            chains.append(('spine_03',*[(k+side) for k in
                          ('clavicle','scapula','upperarm','forearm','hand')]))
        for chain in chains:
            for parent,child in zip(chain,chain[1:]):
                if child not in self.index or parent not in self.index or (
                        self.parent.get(self.index[child]) != self.index[parent]):
                    raise ValueError(f"Missing or incompatible joint chain {parent} -> {child}")
        if not self.meshes or self.p[self.index['foot_l'],0] >= self.p[self.index['foot_r'],0]:
            raise ValueError("Check skin and side convention")
        if any(self.p[self.index['toe'+s],2] <= self.p[self.index['foot'+s],2]
               for s in ('_l','_r')):
            raise ValueError("Expected forward +Z")

    def array(self, index):
        a = self.doc['accessors'][index]
        v = self.doc['bufferViews'][a['bufferView']]
        if 'sparse' in a or v['buffer']:
            raise ValueError("Packed embedded attributes required")
        dtype = np.dtype({5121:'u1',5122:'<i2',5123:'<u2',5125:'<u4',5126:'<f4'}[a['componentType']])
        k = {'SCALAR':1,'VEC3':3,'VEC4':4,'MAT4':16}[a['type']]
        offset = a.get('byteOffset',0)
        count = a['count']*k
        stride = v.get('byteStride',k*dtype.itemsize)
        if offset + (a['count']-1)*stride + k*dtype.itemsize > v['byteLength']:
            raise ValueError("Accessor exceeds view")
        arr = np.ndarray((a['count'],k),dtype,self.data,v.get('byteOffset',0)+offset,(stride,dtype.itemsize))
        if a.get('normalized'):
            arr = np.maximum(-1,arr.astype('f')/float(np.iinfo(dtype).max))
        return arr


def rot(x=0,y=0,z=0):
    return R.from_euler('xyz',[x,y,z],degrees=True).as_matrix()


# Normalised controls, named independently of joint indices.
TRIALS = {
    'breath': dict(breath=1),
    'look': dict(yaw=1),
    'nod': dict(nod=1),
    'turn': dict(turn=1),
    'side_bend': dict(bend=1),
    'elbows': dict(curl=1),
    'forearms': dict(curl=.68,roll=1),
    'wrists': dict(curl=.6,wrist=1),
    'reach': dict(reach=1),
    'spread': dict(spread=1),
    'hinge': dict(hinge=1),
    'squat': dict(squat=1,reach=.74),
    'shift': dict(shift=1),
    'diagonal': dict(turn=.64,shift=.7,single=.85),
}
SIGNED = {'yaw','nod','turn','bend','shift','roll','wrist','single'}


def controls(name,t):
    if not 0 <= t <= 1:
        raise ValueError("Phase must be in [0,1]")
    def pulse(x):
        return np.sin(np.pi*x)**2
    return {k:v*((1 if t<.5 else -1)*pulse(t*2) if k in SIGNED else pulse(t))
            for k,v in TRIALS[name].items()}


def pose(r, **values):
    """Return bind-relative global rotations and joint origins. No mesh edits."""
    valid = set().union(*TRIALS.values())
    for k,v in values.items():
        if k not in valid or not (-1 if k in SIGNED else 0) <= v <= 1:
            raise ValueError(f"Invalid control {k}")
    def val(key):
        return values.get(key,0.)
    p, idx = r.p, r.index
    out = p.copy()
    delta = np.tile(I,(len(p),1,1))
    prescribed = {}
    squat, hinge, shift = val('squat'), val('hinge'), val('shift')
    if squat+hinge>1 or val('reach')+val('spread')+abs(val('single'))>1:
        raise ValueError("Outside calibrated movement envelope")
    scale = p[idx['pelvis'],1]/.971
    move = scale*np.array([.089*shift,-.0025-.27*squat-.067*hinge-.021*shift**2,
                           -.173*squat-.173*hinge-.024*shift**2])
    tilt = 22*squat+42*hinge
    prescribed['pelvis'] = rot(tilt*.66)
    for side,sign in [('l',-1),('r',1)]:
        u,k,f = [idx[key+'_'+side] for key in ('thigh','shin','foot')]
        centre = p[idx['pelvis']]
        hip = centre+move+prescribed['pelvis']@(p[u]-centre)
        target = knee_target(hip,p[f],np.array([.14*sign,0.,1.]),
                             np.linalg.norm(p[k]-p[u]),np.linalg.norm(p[f]-p[k]))
        prescribed['thigh_'+side] = align(p[k]-p[u],target-hip)
        prescribed['shin_'+side] = align(p[f]-p[k],p[f]-target)
        prescribed['foot_'+side] = I
    torso = rot(tilt-1.4*val('breath'),32*val('turn'),15*val('bend')+4*shift)
    for n,w in enumerate((.22,.57,1.),1):
        prescribed['spine_0'+str(n)] = R.from_rotvec(
            R.from_matrix(torso@prescribed['pelvis'].T).as_rotvec()*w).as_matrix()@prescribed['pelvis']
    for key,w in [('neck',.42),('head',1.)]:
        prescribed[key] = torso@rot(w*(19*val('nod')-.38*tilt),
                                    w*(49*val('yaw')-12*val('turn')),-w*9*val('bend'))
    for side,s in [('l',-1),('r',1)]:
        def setbone(name,matrix):
            prescribed[name+'_'+side]=torso@matrix
        reach = val('reach')+max(0,-s*val('single'))
        spread = val('spread')
        lift = reach+spread
        setbone('clavicle',rot(0,-s*9*reach,s*9*lift))
        setbone('scapula',rot(-6*reach,-s*13*reach,s*16*lift))
        shoulder = rot(-42*hinge-89*reach,0,s*(75*spread-10))
        setbone('upperarm',shoulder)
        setbone('shoulder_cap',rot(-21*hinge-45*reach,0,s*(47*spread-5)))
        elbow,hand = [idx[n+'_'+side] for n in ('forearm','hand')]
        axis = p[hand]-p[elbow]
        rest = align(axis,np.array([s*.18,-1.,.19]))
        flex = rot(-42*hinge-89*reach-109*val('curl'),0,s*88*spread)@rest
        def twist(fraction):
            return flex@R.from_rotvec(unit(axis)*s*1.1*val('roll')*fraction).as_matrix()
        setbone('forearm',flex)
        setbone('forearm_tw0',twist(.3))
        setbone('forearm_tw1',twist(.72))
        setbone('hand',twist(1)@rot(0,0,s*26*val('wrist')))
    for i in r.order:
        parent = r.parent.get(i)
        if parent is not None:
            out[i] = out[parent]+delta[parent]@(p[i]-p[parent])
            delta[i] = delta[parent]
        if r.names[i]=='pelvis':
            out[i]+=move
        if r.names[i] in prescribed:
            delta[i]=prescribed[r.names[i]]
    return delta,out


def waist_weights(r, pos, j, w):
    """V12 only. Share the belt transition across garment and abdomen."""
    allowed = ['pelvis','spine_01','spine_02','thigh_l','thigh_r']
    ids = [r.index[k] for k in allowed]
    y = pos[:,1]
    mask = (y>.74)&(y<1.15)&(np.abs(pos[:,0])<.237)&np.all(np.isin(j,ids)|(w==0),axis=1)
    def smooth(x):
        t = np.clip(x,0,1)
        return t*t*(3-2*t)
    h = y[mask]
    alpha = smooth((h-.88)/.096)*smooth((1.15-h)/.078)
    a = smooth((h-.96)/.16)
    b = smooth((h-1.04)/.18)
    weights = np.stack([(w[mask]*(j[mask]==k)).sum(1) for k in ids],axis=1)
    weights *= 1-alpha[:,None]
    weights[:,:3] += np.column_stack([1-a,a*(1-b),a*b])*alpha[:,None]
    # Distribute upper-thigh compression over the hip crease instead of
    # pulling the front hem through the lower abdomen during hip flexion.
    transfer = .70*smooth((h-.74)/.20)*np.clip((.985-h)/.07,0,1)
    weights *= 1-transfer[:,None]
    weights[:,0] += transfer
    order = np.argsort(-weights,axis=1)[:,:4]
    new = np.take_along_axis(weights,order,axis=1)
    joints, result = j.copy(),w.copy()
    joints[mask] = np.array(ids)[order]
    result[mask] = new/new.sum(1,keepdims=True)
    return joints,result
