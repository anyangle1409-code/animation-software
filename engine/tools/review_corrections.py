"""Review 02 corrections for the V12 private preview caches. See REVIEW_02.md."""
import json,sys
from pathlib import Path
from types import SimpleNamespace
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from build_seated_press import read_frame

if __name__ != '__main__':
    raise ImportError('Run this trial as a command from the private cache root')

meta=json.loads(Path('hammer/layout.json').read_text())
counts=[m['count'] for m in meta['meshes']]
if counts[:2]!=[50584,46809]:
    raise ValueError('V12 body layout required')
F=[np.fromfile(f'hammer/idx{i}','<u4').reshape(-1,3) for i in range(9)]
def load(i,folder):
    return read_frame(Path(folder)/f'frame{i}',meta['meshes'])

def read_rig():
    raw=Path('press/source.glb').read_bytes()
    n=int.from_bytes(raw[12:16],'little')
    doc=json.loads(raw[20:20+n])
    def attr(i,width):
        a=doc['accessors'][i]
        v=doc['bufferViews'][a['bufferView']]
        if a['componentType']!=5126 or 'byteStride' in v:
            raise ValueError('Packed float input required')
        off=28+n+v.get('byteOffset',0)+a.get('byteOffset',0)
        return np.frombuffer(raw,'<f4',a['count']*width,off).reshape(-1,width)
    skin=doc['skins'][0]
    bind=np.linalg.inv(attr(skin['inverseBindMatrices'],16).reshape(-1,4,4).transpose(0,2,1))
    pos=doc['meshes'][0]['primitives'][0]['attributes']['POSITION']
    return SimpleNamespace(bind=bind,bones=skin['joints'],p=attr(pos,3))

from hgpt_engine.seated_press import smooth
from hgpt_engine.reference_fit import normals
from scipy.sparse import coo_matrix,diags
from scipy.spatial.transform import Rotation
rig=read_rig()
base=load(0,'hammer')[0][0].astype(float)
_,first,inv=np.unique(base,axis=0,return_inverse=True,return_index=True)
inv=inv.ravel()
faces=inv[F[0]]
edges=np.vstack([faces[:,[i,(i+1)%3]] for i in range(3)])
a=coo_matrix((np.ones(len(edges)),edges.T),shape=(len(first),)*2).tocsr()
a=a+a.T
a=diags(1/np.maximum(1,a.sum(1).A1))@a
x,y,z=base[first].T
def wm(folder,i):
 return np.fromfile(f'{folder}/world{i}').reshape(-1,4,4).transpose(0,2,1)
w=wm('hammer',40)
def filtermesh(part,q,mask,steps,alpha=.5):
 ids=np.where(mask>0)[0]
 b=a[ids]
 weight=mask[ids,None]*alpha
 for it in range(steps):
  q[ids]+=(b@q-q[ids])*weight
 n=normals(q,faces)
 sel=(mask>0)[inv]
 part[0,sel]=q[inv[sel]]
 t=np.minimum(1,mask[inv[sel]]*6)[:,None]
 v=part[1,sel]*(1-t)+n[inv[sel]]*t
 part[1,sel]=v/np.maximum(np.linalg.norm(v,axis=1)[:,None],1e-12)
