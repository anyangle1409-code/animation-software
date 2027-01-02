"""Apply the approved preview style to the twelve private Review 02 caches."""
import numpy as np
from scipy.spatial.transform import Rotation
from .secondary_motion import frame,smooth
from .review_tempo import samples,interpolate

EXERCISES = tuple(f'{i:02}' for i in range(1,13))
PRESSES = ('11','12')
ALTERNATING = ('06','07')
BARE = ('01','03')
LOWER = {'01':(.439,.247,26), '02':(.421,.238,26), '03':(.095,.272,53)}


def schedule(number):
    if number not in EXERCISES:
        raise ValueError('Unknown review clip')
    if number in PRESSES:
        return samples('11')
    if number in LOWER:
        return samples('01')
    return samples('09')


def add_motion(number, index, sample, parts, masks):
    if number in PRESSES+ALTERNATING+('09','10'):
        style = '11' if number in PRESSES else '06' if number in ALTERNATING else '09'
        frame(style,index,parts,masks,emphasis=1.35)
        return
    # In a hinge or squat, work in the moving chest frame, using the same
    # pelvis trajectory as the lower body builder. Anchor below the waist.
    lower = number in LOWER
    phase = index * (2*np.pi/90)
    effort = .5-.5*np.cos(phase-.4)
    breath = .5+.5*np.cos(phase+.72+.13*np.sin(phase/2))
    if lower:
        breath=1-breath
    drop,back,angle=LOWER.get(number,(0,0,0))
    t=.5-.5*np.cos(sample*np.pi/40)
    base=Rotation.from_euler('x', angle*t, degrees=True).as_matrix().astype('f')
    centre=np.array([0.,.912-drop*t**1.68,.0156-back*t],dtype='f')
    if number=='04':
        centre[1]+=.064*smooth(sample/34)
    spine=centre+base@np.array([0,.166,-.045],dtype='f')
    nod=.6 if lower else 1.1
    tilt=Rotation.from_euler('xyz',[nod*(1-effort),.44*np.sin(phase*.5),.18*np.cos(phase*.5)],degrees=True).as_matrix().astype('f')
    rot=base@tilt@base.T
    rise=base@np.array([0,.006*breath+.002*effort,.003*breath],dtype='f')
    shoulder=base@np.array([0,.004*effort,.004*effort],dtype='f')
    for j,(p,n) in enumerate(parts[:9]):
        if j in (2,3,4):
            continue
        moved=(p-spine)@rot.T+spine+rise
        if j>=5:
            p[:]=moved+shoulder
            n[:]=n@rot.T
            continue
        l,r,h,b=masks[j].T
        arm=np.minimum(1,l+r)
        local=(p-centre)@base
        trunk=smooth((local[:,1]-.17)/.235)*np.clip(b+h,0,1)
        # Keep the lower mesh and the clothing boundary unchanged.
        blend=arm+(1-arm)*trunk
        chest=breath*b*smooth((local[:,1]-.20)/.13)*smooth((.63-local[:,1])/.165)
        p+=(moved-p)*blend[:,None]+arm[:,None]*shoulder
        p+=chest[:,None]*(local[:,0,None]*.023*base[:,0]+.007*smooth((local[:,2]+.04)/.12)[:,None]*base[:,2])
        n+=(n@rot.T-n)*blend[:,None]
        n/=np.maximum(1e-9,np.linalg.norm(n,axis=1)[:,None])


def evaluate(number,index,read,split,masks):
    time=schedule(number)[index%90]
    buf=interpolate(read,time,number in PRESSES).copy()
    parts=split(buf)
    if number in ALTERNATING:
        rest=split(read(0))
        pick=(rest[0][0,:,0]>0)==(index%180>=90)
        parts[0][:,pick]=rest[0][:,pick]
        k=7 if index%180>=90 else 5
        for j in (k,k+1):
            parts[j][:]=rest[j]
    add_motion(number,index,time,parts,masks)
    return buf
