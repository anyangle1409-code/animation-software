"""Pack the unchanged source and alternate arm curves for the first-party player."""
import json
import struct
import sys
from pathlib import Path
from press_variant import build

KEY = 'HGPT_press_transfer'


def unpack(data):
    length = int.from_bytes(data[12:16], 'little')
    return json.loads(data[20:20+length]), data[28+length:]


def pack(data, recipe):
    doc, base = unpack(data)
    if KEY in doc.get('extensions',{}):
        raise ValueError('Expected the original press')
    variant, updated = unpack(build(data,recipe))
    binary = bytearray(base)
    clip = doc['animations'][0]
    nodes = {v.get('name'):i for i,v in enumerate(doc['nodes'])}
    chains = [[nodes[side[k]] for k in ('upper','fore','hand')] for side in recipe['arms']]
    body = next(i for i,v in enumerate(doc['nodes']) if 'mesh' in v)
    curves = []
    for channel in clip['channels']:
        sampler = clip['samplers'][channel['sampler']]
        idx = sampler['output']
        a = doc['accessors'][idx]
        target = channel['target']
        if target['path'] == 'weights' or 'bufferView' not in a:
            continue
        view = doc['bufferViews'][a['bufferView']]
        start = view.get('byteOffset',0)+a.get('byteOffset',0)
        width = {'SCALAR':1,'VEC3':3,'VEC4':4}[a['type']]
        end = start + a['count']*width*4
        if base[start:end] == updated[start:end]:
            continue
        if target['path'] not in ('rotation','translation') or a['componentType']!=5126:
            raise ValueError('Unexpected change outside the rigid tracks')
        binary.extend(bytes(-len(binary)%4))
        view_id = len(doc['bufferViews'])
        doc['bufferViews'].append(dict(buffer=0,byteOffset=len(binary),byteLength=end-start))
        binary.extend(updated[start:end])
        curves.append(dict(**target,accessor=len(doc['accessors'])))
        doc['accessors'].append(dict(bufferView=view_id,count=a['count'],type=a['type'],componentType=5126))
    if not curves:
        raise ValueError('Recipe produced no changes')
    doc.setdefault('extensions',{})[KEY]=dict(version=1,chains=chains,body=body,curves=curves)
    for key in ('extensionsUsed','extensionsRequired'):
        doc.setdefault(key,[]).append(KEY)
    doc['asset']['extras']=variant['asset']['extras']
    doc['buffers'][0]['byteLength']=len(binary)
    meta=json.dumps(doc,separators=(',',':')).encode()
    meta+=b' '*(-len(meta)%4)
    return (struct.pack('<4sIII4s',b'glTF',2,28+len(meta)+len(binary),len(meta),b'JSON')
            +meta+struct.pack('<I4s',len(binary),b'BIN\0')+binary)


if __name__=='__main__':
    source, config, dest = map(Path,sys.argv[1:])
    result=pack(source.read_bytes(),json.loads(config.read_text()))
    with dest.open('xb') as f:
        f.write(result)
