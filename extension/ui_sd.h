#pragma once
/* The two groups share an aligned NOLOAD bank. Only the menu task changes it. */
enum { UI_NONE, UI_S9, UI_CLASSIC, UI_BANK_BYTES = 24 * 1024 };
extern unsigned ui_page;
extern unsigned ui_words[UI_BANK_BYTES / 4];
#define UI_BYTES ((const unsigned char *)ui_words)
unsigned ui_request(void);
void ui_refresh_s9(void);
enum { UI_BG_MAX = 8448 };
extern unsigned ui_bg_scale;
unsigned char *ui_bg_storage(void);
void ui_bg_draw(void);
