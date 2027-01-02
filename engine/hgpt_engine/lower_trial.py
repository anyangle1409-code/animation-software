"""Y-up lower body trials for the V12 arms-up curl cache. Metres."""
import numpy as np
from .seated_press import smooth,ramp


def pitch(v,a):
    c,s=np.cos(a),np.sin(a)
    x,y,z=v.T
    return np.column_stack((x,y*c-z*s,z*c+y*s))


def solve(h,k,a,shift,spread):
    """Intersect thigh and shin spheres in a prescribed knee tracking plane."""
    target=h+shift
    x=k[0]+np.sign(k[0])*spread
    thigh=(k-h)@(k-h)-(x-h[0])**2
    shin=(k-a)@(k-a)-(x-a[0])**2
    line=target[1:]-a[1:]
    dist=np.linalg.norm(line)
    up=line/dist
    y=(shin-thigh+dist**2)/(2*dist)
    if shin-y*y < -1e-10:
        raise ValueError('Unreachable leg')
    front=np.array([-up[1],up[0]])
    return np.r_[x,a[1:]+up*y+front*np.sqrt(max(0,shin-y*y))]


def pose(w,t,drop,retreat,lean,spread):
    hips=w[[73,77],:3,3]
    knees=w[[74,78],:3,3]
    feet=w[[75,79],:3,3]
    shift=np.array([0.,-drop*t**1.68,-retreat*t])
    moved=np.stack([solve(h,k,a,shift,spread*t**1.5) for h,k,a in zip(hips,knees,feet)])
    if t==0:moved=knees.copy()
    def angle(v):
        return np.arctan2(v[:,2],v[:,1])
    thigh=angle(hips+shift-moved)-angle(hips-knees)
    shin=angle(moved-feet)-angle(knees-feet)
    torso=np.deg2rad(lean*t)
    pivot=hips.mean(0)
    def apply(p):
        x,y,z=p.T
        side=smooth((x+.05)/.1)
        def pair(v):
            return v[0]+side*(v[1]-v[0])
        def point(arr):
            return np.stack([pair(v) for v in arr.T],axis=1)
        k=point(knees)
        dest=point(moved)
        h=point(hips)
        ta,sa=pair(thigh),pair(shin)
        phi=np.degrees(np.arctan2(abs(z-h[:,2]),y-h[:,1]))
        g=np.where(z>h[:,2],ramp(phi,13,167),ramp(phi,25,155))
        top=h+shift+pitch(p-h,torso+(ta-torso)*g)
        top[:,0]+=(dest[:,0]-k[:,0])*smooth((h[:,1]-y)/.40)
        r=p-k
        theta=np.degrees(np.arctan2(abs(r[:,2]),r[:,1]))
        u=np.where(r[:,2]<0,ramp(theta,14,166),ramp(theta,32,148))
        lower=dest+pitch(r,ta+(sa-ta)*u)
        chord=pitch(r,ta)*(1-u[:,None])+pitch(r,sa)*u[:,None]
        lower+=(dest+chord-lower)*smooth((r[:,2]+.035)/.10)[:,None]*.43
        lower[:,0]-=(dest[:,0]-k[:,0])*smooth((k[:,1]-y)/.415)
        lower=p+(lower-p)*smooth((y-.116)/.118)[:,None]
        q=lower+(top-lower)*smooth((y-.675)/.080)[:,None]
        rigid=pivot+shift+pitch(p-pivot,torso)
        upper=smooth((y-1.012)/.14)
        q+=(rigid-q)*upper[:,None]
        neck=np.array([0,1.524,-.029])
        q+=pitch(pitch(p-neck,-torso*.62)-(p-neck),torso)*smooth((y-1.47)/.129)[:,None]
        return q
    return apply,moved,shift
