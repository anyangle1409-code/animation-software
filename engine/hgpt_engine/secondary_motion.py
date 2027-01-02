"""Draft secondary motion for evaluated V12 review buffers in metres."""
import numpy as np
from scipy.spatial.transform import Rotation


def smooth(t):
    t = np.clip(t, 0, 1)
    return t*t*(3-2*t)


def influence(joints, weights):
    """Carry the hand, forearm and load together. Blend at the shoulder."""
    ids = np.asarray(joints)
    w = np.asarray(weights, float)
    w = w / np.maximum(1e-9,w.sum(1)[:,None])
    def group(indices):
        return np.sum(w*np.isin(ids,indices),axis=1)
    return np.column_stack([group(range(7,32)),group(range(36,61)),group([64]),group([2,3,4,5,6,34,35,32,61,63,65,66,67,68])]).astype('f')


def frame(number, index, data, masks, *, emphasis=1.0):
    """Two reps at 30 Hz. The caller owns fresh position and normal arrays."""
    if number not in ('06','09','11'):
        raise ValueError('No secondary motion for this movement')
    if not 1.0 <= emphasis <= 1.4:
        raise ValueError("Emphasis outside preview range")
    extra = emphasis-1.
    press = number=='11'
    alternate = number=='06'
    floor = 0 if alternate else -.3517
    phase = 2*np.pi*index/90
    lift = .5-.5*np.cos(phase+.28*np.sin(phase*.5)*np.sin(phase))
    # Slight anticipation before the lift and a delayed recovery.
    effort = .5-.5*np.cos(phase+.44-.38*(1-np.cos(phase)))
    breath = .5+.5*np.cos(phase+.82+.14*np.sin(.5*phase))
    side = np.sin(phase*.5)
    up = .5-.5*np.cos(phase-.58)
    spine = np.array([0,1.066+floor,-.056],dtype='f')
    neck = np.array([0,1.534+floor,-.012],dtype='f')
    pitch = .34*breath if press else (1.75 if alternate else 1.42)*(1-effort)
    yaw = -3.2*side if alternate else .45*np.sin(phase*.5-.27)
    roll = .65*side if alternate else .21*np.sin(phase*.5)
    rot = Rotation.from_euler('xyz',[pitch,yaw,roll],degrees=True).as_matrix().astype('f')
    head = Rotation.from_euler('xyz',[
        (.9 if press else 2.3)*up-pitch*.52,-yaw*.75+.45*np.sin(phase*.5-.52),-.76*roll
    ],degrees=True).as_matrix().astype('f')
    rise = np.array([0,.004*breath+.002*effort,0],dtype='f')
    anchor = spine+rot@(neck-spine)+rise
    # Blend the extra chest motion out towards the neck. Keep the original head trajectory.
    forward = (.002 if press else .010)*(1-effort)
    lift_delta = .007*breath+.002*effort
    boost = extra*np.array([-.006*side if alternate else 0.,lift_delta,forward],dtype='f')
    offsets=[]
    for sign in (-1,1):
        active = (.5+sign*.5*side) if alternate else 1.
        if press:
            offsets.append(np.array([0,.0015*breath,.001],dtype='f'))
        else:
            offsets.append(np.array([sign*.0015*breath,.007*active*effort,
                                     .009*active*lift+.003*breath],dtype='f'))
    offsets=[v*emphasis+boost for v in offsets]
    for j,(p,n) in enumerate(data[:9]):
        if j in (2,3,4):
            continue
        if j>=5:
            p[:]=(p-spine)@rot.T+spine+rise+offsets[int(j>=7)]
            n[:]=n@rot.T
            continue
        l,r,h,b=masks[j].T
        arm=np.minimum(l+r,1)
        y=p[:,1]-floor
        front=smooth((p[:,2]+.143)/.106) if not alternate else 1.
        trunk=smooth((y-1.065)/.28)*front
        # Keep the backrest contact patch and waistband in place.
        blend=arm+(1-arm)*trunk
        face=smooth((y-1.488)/.135)*(1-arm)*np.minimum(1,h*2+smooth((y-1.54)/.10))
        blend+=face*(1-blend)
        q=(p-spine)@rot.T+spine+rise
        q+=(q-anchor)@(head.T-np.eye(3,dtype='f'))*face[:,None]
        delta=(q-p)*blend[:,None]+l[:,None]*offsets[0]+r[:,None]*offsets[1]
        delta+=((1-arm)*trunk*(1-face))[:,None]*boost
        chest=emphasis*b*smooth((y-1.11)/.14)*smooth((1.55-y)/.17)*breath
        delta[:,0]+=p[:,0]*.021*chest
        delta[:,2]+=.006*chest*smooth((p[:,2]+.035)/.116)
        p+=delta
        v=n@rot.T
        v+=(v@head.T-v)*face[:,None]
        n+=(v-n)*blend[:,None]
        n/=np.maximum(1e-9,np.linalg.norm(n,axis=1)[:,None])