def knees(part,num,i):
 q=part[0,first].astype(float)
 t=.5-.5*np.cos(i*np.pi/40)
 mask=smooth((y-.164)/.134)*smooth((.737-y)/.102)
 if num in ('01','02'): mask*=smooth((.696-y)/.065)
 sided=num in ('09','10','11','12')
 for sign,k in [(-1,73),(1,77)]:
  if sided:
   from hgpt_engine.seated_press import ChairPose
   pose=ChairPose(w[[73,77],:3,3],w[[74,78],:3,3],[-.0327065,-.03270661])
   j=(sign+1)//2
   h=w[k,:3,3]+[0,pose.shift,0]
   knee=w[k+1,:3,3]+np.r_[0,pose.step[j]]
   ankle=w[k+2,:3,3]+np.r_[0,pose.step[j]]
  else:
   from hgpt_engine.lower_trial import pose
   settings={'01':(.439,.247,26,.065),'02':(.421,.238,26,.065),'03':(.095,.272,53,.021)}
   _,new,delta=pose(w,t,*settings[num]);knee=new[(sign+1)//2];h=w[k,:3,3]+delta;ankle=w[k+2,:3,3]
  ids=(mask>0)&(sign*x>0)
  X,Y,Z=x[ids],y[ids],z[ids]
  u=Y-.508
  # Smooth two segment directions through the kneecap.
  hi=np.arctan2(h[2]-knee[2],h[1]-knee[1])
  lo=np.arctan2(knee[2]-ankle[2],knee[1]-ankle[1])
  beta=lo-hi
  L=.052+.017*abs(beta)
  r=L/np.tan(max(.0001,beta/2))
  a=(hi+lo)*.5-beta*.5*np.clip(u/L,-1,1)
  cy=knee[1]+L*np.cos(hi)+r*(np.sin(hi)-np.sin(a))
  cz=knee[2]+L*np.sin(hi)+r*(np.cos(a)-np.cos(hi))
  extra=u-np.clip(u,-L,L)
  cy+=np.cos(a)*extra;cz+=np.sin(a)*extra
  ts=[.16,.26,.38,.455,.5,.54,.60,.67,.735]
  dx=sign*X-np.interp(Y,ts,[.175,.172,.163,.164,.156,.14,.131,.127,.124])
  dz=Z-np.interp(Y,ts,[-.066,-.068,-.072,-.066,-.052,-.036,-.023,-.012,-.009])
  dz*=np.interp(Y,ts,[1,1,.96,.88,.94,1,.99,1,1])
  dz-=smooth((-dz-.01)/.06)*np.minimum(0,r-.087)*.8
  dz+=.020*np.exp(-(u/.058)**2)*smooth((dz-.005)/.045)*min(1,beta/1.35)
  cx=knee[0]+np.where(u>0,(h[0]-knee[0])*u/.404,(knee[0]-ankle[0])*u/.419)
  new=np.stack([cx+sign*dx,cy-np.sin(a)*dz,cz+np.cos(a)*dz],axis=1)
  strength=.67 if sided else .63*smooth(t/.8)
  q[ids]+=(new-q[ids])*mask[ids,None]*strength*smooth((Y[:,None]-.315)/.134)
 filtermesh(part,q,mask,39,.6)
def opened():
 p=load(40,'hammer')[0][0].astype(float)
 for k,s in [(11,-1),(40,1)]:
  orig=rig.bind[rig.bones.index(k)]
  hand=w[k]
  ids=(s*base[:,0]>.237)&(base[:,1]<1.018)&(base[:,1]>.666)
  pos=(rig.p[ids]-orig[:3,3])@orig[:3,:3]@hand[:3,:3].T
  end=w[k,:3,3]
  fwd=end-w[k-3,:3,3];fwd/=np.linalg.norm(fwd)
  middle=rig.bind[rig.bones.index(k+6),:3,3]
  aim=hand[:3,:3]@orig[:3,:3].T@(middle-orig[:3,3]);aim/=np.linalg.norm(aim)
  turn=Rotation.from_quat(np.r_[np.cross(aim,fwd),1+aim@fwd])
  new=turn.apply(pos)+end
  blend=smooth(((p[ids]-end)@fwd+.065)/.084)
  p[ids]+=(new-p[ids])*blend[:,None]
 return p
def relax(part,num,i):
 t=.5-.5*np.cos(i*np.pi/40)
 q=part[0,first].astype(float)
 h=w[[73,77],:3,3].mean(0)
 drop,retreat,lean=(.439,.247,26) if num=='01' else (.095,.272,53)
 hand=opened()[first]
 new=Rotation.from_euler('x',lean*t,degrees=True).apply(hand-h)+h+[0,-drop*t**1.68,-retreat*t]
 mask=smooth((1.002-y)/.069)*(abs(x)>.237)*(y>.665)
 q+=(new-q)*mask[:,None]
 filtermesh(part,q,mask,2,.15)
def calf(raw,i):
 from hgpt_engine.lower_trial import pitch
 # Raise the heel around the forefoot and leave the toe end down.
 t=smooth(min(1,i/34))
 angle=.56*t
 origin=np.array([0,-.0327066,.086])
 def foot(p):
  return origin+pitch(p-origin,angle)
 move=foot(w[[75],:3,3])[0]-w[75,:3,3]
 start=load(0,'hammer')
 offsets=np.cumsum([0]+counts)*6
 for j,(p,n) in enumerate(start):
  p=p.astype(float)
  blend=smooth((p[:,1]-.129)/.135)[:,None]
  q=foot(p)
  q+=(p-q)*smooth((p[:,2]-.051)/.059)[:,None]
  q=q+(p+move-q)*blend
  if j in [3,4]:
   q[:,1]+=p[:,1].min()-q[:,1].min()
  if j in [0,3,4]:
   n=n+normals(q,F[j])-normals(p,F[j])
   n/=np.maximum(1e-12,np.linalg.norm(n,axis=1)[:,None])
  dest=raw[offsets[j]:offsets[j+1]].reshape(2,-1,3)
  dest[0]=q;dest[1]=n

def arms(part,raw,num,i):
 src={'06':'w5','08':'batch/prone','09':'rev/grad'}[num]
 wa=wm(src,i)
 q=part[0,first].astype(float)
 active=np.zeros(len(x))
 for sign,k,d in [(-1,7,87),(1,36,90)]:
  origin=wa[k+1,:3,3]
  end=wa[k+4,:3,3]
  axis=end-origin;axis/=np.linalg.norm(axis)
  lat=wa[d,:3,2]
  normal=np.cross(axis,lat);normal/=np.linalg.norm(normal)
  lat=np.cross(normal,axis)
  ids=(x*sign>np.where(y<.99,.236,.194))&(y<1.26)&(y>.68)
  v=q[ids]-origin
  u=v@axis
  dist=np.linalg.norm(v,axis=1)
  grasp=np.linalg.norm(q[ids]-wa[d,:3,3],axis=1)
  if num in ('06','08'):
   axes=np.stack([lat,normal]).T
   grid=np.arange(.125,.321,.025)
   centers=[]
   for t in grid:
    ring=v[(abs(u-t)<.014)&(y[ids]<1.09)]@axes
    centers.append((np.percentile(ring,97,axis=0)+np.percentile(ring,3,axis=0))/2)
   offset=np.stack([np.interp(u,grid,s) for s in np.array(centers).T],axis=1)
   blend=smooth((u-.115)/.081)*smooth((grasp-.059)/.047)
   v-=.84*(offset@axes.T)*blend[:,None]
   active[ids]=smooth((u-.085)/.092)*smooth((grasp-.059)/.064)
   if num=='08':
    active[ids]=np.maximum(active[ids],smooth((.204-dist)/.09)*smooth((1.227-y[ids])/.046))
   q[ids]=origin+v
  else:
   t=.5-.5*np.cos(np.pi*i/40)
   yaw=sign*np.deg2rad(16)*np.sin(np.pi*t)
   share=smooth((1.215-y[ids])/.156)
   q[ids]=origin+Rotation.from_rotvec((yaw*share)[:,None]*[0,1,0]).apply(v)
   active[ids]=smooth((1.225-y[ids])/.055)*smooth((grasp-.081)/.048)
   r=Rotation.from_rotvec(np.array([0,yaw,0]))
   part[1,first[ids]]=Rotation.from_rotvec((yaw*share)[:,None]*[0,1,0]).apply(part[1,first[ids]])
   for j in ([5,6] if sign<0 else [7,8]):
    off=sum(counts[:j])*6
    db=raw[off:off+6*counts[j]].reshape(2,-1,3)
    db[0]=origin+r.apply(db[0]-origin)
    db[1]=r.apply(db[1])
 if num=='09':
  other=load(i,src)[0]
  other[0]=q[inv]
  other[1]=part[1,first][inv]
  filtermesh(other,q,active,3,.34)
  body=np.fromfile(f'batch/10/frame{i}','<f4')
  shift=w[[73,77],1,3].mean()-.56
  arm=(base[:,1]>.68)&(abs(base[:,0])>np.where(base[:,1]<.99,.236,.194))
  other[0,:,1]-=shift
  body[:6*counts[0]].reshape(2,-1,3)[:,arm]=other[:,arm]
  body[sum(counts[:5])*6:sum(counts)*6]=raw[sum(counts[:5])*6:]
  for j in range(5,9):
   off=sum(counts[:j])*6
   body[off:off+3*counts[j]].reshape(-1,3)[:,1]-=shift
  return body
 filtermesh(part,q,active,49 if num=='08' else 9,.46)
 return raw

def save(num,i):
 src='batch/'+{'06':'../w5','08':'prone','09':'../rev/grad'}.get(num,num)
 raw=np.fromfile(f'{src}/frame{i}','<f4')
 if num=="04":calf(raw,i)
 part=raw[:6*counts[0]].reshape(2,-1,3)
 if num in ('06','08','09'):
  raw=arms(part,raw,num,i)
  part=raw[:6*counts[0]].reshape(2,-1,3)
 if num in ('01','02','03','09' ,'10','11','12'):
  knees(part,num,i)
 if num in ('01','03'):relax(part,num,i)
 out=Path(sys.argv[1])/num;out.mkdir(exist_ok=True,parents=True)
 with (out/f'frame{i}').open('xb') as f:raw.tofile(f)
if __name__=='__main__':
 for num in sys.argv[2].split(','):
  for i in list(map(int,sys.argv[3:])) or range(80 if num in ("11","12") else 41):save(num,i)
