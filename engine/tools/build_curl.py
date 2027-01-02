"""Offline bilateral curl from the private Raise Trial05 arms-down buffers."""
from pathlib import Path
import sys,json,shutil
import numpy as np
from scipy.spatial.transform import Rotation
from scipy.sparse import coo_matrix,diags
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from hgpt_engine.reference_fit import normals
from hgpt_engine.seated_press import smooth,ramp


def phase(i):
    return .5-.5*np.cos(np.pi*(i%80)/40)


def rot(axis,angle):
    return Rotation.from_rotvec(np.asarray(angle)[...,None]*axis).as_matrix()


def chain(c,side,t):
    tilt=np.deg2rad(c['axis_tilt_degrees'])
    hinge=np.array([-np.cos(tilt),-side*np.sin(tilt),0.])
    bend=np.deg2rad(np.interp(t,[0,1],c['bend_degrees']))
    roll=-side*np.deg2rad(np.interp(smooth(t/.72),[0,1],c['roll_degrees']))
    return hinge,bend,roll


def basis(direction, handle):
    along = direction / np.linalg.norm(direction)
    normal = np.cross(along, handle)
    if np.linalg.norm(normal) < 1e-6:
        raise ValueError('Degenerate grip reference')
    normal /= np.linalg.norm(normal)
    return np.column_stack([along, np.cross(normal, along), normal])


def calibrate(forearm, grasp, handle, hinge):
    # Calibrate once in the unbent frame. Forearm roll then carries the grasp.
    neutral = basis(np.cross(hinge,[0,0,-1]), np.array([0.,0.,1.]))
    rest = basis(forearm, np.array([0.,0.,1.]))
    return neutral @ rest.T, rest @ basis(grasp,handle).T


def build(src,c,out,selected):
    sizes=[m['n'] for m in json.loads((src/'scene.json').read_text())['meshes']]
    if len(sizes)!=9 or sizes[:2]!=[50584,46809]:
        raise ValueError('Check trial topology')
    raw=np.fromfile(src/'grip/frame0','<f4')
    offsets=np.cumsum([0]+sizes)*6
    def split(buf):
        return [buf[a:b].reshape(2,-1,3) for a,b in zip(offsets,offsets[1:])]
    base=split(raw)
    w=np.fromfile(src/'world0','<f8').reshape(-1,4,4).transpose(0,2,1)
    out.mkdir()
    for i in range(9):
        shutil.copy(src/f'idx{i}',out)
    (out/'layout.json').write_text(json.dumps(dict(frames=160,fps=20,meshes=[dict(count=n) for n in sizes])))
    p,first,inv=np.unique(base[0][0].astype(float),axis=0,return_index=True,return_inverse=True)
    inv=inv.ravel()
    f=inv[np.fromfile(src/'idx0','<u4').reshape(-1,3)]
    edges=np.vstack([f[:,[i,(i+1)%3]] for i in range(3)])
    a=coo_matrix((np.ones(len(edges)),edges.T),shape=(len(p),)*2).tocsr()
    a=a+a.T
    a=diags(1/np.maximum(1,a.sum(1).A1))@a
    n0=normals(p,f)
    for i in selected or range(41):
        buf=raw.copy()
        parts=split(buf)
        q=p.copy()
        ws=w.copy()
        for side,k,d,m in c['arms']:
            elbow=w[k+1,:3,3]
            axis=w[k+4,:3,3]-elbow
            axis/=np.linalg.norm(axis)
            hinge,bend,roll=chain(c,side,phase(i))
            origin=w[k+4,:3,3]-elbow
            align,grip=calibrate(axis,w[d,:3,3]-w[k+4,:3,3],w[d,:3,2],hinge)
            R=rot(hinge,bend)@align@rot(axis,roll)
            wrist=R@origin
            C=R@grip@R.T
            correction=Rotation.from_matrix(C)
            for j in [*range(k+1,k+24),d,d+1,d+2]:
                fraction={k+1:0,k+2:.25,k+3:.68}.get(j,1)
                r=rot(hinge,bend)@align@rot(axis,roll*fraction)
                ws[j,:3,:3]=r@w[j,:3,:3]
                ws[j,:3,3]=elbow+r@(w[j,:3,3]-elbow)
                if fraction==1:
                    ws[j,:3,:3]=C@ws[j,:3,:3]
                    ws[j,:3,3]=elbow+wrist+C@(ws[j,:3,3]-elbow-wrist)
            for j in (m,m+1):
                parts[j][0]=(base[j][0].astype(float)-elbow)@R.T@C.T+elbow+wrist-C@wrist
                parts[j][1]=base[j][1]@R.T@C.T
            ids=np.flatnonzero((side*p[:,0]>np.where(p[:,1]<.99,.241,.196))&(p[:,1]<1.265)&(p[:,1]>.65))
            v=p[ids]-elbow
            v=Rotation.from_rotvec((roll*smooth((v@axis-.014)/.204))[:,None]*axis).apply(v)
            blend=smooth(((p[ids]-elbow)@axis+.051)/.142)
            v=Rotation.from_rotvec(blend[:,None]*Rotation.from_matrix(align).as_rotvec()).apply(v)
            up=np.cross(hinge,[0,0,1])
            y=v@up
            z=v[:,2]
            phi=np.degrees(np.arctan2(abs(z),y))
            u=np.where(z>0,ramp(phi,14,166),ramp(phi,30,150))
            u*=smooth((1.225-p[ids,1])/.043)
            u+= (1-u)*smooth((1.04-p[ids,1])/.06)
            bent=Rotation.from_rotvec((u*bend)[:,None]*hinge).apply(v)
            share=smooth((.145-np.linalg.norm(p[ids]-w[d,:3,3],axis=1))/.064)
            q[ids]=elbow+wrist+Rotation.from_rotvec(share[:,None]*correction.as_rotvec()).apply(bent-wrist)
            weight=smooth((.114-np.linalg.norm(v,axis=1))/.073)*smooth((1.226-p[ids,1])/.038)
            b=a[ids]
            cuff=smooth((.306-(p[ids]-elbow)@axis)/.05)*smooth((np.linalg.norm(p[ids]-w[d,:3,3],axis=1)-.081)/.026)*smooth(((p[ids]-elbow)@axis-.116)/.095)
            for _ in range(12):
                q[ids]+=(b@q-q[ids])*(cuff*.48)[:,None]
            for _ in range(12):
                q[ids]+=(b@q-q[ids])*(weight*.44*phase(i))[:,None]
        normal=base[0][1]+(normals(q,f)-n0)[inv]
        parts[0][0]=q[inv]
        parts[0][1]=normal/np.maximum(1e-12,np.linalg.norm(normal,axis=1)[:,None])
        buf.tofile(out/f'frame{i}')
        ws.transpose(0,2,1).astype('<f8').tofile(out/f'world{i}')
    if not selected:
        for i in range(41,160):
            for prefix in ['frame','world']:
                shutil.copyfile(out/f'{prefix}{min(i%80,80-i%80)}',out/f'{prefix}{i}')


if __name__=='__main__':
    src,recipe,out,*indices=sys.argv[1:]
    build(Path(src),json.loads(Path(recipe).read_text()),Path(out),list(map(int,indices)))
