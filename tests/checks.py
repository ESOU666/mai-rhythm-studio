"""Independent luma, note-position and audio comparisons for offline tests."""
from functools import lru_cache
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import imageio_ffmpeg
import numpy as np
import skia as sk

from studio.audio import write_audio
from studio.numerals import WIDTH, numbers
from studio.produce import new_path, MIX_GAIN
from studio.simai import fields, read_text
from studio.video import rate


def audio(path,idx):
    b=subprocess.check_output([imageio_ffmpeg.get_ffmpeg_exe(),"-v","error","-xerror","-nostdin","-i",str(path),
                               "-map",f"0:a:{idx}","-ac","2","-ar","48000","-f","f32le","pipe:1"])
    return np.frombuffer(b,dtype="<f4").reshape(-1,2)


def save_hits(project,seconds,output,pcm=None):
    """Write the same pre-limiter hit stem used by the video mixer."""
    target=new_path(output)
    with TemporaryDirectory(dir=target.parent) as temp:
        tmp=Path(temp)
        if pcm is None:
            pcm=tmp/"sound.wav"
            write_audio(pcm,project.tl,project.tl.film_start,seconds,"mix",
                        project.samples,project.hit_volume*MIX_GAIN,project.export_speed)
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),"-v","error","-nostdin","-n","-i",
                        str(pcm),"-c:a","flac",str(tmp/"hits.flac")],check=True)
        (tmp/"hits.flac").rename(target)
    return target


def find(root,keys,optional=()):
    wanted=set(keys)
    allowed=wanted.union(optional)
    found={}
    root=Path(root)
    for txt in sorted(list(root.glob("*/maidata.txt"))+list(root.glob("Songs/*/maidata.txt"))):
        key=fields(read_text(txt)).get("shortid","").zfill(6)
        if key not in allowed:continue
        if key in found:
            raise ValueError(f"找到两份 {key}，请指定每首歌只保留一份的目录")
        found[key]=txt.parent
    missing=wanted-set(found)
    if missing:raise ValueError(f"缺少歌曲目录 {sorted(missing)}")
    return found


def model(tl,t,*,reference_clock=False):
    # Historical screenshots start counting at the first numbered segment.
    origin=tl.segment_origin if reference_clock else tl.origin
    n,pos,d=tl.segment(t)
    fraction=f"{pos}/{d}" if n and t<tl.end else ""
    i=tl.chart.tempo_index(t)
    cd=float(rate(tl.chart.changes[i+1]-t)) if i+1<len(tl.chart.changes) else 0.
    return (round(1000*min(max(t-origin,0),tl.end-origin)),n,fraction,
            float(rate(tl.current(t)[1])),cd)


RADII=np.arange(49,221)
OFFSETS=np.arange(-24,25,3)
SPOKES=np.exp(1j*(np.arange(8)*np.pi/4-3*np.pi/8))
# A wide, zero-mean annulus finds coloured rings as well as single TAPs.
DIST=np.hypot(OFFSETS[:,None],np.arange(-26,27)[None,:])
TEMPLATE=np.exp(-((DIST-18.25)/4.4)**4)
TEMPLATE-=TEMPLATE.mean()
TEMPLATE/=TEMPLATE[TEMPLATE>0].sum()
KERNEL=np.fft.rfft(TEMPLATE,n=288,axis=1).conj()
RADIAL=np.arange(0,28.1,.25)
ANGLES=np.exp(1j*np.arange(32)*np.pi/16)[:,None]


def sample(frames,i,pos):
    center=(frames.shape[-1]-1)/2
    x,y=pos.real+center,pos.imag+center
    u,v=x.astype(int),y.astype(int)
    a,b=x-u,y-v
    return (frames[i,v,u]*(1-a)*(1-b)+frames[i,v+1,u]*(1-a)*b+
            frames[i,v,u+1]*a*(1-b)+frames[i,v+1,u+1]*a*b)


