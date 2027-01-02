"""Procedural, unbranded review bench. World coordinates in metres, Y up."""
import numpy as np
from .seated_press import smooth

MATERIALS = {
    'pad': [.044,.052,.065,1],
    'edge': [.095,.108,.12,1],
    'steel': [.095,.116,.137,1],
    'feet': [.022,.026,.03,1],
    'pin': [.10,.46,.44,1],
    'bolt': [.33,.37,.39,1],
}


def box(center, size, radius):
    half = np.array(size)/2
    inner = half-radius
    if inner.min()<=0:
        raise ValueError('Fillet too large')
    positions, normals, triangles = [],[],[]
    for axis in range(3):
        u,v = (axis+1)%3,(axis+2)%3
        def line(j):
            a = inner[j]+radius*np.array([0,.28,.58,1])
            mid = np.linspace(-inner[j],inner[j],34)[1:-1] if j==1 and inner[j]>.37 else []
            return np.r_[-a[::-1],mid,a]
        a,b = line(u),line(v)
        for sign in [-1,1]:
            for i,x in enumerate(a):
                for j,y in enumerate(b):
                    q = np.zeros(3)
                    q[axis],q[u],q[v] = sign*half[axis],x,y
                    base = np.clip(q,-inner,inner)
                    n = (q-base)/np.linalg.norm(q-base)
                    k = len(positions)
                    positions.append(center+base+radius*n)
                    normals.append(n)
                    if i and j:
                        t = k-len(b)
                        for f in [[t-1,k-1,k],[t-1,k,t]]:
                            triangles.append(f if sign>0 else f[::-1])
    return np.array(positions),np.array(normals),np.array(triangles,dtype=np.uint32)


class Bench:
    def __init__(self,config):
        c=self.c=config
        self.parts=[]
        def add(material,center,size,r=.004):
            self.parts.append((material,*box(center,size,r)))
        h,z=c['seat_height'],c['back_front']
        top,low,depth=c['back_top'],c['back_bottom'],c['pad_depth']
        add('pad',[0,(top+low)/2,z-depth/2],[c['back_width'],top-low,depth],.018)
        add('edge',[0,(top+low)/2,z-depth-.002],[c['back_width']-.012,top-low-.012,.012],.005)
        end=c['seat_front']
        add('pad',[0,h-.032,(end-.135)/2],[.327,.064,end+.135],.018)
        add('edge',[0,h-.066,(end-.135)/2],[.318,.012,end+.124],.005)
        add('steel',[0,.079,-.103],[.076,.077,.666])
        add('steel',[0,(h+.02)/2,.134],[.071,h-.14,.071])
        add('steel',[0,(h+.02)/2,-.142],[.072,h-.14,.072])
        add('steel',[0,h-.094,-.01],[.082,.046,.427])
        add('steel',[0,.73,z-depth-.042],[.07,.847,.065])
        add('steel',[0,.317,-.193],[.086,.098,.129])
        for zp in [-.38,.193]:
            add('steel',[0,.037,zp],[.493,.061,.07])
            for x in [-.234,.234]:
                add('feet',[x,.038,zp],[.07,.076,.083],.009)
        for sign in [-1,1]:
            for zp in [-.142,.134]:
                add('bolt',[sign*.039,.134,zp],[.011,.023,.023],.005)
            add('bolt',[sign*.047,.314,-.189],[.014,.033,.033],.006)
        add('pin',[.069,.309,-.236],[.054,.028,.028],.008)

    def contact(self,points):
        c=self.c
        z=c['back_front']
        x,y,d = points.T
        inside=(abs(x)<c['back_width']/2+.005)&(y>.89)&(y<c['back_top'])
        nearest=d[inside].min()
        shift=z+c['pad_clearance']-nearest
        if shift<0 or shift>c['max_compression']:
            raise ValueError(f'Back outside compression range: {shift} m')
        return shift

    def geometry(self,shift):
        c=self.c
        for i,(material,p,n,f) in enumerate(self.parts):
            if not i:
                p=p.copy()
                p[:,2]-=shift*smooth((p[:,1]-.70)/.19)*smooth((p[:,2]-c['back_front']+.06)/.04)
            yield material,p,n,f
