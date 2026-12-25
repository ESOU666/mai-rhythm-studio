"""Sampled hits for every mode, with an optional metrical bed for bare charts."""
from functools import lru_cache
import math
import wave
import numpy as np
from .effects import write_hits, audio_blocks

SR = 48000
TAU = 2*math.pi


def hz(midi):
    return 440*2**((midi-69)/12)


@lru_cache(maxsize=160)
def voice(kind, pitch=0):
    lengths = {"kick":.32, "hat":.07, "snare":.17, "bass":.46, "bell":1.22, "ready":.12}
    t = np.arange(int(SR*lengths[kind]))/SR
    rng = np.random.default_rng(3325+pitch)
    noise = rng.uniform(-1.,1.,len(t))
    bright = noise-np.roll(noise,1)
    f = hz(pitch) if pitch else 940.
    def ring(freq,decay,partial=1):
        return np.sin(TAU*freq*t*partial)*np.exp(-t*decay)
    if kind=="kick":
        x=np.sin(TAU*(47*t+2.2*(1-np.exp(-61*t))))*np.exp(-14*t)
    elif kind=="hat":
        x=bright*np.exp(-100*t)
    elif kind=="snare":
        x=.52*ring(190,34)+.63*noise*np.exp(-31*t)+.24*bright*np.exp(-22*t)
    elif kind=="bass":
        x=.68*ring(f,7)+.29*ring(f,8,2)+.16*ring(f,10,3)
    elif kind=="bell":
        x=.55*ring(f,4)+.26*ring(f,7,2.002)+.17*ring(f,5,.999)+.06*ring(f,8,5.03)
    elif kind=="ready":
        x=.38*ring(f,43)+.17*ring(f,70,2)
    else:
        raise ValueError(f"未知伴奏 {kind}")
    fade = .00035 if kind=="ready" else .003
    env = np.minimum(np.minimum(1.,t/fade), (lengths[kind]-t)/.01)
    return (x*env).astype("float32")


def cues(tl, mode):
    c=tl.chart
    # The original rhythm bed is optional and never substitutes for a supplied track.
    if mode=="study":
        song = tl.info["id"]
        prog = {"11612":[38,34,41,36,38,34,36,33], "11537":[45,41,38,40,45,43,41,40],
                "11662":[36,32,34,31,36,39,34,32]}.get(song,[38,34,41,36])
        # A two-beat count-in and a quiet pitched lead-in while the stage settles.
        interval = 60/c.tempos[c.tempo_index(tl.times[0])][2]
        intro_end=tl.times[0]-4*interval
        for k in range(min(40,max(0,math.floor((intro_end-tl.film_start)/.56)))):
            t = tl.film_start + k*.56+.04
            yield t,"bell",prog[0]+[12,19,24,27,31,34,27,24][k%8],.17,(-1)**k*.38
            if not k%4:
                yield t,"bell",prog[0]+7,.14,0.
        for k in range(4,0,-1):
            yield tl.times[0]-k*interval,"ready",83 if k==4 else 78,.44,0.
        if tl.film_end-c.last_sound>1.8:
            for k,pitch in enumerate((12,19,24,27,31,36,39)):
                yield c.last_sound+.46+k*.129,"bell",prog[0]+pitch,.19,(-1)**k*.43
        for idx,(a,b) in enumerate(zip(tl.bars,tl.bars[1:])):
            root = prog[(idx//2)%len(prog)]
            for j in range(math.ceil((b-a)*2)):
                beat=a+j/2
                t=c.sec(beat)
                if t>=c.last_sound or t<tl.times[0]-.005 or (j and c.sec(beat)-c.sec(beat-.5)<.06):
                    continue
                if j%4==0:
                    yield t,"kick",0,.36,0.
                    yield t+.014,"bass",root,.23,0.
                elif j%4==2:
                    yield t,"snare",0,.132,.06
                else:
                    yield t,"hat",0,.052,(-1)**(j//2)*.26
                if j%4==0:
                    f = root+[24,31,27,34][(idx+j//4)%4]
                    yield t,"bell",f,.103,.35
                    yield t+.012,"bell",f+7,.058,-.48


def write_audio(dest,tl,start,duration,mode,files=None,volume=1.,rate=1.):
    """Mix in blocks to bound working memory even for long charts."""
    if mode in ("mix","answer"):
        with wave.open(str(dest),"wb") as w:
            w.setparams((2,2,SR,0,"NONE","not compressed"))
            write_hits(w,tl,start,duration,files,volume,rate)
        return
    with wave.open(str(dest),"wb") as w:
        w.setparams((2,2,SR,0,"NONE","not compressed"))
        for buf in study_blocks(tl,start,duration,mode,files,volume,rate):
            w.writeframesraw((buf*32767).astype("<i2").tobytes())


def study_blocks(tl,start,duration,mode,files,volume,rate,block_size=SR*4):
    events = sorted((round((time-start)*SR/rate),kind,pitch,volume,pan)
                    for time,kind,pitch,volume,pan in cues(tl,mode)
                    if start-1.25*rate < time < start+duration*rate)
    hits = audio_blocks(tl,start,duration,files,volume,rate,block_size)
    samples = math.ceil(duration*SR)
    pointer = 0
    for lo in range(0,samples,block_size):
        hi = min(lo+block_size,samples)
        buf=np.zeros((hi-lo,2),np.float32)
        while pointer<len(events) and events[pointer][0]+SR*1.25<=lo:
            pointer+=1
        for i in range(pointer,len(events)):
            at,kind,pitch,vol,pan=events[i]
            if at>=hi:
                break
            signal=voice(kind,pitch)
            x,y=max(at,lo),min(at+len(signal),hi)
            if x<y:
                src=signal[x-at:y-at]*vol
                buf[x-lo:y-lo,0]+=src*math.sqrt(1-pan)
                buf[x-lo:y-lo,1]+=src*math.sqrt(1+pan)
        # Leave AAC reconstruction headroom for the busiest transients.
        buf=np.tanh(buf*1.32+next(hits)*1.30)*.76
        yield buf
