"""Check preservation of independently timed tracks on a supplied private press."""
import json
import struct
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from export_press_playback import pack, unpack, KEY


def check(source, recipe):
    doc, binary = unpack(source.read_bytes())
    buf = bytearray(binary)
    anim = doc['animations'][0]
    # A detached synthetic lid bone tests the transport of a short blink-like
    # signal. This does not simulate facial geometry or claim a visual blink.
    node = len(doc['nodes'])
    doc['nodes'].append({'name':'test_lid'})
    doc['scenes'][0]['nodes'].append(node)

    def accessor(values, kind):
        data = np.asarray(values,dtype='<f4').tobytes()
        doc['bufferViews'].append(dict(buffer=0,byteOffset=len(buf),byteLength=len(data)))
        buf.extend(data)
        doc['accessors'].append(dict(bufferView=len(doc['bufferViews'])-1,
                                     componentType=5126,type=kind,count=len(values)))
        return len(doc['accessors'])-1
    times = accessor([0,.22,.28,.41],'SCALAR')
    values = accessor([[0,0,0],[0,0,0],[0,-.005,0],[0,0,0]],'VEC3')
    anim['channels'].append(dict(sampler=len(anim['samplers']),target=dict(node=node,path='translation')))
    anim['samplers'].append(dict(input=times,output=values,interpolation='LINEAR'))
    doc['buffers'][0]['byteLength']=len(buf)
    meta=json.dumps(doc).encode()
    meta+=b' '*(-len(meta)%4)
    raw=(struct.pack('<4sIII4s',b'glTF',2,28+len(meta)+len(buf),len(meta),b'JSON')+
         meta+struct.pack('<I4s',len(buf),b'BIN\0')+buf)
    config=json.loads(recipe.read_text())
    packed=pack(raw,config)
    result, data=unpack(packed)
    assert result['animations']==doc['animations']
    assert data[:len(buf)]==buf
    assert all(c['node']!=node and c['path']!='weights' for c in result['extensions'][KEY]['curves'])
    try:
        pack(packed,config)
    except ValueError:
        return
    raise AssertionError('A second transfer should be rejected')


if __name__=='__main__':
    check(*map(Path,sys.argv[1:]))
    print('Source animation, original binary and independent lid track preserved')
