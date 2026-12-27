"""UI2 offline gate. No personal artwork or font installation required."""
import struct
from test_ui import APP, BACK, DOWN, Display, disk

BG = 'A:\\NOVABG.BIN'


def seal(data):
    h = 2166136261
    for b in data[8:]:
        h = ((h ^ b) * 16777619) & 0xffffffff
    struct.pack_into('<I', data, 4, h)
    return bytes(data)


def fixture(scale):
    data = bytearray(112)
    data[:4] = b'NBG1'
    data[8] = scale
    for j in range(16):
        struct.pack_into('<I',data,12+4*j,0xff182028+j)
    for band in range(18):
        struct.pack_into('<H',data,76+band*2,len(data))
        for _ in range(24//scale):
            for color in (0, 1):
                data.extend([0xf0+color,276//scale-16])
    return seal(data)


def exercise(files, payload):
    cam = Display(APP, {**files, BG:payload})
    cam.start()
    assert cam.num('ui_bg_scale') == payload[8]
    buf = cam.call('ui_bg_storage')
    assert buf == cam.sym['cols'] and buf % 64 == 0
    def loads():
        return [r for r in cam.reads if r[0] == BG]
    assert loads() == [(BG,0,len(payload))]
    original = cam.frame()
    for _ in range(10):
        cam.step(DOWN)
    cam.delegate(1)
    cam.frame()
    cam.step(BACK)
    assert cam.num('ui_bg_scale') == payload[8] and len(loads()) == 1
    cam.delegate(0)
    cam.frame()
    assert cam.num('ui_bg_scale') == 0  # can_draw now owns cols
    cam.step(BACK)
    assert cam.num('ui_bg_scale') == payload[8] and len(loads()) == 2
    assert bytes(cam.u.mem_read(buf,len(payload))) == payload
    cam.frame()
    assert len(loads()) == 2
    return original


def verify_background(cfg):
    files = disk(cfg)
    no_bg = Display(APP, files)
    no_bg.start()
    stock = no_bg.frame()
    for scale in (2,3,4):
        assert exercise(files, fixture(scale)) != stock
    good = fixture(3)
    for pos,value in [(8,0),(8,5),(76,0),(113,255),(15,0),(12,255)]:
        bad = bytearray(good)
        bad[pos] = value
        cam = Display(APP, {**files, BG:seal(bad)})
        cam.prepare(1)
        assert not cam.num('ui_bg_scale') and cam.num('ui_page') == 1
    for payload in (good[:111], good[:-1], good+b'\0', bytes(8449)):
        cam = Display(APP, {**files, BG:payload})
        cam.start()
        assert not cam.num('ui_bg_scale') and cam.frame() == stock
        if len(payload) > 8448:
            assert not [r for r in cam.reads if r[0] == BG]
    print('PASS: optional background, three scales, S9/LUT/shelf round trip and malformed inputs')
