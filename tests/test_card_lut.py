"""Unicorn camera harness for the F175C SD app."""
import hashlib
import struct
import subprocess
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UcError
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)

ROOT = Path(__file__).resolve().parent
LABELS = {
    'VLGACROS': 'ACROS', 'VLGASTIA': 'ASTIA/Soft', 'VLGCC': 'Classic Chrome',
    'VLGCN': 'Classic Neg.', 'VLGEBB': 'ETERNA BLEACH BYPASS',
    'VLGETERN': 'ETERNA/Cinema', 'VLGPN': 'PRO Neg.Std', 'VLGPROV': 'PROVIA/Standard',
    'VLGREALA': 'REALA ACE', 'VLGVELV': 'Velvia/Vivid', 'VLGWDR': 'WDR',
}
REGS = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
STOP, BUF, STACK = 0x7000000, 0x7001000, 0x701fff0
APP = 0x5380000
LUT_OFFSET = 14 * 4  # config.lut in upstream feat.h
SELECT_OFFSET = 5 * 4 + 400 * 2 + 401 * 4  # list_t.sel in menu.c


def digest(b):
    return hashlib.sha256(b).hexdigest()


def load_image(target):
    out = ROOT / 'arm' / target
    image = (out / 'G100DLDR.BIN').read_bytes()
    nm = subprocess.check_output(['arm-none-eabi-nm', '-n', str(out / 'layout.elf')], text=True)
    sy = {r[2]: int(r[0], 16) for line in nm.splitlines() if len(r := line.split()) == 3}
    assert sy['__img_end'] == APP + len(image)
    assert sy['__cache_end'] <= sy['__bss_start'] == sy['g_state'] == 0x53e50c0
    assert sy['__bss_end'] <= 0x53f0000 and sy['__far_end'] <= APP
    return image, sy


class Camera:
    """Exercise the pack reader, directory parser, CFG reader, menu and baker.
    Provide just the SD stream, idle signal and photo style in the host.
    """
    def __init__(self, target, files, order):
        image, self.sym = load_image(target)
        self.files, self.order = files, order
        self.stream, self.pos, self.opened = b'', 0, []
        self.reads, self.idle = [], True
        self.u = u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        u.mem_map(0x5340000, 0xb0000)
        u.mem_map(STOP, 0x20000)
        u.mem_map(0x865f000, 0x1000)  # zero = ordinary camera style
        u.mem_write(APP, image)
        for name in ('p_fopen', 'p_fsize', 'p_fread', 'p_fclose', 'p_fseek', 'p_file_read',
                     'fs_get_volume', 'fs_find', 'fs_find_close', 'nova_fs_ok',
                     'p_state_text', 'g100d_battery_percent', 'gd_font_call', 'gd_font_yield'):
            if name in self.sym:
                pc = self.sym[name]
                u.hook_add(UC_HOOK_CODE, self.io, name, pc, pc)
        self.call('feat_init')
        assert self.num('cfg_load_result') in (1, 2)

    def num(self, key, off=0):
        return struct.unpack('<i', self.u.mem_read(self.sym[key] + off, 4))[0]

    def put(self, addr, val):
        self.u.mem_write(addr, struct.pack('<I', val))

    def string(self, addr, n=64):
        return bytes(self.u.mem_read(addr, n)).split(b'\0')[0].decode()

    def io(self, u, addr, size, name):
        a, b, c, d = (u.reg_read(r) for r in REGS)
        ret = 0
        if name == 'p_fopen':
            path = self.string(a).upper()
            self.opened.append(path)
            self.stream, self.pos = self.files.get(path, b''), 0
            ret = 0 if path in self.files else -1
        elif name == 'p_fread':
            part = self.stream[self.pos:self.pos+b]
            self.reads.append((self.opened[-1], self.pos, b))
            ret = len(part)
            if part:
                u.mem_write(a, part)
            self.pos += ret
        elif name == 'p_fseek':
            self.pos = a
        elif name == 'p_fsize':
            ret = len(self.stream)
        elif name == 'p_file_read':
            ret = -1  # no GXL looks
        elif name == 'fs_get_volume':
            self.put(b, 1)
        elif name == 'fs_find':
            found = struct.unpack('<I', u.mem_read(u.reg_read(UC_ARM_REG_SP), 4))[0]
            # The third cube_list attempt uses the array API, not callbacks.
            limit = struct.unpack('<H', u.mem_read(b+6, 2))[0]
            names = self.order[:limit] if d else []
            for i, file in enumerate(names):
                u.mem_write(d + 128*i, file.encode('ascii').ljust(128, b'\0'))
            self.put(found, len(names))
        elif name == 'nova_fs_ok':
            ret = int(self.idle)
        elif name == 'p_state_text':
            u.mem_write(b, b'--:--\0')
        elif name == 'g100d_battery_percent':
            ret = -1
        u.reg_write(UC_ARM_REG_R0, ret & 0xffffffff)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def call(self, name, *args, timeout=15000000, count=0):
        u = self.u
        for reg, val in zip(REGS, args):
            u.reg_write(reg, val)
        u.reg_write(UC_ARM_REG_SP, STACK)
        u.reg_write(UC_ARM_REG_LR, STOP | 1)
        try:
            u.emu_start(self.sym[name] | 1, STOP, timeout=timeout, count=count)
        except UcError as err:
            raise RuntimeError(f'{name} at {u.reg_read(UC_ARM_REG_PC):#x}') from err
        assert u.reg_read(UC_ARM_REG_PC) == STOP, name
        return u.reg_read(UC_ARM_REG_R0)

    def key(self, idx):
        return self.string(self.sym['lut_name'] + idx * 20, 20)

    def selected(self):
        return self.num('cfg', LUT_OFFSET) - 1

    def saved(self):
        self.call('g100d_cfg_begin')
        data = bytes(self.u.mem_read(self.sym['nova_scratch'], 6144)).split(b'\0')[0]
        assert len(data) < 6144 and data.endswith(b'\nend\n')
        return data

    def output(self, idx):
        assert self.selected() == idx and self.num('g_state', 20) == self.num('g_state', 24) == 1
        table = bytes(self.u.mem_read(self.sym['lut_tab'], 2187))
        assert max(table) <= 63 and max(table) > min(table)
        front = self.num('g_packed_front')
        assert front in (0, 1)
        packed = bytes(self.u.mem_read(self.sym['g_packed_lut'] + 2916*front, 2916))
        assert any(packed)
        return table, packed

    def menu(self, counts):
        self.put(self.sym['stk'], 4)  # SC_LUT
        self.call('enter', 1)
        n = self.num('nlr')
        assert 3 <= n <= 400
        rows = self.sym['menu_rows']
        kinds = self.u.mem_read(rows, n)
        vals = struct.unpack(f'<{n}h', self.u.mem_read(rows + 400, 2*n))
        headers = [v for k, v in zip(kinds, vals) if k == 3]
        assert headers == counts, (headers, counts)
        items = {v: i for i, (k, v) in enumerate(zip(kinds, vals)) if k == 4}
        assert len(items) == sum(counts) == self.call('g100d_card_lut_count')
        assert sorted(items) == list(range(self.num('first_gx3'), self.num('n_luts')))
        if self.selected() >= 0:
            assert items[self.selected()] == self.num('L', SELECT_OFFSET)
        return items

