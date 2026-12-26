/* SD thumbnails are for the browser alone. No code on the capture path
 * accepts this data, including the native V-Log / camera style path. */
enum { PROBE, MISSING, DIRTY };
static u8 browse_state[MAXCUBE];
extern int nova_preview_ok(void);
static int cfg_write_safe_now(int open);

static void browse_init(void)
{
    hot_clock = 0;
    p_memset(hot_id, 0, sizeof hot_id);
    p_memset(hot_use, 0, sizeof hot_use);
    p_memset(browse_state, 0, sizeof browse_state);
    p_memset(browse_source, 0, sizeof browse_source);
}

static int browse_slot(int c, int create)
{
    int h = 0;
    for (int j = 0; j < BROWSE_HOT; ++j) {
        if (hot_id[j] == c + 1) return j;
        if (hot_use[j] < hot_use[h]) h = j;
    }
    if (!create) return -1;
    hot_id[h] = c + 1;
    hot_use[h] = ++hot_clock;
    p_memset(&hot[h], 0, sizeof hot[h]);
    return h;
}

static int browse_path(int c, char *path)
{
    const char *prefix = "a:\\LUTCACHE\\", *n = cube_names[c];
    while (*prefix) *path++ = *prefix++;
    int k = 0;
    for (; k < 8 && n[k] && n[k] != '.'; ++k) {
        int ch = fold((u8)n[k]);
        if (ch < 33 || ch > 126 || ch == '\\' || ch == '/' || ch == ':') return 0;
        *path++ = ch;
    }
    if (!k || !name_eq(n + k, ".CUB")) return 0;
    p_memcpy(path, ".NLP", 5);
    return 1;
}

static u32 chart_key(int idx)
{
    return 1u + g100d_lut_opacity(idx) + 128u * feat_lut_base(idx);
}

static u32 browse_check(const browse_file *f)
{
    return fnv((const char *)f, sizeof(*f) - sizeof(f->check));
}

/* The render band is free at init and between frames. Do not retain a
 * pointer into it across file operations on the original CUB. */
static browse_file *browse_read(int c)
{
    char path[28];
    u32 len;
    browse_file *f = p_scratch(&len);
    if (len < sizeof(*f) + CUBE_TABLE_BYTES || !browse_source[c] ||
        !browse_path(c, path) || p_fopen(path)) return 0;
    int ok = p_fsize() == sizeof(*f) && p_fread(f, sizeof(*f)) == sizeof(*f);
    p_fclose();
    if (!ok || f->magic != BROWSE_MAGIC || f->source != browse_source[c] ||
        f->check != browse_check(f)) return 0;
    card_details *d = &f->chart.detail;
    d->author[sizeof d->author - 1] = 0;
    d->desc[sizeof d->desc - 1] = 0;
    d->version[sizeof d->version - 1] = 0;
    return f;
}

static void browse_warm(void)
{
    for (int c = 0; c < n_cubes && c < BROWSE_HOT; ++c) {
        browse_file *f = browse_read(c);
        if (f) p_memcpy(&hot[browse_slot(c, 0)], &f->chart, sizeof f->chart);
        else browse_state[c] = MISSING;
    }
}

/* -1 defer, 0 normal read, 1 ready RGB, 2 ready table, 3 raw RAM hit.
 * No debounce on a memory hit. Only a small validated SD record can
 * bypass the original long-read idle timer. */
int g100d_preview_fetch(int idx, u8 *tab, u32 *patch, u32 *wedge)
{
    if (!is_cube(idx)) return 0;
    int c = idx - first_cube, h = browse_slot(c, 0);
    u32 key = chart_key(idx);
    if (h < 0 || hot[h].key != key) {
        int raw_hit = cache_find(c) >= 0;
        if (raw_hit && (h >= 0 || browse_state[c] != PROBE)) return 3;
        if (browse_state[c] != PROBE) return 0;
        if (!nova_preview_ok()) return -1;
        browse_file *f = browse_read(c);
        if (!f) { browse_state[c] = MISSING; return raw_hit ? 3 : 0; }
        h = browse_slot(c, 1);
        p_memcpy(&hot[h], &f->chart, sizeof f->chart);
        if (f->chart.key != key) {
            /* A changed base or opacity only needs the original 6-bit
             * preview lattice. Match feat_lut_preview's interpolation. */
            int vb = feat_lut_base(idx);
            u8 *raw = (u8 *)(f + 1);
            up6(raw, f->raw);
            if (vb) { resample_lift(raw, tab); raw = tab; }
            lut_blend(raw, tab, g100d_lut_opacity(idx), vb);
            return 2;
        }
    }
    hot_use[h] = ++hot_clock;
    p_memcpy(patch, hot[h].patch, sizeof hot[h].patch);
    p_memcpy(wedge, hot[h].wedge, sizeof hot[h].wedge);
    return 1;
}

void g100d_preview_finish(int idx, const u32 *patch, const u32 *wedge, int converted)
{
    if (!is_cube(idx)) return;
    int c = idx - first_cube, h = browse_slot(c, 1);
    hot_use[h] = ++hot_clock;
    browse_chart *chart = &hot[h];
    chart->key = chart_key(idx);
    p_memcpy(chart->patch, patch, sizeof chart->patch);
    p_memcpy(chart->wedge, wedge, sizeof chart->wedge);
    if (converted) {
        int slot = cache_find(c);
        if (slot < 0) return;
        p_memcpy(&chart->detail, &preview_details[slot], sizeof chart->detail);
        if (browse_state[c] == MISSING && browse_source[c]) browse_state[c] = DIRTY;
    }
}

/* At most one write per idle check. Never write to the CUB or settings.
 * Failed or interrupted records are disposable. Avoid a retry loop when
 * the card is full, read-only or has no LUTCACHE folder. */
static void browse_flush(void)
{
    for (int c = 0; c < n_cubes; ++c) if (browse_state[c] == DIRTY) {
        int h = browse_slot(c, 0), slot = cache_find(c);
        char path[28];
        u32 len;
        browse_file *f = p_scratch(&len);
        if (h < 0 || slot < 0 || len < sizeof(*f) || !browse_path(c, path)) {
            browse_state[c] = MISSING;
            continue;
        }
        if (!cfg_write_safe_now(0)) return;
        p_memset(f, 0, sizeof(*f));
        f->magic = BROWSE_MAGIC;
        f->source = browse_source[c];
        p_memcpy(&f->chart, &hot[h], sizeof f->chart);
        p_memcpy(f->raw, cube_cache[slot], sizeof f->raw);
        f->check = browse_check(f);
        browse_state[c] = p_file_write(path, f, sizeof(*f)) == sizeof(*f) &&
            browse_read(c) ? PROBE : MISSING;
        return;
    }
}
