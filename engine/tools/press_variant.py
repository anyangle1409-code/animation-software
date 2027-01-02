"""Offline recipe for a bilateral dumbbell press. Python, NumPy and SciPy."""
import json
from pathlib import Path
import struct
import sys
import numpy as np
from scipy.spatial.transform import Rotation


def yaw(degrees):
    return Rotation.from_euler('y', degrees[:,None], degrees=True).as_matrix()


def pivot(point, rotation):
    m = np.tile(np.eye(4), (len(point), 1, 1))
    m[:, :3, :3] = rotation
    m[:, :3, 3] = point - (rotation @ point[..., None])[..., 0]
    return m


def arm(world, names, recipe):
    """Transform one chain. The hand and equipment share exactly one rigid motion."""
    upper, fore, hand, load = (names[k] for k in ('upper', 'fore', 'hand', 'load'))
    shoulder, elbow, wrist = (world[k][:,:3,3] for k in (upper,fore,hand))
    lift = wrist[:,1] - wrist[:,1].min()
    if lift.max() < .01:
        raise ValueError('Expected a moving press')
    t = lift/lift.max()
    t = t*t*(3-2*t)
    sign = np.sign(np.mean(shoulder[:,0]-elbow[:,0]))
    if not sign:
        raise ValueError('Ambiguous arm side')
    start, end = recipe['elbow_yaw_deg']
    angle = sign*(start+(end-start)*t)
    move = pivot(shoulder, yaw(angle))
    axis = world[load][:,:3,2]
    if np.max(np.abs(axis[:,1])) > .05:
        raise ValueError('Expected level local Z handles')
    heading = np.rad2deg(np.arctan2(axis[:,0], -axis[:,2]))
    turn = (heading - sign*recipe['handle_from_forward_deg'] - angle + 180)%360-180
    if np.max(abs(turn)) > 95:
        raise ValueError('Check handle axes and equipment pairing')
    # Swing the forearm onto the new wrist path, then distribute the remaining
    # axial twist from elbow to hand. All rotations preserve segment lengths.
    unit = wrist-elbow
    unit /= np.linalg.norm(unit,axis=1)[:,None]
    rotation = yaw(turn)
    dest = (rotation @ unit[...,None])[...,0]
    cross = np.cross(unit,dest)
    swing = Rotation.from_quat(np.c_[cross,1+(unit*dest).sum(1)]).as_matrix()
    twist = Rotation.from_matrix(rotation @ swing.transpose(0,2,1)).as_rotvec()
    result = {upper:move @ world[upper]}
    for node, fraction in [(fore,0.), *names['twists']]:
        partial = Rotation.from_rotvec(twist*fraction).as_matrix() @ swing
        result[node] = move @ pivot(elbow,partial) @ world[node]
    full = move @ pivot(elbow,rotation)
    for node in (hand,load):
        result[node] = full @ world[node]
    helper = names['helper']
    result[helper] = pivot(shoulder,yaw(angle*recipe['helper_share'])) @ world[helper]
    return result


