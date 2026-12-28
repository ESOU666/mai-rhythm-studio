"""Exercise the interactive transport without an audio device or video export."""
from pathlib import Path
import io
import json
import mmap
import os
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
from studio.effects import audio_blocks, Cue, schedule, SR
from studio.live import Monitor, pcm, music_blocks, serve
from studio.notes import category
from studio.produce import resolve, report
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

    def test_preview_inspection_reuses_chart_and_decoded_duration(self):
        p=resolve(self.root,6)
        monitor=Monitor(p)
        self.addCleanup(monitor.close)
        with patch.object(Path,'read_bytes',side_effect=AssertionError("hashed media during preview")):
            info=json.loads(monitor.request('info'))
        self.assertEqual(info.pop("preview_source"),str(p.path))
        expected=[round(1000*(e.time-p.tl.origin)) for e in p.tl.chart.events for h in e.hits if not h.touch]
        self.assertEqual(info.pop("preview_heads"),expected)
        self.assertEqual(info.pop("preview_kinds"),[category(h) for e in p.tl.chart.events for h in e.hits if not h.touch])
        exported=report(p)
        self.assertNotIn("preview_source",exported)
        self.assertNotIn("preview_heads",exported)
        self.assertEqual(info,{key:exported[key] for key in info})
        with patch('studio.produce.track_length',side_effect=AssertionError("decoded twice")):
            sibling=resolve(self.root,6,preview_track_seconds=info["track_seconds"])
        self.assertEqual(sibling.tl.end,p.tl.end)
        self.assertEqual(sibling.tl.film_end,p.tl.film_end)
        self.assertEqual(sibling.samples,{})
        self.assertEqual(bytes(monitor.request('frame 1 540')),sibling.film(540).frame(p.tl.origin+1).tobytes())

    def test_seeks_reuse_one_cue_sheet(self):
        monitor=Monitor(resolve(self.root,6,mode="answer"))
        self.addCleanup(monitor.close)
        with patch("studio.live.schedule",wraps=schedule) as count:
            monitor.request("info")
            for at in (1.2,.31,1.9,.75):
                block=bytes(monitor.request(f"play {at} 2.7 0.75"))
                expected=pcm(monitor.project,at,2.7,.75)
                try:
                    self.assertEqual(block,next(expected).tobytes())
                finally:
                    expected.close()
                monitor.request("stop")
        self.assertEqual(count.call_count,1)

    def test_idle_releases_slide_rasters_without_changing_the_frame(self):
        p=resolve(self.root,6)
        monitor=Monitor(p)
        self.addCleanup(monitor.close)
        command=f"frame {p.tl.chart.slides[0].head-p.tl.origin} 720 1 -1"
        retained=monitor.request(command)
        expected=bytes(retained)
        stage=monitor.scenes[720].stage
        self.assertIsNotNone(stage.layer)
        self.assertGreater(stage.slide_tiles.bytes,0)
        monitor.request("stop")
        self.assertIsNone(stage.layer)
        self.assertEqual(stage.slide_tiles.bytes,0)
        self.assertEqual(bytes(retained),expected)
        self.assertEqual(bytes(monitor.request(command)),expected)

    def test_hold_release_spans_blocks_and_survives_seek(self):
        gate=2049
        clip=np.full((gate*2,2),.25,dtype="f")
        clip.setflags(write=False)
        expected=clip[:gate].copy()
        fade=round(.012*SR)
        expected[-fade:]*=np.linspace(1,0,fade,dtype="f")[:,None]
        bank={"thold":self.track}
        hit=Cue(0,"thold",1.,True,gate)
        with patch("studio.effects.sound",return_value=clip):
            for begin in (0,gate-fade+12,gate-5):
                blocks=audio_blocks(None,begin/SR,(gate-begin)/SR,bank,block_size=123,cues=[hit])
                audio=np.vstack(list(blocks))
                np.testing.assert_array_equal(audio[:gate-begin],expected[begin:])
                self.assertFalse(audio[gate-begin:].any())
        self.assertTrue((clip==.25).all())

    def test_seek_does_not_decode_the_rest_of_the_song(self):
        files={"tap":self.track,"slide":self.root/"later.wav"}
        cues=[Cue(0,"tap",.5,True),Cue(2400,"slide",.25,True)]
        clip=np.ones((3000,2),dtype="f")*.5
        with patch("studio.effects.sound",return_value=clip) as load:
            blocks=audio_blocks(None,0,.15,files,block_size=1200,cues=cues)
            first=next(blocks)
            second=next(blocks)
            load.assert_called_once_with(self.track)
            third=next(blocks)
            self.assertEqual(load.call_count,2)
            self.assertTrue(np.all(first==.25) and np.all(second==.25))
            self.assertTrue(np.all(third[:600]==.375))
            self.assertTrue(np.all(third[600:]==.125))
            blocks.close()

    def test_mapped_frames_do_not_overwrite_leases_or_raw_fallback(self):
        for height,layout in [(720,"rhythm"),(540,"focus")]:
            with self.subTest(height=height,layout=layout):
                p=resolve(self.root,6,layout=layout)
                stride=height*(height*16//9)*4
                out=io.BytesIO()
                raw=f"frame 1.125 {height} 0.75 -0.2"
                first=f"frame 1.5 {height} 1 0"
                last=f"frame 1.75 {height} 1.25 0.5"
                commands=[first+" 5",raw,last+" 0","frame 1 1080 1",
                          first+" -1",first+" 6","quit"]
                with (self.root/"frames").open("w+b") as f:
                    f.truncate(6*stride)
                    shared=mmap.mmap(f.fileno(),0)
                    with patch.dict(os.environ,{"MAI_PREVIEW_HEIGHT":str(height)}), \
                            patch('studio.live._frame_memory',return_value=shared):
                        serve(p,commands,out)
                    self.assertTrue(shared.closed)
                    ref=Monitor(p)
                    try:
                        f.seek(5*stride)
                        self.assertEqual(f.read(stride),bytes(ref.request(first)))
                        f.seek(0)
                        self.assertEqual(f.read(stride),bytes(ref.request(last)))
                        self.assertEqual(f.read(stride),bytes(stride))
                        out.seek(0)
                        self.assertEqual(struct.unpack("<2i",out.read(8)),(0,stride))
                        self.assertEqual(out.read(stride),bytes(ref.request(raw)))
                    finally:
                        ref.close()
                self.assertEqual(struct.unpack("<i",out.read(4))[0],0)
                for _ in range(3):
                    error=struct.unpack("<i",out.read(4))[0]
                    self.assertLess(error,0)
                    out.read(-error)
                self.assertEqual(out.read(),b"")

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

    def test_two_workers_share_one_extracted_chart(self):
        archive=self.root/'input.adx'
        with zipfile.ZipFile(archive,'w') as out:
            for file in (self.chart,self.track):
                out.write(file,'song/'+file.name)
        cmd=[sys.executable,'-B','-u',str(ROOT/'make.py'),str(archive),'--live',
             '--skin',str(self.skin_dir),'--sounds',str(self.sounds_dir)]
        env={**os.environ,'TMPDIR':str(self.root)}
        with subprocess.Popen(cmd,cwd=self.root,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as owner:
            try:
                def request(op):
                    owner.stdin.write((op+"\n").encode())
                    owner.stdin.flush()
                    n=struct.unpack("<i",owner.stdout.read(4))[0]
                    self.assertGreater(n,0)
                    return owner.stdout.read(n)
                info=json.loads(request("info"))
                source=Path(info["preview_source"])
                self.assertTrue(source.is_file())
                self.assertNotEqual(source,self.chart)
                env.update(MAI_PREVIEW_SOURCE=str(source),MAI_PREVIEW_SECONDS=str(info["track_seconds"]),
                           MAI_PREVIEW_DIGEST=info["chart_sha256"])
                frame="frame 1.3 540 1.25 -0.4"
                reply=subprocess.check_output(cmd,cwd=self.root,env=env,timeout=15,
                                              input=f"info\n{frame}\nquit\n".encode())
                n=struct.unpack("<i",reply[:4])[0]
                sibling=json.loads(reply[4:4+n])
                self.assertEqual(sibling["preview_source"],str(source))
                self.assertEqual(sibling["progress_seconds"],info["progress_seconds"])
                self.assertEqual(reply[8+n:],request(frame))
                self.assertTrue(source.is_file())
            finally:
                owner.stdin.close()
                owner.wait(timeout=15)
        self.assertFalse(source.exists())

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
