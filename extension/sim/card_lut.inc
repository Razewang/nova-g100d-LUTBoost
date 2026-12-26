/* Included by feat_g100d.c. The SD and render scratch buffers are only used
 * in the NOVA task, never from the draw functions or the image hook. */
enum { CARD_HEADER = 2048, BASE_AUTO = 2, OPACITY_AUTO = 101 };
typedef struct {
    u16 order;
    char name[32], group[24], id[CARD_ID_LEN];
    u8 base, opacity, user_base, user_opacity, duplicate;
} card_meta;
static card_meta cards[CARD_CUBES];
#ifdef NOVA_BROWSE_CACHE
/* Incremented when the preview sampling, layout or colour math changes. */
enum { BROWSE_MAGIC = 0x31504c4e, BROWSE_HOT = 16 };
typedef struct {
    u32 key, patch[24], wedge[11];
    card_details detail;
} browse_chart;
typedef struct {
    u32 magic, source;
    browse_chart chart;
    u8 raw[1641], reserved[107];
    u32 check;
} browse_file;
_Static_assert(sizeof(browse_file) == 2048, "NLP1 layout");
static u32 fnv(const char *b, int n);
static u32 browse_source[CARD_CUBES];
static browse_chart hot[BROWSE_HOT];
static int hot_id[BROWSE_HOT];
static u32 hot_use[BROWSE_HOT], hot_clock;
static int browse_slot(int c, int create);
static void browse_init(void);
static void browse_flush(void);
/* File size + header (including the NOVA tags) + two separated data samples.
 * This is a cheap preview freshness check, never an authority for capture. */
static u32 browse_fingerprint(int size, char *buf, int got)
{
    if (size <= 0 || got != (size < CARD_HEADER ? size : CARD_HEADER)) return 0;
    u32 sig = fnv(buf, got) ^ (u32)size;
    if (size > CARD_HEADER) {
        for (int i = 0; i < 2; ++i) {
            int pos = i ? size - 512 : (size - 512) / 2;
            if (p_fseek(pos) || p_fread(buf + CARD_HEADER, 512) != 512) return 0;
            sig = sig * 16777619u ^ fnv(buf + CARD_HEADER, 512);
        }
    }
    return sig ? sig : 1;
}
#endif
static int has_vlog(const char *t);
static int fold(int c) { return c >= 'a' && c <= 'z' ? c - 32 : c; }
static int cmp_text(const char *a, const char *b)
{
    while (*a && fold((u8)*a) == fold((u8)*b)) { ++a; ++b; }
    return fold((u8)*a) - fold((u8)*b);
}
static int name_eq(const char *a, const char *b) { return !cmp_text(a,b); }
static int blank(char c) { return c == ' ' || c == '\t'; }
static int is_cube(int idx) { return idx >= first_cube && idx < first_cube + n_cubes; }
static card_meta *metadata(int idx) { return is_cube(idx) ? &cards[idx - first_cube] : 0; }

/* Text is passed to NOVA's BMP renderer. Reject malformed, control and
 * oversized values as a whole, especially IDs that might otherwise collide. */
static int copy_value(char *dst, int cap, const char *s, int id)
{
    int n = 0;
    while (s[n]) {
        unsigned c = (u8)s[n++];
        if (id && !((fold(c) >= 'A' && fold(c) <= 'Z') || (c >= '0' && c <= '9')
                    || c == '.' || c == '_' || c == '-')) return 0;
        if (c < 32 || c == 127 || (c >= 128 && c < 194) || c >= 240) return 0;
        if (c >= 194) {
            unsigned b = (u8)s[n++];
            if ((b & 192) != 128) return 0;
            if (c >= 224) {
                if ((c == 224 && b < 160) || (c == 237 && b >= 160)
                    || ((u8)s[n++] & 192) != 128) return 0;
            }
        }
        if (n >= cap) return 0;
    }
    if (!n) return 0;
    for (int j = 0; j <= n; ++j) dst[j] = s[j];
    return 1;
}
static int decimal(const char *v, int max)
{
    if (!*v) return -1;
    int n = 0;
    for (; *v; ++v) {
        if (*v < '0' || *v > '9') return -1;
        n = n * 10 + *v - '0';
        if (n > max) return -1;
    }
    return n;
}
static void reset_overrides(card_meta *m)
{
    m->user_base = BASE_AUTO;
    m->user_opacity = OPACITY_AUTO;
}

/* Read at most one header per entry. cube_convert handles the numeric rows
 * and the standard size/domain directives independently, at preview/apply. */
