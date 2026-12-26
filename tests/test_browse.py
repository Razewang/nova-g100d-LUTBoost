"""Generate and test menu caches on an emulated SD card."""
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0
from test_card_lut import Camera, ROOT, LABELS, REGS, SELECT_OFFSET, digest

TARGET = 'film175c'
BUILD = ROOT/'arm'/TARGET
NAMES = [k+'.CUB' for k in LABELS]
CACHE = 'A:\\LUTCACHE\\'
LUTS = 'A:\\LUTS\\'


def path(key):
    return CACHE + key + '.NLP'


class Browse(Camera):
    def __init__(self, target, files, names=NAMES):
        super().__init__(target, files, names)
        self.writes, self.conversions = [], []
        self.recording = self.short = False
        for name in ('p_recording', 'get_lcd_fbs', 'p_file_write', 'cube_convert'):
            pc = self.sym[name]
            self.u.hook_add(UC_HOOK_CODE, self.io, name, pc, pc)
        self.first = self.num('first_cube')
        self.call('feat_boot_apply')
        self.call('g100d_cfg_begin')
        self.call('g_init', self.sym['g_band_buf'])
        self.call('pages_init')
        self.call('menu_open_classic')
        self.put(self.sym['g_state']+92, 1)
        self.rows = self.menu([len(names)])
        self.index = {self.key(i):i for i in self.rows}
        self.t = 10000
        self.clear()

    def io(self, u, addr, size, name):
        if name == 'nova_fs_ok':
            return  # exercise both real read and write gates
        if name == 'cube_convert':
            self.conversions.append((self.string(u.reg_read(REGS[0])),u.reg_read(REGS[2])))
            return
        if name == 'p_file_write':
            a, b, n = [u.reg_read(r) for r in REGS[:3]]
            filename = self.string(a).upper()
            assert filename.startswith(CACHE) and filename.endswith('.NLP'), filename
            self.writes.append(filename)
            ret = 100 if self.short else n
            self.files[filename] = bytes(u.mem_read(b, ret))
        elif name == 'p_recording':
            ret = int(self.recording)
        elif name == 'get_lcd_fbs':
            ret = 1
        else:
            return super().io(u, addr, size, name)
        u.reg_write(UC_ARM_REG_R0, ret)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def clear(self):
        self.writes.clear()
        self.reads.clear()
        self.opened.clear()
        self.conversions.clear()

    def tick(self, delay=0):
        self.t += delay
        self.put(self.sym['g_ticks_ms'], self.t)
        self.call('menu_tick', self.t)

    def select(self, key):
        self.t += 30
        self.put(self.sym['L']+SELECT_OFFSET, self.rows[self.index[key]])
        self.put(self.sym['g_last_input'], self.t)
        self.tick()
        assert self.num('lp_want') == self.index[key]

    def flush(self, delay=500):
        self.t += delay
        self.put(self.sym['g_ticks_ms'], self.t)
        self.call('feat_autosave_tick', self.t, 1)

    def display(self, key):
        idx = self.index[key]
        assert self.num('lp_idx') == idx and self.num('lp_ok'), (key,self.num('lp_idx'))
        label = self.string(self.call('g100d_lut_label',idx))
        d = self.call('g100d_lut_details',idx)
        assert d
        details = (self.string(d,32), self.string(d+32,16), self.string(d+48,96))
        return (label, details, *(bytes(self.u.mem_read(self.sym[s],n)) for s,n in
                                [('lp_patch',96),('lp_orig',96),('lp_wedge',44)]))


def verify(sd, cfg):
    app = (sd/'G100DLDR.BIN').read_bytes()
    assert app == (BUILD/'G100DLDR.BIN').read_bytes() and b' S9 F175C' in app
    disk = {'A:\\NOVA.CFG':cfg,'A:\\NOVA.NEW':cfg,'A:\\NOVALUTS.BIN':(sd/'NOVALUTS.BIN').read_bytes()}
    for name in NAMES:
        disk[LUTS+name] = (sd/'LUTS'/name).read_bytes()
    old = Browse('film175',dict(disk))
    cold = Browse(TARGET,disk)
    assert old.selected() == cold.selected() and cold.key(cold.selected()) == 'VLGASTIA' and old.output(old.selected()) == cold.output(cold.selected())
    print('PASS: synthetic SD boot, selected', cold.key(cold.selected()))
    charts = {}
    for key in LABELS:
        old.select(key)
        old.tick(1200)
        charts[key] = old.display(key)
        cold.clear()
        cold.select(key)
        assert cold.num('lp_idx') != cold.index[key]
        assert not cold.reads and not cold.conversions
        d = cold.call('g100d_lut_details',cold.index[key])
        assert d and cold.string(d+48,96) == charts[key][1][2]
        cold.tick(1199)
        assert not cold.conversions
        cold.tick(1)
        assert cold.display(key) == charts[key]
        assert len(cold.conversions) == 1 and not cold.writes
        cold.recording = True
        cold.flush()
        cold.recording = False
        cold.put(cold.sym['g_last_shutter'], cold.t)
        cold.flush()
        assert not cold.writes
        cold.flush(3000)
        assert cold.writes == [path(key)], (key,cold.writes)
        assert len(disk[path(key)]) == 2048
        print('PASS: 24 patches, 11 greys, text, idle write',key,digest(disk[path(key)])[:12])
    warm = Browse(TARGET,disk,NAMES[::-1])
    for key in list(LABELS)*3:
        warm.select(key)
        assert warm.display(key) == charts[key]
    assert not (warm.reads or warm.conversions or warm.writes or warm.opened)
    print('PASS: 33 selections on first menu tick, zero file opens, reads, conversions or writes')
    for key in LABELS:
        old.call('feat_lut_select',old.index[key]+1)
        warm.call('feat_lut_select',warm.index[key]+1)
        assert old.output(old.selected()) == warm.output(warm.selected())
    print('PASS: 11 real-time tables and 11 packed outputs identical to F175')
    extra_tests(disk, charts)
    out = sd/'LUTCACHE'
    out.mkdir(exist_ok=True)
    for key in LABELS:
        (out/(key+'.NLP')).write_bytes(disk[path(key)])
    print('PASS: F175C READY',digest(app))