def external_tests(target, files):
    from lut_card import encode_lut
    src = b'LUT_3D_SIZE 2\n0 0 0\n1 0 0\n0 1 0\n1 1 0\n0 0 1\n1 0 1\n0 1 1\n1 1 1\n'

    def boot(inputs, config=None, gx=0):
        disk = {**files, **{'A:\\LUTS\\'+k.upper(): v for k,v in inputs.items()}}
        if config:
            disk['A:\\NOVA.CFG'] = config
        for i in range(gx):
            disk[f'A:\\LUT{i+1:02}.GX3'] = b'GX3L\0\0SAMPLE'.ljust(16, b'\0') + bytes(2187)
        return Camera(target, disk, list(inputs))

    def group(cam, i):
        return cam.string(cam.call('g100d_lut_group', i))

    def label(cam, i):
        return cam.string(cam.call('g100d_lut_label', i))

    pack_count = struct.unpack_from('<H', files['A:\\NOVALUTS.BIN'], 4)[0]
    first = pack_count + 2
    trip = first + 1
    extra = encode_lut(src, name='湖边小景', group='我的旅行', uid='summer-24',
                       order=7, opacity=65, author='Example', version='v2.3',
                       desc='测试新分类。', base='CAMERA')
    second = encode_lut(src, name='AAA', group='我的旅行', uid='ice',
                        order=11, opacity=0, base='VLOG')
    minimal = (b'#NOVA_ID day\n#NOVA_NAME Day\n#NOVA_GROUP City\n#NOVA_BASE CAMERA\n'+src)
    bad = [src, b'TITLE "Sunrise"\n'+src, extra.replace(b'VLG', b'')[:22],
           extra.replace(b'CAMERA',b'INVALID'),extra.replace(b'65\n',b'101\n'),
           extra.replace(b'LUT_3D_SIZE 2',b'LUT_3D_SIZE 66'),
           extra.replace(b'summer-24',b'bad id'),b'#NOVA_NAME duplicate\n'+extra,
           b'LUT_1D_SIZE 2\n'+extra,extra.replace(b'Example',b'X'*32),
           b'#'+b'X'*2040+b'\n'+extra, extra.replace(b'Example',b'\xe0\x80')]
    for field in (b'ID',b'NAME',b'GROUP',b'BASE'):
        bad.append(b'\n'.join(line for line in extra.split(b'\n')
                              if not line.startswith(b'#NOVA_'+field+b' ')))
    inputs = {f'BAD{i}.CUB': data for i,data in enumerate(bad)}
    inputs.update({'LONG-FILE.CUB':extra,'BAD!.CUB':extra,'OLD.CUB':src})
    cam = boot({**inputs, 'SUN.CUB':second, 'VLGNEW.CUB':extra, 'DAY.CUB':minimal}, gx=1)
    assert cam.selected() == -1 and cam.num('n_cubes') == 3
    items = cam.menu([1,2])
    assert [i-first for i in items] == [2,1,0]
    assert label(cam, first+2) == 'Day'
    print('PASS: skip untagged, malformed, duplicate fields, 1D, invalid size, UTF-8 and names')
    assert group(cam, trip) == '我的旅行' and label(cam, trip) == '湖边小景'
    assert cam.call('feat_lut_base', trip) == 0  # explicit CAMERA overrides VLG filename
    assert cam.call('feat_lut_base', first) == 1
    cam.idle = False
    assert cam.call('g100d_preview_ready', trip) == 0
    cam.idle = True
    assert cam.call('feat_lut_preview', trip, BUF) == 0
    detail = cam.call('g100d_lut_details', trip)
    assert (cam.string(detail),cam.string(detail+32),cam.string(detail+48)) == ('Example','v2.3','测试新分类。')
    cam.call('lut_activate', items[trip], 0)
    assert cam.num('ui_lut_strength') == 65 and cam.selected() == trip
    cam.call('lut_activate', 1, 1)
    assert cam.num('ui_lut_strength') == 75
    cam.call('lut_activate', 2, 1)
    assert cam.call('feat_lut_base', trip) == 1 and cam.num('ui_lut_strength') == 75
    saved = cam.saved()
    assert b'lutid=summer-24\n' in saved and b'lutfile=VLGNEW.CUB\n' in saved
    renamed = extra.replace('湖边小景'.encode(), b'Trip').replace('我的旅行'.encode(), b'New group')
    after = boot({'TRIP.CUB': renamed, 'SUN.CUB': second}, saved)
    assert after.selected() == first and label(after, first) == 'Trip'
    assert group(after, first) == 'New group' and after.num('cfg_load_result') == 1
    assert after.call('feat_lut_base', first) == 1 and after.num('ui_lut_strength') == 75
    after.call('feat_lut_select', first+2)
    assert after.num('ui_lut_strength') == 0
    after.call('feat_lut_select', first+1)
    assert after.num('ui_lut_strength') == 75
    dup = boot({'COPY.CUB': extra,'VLGNEW.CUB': extra,'LAST.CUB':minimal}, saved)
    assert dup.selected() == -1 and dup.num('n_cubes') == 1 and label(dup,first) == 'Day'
    for invalid in (src,second,extra.replace(b'CAMERA',b'BROKEN')):
        missing = boot({'VLGNEW.CUB':invalid},saved)
        assert missing.selected() == -1
    print('PASS: no restoration by stale index, filename, mismatched or ambiguous ID')
    damaged = boot({'OK.CUB':minimal,'FAIL.CUB':extra[:-12]})
    damaged.call('feat_lut_select', first+1)
    previous = damaged.output(first)
    damaged.call('feat_lut_select', first+2)
    assert damaged.output(first) == previous and damaged.num('ui_lut_strength') == 100
    print('PASS: truncated body cannot replace the active LUT')
    many = {f'C{i:03}.CUB': encode_lut(src, name='Same', group=f'Group {i:03}',
            uid=f'{i:020}', base='CAMERA', order=i) for i in reversed(range(128))}
    full = boot(many, gx=16)
    start, end = first, first + 128
    assert full.num('n_luts') == end and full.num('first_cube') == start
    listing = full.menu([1]*128)
    assert list(listing)[:128] == list(reversed(range(start,end)))
    for i in range(start,end):
        full.call('feat_lut_set_base', i, 1)
        full.put(full.sym['cfg'] + LUT_OFFSET, i+1)
        full.put(full.sym['ui_lut_strength'], 37)
        full.call('g100d_remember_opacity')
    full.call('feat_lut_select', end)
    assert full.selected() == end-1
    snapshot = full.saved()
    assert snapshot.count(b'\nlc.') == 128
    reboot = boot(dict(reversed(list(many.items()))), snapshot, gx=16)
    assert reboot.num('cfg_load_result') == 1 and reboot.selected() == start
    for i in range(start, end):
        assert reboot.call('feat_lut_base', i) == 1 and reboot.call('g100d_lut_opacity', i) == 37
    print(f'PASS: {pack_count} pack + 2 companion + 128 CUB, 128 distinct groups, index {end}, CFG bytes',len(snapshot))
