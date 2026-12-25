"""Read-only geometry queries backed by MajdataPlay's slide metadata.

Playback uses SlidePath.frame. These normalized queries are used by the
chart checker and by callers that need arc length independent of frame rate.
"""
import cmath
import math
from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache

from .majdata import SlidePath, backend, sensor_id, Buffer


@lru_cache(maxsize=32)
def button(n):
    return cmath.rect(1., (n-1)*math.pi/4 - 3*math.pi/8)


@lru_cache(maxsize=72)
def sensor(pad):
    if pad.isdigit():
        return button(int(pad))
    b = Buffer()
    backend().mp_touch(sensor_id(pad), 0, 0, 7.0, b)
    return complex(b[0], -b[1])/4.8


@dataclass(frozen=True)
class Curve:
    points: tuple
    times: tuple

    def position(self, t):
        if t<=0:
            return self.points[0]
        if t>=1:
            return self.points[-1]
        j = bisect_right(self.times,t)
        f = (t-self.times[j-1])/(self.times[j]-self.times[j-1])
        return self.points[j-1]*(1-f)+self.points[j]*f


def paths(slide):
    data = SlidePath(slide)
    first, last = slide.legs[0], slide.legs[-1]
    if data.wifi:
        return tuple(Curve((button(first.start),button(last.end+k)),(0.,1.)) for k in (-1,0,1))
    poses = data.guides
    pts = [complex(x,-y)/4.8 for x,y,_,_ in poses]
    pts[0],pts[-1] = button(first.start),button(last.end)
    total = poses[-1][3]
    times = [p[3]/total for p in poses]
    if data.knots:
        for (i,t),(j,u) in zip(data.knots, data.knots[1:]):
            dist = times[j]-times[i]
            if dist>0:
                start = times[i]
                for k in range(i,j):
                    times[k]=t+(u-t)*(times[k]-start)/dist
    return Curve(tuple(pts),tuple(times)),