def extra_tests(disk, charts):
    key = 'VLGACROS'
    name = path(key)
    cub = LUTS+key+'.CUB'
    good = disk[name]
    for bad in (b'',good[:123],good[:-1]+bytes([good[-1]^1]),disk[path('VLGCC')]):
        cam = Browse(TARGET,{**disk,name:bad})
        cam.select(key)
        assert cam.num('lp_idx') != cam.index[key]
        cam.tick(1200)
        assert cam.display(key) == charts[key] and len(cam.conversions) == 1
        cam.short = True
        cam.flush()
        cam.flush()
        assert cam.writes == [name]
    for offset in (32,len(disk[cub])//2,-40):
        changed = bytearray(disk[cub])
        changed[offset] ^= 1
        cam = Browse(TARGET,{**disk,cub:bytes(changed)})
        cam.select(key)
        assert cam.num('lp_idx') != cam.index[key]
    print('PASS: missing/truncated/corrupt/wrong/stale records and short writes')
    cam = Browse(TARGET,dict(disk))
    cam.select(key)
    cam.call('g100d_menu_key',0x800,0x800)
    assert cam.call('menu_compact')
    cam.clear()
    cam.call('g100d_menu_key',32,32)
    assert len(cam.conversions) == 1 and cam.conversions[0][1] == 2
    cam.clear()
    for step in (0,220,980,2000):
        cam.tick(step)
    assert not cam.conversions and not cam.opened
    cam.call('g100d_menu_key',0x800,0x800)
    cam.tick()
    assert cam.display('VLGASTIA') == charts['VLGASTIA'] and not cam.reads
    print('PASS: DISP skips hidden chart; first frame on exit is cached')
    # After changing base/opacity the file's raw lattice must reproduce
    # the old preview precisely, without feeding that file to the engine.
    for base in (1,0):
        old, warm = [Browse(t, dict(disk)) for t in ('film175',TARGET)]
        for cam in (old,warm):
            idx = cam.index[key]
            cam.call('feat_lut_set_base',idx,base)
            cam.put(cam.sym['ui_lut_strength'],37)
            cam.call('feat_lut_select',idx+1)
            cam.put(cam.sym['ui_lut_strength'],37)
            cam.call('g100d_remember_opacity')
            cam.call('feat_apply_engine')
            cam.clear()
            cam.select(key)
        old.tick(1200)
        assert warm.display(key) == old.display(key) != charts[key]
        assert old.output(old.selected()) == warm.output(warm.selected())
        assert not warm.conversions and all(f == name for f,_,_ in warm.reads)
        warm.clear()
        warm.select('VLGCC')
        warm.select(key)
        assert warm.display(key) == old.display(key) and not warm.reads
    print('PASS: 37% opacity, camera base and V-Log, preview and packed outputs')
    # Force a miss in the RAM tier while a full 128-file catalogue is loaded.
    extra = [f'T{i:03}.CUB' for i in range(117)]
    many = {**disk, **{LUTS+n:disk[cub].replace(b'VLGACROS',n[:-4].encode()) for n in extra}}
    cam = Browse(TARGET,many,extra + NAMES)
    cam.recording = True
    cam.select(key)
    assert not cam.opened and cam.num('lp_idx') != cam.index[key]
    cam.recording = False
    cam.put(cam.sym['g_last_shutter'],cam.t)
    cam.tick(2999)
    assert not cam.opened
    cam.tick(1)
    assert cam.display(key) == charts[key] and cam.reads == [(name,0,2048)]
    for other in LABELS:
        cam.clear()
        cam.select(other)
        assert cam.display(other) == charts[other]
        assert not cam.conversions and sum(r[2] for r in cam.reads) <= 2048
    assert not cam.writes
    print('PASS: 128-file catalogue, <=2 KiB per SD miss, recording/shutter gate')
