"""Exercise the interactive transport without an audio device or video export."""
from pathlib import Path
import io
import subprocess
import sys
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave
import zipfile

import numpy as np

from fixtures import RenderTest
from studio.effects import audio_blocks, SR
from studio.live import Monitor, pcm, music_blocks, serve
from studio.produce import resolve
from studio.tempo import stretch
from studio.video import Film

ROOT=Path(__file__).resolve().parents[1]


class LiveTest(RenderTest):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.chart=self.root/'maidata.txt'
        self.chart.write_text("&title=Live\n&shortid=11663\n&inote_5=(120){4}1,2,E\n"
                              "&inote_6=(120){4}1b,8x,Ch[4:2],2,3-6[8:1],5,1,2,E")
        source=np.sin(np.arange(3*SR)*2*np.pi*440/SR)
        self.data=np.stack([source,source*.5],axis=1)
        self.data=np.rint(self.data*8000).astype('<i2')
        self.track=self.root/'track.wav'
        with wave.open(str(self.track),'wb') as w:
            w.setparams((2,2,SR,0,'NONE','not compressed'))
            w.writeframes(self.data.tobytes())

    def test_live_audio_keeps_offline_sample_clock(self):
        for speed in [.25,.73,1.,1.25,4.]:
            offset=SR//4
            count=round(3*SR/speed)
            actual=np.vstack(list(music_blocks(self.track,.25,count,speed)))
            src=self.data.astype('f')/32768
            if speed==1:
                ideal=np.vstack([src[offset:],np.zeros((offset,2),'f')])
            else:
                ideal=np.empty_like(actual)
                stretch(src,offset,ideal,speed)
            np.testing.assert_array_equal(actual,ideal)

    def test_hit_seek_and_modes(self):
        for mode in ('track','answer','mix','study'):
            p=resolve(self.root,6,mode=mode)
            rate=.8
            sound=np.hstack(list(pcm(p,.42,2.8,rate))).T
            self.assertEqual(sound.shape,(round((2.8-.42)*SR/rate),2))
            self.assertTrue(np.isfinite(sound).all())
            self.assertGreater(abs(sound).max(),.01)
            self.assertLess(abs(sound).max(),1.)
            if mode=='answer':
                guide=np.vstack(list(audio_blocks(p.tl,.42,(2.8-.42)/rate,p.samples,1.,rate)))
                small=np.abs(guide)<.68
                np.testing.assert_array_equal(sound[small],guide[small])

    def test_reverse_seek_pause_and_restart(self):
        p=resolve(self.root,6)
        m=Monitor(p)
        self.addCleanup(m.close)
        b=bytes(m.request('frame 2.25 540'))
        first=bytes(m.request('play 1.5 2.76 1'))
        self.assertNotEqual(first,bytes(m.request('next')))
        m.request('frame 3.2 540')
        m.request('stop')
        self.assertEqual(m.request('next'),b'')
        self.assertEqual(bytes(m.request('play 1.5 2.76 1')),first)
        self.assertEqual(bytes(m.request('frame 2.25 540')),b)
        ideal=Film(p.tl,540,p.artwork).frame(p.tl.origin+2.25)
        self.assertEqual(b,ideal.tobytes())

    def test_pipe_protocol_no_render_files(self):
        z=self.root/'song.adx'
        with zipfile.ZipFile(z,'w') as out:
            for f in [self.chart,self.track]:out.write(f,'song/'+f.name)
        before=set(self.root.iterdir())
        commands=b"frame 1 540\nplay 1 1.2 0.75\nnext\nplay 1 0 1\nframe 2 540\nquit\n"
        reply=subprocess.check_output([sys.executable,'-B','-u',str(ROOT/'make.py'),str(z),'--live','--layout','focus',
                                       '--skin',str(self.skin_dir),'--sounds',str(self.sounds_dir)],
                                      cwd=self.root,input=commands,timeout=15)
        data=io.BytesIO(reply)
        def size():
            n=struct.unpack('<i',data.read(4))[0]
            self.assertEqual(len(data.read(abs(n))),abs(n))
            return n
        self.assertEqual(size(),540*960*4)
        self.assertEqual(size(),round(.2*SR/.75)*8)
        self.assertEqual(size(),0)
        self.assertLess(size(),0)
        self.assertEqual(size(),540*960*4)
        self.assertEqual(data.read(),b'')
        self.assertEqual(set(self.root.iterdir()),before)

    def test_shared_slots_preserve_pixels_and_pcm(self):
        # Emulate the editor's memory slots without opening named shared
        # memory in CI. Only the acknowledgement goes down the video pipe.
        p=resolve(self.root,6)
        stride=1920*1080*4
        class Slots(dict):
            def __setitem__(self,key,data):
                super().__setitem__((key.start,key.stop),bytes(data))
            def close(self):
                self.closed=True
        slots=Slots()
        out=io.BytesIO()
        with patch('studio.live._frame_memory',return_value=slots):
            serve(p,["frame 1.5 1080 0","frame 2 720 5","frame 1.75 1080 1",
                     "play 0.5 0.6 1","stop","frame 1 1080 6","quit"],out)
        self.assertTrue(slots.closed)
        self.assertEqual(len(slots),3)
        for t,height,index in [(1.5,1080,0),(2,720,5),(1.75,1080,1)]:
            raw=Film(p.tl,height,p.artwork).frame(p.tl.origin+t).tobytes()
            offset=index*stride
            self.assertEqual(slots[(offset,offset+len(raw))],raw)
        out.seek(0)
        self.assertEqual(struct.unpack("<4i",out.read(16)),(0,0,0,4800*8))
        out.seek(4800*8,io.SEEK_CUR)
        self.assertEqual(struct.unpack("<i",out.read(4))[0],0)
        self.assertLess(struct.unpack("<i",out.read(4))[0],0)


if __name__=='__main__':
    unittest.main()
