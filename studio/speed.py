"""User-facing DX scroll levels. Production frames run MajdataPlay C#.
These scalar helpers also allow analysis-only use without a native library.
"""
import math


def level(value, label="拍击"):
    try:
        value=float(value)
    except (TypeError, ValueError):
        raise ValueError(label+"流速需要数字")
    if not (1.0<=value<=10.0 and (value*4).is_integer()):
        raise ValueError(label+"流速为 1.00 至 10.00，每档 0.25")
    return value


def tap_flight(value):
    # 3.575 world units from the fully grown position to the judgement circle.
    return (71.4184491/30.0)*(level(value)+.9975)**(-.985558604)


def touch_duration(value):
    return 3.209385682*level(value,"触摸")**(-.9549621752)


def nearest_speed(pixels_per_second, radius=213.):
    if not math.isfinite(pixels_per_second) or pixels_per_second<=0:
        raise ValueError("速度必须为正数")
    seconds=radius*(1-1.225/4.8)/pixels_per_second
    return min((i/4 for i in range(4,41)),key=lambda s: abs(tap_flight(s)-seconds))
