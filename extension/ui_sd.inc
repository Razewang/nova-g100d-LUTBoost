/* Included after the platform SD gate. No filesystem work from display, input,
 * capture or rendering callbacks. The stream belongs to the menu task. */
#include "ui_sd.h"
#include "ui_layout.h"

unsigned ui_words[UI_BANK_BYTES / 4] __attribute__((section(".ui_bank"), aligned(64)));
unsigned ui_page;
static unsigned ui_failed;
#include "ui_background.inc"

/* FNV-1a over little-endian words. Expected values are linked into the app,
 * never read from the SD file. The file contains no pointers or dimensions. */
static unsigned ui_sum(void)
{
    unsigned h = 2166136261u;
    for (unsigned i = 0; i < UI_BANK_BYTES / 4; ++i)
        h = (h ^ ui_words[i]) * 16777619u;
    return h;
}

/* Called at boot and before menu_tick, including when idle so deferred loads
 * work as soon as the shutter, recorder, touch or native page releases us.
 * The transition read shares the preview gate, not the LUT conversion timer. */
static __attribute__((noinline)) int ui_prepare(unsigned want)
{
    if (want == ui_page || !want || want > UI_CLASSIC || (ui_failed & (1u << want))) return 0;
    if (g_strm_open || !fs_allowed(1) || g_shutter_exit) return 0;
    if (p_fopen("A:\\NOVAUI.BIN") != 0) {
        if (!p_recording()) ui_failed |= 1u << want;
        return 0;
    }
    int ok = 0;
    if (p_fsize() == UI_BANK_BYTES * 2 &&
        (want == UI_S9 || p_fseek(UI_BANK_BYTES) == 0)) {
        ui_page = UI_NONE;
        ok = p_fread(ui_words, UI_BANK_BYTES) == UI_BANK_BYTES &&
             ui_sum() == (want == UI_S9 ? UI_S9_SUM : UI_CLASSIC_SUM);
    }
    p_fclose();
    if (ok) {
        ui_page = want;
        if (want == UI_S9) {
            bg_load();
            ui_refresh_s9();
        }
    } else ui_failed |= 1u << want;
    return 1;  /* refresh after a load or a short/corrupt read */
}
