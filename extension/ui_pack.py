"""Partition the already-pruned, RLE-encoded UI bitmaps. Keep metrics in ROM."""
import re
import struct

from asset_pack import compact, glyph_stream, rle_decode_4bit, _icon_names

BANK = 24 * 1024
LABELS = {'F_LBIG_g', 'F_LNAME_g', 'F_LSM_g'}
S9 = {'F_S9P_g', 'F_S9IT_g', 'F_S9IS_g', 'F_S9IB_g'}
TABLE = re.compile(r'(static const glyph |const icon )(\w+)\[\]=\{([^;]+)\};')
RECORD = re.compile(r'\{(\d+)((?:,-?\d+)*)\}')


def edit(src, before, after, count=1):
    if src.count(before) != count:
        raise ValueError(f'Unexpected UI source layout at {before!r}')
    return src.replace(before, after)


def word_sum(data):
    h = 2166136261
    for (word,) in struct.iter_unpack('<I', data):
        h = ((h ^ word) * 16777619) & 0xffffffff
    return h


def array(src, name):
    line, = re.findall(r'^.*? ' + name + r'\[\]=\{([0-9,]+)\};$', src, re.M)
    return bytes(map(int, line.rstrip(',').split(',')))


def partition(assets, gd, header, out):
    original = array(assets, 'asset_blob')
    s9 = array(assets, 'asset_blob_s9')
    extra = array(gd, 'gdart')
    visibility = _icon_names(header).index('IC_VISIBILITY')
    resident, classic, entries = [], [], {}
    seen = set()
    for table in TABLE.finditer(assets + '\n' + gd):
        name = table[2]
        if name == 'F_S9L_g':  # replaced by the camera font service in slim.py
            continue
        if name.startswith('F_S9') and name not in S9:
            raise ValueError('Unmapped S9 font ' + name)
        if name in seen:
            raise ValueError('Duplicate glyph table ' + name)
        seen.add(name)
        source = s9 if name in S9 else extra if name == 'gdico' else original
        for i, rec in enumerate(RECORD.finditer(table[3])):
            fields = list(map(int, rec[0][1:-1].split(',')))
            if fields == [0]:
                continue
            off = fields[0]
            w, h = fields[1:3] if name == 'icons_M' else fields[3:5]
            if not w * h:
                continue
            data = glyph_stream(source, off, w*h)
            rle_decode_4bit(data, w*h)
            if source is original:
                entries[name, i] = data
                (classic if name in LABELS or name == 'icons_M' else resident).append(data)
    if not (S9 | LABELS | {'icons_M', 'gdico'}) <= seen:
        raise ValueError('Incomplete bitmap tables')
    common = entries['icons_M', visibility]
    core, core_off = compact(resident)
    # Live LUT only draws the visibility icon. Offset zero in both banks lets
    # the S9 -> Live LUT -> S9 round trip stay in the initially loaded bank.
    other, classic_off = compact([c for c in classic if c != common])
    classic_off = {c: len(common) + i for c, i in classic_off.items()}
    classic_off[common] = 0
    banks = [common + s9 + extra, common + other]
    sizes = list(map(len, banks))
    if max(sizes) > BANK:
        raise ValueError(f'UI bank overflow {sizes}')
    pages = [b.ljust(BANK, b'\0') for b in banks]
    (out/'NOVAUI.BIN').write_bytes(b''.join(pages))
    (out/'ui_layout.h').write_text(
        f'#define UI_S9_SUM 0x{word_sum(pages[0]):08x}u\n'
        f'#define UI_CLASSIC_SUM 0x{word_sum(pages[1]):08x}u\n'
        f'#define UI_S9_ART (UI_BYTES + {len(common)})\n'
        f'#define UI_GD_ART (UI_BYTES + {len(common)+len(s9)})\n', encoding='ascii')

    def relocate(table):
        name = table[2]
        if name.startswith('F_S9'):
            return table[0]
        external = name in LABELS or name == 'icons_M'
        target, offsets = (pages[1], classic_off) if external else (core, core_off)
        indices = iter(range(table[3].count('{')))

        def move(rec):
            data = entries.get((name, next(indices)))
            if data is None:
                return rec[0]
            off = offsets[data]
            assert target[off:off+len(data)] == data
            return '{' + str(off) + rec[2] + '}'

        return table[1] + name + '[]={' + RECORD.sub(move, table[3]) + '};'

    assets = TABLE.sub(relocate, assets)
    assets = re.sub(r'const unsigned char asset_blob_s9\[\]=\{[^}]+\};', '', assets)
    assets = re.sub(r'const unsigned char asset_blob\[\]=\{[^}]+\};',
                    'const unsigned char asset_blob[]={' + ','.join(map(str, core)) + '};', assets)
    gd = re.sub(r'static const u8 gdart\[\]=\{[^}]+\};', '', gd)
    (out/'gd_icons.inc').write_text(gd, encoding='utf8')
    print(f'UI: resident {len(core)} B, SD banks {sizes}, shared {len(common)} B, '
          f'{len(classic)} classic icons and label glyphs')
    return assets


