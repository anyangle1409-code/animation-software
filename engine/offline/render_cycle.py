"""Offline rig-to-frame adapter. Input is read-only. No per-character fixes."""
import ctypes as ct
import io
import os
from pathlib import Path
import sys

import numpy as np
from scipy.sparse import csr_matrix
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from hgpt_engine.movement_lab import Rig, pose


class Character(Rig):
    def array(self,index):
        a=self.doc['accessors'][index]
        if a['type']!='VEC2':
            return super().array(index)
        view=self.doc['bufferViews'][a['bufferView']]
        if 'sparse' in a or view['buffer']!=0:
            raise ValueError('Expected embedded UVs')
        dtype=np.dtype({5121:'u1',5123:'<u2',5126:'<f4'}[a['componentType']])
        size=dtype.itemsize*2
        stride=view.get('byteStride',size)
        off=a.get('byteOffset',0)
        if off+(a['count']-1)*stride+size>view['byteLength']:
            raise ValueError('Invalid UV data')
        uv=np.ndarray((a['count'],2),dtype,self.data,view.get('byteOffset',0)+off,(stride,dtype.itemsize))
        if a.get('normalized'):
            uv=uv.astype('f')/np.iinfo(dtype).max
        return uv

    def texture(self,index):
        image=self.doc['images'][self.doc['textures'][index]['source']]
        view=self.doc['bufferViews'][image['bufferView']]
        offset=view.get('byteOffset',0)
        with Image.open(io.BytesIO(self.data[offset:offset+view['byteLength']])) as source:
            if max(source.size)>8192:
                raise ValueError('Texture exceeds 8192 pixels')
            return np.ascontiguousarray(source.convert('RGB'),dtype='u1')


def operator(field,joints,weights,bones,point):
    n=len(field)
    ids=joints.astype('i')[:,:,None]*4+np.arange(4)
    values=weights[:,:,None]*np.column_stack([field,np.full(n,point,'f')])[:,None,:]
    m=csr_matrix((values.astype('f').ravel(),ids.ravel(),np.arange(n+1)*16),shape=(n,bones*4))
    m.eliminate_zeros()
    return m


def geometry(r):
    textures={None:np.full((1,1,3),255,'u1')}
    for node in r.meshes:
        n=r.doc['nodes'][node]
        m=r.doc['meshes'][n['mesh']]
        if any(n.get('weights',m.get('weights',[]))):
            raise ValueError('Active default morphs require a mapped profile')
        for pr in m['primitives']:
            attrs=pr['attributes']
            if pr.get('mode',4)!=4 or 'JOINTS_1' in attrs:
                raise ValueError('Expected indexed triangles and four influences')
            p,normal,j,w=[r.array(attrs[k]) for k in ('POSITION','NORMAL','JOINTS_0','WEIGHTS_0')]
            faces=np.ascontiguousarray(r.array(pr['indices']),dtype='u4').ravel()
            if (not len(p) or not len(faces) or len(faces)%3 or faces.max()>=len(p)
                or p.shape!=(len(p),3) or normal.shape!=p.shape or j.shape!=(len(p),4)
                or j.dtype.kind!='u' or j.max()>=len(r.ids) or w.shape!=j.shape
                or not all(np.isfinite(v).all() for v in (p,normal,w))
                or (w<0).any() or np.max(abs(w.sum(1)-1))>.005):
                raise ValueError('Check triangle indices, geometry and skin weights')
            material=r.doc['materials'][pr['material']] if 'material' in pr else {}
            if material.get('alphaMode','OPAQUE')!='OPAQUE':
                raise ValueError('Transparent materials need a supported shader')
            mat=material.get('pbrMetallicRoughness',{})
            tex=mat.get('baseColorTexture',{})
            key=tex.get('index')
            uv=np.zeros((len(p),2),'f')
            if key is not None:
                if key not in textures:
                    textures[key]=r.texture(key)
                uv=r.array(attrs['TEXCOORD_'+str(tex.get('texCoord',0))])
                if uv.shape!=(len(p),2) or not np.isfinite(uv).all():
                    raise ValueError('Invalid UVs')
            color=np.array(mat.get('baseColorFactor',[1]*4)[:3],dtype='f')
            if color.shape!=(3,) or not np.isfinite(color).all() or (color<0).any():
                raise ValueError('Invalid colour')
            ops=[operator(field,j,w,len(r.ids),value) for field,value in [(p,1),(normal,0)]]
            yield faces,textures[key],color**(1/2.2),uv,ops


def matrices(r,values):
    d,p=pose(r,**values)
    if not np.isfinite(p).all() or not np.isfinite(d).all():
        raise ValueError('Invalid pose')
    for name in ('foot_l','foot_r','toe_l','toe_r'):
        k=r.index[name]
        if np.linalg.norm(p[k]-r.p[k])>1e-5:
            raise ValueError('Planted foot moved')
    return np.concatenate([d,p[...,None]-d@r.p[...,None]],axis=2).transpose(0,2,1).reshape(-1,3).astype('f')


class Renderer:
    def __init__(self,r):
        path=Path(__file__).with_name('raster.dll' if os.name=='nt' else 'raster.so')
        self.draw=ct.CDLL(str(path)).draw
        i,b=ct.c_int,ct.c_void_p
        self.draw.argtypes=[i,i,b,b,i,b,b,i,i,b,b]
        self.draw.restype=None
        self.parts=list(geometry(r))
        if not self.parts:
            raise ValueError('No body meshes')
        view=np.array([1.,.095,1.])
        view/=np.linalg.norm(view)
        right=np.array([1.,0.,-1.])/np.sqrt(2)
        self.camera=np.array([right,np.cross(right,view),view],dtype='f').T

    def fit(self,poses):
        lo=np.full(2,np.inf)
        hi=-lo.copy()
        for mat in poses:
            for *_,ops in self.parts:
                xy=(ops[0]@mat)@self.camera[:,:2]
                lo=np.minimum(lo,xy.min(0))
                hi=np.maximum(hi,xy.max(0))
        if not np.isfinite([lo,hi]).all() or min(hi-lo)<.001:
            raise ValueError('Invalid camera bounds')
        self.centre=(lo+hi)*.5
        self.span=max((hi-lo)/[.6,1])/.91

    def render(self,mat):
        width,height=900,1500
        image=np.full((height,width,3),10,dtype='u1')
        depth=np.full((height,width),-np.inf,dtype='f')
        for faces,tex,color,uv,ops in self.parts:
            v=np.empty((len(uv),8),dtype='f')
            v[:,:3]=(ops[0]@mat)@self.camera
            v[:,:2]=(v[:,:2]-self.centre)*(height/self.span)+[width/2,height/2]
            v[:,3:6]=ops[1]@mat
            v[:,6:]=uv
            if not np.isfinite(v).all() or (v[:,:2]<0).any() or (v[:,:2]>[width,height]).any():
                raise ValueError('Invalid or clipped pose')
            self.draw(width,height,image.ctypes.data,depth.ctypes.data,len(faces)//3,
                      faces.ctypes.data,v.ctypes.data,tex.shape[1],tex.shape[0],
                      tex.ctypes.data,color.ctypes.data)
        return image
