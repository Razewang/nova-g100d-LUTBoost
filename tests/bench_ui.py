"""Optional local sensitivity test. These are host times, NOT camera FPS.

Run from the prepared developer/s9_bridge directory after building film175c.
Each UI read adds a synthetic open/seek latency plus its transfer time.
"""
from statistics import median
from time import perf_counter_ns, sleep

from test_ui import BANK, PACK, APP, REF, S9, CLASSIC, RIGHT, DOWN, BACK, Display, disk
from verify import settings


class TimedDisplay(Display):
    delay = 0

    def prepare(self, requested):
        # A wall-clock watchdog starts a timer thread on every Unicorn call.
        # Bound work by instructions instead, avoiding a Windows scheduler tick.
        return self.call('ui_prepare', requested, timeout=0, count=200000)

    def io(self, u, addr, size, name):
        if name == 'p_fread' and self.opened[-1] == PACK and self.delay:
            sleep(self.delay)
        super().io(u, addr, size, name)


def benchmark():
    cam = TimedDisplay(APP, disk(settings()))
    cam.prepare(S9)
    cam.prepare(CLASSIC)
    cam.prepare(S9)  # warm up the emulator
    for fixed, rate in [(0, None), (1, 20), (5, 5), (20, 1)]:
        cam.delay = (fixed / 1000 + BANK / (rate * 1024**2)) if rate else 0
        count = len(cam.requests())
        misses, hits = [], []
        for page in [CLASSIC, S9]*10:
            for bucket in (misses, hits):
                start = perf_counter_ns()
                cam.prepare(page)
                bucket.append((perf_counter_ns() - start) / 1e6)
                assert cam.num('ui_page') == page
        assert len(cam.requests()) == count + 20
        medium = f'{fixed} ms + {rate} MiB/s' if rate else 'memory'
        print(f'{medium}, injected {cam.delay*1000:.2f} ms, '
              f'20 loads median {median(misses):.2f} ms, 20 hits median {median(hits):.2f} ms')


class WarmDisplay(Display):
    def call(self, name, *args):
        return super().call(name, *args, timeout=0, count=30000000)

    def redraw(self, key):
        self.step(key)
        buf = self.sym['g_band_buf']
        for y in range(0, 480, 24):
            self.call('g_band', buf, y, 24)
            self.call('menu_draw')


def compare_frames():
    """Alternate the two targets. Exclude LCD scaling and display swaps."""
    files = disk(settings())
    old, new = pair = [WarmDisplay(t, files) for t in (REF, APP)]
    for c in pair:
        c.start()
    for scene in ('S9', 'LUT', 'shelf'):
        if scene != 'S9':
            for c in pair:
                c.delegate(int(scene == 'LUT'))
        for c in pair:
            for _ in range(4):
                c.redraw(0)
        reads = len(new.requests())
        times = {old: [], new: []}
        for i in range(24):
            key = (RIGHT if scene == 'shelf' else DOWN) if i % 4 == 0 else 0
            for c in (pair if i % 2 == 0 else pair[::-1]):
                start = perf_counter_ns()
                c.redraw(key)
                times[c].append((perf_counter_ns() - start) / 1e6)
        assert len(new.requests()) == reads
        print(scene, 'host ms per 20-band draw (median), reference / UI1:',
              *(round(median(times[c]), 2) for c in pair), 'UI card reads 0')
        if scene == 'LUT':
            for c in pair:
                c.step(BACK)


if __name__ == '__main__':
    benchmark()
    compare_frames()
