"""Test the compiled resident decoder against the uncompressed input bitmaps."""
import re
import struct
import subprocess
import sys

from test_card_lut import BUF, ROOT
from test_ui import APP, Display, disk


def verify_resident(cfg):
    sys.path.insert(0, str(ROOT/'sim'))
    from asset_pack import glyph_stream, rle_decode_4bit
    inputs = (ROOT/'sim/out/assets.c').read_text(encoding='utf8')
    raw = re.search(r'const unsigned char asset_blob\[\]=\{([^}]+)\};', inputs)[1]
    blob = bytes(map(int,raw.rstrip(',').split(',')))
    cam = Display(APP, disk(cfg))
    symbols = subprocess.check_output(['arm-none-eabi-nm', '-S', str(ROOT/'arm'/APP/'layout.elf')], text=True)
    sizes = {r[3]: int(r[1],16) for l in symbols.splitlines() if len(r:=l.split())==4}
    assert cam.sym['__far_ldr_start'] <= cam.sym['cols'] < cam.sym['__far_ldr_end']
    assert cam.sym['__far_ldr_start'] <= cam.sym['ramp_tab'] < cam.sym['__far_ldr_end']
    assert sizes['cols']==8448 and sizes['ramp_tab']==10240 and sizes['ui_words']==24576
    count = pixels = 0
    for table in ('XS','SM','MD','MDB','LG','ROW','XL'):
        name = 'F_'+table+'_g'
        rows = re.search(r'static const glyph '+name+r'\[\]=\{([^;]+)\};', inputs)[1]
        for i,s in enumerate(re.findall(r'\{([^}]+)\}', rows)):
            off, bx, by, w, h, adv = map(int, s.split(','))
            record = cam.u.mem_read(cam.sym[name]+12*i, 12)
            bit, *metrics = struct.unpack('<IbbBBhxx',record)
            assert metrics == [bx,by,w,h,adv],(name,i)
            if not w*h:
                continue
            expected = rle_decode_4bit(glyph_stream(blob,off,w*h),w*h)
            state, row = BUF, BUF+64
            cam.u.mem_write(row,bytes(48))
            cam.call('asset_huff_init', state, cam.sym['asset_blob'], bit, timeout=0,count=100000)
            for y in range(h):
                cam.call('asset_huff_row', state, row, w, timeout=0,count=100000)
                assert cam.u.mem_read(row,w)==expected[y*w:(y+1)*w],(name,i,y)
            count += 1
            pixels += w*h
    assert count==714
    print('PASS: ARM resident glyphs, all metrics and pixels', count, pixels)