def install(srcs, out, pc, up):
    """Transform only this build's generated copies, never the reference target."""
    def patch(file, change):
        idx, = [i for i, p in enumerate(srcs) if p.name == file]
        text = change(srcs[idx].read_text(encoding='utf8'))
        srcs[idx] = out/file
        srcs[idx].write_text(text, encoding='utf8')

    inc = '#include "ui_sd.h"\n'
    gd = (pc/'gd_icons.inc').read_text(encoding='utf8')
    patch('assets.c', lambda s: partition(s, gd, up/'assets.h', out))

    def classic(s):
        gate = '''    if (ui_page != UI_CLASSIC && !(ui_page && id == IC_VISIBILITY)) {
        g_fill(x + 10, y + 10, 6, 6, c);
        return;
    }
'''
        s = edit(s, '    const icon *ic = &set[id];', gate + '    const icon *ic = &set[id];', 2)
        s = edit(s, 'glyph_draw(&g, asset_blob, x, y, c);', 'glyph_draw(&g, UI_BYTES, x, y, c);')
        return inc + edit(s, 'asset_blob + ic->off', 'UI_BYTES + ic->off')

    def can(s):
        # Only can_draw uses these scratch columns. No film textures are evicted.
        s = edit(s, 'static can_col cols[MAX_COLS];', '''static can_col cols[MAX_COLS] __attribute__((aligned(64)));
_Static_assert(sizeof(cols) == UI_BG_MAX, "Unexpected film scratch size");
unsigned char *ui_bg_storage(void) { return (unsigned char *)cols; }''')
        s = edit(s, 'const slot *c = find_slot(film); if (!c) return;', '''const slot *c = find_slot(film); if (!c) return;
    if (ui_bg_scale && ui_page != UI_CLASSIC) return;
    ui_bg_scale = 0;''')
        # Never cache a canister painted with missing or wrong label textures.
        s = edit(s, 'slot *s = find_slot(film);', '''slot *s = find_slot(film);
    if (!s && ui_page != UI_CLASSIC) return 0;''')
        return inc + edit(s, 'asset_blob + g->off', 'UI_BYTES + g->off')

    def s9(s):
        s = edit(s, 'g_clear(C9_BG);', 'ui_bg_draw();', 2)
        s = edit(s, '#define C9_GREY   RGB(78,78,78)',
                 '#define C9_GREY   (ui_bg_scale ? RGB(136,130,140) : RGB(78,78,78))')
        s = edit(s, 'if (k & 1) {} else g_fill(', 'if ((k & 1) || ui_bg_scale) {} else g_fill(')
        s = s.replace('asset_blob_s9', 'UI_S9_ART')
        s = edit(s, 'glyph_1x(g,gdart,', 'glyph_1x(g,UI_GD_ART,')
        # Recompute cached row values when a deferred load finishes. Without
        # pictograms use the original native text / numeric popup choices.
        s = edit(s, 'x->glyph != 0xffff ? picto_of(x->glyph) : -1;',
                 'ui_page == UI_S9 && x->glyph != 0xffff ? picto_of(x->glyph) : -1;', 2)
        s += '\nvoid ui_refresh_s9(void) { cache_sub = -1; }\n'
        s = edit(s, 'char b[4]; utf8_cp(b, 0xE000u + (unsigned)id);', '''if (ui_page != UI_S9) {
        char tag[12];
        fmt_int(tag, id + 1);
        g_textb_c(&F_SM, cx, cy + 6, f == &F_S9IB ? "<" : tag, c, 0);
        return;
    }
    char b[4]; utf8_cp(b, 0xE000u + (unsigned)id);''')
        s = edit(s, 'unsigned ix=next_cp(&p)-0xe100;', '''unsigned ix=next_cp(&p)-0xe100;
 if(draw && ui_page != UI_S9) {
    g_textb(&F_SM,x,cy+6,"--",c,0);
    draw=0;
 }''')
        return inc + '#include "ui_layout.h"\n' + s

    def platform(s):
        s = edit(s, 'int nova_fs_ok(void) { return fs_allowed(0); }',
                 '#include "ui_sd.inc"\nint nova_fs_ok(void) { return fs_allowed(0); }')
        s = edit(s, '    g100d_cfg_begin();', '    g100d_cfg_begin();\n    ui_prepare(UI_S9);')
        s = edit(s, '            if(!resume){ if(om==1u)menu_open();',
                 '            if(!resume){ ui_failed=0; if(om==1u)menu_open();')
        return edit(s, '            int anim = menu_animating();', '''            if (ui_prepare(ui_request())) {
                g_need_prewarm = g_ui_dirty = 1u;
                g_hash_valid = 0;
            }
            int anim = menu_animating();''')

    patch('gfx.c', classic)
    patch('can_g100d_generated.c', can)
    patch('s9.c', s9)
    patch('plat_g100d.c', platform)
    patch('menu_g100d_port.c', lambda s: inc + s + '''
unsigned ui_request(void)
{
    if (!g_open) return s9_is_open() ? UI_S9 : UI_NONE;
    if (stk[sp].scr == SC_LUT) return ui_page ? ui_page : UI_S9;
    return UI_CLASSIC;
}
''')

    # NOVAUI.BIN must already have been packed from the original RLE bytes.
    from slim import pack_main_assets
    assets, gfx, _ = pack_main_assets((out/'assets.c').read_text('utf8'),
                                      (out/'gfx.c').read_text('utf8'), None, resident=True)
    (out/'assets.c').write_text(assets, encoding='utf8')
    (out/'gfx.c').write_text(gfx, encoding='utf8')