def build(raw, recipe):
    magic, version, size, length, tag = struct.unpack_from('<4sIII4s', raw)
    if (magic,version,size,tag) != (b'glTF',2,len(raw),b'JSON'):
        raise ValueError('Expected a GLB 2.0 source')
    doc = json.loads(raw[20:20+length])
    size,tag = struct.unpack_from('<I4s',raw,20+length)
    buf = bytearray(raw[28+length:])
    if tag != b'BIN\0' or size != len(buf) or len(doc['animations']) != 1:
        raise ValueError('Expected a single packed clip')
    anim = doc['animations'][0]
    nodes = doc['nodes']
    parents = {child:i for i,node in enumerate(nodes) for child in node.get('children',[])}
    ids = {node['name']:i for i,node in enumerate(nodes)}
    def array(index):
        acc = doc['accessors'][index]
        view = doc['bufferViews'][acc['bufferView']]
        if acc['componentType'] != 5126 or 'byteStride' in view or 'sparse' in acc:
            raise ValueError('Expected packed float tracks')
        width = {'SCALAR':1,'VEC3':3,'VEC4':4}[acc['type']]
        return np.frombuffer(buf,'<f4',acc['count']*width,
                             view.get('byteOffset',0)+acc.get('byteOffset',0)).reshape(-1,width)
    # Independent face, eye and helper tracks can have their own sample rates.
    needed = set()
    for side in recipe['arms']:
        names = [v for k,v in side.items() if k != 'twists']+[k for k,_ in side['twists']]
        for name in names:
            node = ids[name]
            while node is not None and node not in needed:
                needed.add(node)
                node = parents.get(node)
    tracks = {}
    times = None
    for c in anim['channels']:
        target = c['target']
        if target['path'] == 'weights' or target['node'] not in needed:
            continue
        sampler = anim['samplers'][c['sampler']]
        t = array(sampler['input'])
        data = array(sampler['output'])
        if len(t)==2 and len(data)==2 and np.array_equal(data[0],data[1]):
            tracks[target["node"],target["path"]] = data[0].astype(float)
            continue
        if times is None:
            times = t
        if not np.array_equal(times,t) or len(data) != len(t) or target['path']=='scale':
            raise ValueError('Expected synchronous, rigid tracks')
        tracks[target['node'],target['path']] = data
    world = {}
    def evaluate(i):
        if i in world:
            return world[i]
        node = nodes[i]
        if 'matrix' in node or not np.allclose(node.get('scale',[1,1,1]),1):
            raise ValueError('Expected rigid TRS chain')
        local = np.tile(np.eye(4),(len(times),1,1))
        q = tracks.get((i,'rotation'),node.get('rotation',[0,0,0,1]))
        local[:,:3,:3] = Rotation.from_quat(q).as_matrix()
        local[:,:3,3] = tracks.get((i,'translation'),node.get('translation',[0,0,0]))
        world[i] = evaluate(parents[i]) @ local if i in parents else local
        return world[i]
    changes = {}
    for side in recipe['arms']:
        chain = {k:ids[v] for k,v in side.items() if k != 'twists'}
        for i in chain.values():
            evaluate(i)
        chain['twists'] = [(ids[name],fraction) for name,fraction in side['twists']]
        for i,_ in chain['twists']:
            evaluate(i)
        if parents[chain['hand']] != chain['fore'] or parents[chain['upper']] != parents[chain['helper']]:
            raise ValueError('Unexpected skeleton layout')
        changes.update(arm(world,chain,recipe))
    for i,m in changes.items():
        parent = parents.get(i)
        if parent is not None:
            m = np.linalg.inv(changes.get(parent,world[parent])) @ m
        q = Rotation.from_matrix(m[:,:3,:3]).as_quat()
        for k in range(1,len(q)):
            if q[k] @ q[k-1] < 0:
                q[k] *= -1
        tracks[i,'rotation'][:] = q
        if (i,'translation') in tracks:
            tracks[i,'translation'][:] = m[:,:3,3]
        elif not np.allclose(m[:,:3,3],nodes[i]['translation'],atol=1e-6):
            raise ValueError('Missing translation track')
    anim['name'] = recipe['name']
    doc['asset'].setdefault('extras',{}).update(title=recipe['name'],status='DRAFT')
    meta = json.dumps(doc,separators=(',',':')).encode()
    meta += b' '*(-len(meta)%4)
    return (struct.pack('<4sIII4s',b'glTF',2,28+len(meta)+len(buf),len(meta),b'JSON')+
            meta+struct.pack('<I4s',len(buf),b'BIN\0')+buf)


if __name__ == '__main__':
    source, recipe, destination = map(Path,sys.argv[1:])
    result = build(source.read_bytes(),json.loads(recipe.read_text()))
    with destination.open('xb') as out:
        out.write(result)
