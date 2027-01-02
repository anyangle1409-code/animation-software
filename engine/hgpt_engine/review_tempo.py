"""Sample the existing review geometry at a new cadence without editing the source."""
import numpy as np

# Number of 30 fps frames before and after the turning point.
PHASES = {'01':(51,39), '09':(36,54), '11':(38,52)}


def samples(number):
    first, second = PHASES[number]
    if number == '11':
        # Retain the rack and overhead poses. Spend less time in near-static frames.
        from scipy.interpolate import PchipInterpolator
        t = [0, 5, first-6, first, first+7, first+second-6, first+second]
        f = [0, 12, 34, 40, 53, 76, 80]
        return PchipInterpolator(t,f)(np.arange(first+second))
    return np.r_[np.arange(first)*40/first,40-np.arange(second)*40/second]


def interpolate(read, time, loop=False):
    # Neighbouring samples are 3D mesh positions and normals with identical topology.
    i = int(np.floor(time))
    def get(j):
        if loop:
            return read(j%80)
        return read(40-abs(j-40) if j>=0 else -j)
    t = np.float32(time-i)
    a = get(i)
    if not t:
        return a
    before,b,after = get(i-1),get(i+1),get(i+2)
    return a + .5*t*((b-before)+t*((2*before-5*a+4*b-after)+t*(3*(a-b)+after-before)))
