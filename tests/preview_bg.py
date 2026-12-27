"""Save the actual 720x480 ARM menu framebuffer. Only the font service is mocked."""
from functools import lru_cache
from pathlib import Path
from struct import unpack
from sys import argv

from PIL import Image, ImageFont
from test_ui import Display, APP, REGS, UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_R0, disk
from verify import settings


@lru_cache(maxsize=128)
def glyph(font, cp, px, size):
    # The G100D service returns a 40x40 mask with 4-bit coverage.
    face = ImageFont.truetype(font, size)
    mask = face.getmask(chr(cp), mode='L')
    w, h = mask.size
    buf = bytearray(1600)
    if w and h:
        dw = max(1, min(38, round(w*px/size)))
        top = max(0, (size-h)//2)
        for y in range(min(h, 40-top)):
            for x in range(dw):
                buf[(top+y)*40+x] = mask[y*w+x*w//dw] >> 4
    return bytes(buf)


class Preview(Display):
    def io(self, u, addr, size, name):
        if name != 'gd_font_call':
            return super().io(u, addr, size, name)
        style, text, pixels = [u.reg_read(r) for r in REGS[:3]]
        px, height = u.mem_read(style,2)
        cp, = unpack('<H', u.mem_read(text,2))
        u.mem_write(pixels,glyph(self.font,cp,px,height))
        u.reg_write(UC_ARM_REG_R0,0)
        u.reg_write(UC_ARM_REG_PC,u.reg_read(UC_ARM_REG_LR))

    def save_screen(self, dest):
        for _ in range(15):
            self.step()
        buf = self.sym['g_band_buf']
        pixels = bytearray()
        before = len(self.reads)
        for y in range(0,480,24):
            self.call('g_band',buf,y,24)
            self.call('menu_draw')
            pixels.extend(self.u.mem_read(buf,720*24*4))
        assert len(self.reads) == before
        Image.frombytes('RGB',(720,480),bytes(pixels),'raw','BGRX').save(dest)
        print('ARM screen',dest,'page',self.num('ui_page'),'background',self.num('ui_bg_scale'))


if __name__ == '__main__':
    font, output, *backgrounds = argv[1:]
    folder = Path(output)
    folder.mkdir(parents=True,exist_ok=True)
    for name in backgrounds:
        data = disk(settings())
        if name != 'stock':
            data['A:\\NOVABG.BIN'] = Path(name).read_bytes()
        cam = Preview(APP, data)
        cam.font = font
        cam.start()
        assert cam.num('ui_bg_scale') or name == 'stock'
        cam.save_screen(folder/(Path(name).stem+'-photo.png'))
        for key in (0x40,0x40,0x10,0x10,0x10,0x10,0x20,0x20):
            cam.step(key)
        cam.save_screen(folder/(Path(name).stem+'-nova.png'))
