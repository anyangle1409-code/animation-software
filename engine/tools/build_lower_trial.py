"""Generate 41 unique poses for a four-second preview, using the private hammer cache."""
import sys,json,shutil
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from build_seated_press import read_frame
from hgpt_engine.lower_trial import pose,pitch,smooth
from hgpt_engine.reference_fit import normals
src,dest=map(Path,sys.argv[1:3])
meta=json.loads((src/'layout.json').read_text())
F=[np.fromfile(src/f'idx{i}','<u4').reshape(-1,3) for i in range(9)]
w=np.fromfile(src/'world40').reshape(-1,4,4).transpose(0,2,1)
settings={'01':(.439,.247,26,.065),'02':(.421,.238,26,.065),'03':(.095,.272,53,.021),'04':(0,0,0,0)}
for num in sys.argv[3].split(','):
 out=dest/num
 out.mkdir(parents=True)
 size=5 if num in ['01','03'] else 9
 for j in range(size):
  shutil.copy(src/f'idx{j}',out)
 (out/'layout.json').write_text(json.dumps(dict(frames=41,fps=20,meshes=meta['meshes'][:size])))
 base=read_frame(src/('frame0' if num=='04' else 'frame40'),meta['meshes'])[:size]
 norm=[normals(m[0].astype(float),f) for m,f in zip(base[:3],F)]
 for i in range(41):
  t=.5-.5*np.cos(i*np.pi/40)
  apply,k,shift=pose(w,t,*settings[num])
  dest=[]
  for j,(p,n) in enumerate(base):
   p=p.astype(float);n=n.astype(float)
   if num=='04':
    a=.35*t
    pivot=np.array([0,-.033,.091])
    move=pitch(w[[75],:3,3]-pivot,a)[0]+pivot-w[75,:3,3]
    move[2]=.056*t
    foot=pitch(p-pivot,a)+pivot
    foot[:,2]+=.056*t-(pitch(w[[75],:3,3]-pivot,a)[0]+pivot-w[75,:3,3])[2]
    foot[:,1]+=smooth((p[:,2]-.061)/.099)*(.017*t)
    q=foot+(p+move-foot)*smooth((p[:,1]-.125)/.115)[:,None]
    if j in (3,4):n=pitch(n,a)
   elif j in (3,4):q=p.copy()
   elif j>=5:
    h=w[[73,77],:3,3].mean(0)
    angle=np.deg2rad(settings[num][2]*t)
    q=h+shift+pitch(p-h,angle);n=pitch(n,angle)
   else:q=apply(p)
   if j<3:
    n+=normals(q,F[j])-norm[j]
    n/=np.maximum(1e-12,np.linalg.norm(n,axis=1,keepdims=True))
   dest.extend([q,n])
  with open(out/f'frame{i}','wb') as f:
   for m in dest:m.astype('<f4').tofile(f)
  if num!='04': print(num,i,k.round(4).tolist(),flush=True)
