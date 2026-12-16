/* Names in stroke order (docs/adr/0003), by the rule of zhuyin.h's zy_by_strokes: the first characters'
 * strokes, the next characters' while those are equal, then the shorter name first. A character without a count
 * (not Han, or not in 全字庫) goes after every one with. Plain C on codec.c, so test_codec.c runs it on the host. */
#include "stroke_table.h" /* tools/zhuyin.py strokes */

static int stroke_count(unsigned w) {
    unsigned i = w - STROKES_FIRST;
    return i < sizeof g_strokes && g_strokes[i] ? g_strokes[i] : 99;
}

/* a and b NUL-terminated in the game's encoding; < 0, 0 or > 0. */
static int by_strokes(const char *a, const char *b) {
    u16 wa[32], wb[32];
    int na = codec_decode((const unsigned char *)a, (int)strlen(a), wa, 32, NULL, NULL);
    int nb = codec_decode((const unsigned char *)b, (int)strlen(b), wb, 32, NULL, NULL);
    for (int i = 0; i < na && i < nb; i++) {
        int sa = stroke_count(wa[i]), sb = stroke_count(wb[i]);
        if (sa != sb) return sa - sb;
    }
    return na - nb;
}