def measure(frames,items,zoom=1.):
    local,pad,ms,old=np.array(items,dtype=float).T
    i=local.astype(int)[:,None,None]
    z=SPOKES[pad.astype(int)-1]
    strip=z[:,None,None]*(np.arange(253)[None,None,:]+1j*OFFSETS[None,:,None])
    # Keep the fitted radii in reference pixels across presentation layouts.
    light=sample(frames,i,strip*zoom)
    spectrum=np.fft.rfft(light,n=288,axis=2)
    score=np.fft.irfft((spectrum*KERNEL).sum(1),n=288,axis=1)[:,RADII-26]
    # Allow a wide range of positions relative to the earlier measured
    # radius, limiting mistaken matches with adjacent notes on a spoke.
    candidates=np.abs(RADII-old[:,None])<56.
    row=np.arange(len(score))
    p=np.clip(np.argmax(np.where(candidates,score,-np.inf),axis=1),1,len(RADII)-2)
    left,center,right=[score[row,p+d] for d in (-1,0,1)]
    r=RADII[p]+np.clip(.5*(right-left)/np.maximum(2*center-left-right,.01),-.5,.5)
    position=(r*z)[:,None,None]+ANGLES*RADIAL
    profile=sample(frames,i,position*zoom).mean(1)
    return np.column_stack([ms/1000,old,r,center,profile])


REGIONS=[(856,452,56),(1098,588,52),(1090,718,54),(18,844,30)]
STRIP=288
DIGITS="0123456789"
CLOCK_CELLS=[(0,60000),(2,10000),(3,1000),(5,100),(6,10),(7,1)]


@lru_cache(maxsize=256)
def templates(x,baseline,size,alphabet):
    """Use only the visual alphabet and the subpixel origin of each cell."""
    ix,iy=round(x),baseline-round(size*.80)
    w=round(x+size*WIDTH)-ix
    h=baseline-iy+round(size*.055)
    patterns=[]
    for char in alphabet:
        surface=sk.Surface(w,h)
        c=surface.getCanvas()
        c.clear(sk.ColorBLACK)
        numbers(c,x-ix,baseline-iy,char,size,0xffffff,"left",None,255)
        patterns.append(surface.makeImageSnapshot().toarray()[:,:,0].astype("f").ravel()/255.)
    chars=np.array(patterns)
    return ix,iy,w,h,chars/np.linalg.norm(chars,axis=1,keepdims=True)


def read(images):
    seg,equiv,change,clock=np.split(images,np.cumsum([r[2] for r in REGIONS[:-1]]),axis=1)
    n=len(images)
    low=1.
    def letter(frames,x,y,size,alphabet=DIGITS,skip_lower=0):
        nonlocal low
        ix,iy,w,h,font=templates(round(x,5),y,size,alphabet)
        data=frames[:,iy:iy+h,ix:ix+w].reshape(len(frames),-1).astype('f')
        # Dark blue and purple progress backgrounds are below this threshold.
        pix=np.clip((data-65.)/148.,0.,1.)
        scores=(pix@font.T)/np.maximum(1.,np.linalg.norm(pix,axis=1,keepdims=True))
        visible=np.count_nonzero(pix[:,skip_lower*w:]>.48,axis=1)>6
        found=np.argmax(scores,axis=1)
        if visible.any():
            low=min(low,float(np.max(scores[visible],axis=1).min()))
        return np.where(visible,np.array(list(alphabet))[found],"")
    moment=np.zeros(n,dtype=int)
    for i,mul in CLOCK_CELLS:
        moment+=letter(clock,5+WIDTH*25*i,24,25).astype(int)*mul
    segment=np.zeros(n,dtype=int)
    widths=np.zeros(n,dtype=int)
    for i in range(3):
        digits=letter(seg,8+i*50*WIDTH,48,50,skip_lower=30)
        valid=digits!=""
        segment[valid]=segment[valid]*10+digits[valid].astype(int)
        widths[valid]+=1
    division=np.full(n,"",dtype="<U8")
    for width in (1,2,3):
        valid=widths==width
        if not valid.any():continue
        frame=seg[valid]
        start=20+width*50*WIDTH
        for j in range(7):
            division[valid]=np.char.add(division[valid],letter(frame,start+31*WIDTH*j,35,31,DIGITS+'/'))
    def decimal(frame,right,baseline):
        value=np.zeros(len(frame),dtype=int)
        for col in (5,4,3,1):
            ch=letter(frame,right-col*50*WIDTH,baseline,50,DIGITS+'-')
            mask=(ch!='') & (ch!='-')
            value[mask]=10*value[mask]+ch[mask].astype(int)
        return value/10
    bpm=decimal(equiv,282,42)
    # The "--.-" placeholder is set four pixels higher than numeric values.
    # A real last digit always has ink below the horizontal dash.
    active=(change[:,39:51,230:259]>145).sum(axis=(1,2))>8
    seconds=np.zeros(n)
    if active.any():
        seconds[active]=decimal(change[active],259,49)
    return list(zip(moment.tolist(),segment.tolist(),division.tolist(),bpm.tolist(),seconds.tolist())),low
