#pragma once

#define CARD_CUBES 128
#define CARD_GX3 16
#define CARD_ID_LEN 21

/* Keep long descriptions with the preview, not in 128 permanent records. */
typedef struct {
    char author[32], version[16], desc[96];
} card_details;

int g100d_card_lut_count(void);
int g100d_card_order(short *indices);
int g100d_same_group(int a, int b);
const char *g100d_lut_group(int idx);
const char *g100d_lut_label(int idx);
const card_details *g100d_lut_details(int idx);
int g100d_lut_opacity(int idx);
void g100d_remember_opacity(void);
int g100d_preview_ready(int idx);
#ifdef NOVA_BROWSE_CACHE
int g100d_preview_fetch(int idx, unsigned char *tab, unsigned *patch, unsigned *wedge);
void g100d_preview_finish(int idx, const unsigned *patch, const unsigned *wedge, int converted);
#endif
