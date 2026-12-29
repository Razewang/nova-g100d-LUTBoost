"""Offline release gate. All writes from emulated camera code stay in memory."""
import json
from pathlib import Path
import struct
import sys

from test_browse import verify
from test_ui import verify_ui
from test_resident import verify_resident
from test_background import verify_background
from test_card_lut import BUF, Camera, ROOT, external_tests


def settings(selected=False):
    cfg = b'# NOVA settings v2: automated test\ns9.on=1\nlang=0\nlut_opacity=100\n'
    if selected:
        cfg += b'lut=179\nlutfile=VLGASTIA.CUB\nlutid=VLGASTIA\n'
    value = 0x811c9dc5
    for byte in cfg:
        value = ((value ^ byte) * 16777619) & 0xffffffff
    return cfg + f'#fnv={value:08X}\nend\n'.encode()


def verify_shelf(sd, original):
    binary = (sd/'NOVALUTS.BIN').read_bytes()
    indices = json.loads((ROOT/'arm/film175c/film_indices.json').read_text('ascii'))
    assert len(indices) == len(set(indices)) == 175
    assert struct.unpack_from('<4sHH', binary) == (b'NLUT', 175, 2212)
    assert len(binary) == 8 + 175*2212
    data = original.read_bytes()
    for new, old in enumerate(indices):
        assert binary[8+2212*new:8+2212*(new+1)] == data[8+2212*old:8+2212*(old+1)]
    files = {'A:\\NOVA.CFG':settings(), 'A:\\NOVALUTS.BIN':binary}
    cam = Camera('film175c', files, [])
    assert cam.num('n_pack_luts') == 175 and cam.num('n_looks') == 96
    assert cam.num('s9_enabled') == 1 and cam.call('g100d_card_lut_count') == 0
    used = set()
    for i in range(96):
        base, count, *variants = struct.unpack('<hxB4h', cam.u.mem_read(cam.sym['looks']+76*i+60,12))
        for var, expected in enumerate([base] + variants[:count]):
            actual = cam.call('feat_film_lut_index', i+1, var)
            assert actual == (expected & 0xffffffff)
            if expected >= 0:
                assert cam.call('feat_film_table', i+1, var, BUF) == 1
                assert cam.call('feat_lut_table', actual, BUF) == 1
                pos = 8 + actual*2212 + 24
                assert bytes(cam.u.mem_read(BUF,2187)) == binary[pos:pos+2187]
                used.add(actual)
    assert used == set(range(175))
    print('PASS: all 175 records are byte-identical to their source and referenced by the film shelf')
    external_tests('film175c', files)


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Assertions must be enabled')
    stage, source = map(Path,sys.argv[1:])
    verify_shelf(stage, source)
    verify(stage, settings(True))
    verify_resident(settings())
    verify_ui(stage, settings())
    verify_background(settings())
