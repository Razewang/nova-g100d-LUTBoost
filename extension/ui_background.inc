/* Optional S9 wallpaper. The menu task alternates with can_draw(), which owns
 * the very same temporary column buffer on the classic film screens. */
unsigned ui_bg_scale;
static unsigned bg_unavailable;

static unsigned bg_word(const unsigned char *p)
{
    return p[0] | (p[1] << 8) | (p[2] << 16) | ((unsigned)p[3] << 24);
}

static int bg_offset(const unsigned char *p, int band)
{
    return p[76 + 2*band] | (p[77 + 2*band] << 8);
}

/* Check every strip, row, run and end boundary once, before exposing the bank.
 * No SD-supplied coordinates or bytecode go directly to a pixel store. */
static unsigned bg_validate(const unsigned char *p, int size)
{
    if (size < 112 || size > UI_BG_MAX || bg_word(p) != 0x3147424eu) return 0;
    unsigned hash = 2166136261u;
    for (int j = 8; j < size; ++j) hash = (hash ^ p[j]) * 16777619u;
    if (hash != bg_word(p+4)) return 0;
    int scale = p[8], pos = 112;
    if (scale < 2 || scale > 4) return 0;
    for (int i = 0; i < 16; ++i) {
        unsigned c = bg_word(p + 12 + 4*i);
        if ((c >> 24) != 255 || (c & 0x008080u) || ((c >> 16 & 255) > 160)) return 0;
    }
    for (int band = 0; band < 18; ++band) {
        if (bg_offset(p, band) != pos) return 0;
        for (int y = 0; y < 24; y += scale) {
            int x = 0;
            while (x < 552) {
                if (pos >= size) return 0;
                int count = 1 + (p[pos++] >> 4);
                if (count == 16) {
                    if (pos >= size) return 0;
                    count += p[pos++];
                }
                x += count * scale;
            }
            if (x != 552) return 0;
        }
    }
    return pos == size ? (unsigned)scale : 0;
}

static void bg_load(void)
{
    if (ui_bg_scale || bg_unavailable || g_strm_open || !fs_allowed(1) || g_shutter_exit) return;
    if (p_fopen("A:\\NOVABG.BIN") != 0) {
        if (!p_recording()) bg_unavailable = 1;
        return;
    }
    int size = p_fsize();
    unsigned char *dst = ui_bg_storage();
    if (size >= 112 && size <= UI_BG_MAX && p_fread(dst, (u32)size) == size)
        ui_bg_scale = bg_validate(dst, size);
    p_fclose();
    if (!ui_bg_scale) bg_unavailable = 1;
}

/* Decode only the current 24-row band. The header, tabs and popups stay solid.
 * Repeat the same pixels across rows without allocating another scanline. */
typedef struct __attribute__((may_alias)) { u32 px[4]; } bg_quad;

void ui_bg_draw(void)
{
    int y0, y1, scale = (int)ui_bg_scale;
    if (g_prewarm_only) return;
    if (!scale || ui_page != UI_S9 || !g_rows(&y0, &y1) ||
        y0 < 48 || y1 > 480 || y0 % 24 || y1-y0 != 24) {
        g_clear(0xff000000u);
        return;
    }
    const unsigned char *data = ui_bg_storage();
    const unsigned char *p = data + bg_offset(data, y0/24-2);
    for (int y = y0; y < y1; y += scale) {
        u32 *row = g_row(y);
        const bg_quad black = {{0xff000000u,0xff000000u,0xff000000u,0xff000000u}};
        bg_quad *quads = (bg_quad *)row;
        for (int q = 0; q < 168/4; ++q) quads[q] = black;
        int x = 168;
        while (x < 720) {
            int run = *p++, count = 1 + (run >> 4);
            if (count == 16) count += *p++;
            u32 c = bg_word(data + 12 + 4*(run & 15));
            int end = x + count*scale;
            do { row[x++] = c; } while (x < end);
        }
        for (int j = 1; j < scale; ++j) {
            bg_quad *next = (bg_quad *)g_row(y+j);
            for (int k = 0; k < 720/4; ++k) next[k] = quads[k];
        }
    }
}
