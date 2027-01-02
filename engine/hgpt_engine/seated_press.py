"""Draft conversion for a centred upright Y-up rig pressing two free weights."""
import numpy as np


def smooth(v):
    t = np.clip(v, 0, 1)
    return t*t*(3-2*t)


def ramp(angle, lo, hi):
    # Round only the ends of a linear angular map to keep the crease monotonic.
    t = np.clip((angle-lo)/(hi-lo), 0, 1)
    r = .08
    return np.where(t < r, t*t/(2*r),
                    np.where(t>1-r, 1-r-(1-t)**2/(2*r), t-r/2))/(1-r)


class ChairPose:
    def __init__(self, hips, knees, soles, height=.56):
        self.hips, self.knees = np.asarray(hips,float), np.asarray(knees,float)
        self.soles = np.asarray(soles,float)
        if self.hips.shape!=(2,3) or self.knees.shape!=(2,3) or self.soles.shape!=(2,):
            raise ValueError('Expected two leg chains and sole levels')
        if not np.isfinite(np.r_[self.hips.ravel(),self.knees.ravel(),self.soles,height]).all():
            raise ValueError('Nonfinite rig')
        if not self.hips[0,0]<0<self.hips[1,0]:
            raise ValueError('Expected negative then positive X')
        self.shift = height-self.hips[:,1].mean()
        self.h = self.hips[:,1:]
        self.k = self.knees[:,1:]
        delta = self.k-self.h
        self.hk = np.linalg.norm(delta,axis=1)
        y = delta[:,0]-self.soles-self.shift
        if np.any(np.abs(y)>=self.hk):
            raise ValueError('Unreachable floor')
        z = np.sqrt(self.hk**2-y*y)
        self.turn = np.arctan2(y,z)-np.arctan2(delta[:,0],delta[:,1])
        if np.any((self.turn<1.1)|(self.turn>1.78)):
            raise ValueError('Outside upright seated press range')
        self.step = np.column_stack([-self.soles,z-delta[:,1]])

    def apply(self, points):
        p = np.asarray(points,float)
        out = p.copy()
        out[:,1] += self.shift
        idx = np.flatnonzero(p[:,1] < self.h[:,0].max()+.29)
        if not len(idx):
            return out
        x,y,z = p[idx].T
        w = smooth((x+.05)/.1)
        def mix(v):
            return v[0]+w*(v[1]-v[0])
        hy,hz,ky,kz = (mix(v) for v in [*self.h.T,*self.k.T])
        turn = mix(self.turn)
        def bend(cy,cz,angle):
            c,s = np.cos(angle),np.sin(angle)
            return np.array([cy+(y-cy)*c+(z-cz)*s,
                             cz-(y-cy)*s+(z-cz)*c])
        phi = np.degrees(np.arctan2(abs(z-hz),y-hy))
        a = turn*np.where(z>hz,ramp(phi,21,163),ramp(phi,31,151))
        hip = bend(hy,hz,a)
        hip[0] += self.shift
        half = (.088+.088*smooth((kz-z+.04)/.15))
        b = turn*ramp(y-ky,-half,half)
        knee = bend(ky,kz,b)
        t = b/turn
        chord = (1-t)*np.array([y,z])+t*bend(ky,kz,turn)
        knee += (chord-knee)*smooth((z-kz+.065)/.115)*.68
        knee += np.array([mix(v) for v in self.step.T])
        share = smooth(((y-ky)/(hy-ky)-.45)/.12)
        out[idx,1:] = (share*hip+(1-share)*knee).T
        return out

    def skeleton(self, standing, legs):
        """World matrices in row-major array form, acting on column vectors."""
        out = np.array(standing,float,copy=True)
        out[:,1,3] += self.shift
        for i,(thigh,shin,foot,toe,helper) in enumerate(legs):
            angle=self.turn[i]
            c,s=np.cos(angle),np.sin(angle)
            rot=np.array([[1.,0,0],[0,c,s],[0,-s,c]])
            out[thigh,:3,:3]=rot@standing[thigh,:3,:3]
            group=[shin,foot,toe]
            out[group,1:3,3]=standing[group,1:3,3]+self.step[i]
            out[helper,:3,3]=self.apply(standing[[helper],:3,3])[0]
            if not np.allclose(out[thigh,:3,3]+rot@(standing[shin,:3,3]-standing[thigh,:3,3]),
                               out[shin,:3,3],atol=1e-6):
                raise ValueError('This recipe needs stationary hips and legs')
        return out