static int card_header(int c, card_meta *m, card_details *detail)
{
    static const char *const fields[] = {
        "NOVA_ID","NOVA_NAME","NOVA_GROUP","NOVA_BASE","LUT_3D_SIZE",
        "NOVA_ORDER","NOVA_OPACITY","NOVA_AUTHOR","NOVA_VERSION","NOVA_DESC"
    };
    char path[24], discard[96];
    unsigned seen = 0;
    m->name[0] = m->group[0] = m->id[0] = 0;
    m->duplicate = 0;
    m->order = 65535;
    m->base = BASE_AUTO;
    m->opacity = OPACITY_AUTO;
    reset_overrides(m);
    if (detail) detail->author[0] = detail->version[0] = detail->desc[0] = 0;
    const char *file = cube_names[c];
    int k = 0;
    for (; k < 8 && file[k] && file[k] != '.'; ++k) {
        int a = fold((u8)file[k]);
        if (!((a >= 'A' && a <= 'Z') || (a >= '0' && a <= '9') || a == '-' || a == '_')) return 0;
    }
    if (!k || !name_eq(file+k, ".CUB")) return 0;
    cube_path(path, file);
    u32 len;
    char *buf = (char *)p_scratch(&len);
    if (len <= CARD_HEADER || p_fopen(path)) return 0;
    int size = p_fsize();
    int want = size >= 0 && size < CARD_HEADER ? size : CARD_HEADER;
    int got = want ? p_fread(buf, want) : 0;
#ifdef NOVA_BROWSE_CACHE
    if (m == &cards[c] && len >= CARD_HEADER + 512)
        browse_source[c] = browse_fingerprint(size, buf, got);
#endif
    p_fclose();
    if (got <= 0 || got != want) return 0;
    char *end = buf + got, *s = buf;
    *end = 0;
    if (got >= 3 && (u8)s[0] == 239 && (u8)s[1] == 187 && (u8)s[2] == 191) s += 3;
    while (s < end && *s) {
        char *line = s;
        while (s < end && *s && *s != '\n' && *s != '\r') ++s;
        if (s == end && got != size) break; /* never accept a clipped field */
        if (s < end && !*s) return 0;
        *s++ = 0;
        while (blank(*line)) ++line;
        if (!*line) continue;
        if ((*line >= '0' && *line <= '9') || *line == '-' || *line == '+' || *line == '.') break;
        int comment = *line == '#';
        if (comment) ++line;
        while (blank(*line)) ++line;
        char *v = line;
        while (*v && !blank(*v) && *v != '=') ++v;
        if (*v) *v++ = 0;
        while (blank(*v) || *v == '=') ++v;
        char *tail = v;
        while (*tail) ++tail;
        while (tail > v && blank(tail[-1])) *--tail = 0;
        if (tail - v >= 2 && v[0] == '"' && tail[-1] == '"') { ++v; tail[-1] = 0; }
        if (!comment && name_eq(line, "LUT_1D_SIZE")) return 0;
        int tag = 0;
        while (tag < 10 && !name_eq(line, fields[tag])) ++tag;
        if (tag == 10 || comment == (tag == 4)) continue;
        if (seen & (1u << tag)) return 0;
        seen |= 1u << tag;
        int n;
        switch (tag) {
        case 0: if (!copy_value(m->id, sizeof m->id, v, 1)) return 0; break;
        case 1: if (!copy_value(m->name, sizeof m->name, v, 0)) return 0; break;
        case 2: if (!copy_value(m->group, sizeof m->group, v, 0)) return 0; break;
        case 3:
            if (name_eq(v, "VLOG")) m->base = 1;
            else if (name_eq(v, "CAMERA")) m->base = 0;
            else return 0;
            break;
        case 4: if (decimal(v,65) < 2) return 0; break;
        case 5:
            n = decimal(v,65535);
            if (n < 0) return 0;
            m->order = (u16)n;
            break;
        case 6:
            n = decimal(v,100);
            if (n < 0) return 0;
            m->opacity = (u8)n;
            break;
        default:
            if (*v && !copy_value(!detail ? discard : tag == 7 ? detail->author :
                tag == 8 ? detail->version : detail->desc,
                tag == 7 ? 32 : tag == 8 ? 16 : 96, v, 0)) return 0;
        }
    }
    return (seen & 31u) == 31u;
}

int g100d_card_lut_count(void) { return n_luts - first_gx3; }
const char *g100d_lut_label(int idx)
{
    if (idx < 0 || idx >= n_luts) return "";
    const card_meta *m = metadata(idx);
    return m && m->name[0] ? m->name : lut_name[idx];
}
const char *g100d_lut_group(int idx)
{
    const card_meta *m = metadata(idx);
    if (m && m->group[0]) return m->group;
    return feat_lut_is_card(idx) ? "On the card" : "Built-in";
}
int g100d_same_group(int a, int b)
{
    return name_eq(g100d_lut_group(a), g100d_lut_group(b));
}
static int card_compare(int a, int b)
{
    const char *ga = g100d_lut_group(a), *gb = g100d_lut_group(b);
    int d = name_eq(ga, "On the card") - name_eq(gb, "On the card");
    if (!d) d = cmp_text(ga, gb);
    const card_meta *ma = metadata(a), *mb = metadata(b);
    if (!d) d = (ma ? ma->order : 65535) - (mb ? mb->order : 65535);
    if (!d) d = cmp_text(g100d_lut_label(a), g100d_lut_label(b));
    if (!d) d = cmp_text(lut_name[a], lut_name[b]);
    return d;
}
/* Sort only the view. A saved selection always points at the actual file. */
int g100d_card_order(short *indices)
{
    int count = 0;
    for (int idx = first_gx3; idx < n_luts; ++idx) {
        int j = count++;
        while (j && card_compare(idx, indices[j-1]) < 0) {
            indices[j] = indices[j-1];
            --j;
        }
        indices[j] = (short)idx;
    }
    return count;
}

/* Duplicate/absent IDs deliberately fall back to filename-based identity. */
static const char *card_id(int c)
{
    return cards[c].duplicate ? "" : cards[c].id;
}
static const char *card_key(int c)
{
    const char *id = card_id(c);
    return *id ? id : cube_names[c];
}
static int default_opacity(const card_meta *m)
{
    if (m->user_opacity <= 100) return m->user_opacity;
    if (m->opacity <= 100) return m->opacity;
    return ui_lut_strength;
}
int g100d_lut_opacity(int idx)
{
    const card_meta *m = metadata(idx);
    return m && cfg.lut != idx + 1 ? default_opacity(m) : ui_lut_strength;
}
void g100d_remember_opacity(void)
{
    card_meta *m = metadata(cfg.lut - 1);
    if (m) m->user_opacity = m->opacity == ui_lut_strength ? OPACITY_AUTO : (u8)ui_lut_strength;
}
