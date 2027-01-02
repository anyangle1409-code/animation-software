"""Local render-to-loop compiler. Python 3.9+, FFmpeg with libx264 and FFprobe."""
import argparse, base64, hashlib, json, math, re, statistics
import subprocess, tempfile
from pathlib import Path

PROFILES = {'compact': (432,720,24), 'detail': (600,1000,19)}
FPS = 30


def run(tool,*args):
    return subprocess.run([tool,'-v','error','-nostdin',*args] if tool=='ffmpeg'
                          else [tool,'-v','error',*args],check=True,stdout=subprocess.PIPE).stdout


def probe(path):
    streams=json.loads(run('ffprobe','-show_streams','-of','json',str(path)))['streams']
    stream=next(s for s in streams if s['codec_type']=='video')
    if stream['avg_frame_rate']!='30/1' or stream['r_frame_rate']!='30/1':
        raise ValueError(f'{path.name} needs constant 30 fps')
    frames=int(stream['nb_frames'])
    if not 30<=frames<=900 or abs(float(stream['duration'])*FPS-frames)>.01:
        raise ValueError('Expected a complete cycle between 1 and 30 seconds')
    return stream,frames,len(streams)


def motion(raw,frames):
    # Compare motion across the join with typical high-motion steps in the clip.
    size=54*90
    if len(raw)!=frames*size:
        raise ValueError('Unexpected decoded frame count')
    slices=[raw[i:i+size] for i in range(0,len(raw),size)]
    def step(a,b):
        return math.sqrt(sum((x-y)**2 for x,y in zip(a,b))/size)
    steps=[step(a,b) for a,b in zip(slices,slices[1:])]
    seam=step(slices[-1],slices[0])
    p95=statistics.quantiles(steps,n=20)[-1]
    if p95<.15:
        raise ValueError('No meaningful motion detected')
    if seam>max(1.5,1.25*p95):
        raise ValueError(f'Loop jump {seam:.2f} above threshold, inspect cut')
    return dict(joinRms=round(seam,3),p95StepRms=round(p95,3))


def encode(src,dest,profile):
    w,h,crf=PROFILES[profile]
    _,n,_=probe(src)
    # No interpolation, fades, repeated endpoints, captions, sound or extra streams.
    vf=f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0x0a0a0a,setsar=1'
    run('ffmpeg','-threads','2','-i',str(src),'-map','0:v:0','-an','-sn','-dn',
        '-map_metadata','-1','-map_chapters','-1','-vf',vf,'-c:v','libx264',
        '-threads','3','-preset','fast','-crf',str(crf),'-profile:v','high',
        '-pix_fmt','yuv420p','-g','60','-movflags','+faststart',str(dest))
    stream,frames,count=probe(dest)
    if (stream['codec_name'],stream['pix_fmt'],stream['width'],stream['height'],frames,count)!=('h264','yuv420p',w,h,n,1):
        raise ValueError('Export format or frame count mismatch')
    data=dest.read_bytes()
    if not 0<data.find(b'moov')<data.find(b'mdat'):
        raise ValueError('Expected fast-start MP4')
    raw=run('ffmpeg','-threads','2','-stream_loop','2','-i',str(dest),'-vf',
            'scale=54:90,format=gray','-f','rawvideo','-')
    size=n*54*90
    if raw[:size]*3 != raw:
        raise ValueError('Three decoded loops differed')
    return dict(file=dest.name,width=w,height=h,frames=n,fps=FPS,seconds=n/FPS,
                bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),
                **motion(raw[:size],n))


def sources(folder):
    if (folder/'catalog.json').is_file():
        items=json.loads((folder/'catalog.json').read_text(encoding='utf-8-sig'))
    else:
        items=[dict(id=f.stem,title=f.stem.replace('_',' ').title(),source=f.name)
               for f in sorted(folder.glob('*.mp4'))]
    if not items:
        raise ValueError('Add completed MP4 renders to the input folder')
    seen=set()
    for item in items:
        key=item['id']
        if not re.fullmatch('[a-zA-Z0-9_-]{1,80}',key) or key.lower() in seen:
            raise ValueError('Use unique letter, number, dash or underscore IDs')
        seen.add(key.lower())
        name=item['source']
        if '/' in name or chr(92) in name or not name.lower().endswith('.mp4'):
            raise ValueError('Source must be an MP4 filename')
        if not (folder/name).is_file() or not item['title'].strip():
            raise ValueError(f'Missing source or title for {key}')
    return items


def build(folder,out,profiles):
    if out.exists():
        raise FileExistsError(f'Choose a new destination. {out} exists')
    items=sources(folder)
    out.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as td:
        root=Path(td)/'output'
        for profile in profiles:
            target=root/profile
            target.mkdir(parents=True)
            results=[]
            for item in items:
                key=item['id']
                result=encode(folder/item['source'],target/(key+'.mp4'),profile)
                print(profile,key,result['bytes'],result['joinRms'],result['p95StepRms'],flush=True)
                results.append(dict(id=key,title=item['title'],**result))
            manifest=dict(schema=1,status='draft',profile=profile,loop=True,muted=True,clips=results)
            (target/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')
        write_studio(root,profiles)
        root.rename(out)


def write_studio(root,profiles):
    template=Path(__file__).with_name('studio.html').read_text(encoding='utf8')
    packed={}
    for profile in profiles:
        folder=root/profile
        manifest=json.loads((folder/'manifest.json').read_text(encoding='utf8'))
        packed[profile]=dict(manifest=manifest,media=[
            base64.b64encode((folder/clip['file']).read_bytes()).decode()
            for clip in manifest['clips']])
    payload=json.dumps(packed,separators=(',',':')).replace('<',r'\u003c')
    (root/'LoopStudio.html').write_text(template.replace('/*CATALOG*/',payload),encoding='utf8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('new_output',type=Path)
    parser.add_argument('--profile',choices=list(PROFILES)+['both'],default='both')
    args=parser.parse_args()
    build(args.folder.resolve(),args.new_output.resolve(),
          list(PROFILES) if args.profile=='both' else [args.profile])
