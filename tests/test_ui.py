"""ARM comparisons against a second build with fully resident UI bitmaps."""
import json
import struct
import subprocess
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_R0
from test_card_lut import Camera, ROOT, REGS, digest

APP = 'film175c'
REF = 'film175c_ref'
PACK = 'A:\\NOVAUI.BIN'
BANK = 24576
S9, CLASSIC = 1, 2
BACK, DOWN, RIGHT = 0x80, 0x10, 0x20


class Display(Camera):
    """The two targets get identical synthetic stock font and LCD services."""
    def __init__(self, target, files):
        self.external = target == APP
        self.recording = self.short = False
        super().__init__(target, dict(files), [])
        for name in ('p_recording', 'get_lcd_fbs'):
            pc = self.sym[name]
            self.u.hook_add(UC_HOOK_CODE, self.io, name, pc, pc)
        self.put(self.sym['gd_fixture'], 1)
        self.put(self.sym['gd_font_service'], 1)
        self.call('g_init', self.sym['g_band_buf'])
        self.call('pages_init')
        self.call('s9_init')
        self.call('g100d_cfg_begin')
        self.time = 10000
        self.put(self.sym['g_ticks_ms'], self.time)
        self.reads.clear()
        self.opened.clear()

    def io(self, u, addr, size, name):
        if name == 'nova_fs_ok':
            return
        if name == 'gd_font_call':
            style, text, pixels = [u.reg_read(r) for r in REGS[:3]]
            width = max(2, u.mem_read(style, 1)[0] // 2)
            cp, = struct.unpack('<H', u.mem_read(text, 2))
            if cp != 32:
                u.mem_write(pixels, bytes([128 + cp % 128]) * width)
            ret = 0
        elif name == 'p_recording':
            ret = int(self.recording)
        elif name == 'get_lcd_fbs':
            ret = 1
        else:
            if name == 'p_fread' and self.short and self.opened[-1] == PACK:
                u.reg_write(REGS[1], BANK-1)
            return super().io(u, addr, size, name)
        u.reg_write(UC_ARM_REG_R0, ret)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def prepare(self, requested=None):
        if self.external:
            want = self.call('ui_request') if requested is None else requested
            return self.call('ui_prepare', want)

    def step(self, key=0):
        self.time += 32
        self.put(self.sym['g_ticks_ms'], self.time)
        if key:
            self.put(self.sym['g_last_input'], self.time)
            self.call('menu_key', key, key)
        self.prepare()
        self.call('menu_tick', self.time)

    def frame(self):
        before = len(self.opened), len(self.reads)
        buf = self.sym['g_band_buf']
        pixels = bytearray()
        for y in range(0, 480, 24):
            self.call('g_band', buf, y, 24)
            self.call('menu_draw')
            pixels.extend(self.u.mem_read(buf, 720*24*4))
        assert before == (len(self.opened), len(self.reads))
        return digest(pixels)

    def start(self):
        self.prepare(S9)
        self.put(self.sym['g_state']+92, 1)
        self.call('can_lease', 1)
        assert self.num('nslots') == 5
        self.call('menu_open')
        self.step()

    def delegate(self, screen):
        self.call('menu_delegate', screen, 0, self.sym['s9_back_from_nova'] | 1)
        self.step()

    def requests(self):
        return [(offset, size) for path, offset, size in self.reads if path == PACK]


def compare(files):
    old, new = pair = [Display(target, files) for target in (REF, APP)]
    results = {}
    def show(screen):
        ref, actual = (c.frame() for c in pair)
        assert actual == ref, (screen, ref, actual)
        results[screen] = actual
        print('PASS: identical ARM frame', screen, actual[:12], 'UI reads', len(new.requests()))

    for c in pair:
        c.start()
    show('S9')
    for c in pair:
        for _ in range(12):
            c.step(DOWN)
    show('S9-scroll')
    for c in pair:
        c.delegate(1)
    show('Live LUT')
    for c in pair:
        c.step(BACK)
    show('S9-return')
    assert new.requests() == [(0,BANK)]
    for c in pair:
        c.delegate(0)
    show('shelf')
    for c in pair:
        for i in range(40):
            c.step(RIGHT if i % 5 == 0 else 0)
    show('shelf-scroll')
    assert new.requests() == [(0,BANK),(BANK,BANK)]
    for c in pair:
        c.step(BACK)
    show('S9-after-shelf')
    for c in pair:
        c.call('menu_close')
        c.call('menu_open_classic')
        for _ in range(20):
            c.step()
    show('classic')
    assert new.requests() == [(0,BANK),(BANK,BANK)]*2
    assert new.opened.count(PACK) == 4
    return results


def disk(cfg):
    out = ROOT/'arm'/APP
    return {'A:\\NOVA.CFG':cfg, PACK:(out/'NOVAUI.BIN').read_bytes(),
            'A:\\NOVALUTS.BIN':(out/'NOVALUTS.BIN').read_bytes()}


def guards(files):
    c = Display(APP, files)
    c.recording = True
    c.prepare(S9)
    c.recording = False
    for field, val in (('g_strm_open', 1), ('g_hold_active', 1), ('g_touch_down', 1),
                       ('g_shutter_exit', 1), ('g_need_restore_fb', 1),
                       ('g_last_rec', c.time-1999), ('g_last_shutter', c.time-2999)):
        c.put(c.sym[field], val)
        c.prepare(S9)
        c.put(c.sym[field], 0)
    assert not c.opened and c.num('ui_page') == 0
    c.start()
    assert c.num('ui_page') == S9
    c.recording = True
    c.delegate(0)
    assert c.num('ui_page') == S9 and c.requests() == [(0, BANK)]
    c.frame()  # no classic RLE decoding against an S9 bank
    c.recording = False
    c.step()
    assert c.num('ui_page') == CLASSIC
    c.short = True
    c.step(BACK)
    assert c.num('ui_page') == 0 and c.requests()[-1] == (0, BANK-1)
    c.frame()
    assert c.opened.count(PACK) == 3
    for bad in ('missing', 'size', 'wrong bank', 'corrupt'):
        data = dict(files)
        blob = data.pop(PACK)
        if bad == 'size':
            data[PACK] = blob[:-1]
        elif bad == 'wrong bank':
            data[PACK] = blob[BANK:] + blob[:BANK]
        elif bad == 'corrupt':
            data[PACK] = bytes([blob[0]^1]) + blob[1:]
        c = Display(APP, data)
        c.start()
        assert c.num('ui_page') == 0
        c.frame()
        for _ in range(32):
            c.step()
        assert c.opened.count(PACK) == 1  # no repeated reads in fallback
        c.delegate(0)
        assert c.num('ui_page') == (CLASSIC if bad == 'corrupt' else 0)
        c.frame()
        c.step(BACK)
        c.frame()
    print('PASS: recording, shutter, active stream, touch, failure and fallback tests')


def textures(files):
    # Force a single slot to be reused so every texture is painted from scratch.
    a, b = [Display(target, files) for target in (REF, APP)]
    b.prepare(CLASSIC)
    for c in (a,b):
        c.call('can_init')
        assert c.num('nslots') == 1
    for i in range(97):
        for c in (a,b):
            c.call('can_frame')
            assert c.call('can_want', i) == 1
        assert a.u.mem_read(a.sym['slot0'],24060) == b.u.mem_read(b.sym['slot0'],24060), i
    assert b.requests() == [(BANK,BANK)]
    print('PASS: STD and 96 film canisters byte-identical, one shared bank read')


def count_instructions(files):
    c = Display(APP, files)
    count = 0
    def increment(*args):
        nonlocal count
        count += 1
    c.u.hook_add(UC_HOOK_CODE, increment)
    counts = {}
    for label, page in [('S9 load', S9), ('S9 hit', S9),
                        ('classic load', CLASSIC), ('classic hit', CLASSIC)]:
        count = 0
        c.prepare(page)
        counts[label] = count
    assert c.requests() == [(0,BANK),(BANK,BANK)]
    print('ARM ui_prepare instruction counts with mocked I/O:', counts)
    return counts


def check_layout():
    def sizes(target):
        path = ROOT/'arm'/target/'layout.elf'
        nm = subprocess.check_output(['arm-none-eabi-nm','-S',str(path)], text=True)
        return {r[3]:int(r[1],16) for line in nm.splitlines() if len(r:=line.split()) == 4}
    old, new = sizes(REF), sizes(APP)
    assert new['ui_words'] == BANK and 'asset_blob_s9' not in new and 'gdart' not in new
    for name in ('glyph_arena','rcache','g_band_buf','slot0','g_lease_pool',
                 'cube_cache','hot','g_nova_stack','g_packed_lut'):
        assert new[name] == old[name], name
    before, after = [json.loads((ROOT/'arm'/t/'result.json').read_text()) for t in (REF,APP)]
    assert after['image_free_after_scratch'] > before['image_free_after_scratch']
    print('PASS: existing cache sizes unchanged, more image space:',
          after['image_free_after_scratch'] - before['image_free_after_scratch'], 'bytes')


def verify_ui(sd, cfg):
    files = disk(cfg)
    assert (sd/'NOVAUI.BIN').read_bytes() == files[PACK] and len(files[PACK]) == BANK*2
    check_layout()
    results = dict(frames=compare(files), instructions=count_instructions(files))
    guards(files)
    textures(files)
    (ROOT/'arm'/APP/'ui-tests.json').write_text(json.dumps(results, indent=2), encoding='ascii')
