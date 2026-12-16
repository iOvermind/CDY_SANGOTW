/* Host test of codec.c against the real 字碼表, and of strokes.h, with cp932 from iconv.
 * Build and run: sh test_codec.sh (needs build/san6cht.tbl and build/stroke_table.h from build.sh). */
#include <iconv.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "codec.h"
#include "strokes.h"

int cp932_decode(const unsigned char *s, int n, u16 *out, int cap) {
    static iconv_t cd;
    if (!cd) cd = iconv_open("UTF-16LE", "CP932");
    char buf[8], *in = (char *)s, *o = buf;
    size_t il = n, ol = sizeof buf;
    iconv(cd, NULL, NULL, NULL, NULL);
    if (iconv(cd, &in, &il, &o, &ol) == (size_t)-1) return 0;
    int units = (int)(sizeof buf - ol) / 2;
    if (units > cap) return 0;
    for (int i = 0; i < units; i++) out[i] = (u16)((unsigned char)buf[2 * i] | (unsigned char)buf[2 * i + 1] << 8);
    return units;
}

int cp932_encode(u16 c, unsigned char out[2]) {
    static iconv_t cd;
    if (!cd) cd = iconv_open("CP932", "UTF-16LE");
    char in2[2] = {(char)(c & 0xff), (char)(c >> 8)}, buf[4], *in = in2, *o = buf;
    size_t il = 2, ol = sizeof buf;
    iconv(cd, NULL, NULL, NULL, NULL);
    if (iconv(cd, &in, &il, &o, &ol) == (size_t)-1) return 0;
    int n = (int)(sizeof buf - ol);
    memcpy(out, buf, n);
    return n;
}

/* ---- helpers --------------------------------------------------------------------------------- */

static int g_fail, g_pass;

static int utf8_to_u16(const char *s, u16 *out) {
    int k = 0;
    const unsigned char *p = (const unsigned char *)s;
    while (*p) {
        unsigned cp;
        if (*p < 0x80) cp = *p++;
        else if (*p < 0xe0) { cp = (p[0] & 0x1f) << 6 | (p[1] & 0x3f); p += 2; }
        else if (*p < 0xf0) { cp = (p[0] & 0x0f) << 12 | (p[1] & 0x3f) << 6 | (p[2] & 0x3f); p += 3; }
        else { cp = (p[0] & 0x07) << 18 | (p[1] & 0x3f) << 12 | (p[2] & 0x3f) << 6 | (p[3] & 0x3f); p += 4; }
        if (cp >= 0x10000) { out[k++] = 0xd800 + ((cp - 0x10000) >> 10); out[k++] = 0xdc00 + ((cp - 0x10000) & 0x3ff); }
        else out[k++] = (u16)cp;
    }
    return k;
}

static void check(int ok, const char *what) {
    if (ok) g_pass++;
    else { g_fail++; printf("FAIL %s\n", what); }
}

static void hex(const unsigned char *b, int n, char *out) {
    for (int i = 0; i < n; i++) sprintf(out + 3 * i, "%02x ", b[i]);
    out[3 * n] = 0;
}

/* bytes decode to text, and text encodes back to the same bytes */
static void roundtrip(const char *name, const char *bytes, int n, const char *text) {
    u16 want[256], got[256];
    unsigned char back[512];
    char a[1600], b[1600];
    int wn = utf8_to_u16(text, want);
    int gn = codec_decode((const unsigned char *)bytes, n, got, 256, NULL, NULL);
    check(gn == wn && !memcmp(got, want, 2 * wn), name);
    unsigned missing;
    int bn = codec_encode(want, wn, back, sizeof back, &missing);
    hex((const unsigned char *)bytes, n, a);
    hex(back, bn, b);
    if (bn != n || memcmp(back, bytes, n) || missing) printf("  want %s\n  got  %s\n", a, b);
    check(bn == n && !memcmp(back, bytes, n) && !missing, name);
}

static int load(const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f) { perror(path); exit(2); }
    char line[256];
    int n = 0;
    while (fgets(line, sizeof line, f)) {
        unsigned code;
        char *eq = strchr(line, '=');
        if (!eq || sscanf(line, "%x", &code) != 1) continue;
        eq[1 + strcspn(eq + 1, "\r\n")] = 0;
        u16 w[4];
        int k = utf8_to_u16(eq + 1, w);
        unsigned cp = k == 2 ? 0x10000 + ((w[0] - 0xd800) << 10) + (w[1] - 0xdc00) : w[0];
        codec_add(code, cp);
        n++;
    }
    fclose(f);
    return n;
}

/* text (UTF-8) in the game's encoding, NUL-terminated */
static void encoded(const char *text, char *out) {
    u16 w[32];
    unsigned missing;
    int n = codec_encode(w, utf8_to_u16(text, w), (unsigned char *)out, 31, &missing);
    out[n] = 0;
    check(!missing, text);
}

/* each name before every one after it, and after every one before it */
static void in_stroke_order(const char *const *names, int n) {
    char b[16][32];
    for (int i = 0; i < n; i++) encoded(names[i], b[i]);
    for (int i = 0; i < n; i++)
        for (int j = i + 1; j < n; j++) {
            char what[96];
            snprintf(what, sizeof what, "%s before %s", names[i], names[j]);
            check(by_strokes(b[i], b[j]) < 0 && by_strokes(b[j], b[i]) > 0, what);
        }
}

/* every table entry decodes to its character; it encodes back to its code unless cp932 has the character */
static void every_entry(const char *path, int *gaiji) {
    FILE *f = fopen(path, "rb");
    char line[256];
    *gaiji = 0;
    while (fgets(line, sizeof line, f)) {
        unsigned code;
        char *eq = strchr(line, '=');
        if (!eq || sscanf(line, "%x", &code) != 1) continue;
        eq[1 + strcspn(eq + 1, "\r\n")] = 0;
        unsigned char b[2] = {(unsigned char)(code >> 8), (unsigned char)code}, back[4], native[2];
        u16 want[4], got[8];
        int wn = utf8_to_u16(eq + 1, want);
        int gn = codec_decode(b, 2, got, 8, NULL, NULL);
        char what[64];
        snprintf(what, sizeof what, "table %04X=%s decodes", code, eq + 1);
        check(gn == wn && !memcmp(got, want, 2 * wn), what);
        int bn = codec_encode(want, wn, back, 4, NULL);
        int in932 = wn == 1 && cp932_encode(want[0], native) == 2;
        snprintf(what, sizeof what, "table %04X=%s encodes", code, eq + 1);
        check(in932 ? bn == 2 && !memcmp(back, native, 2) : bn == 2 && !memcmp(back, b, 2), what);
        if (code >= 0xf040 && code <= 0xf0a1) ++*gaiji;
    }
    fclose(f);
}

int main(int argc, char **argv) {
    if (argc < 2) { fprintf(stderr, "usage: test_codec san6cht.tbl\n"); return 2; }
    int n = load(argv[1]);
    int gaiji;
    every_entry(argv[1], &gaiji);
    check(gaiji == 57, "all 57 gaiji F040-F0A1 are in the table");
    printf("%d table entries, %d gaiji\n", n, gaiji);

    /* the exe's own format string, as the dialog bug saw it (.data rva 0x370858) */
    roundtrip("ｼﾅﾘｵ format", "\xbc\xc5\xd8\xb5%d (%3d\x94\x4e) :", 16, "ｼﾅﾘｵ%d (%3d年) :");
    /* its exe_tc replacement */
    roundtrip("劇本 format", "\x8c\x80\x96\x7b%d (%3d\x94\x4e) :", 16, "劇本%d (%3d年) :");
    roundtrip("halfwidth and fullwidth kana", "\xb1\xb2\x83\x41\x82\xa0", 6, "ｱｲアあ");
    roundtrip("gaiji 傕 in 李傕たち", "\x97\x9b\xf0\x46\x82\xbd\x82\xbf", 8, "李傕たち");
    roundtrip("gaiji 伷 (not in Big5)", "\x8d\x45\xf0\x5c", 4, "孔伷");
    roundtrip("Ⅵ is the NEC code", "\x87\x59", 2, "Ⅵ");

    /* characters outside cp932 use custom codes, and cp932 characters never do */
    {
        u16 w[8];
        unsigned char b[16];
        int wn = utf8_to_u16("說", w);
        int bn = codec_encode(w, wn, b, sizeof b, NULL);
        check(bn == 2 && b[0] == 0x85, "說 has a custom code in 0x85xx");
        wn = utf8_to_u16("張", w);
        bn = codec_encode(w, wn, b, sizeof b, NULL);
        check(bn == 2 && b[0] == 0x92 && b[1] == 0xa3, "張 keeps its cp932 code 92A3");
    }

    /* characters with no code: visible fallback, reported */
    {
        u16 w[8];
        unsigned char b[16];
        unsigned missing;
        int wn = utf8_to_u16("Aㄅ\xf0\xa0\xae\xb7" "B", w); /* A, bopomofo, U+20BB7, B */
        int bn = codec_encode(w, wn, b, sizeof b, &missing);
        check(bn == 6 && !memcmp(b, "A\x81\x48\x81\x48" "B", 6), "fallback ？ for chars with no code");
        check(missing == 0x3105, "first missing char reported");
    }

    /* buffer limits: never more than cap bytes, never half a character */
    {
        u16 w[8];
        unsigned char b[16];
        int wn = utf8_to_u16("劇本A", w);
        memset(b, 0xee, sizeof b);
        check(codec_encode(w, wn, b, 3, NULL) == 2 && b[2] == 0xee, "cap 3 stops before half a char");
        memset(b, 0xee, sizeof b);
        check(codec_encode(w, wn, b, 1, NULL) == 0 && b[0] == 0xee, "cap 1 writes nothing");
        check(codec_encode(w, wn, b, 5, NULL) == 5 && b[4] == 'A', "cap 5 fits exactly");
        check(codec_encode(w, wn, NULL, 0, NULL) == 5, "length query");
        u16 out[8];
        int k = codec_decode((const unsigned char *)"\x8c\x80\x96\x7b" "A", 5, out, 3, NULL, NULL);
        check(k == 1 && out[0] == 0x5287, "decode leaves room for a NUL and a surrogate pair");
        k = codec_decode((const unsigned char *)"A\x8c", 2, out, 8, NULL, NULL);
        check(k == 2 && out[0] == 'A', "lone lead byte at the end decodes to one unit");
    }

    /* ExtTextOutA spacing: one entry per byte in, one per unit out */
    {
        int dx[4] = {8, 8, 4, 7}, dxo[4];
        u16 out[8];
        int k = codec_decode((const unsigned char *)"\x8c\x80" "A", 3, out, 8, dx, dxo);
        check(k == 2 && dxo[0] == 16 && dxo[1] == 4, "spacing merges both bytes of a char");
    }

    /* the game's save folder: the format string's bytes decode to the folder a Japanese Windows makes */
    {
        const char *folder = "\\KOEI\\35th\\\x8e\x4f\x9a\xa0\x8e\x75\x87\x59 with "
                             "\x83\x70\x83\x8f\x81\x5b\x83\x41\x83\x62\x83\x76\x83\x4c\x83\x62\x83\x67\\NBDATA.S6";
        u16 want[64], got[64];
        int wn = utf8_to_u16("\\KOEI\\35th\\三國志Ⅵ with パワーアップキット\\NBDATA.S6", want);
        int gn = codec_decode((const unsigned char *)folder, (int)strlen(folder), got, 64, NULL, NULL);
        check(gn == wn && !memcmp(got, want, 2 * wn), "save folder decodes to the Unicode name");
    }

    /* names in the game's encoding (cp932, and the 字碼表's code for 黃) sort by strokes: 袁術 10 11, 孫權 10 22,
     * 曹丕 11 5, 張飛 11 9, 曹操 11 16, 黃忠 12 8, 劉備 15 12, 關羽 19 6, then －, which has no count */
    {
        static const char *const names[] = {"袁術", "孫權", "曹丕", "張飛", "曹操", "黃忠", "劉備", "關羽", "－"};
        in_stroke_order(names, sizeof names / sizeof names[0]);
        char b[8];
        encoded("黃", b);
        check((unsigned char)b[0] == 0x85 || (unsigned char)b[0] == 0x86, "黃 has a custom code");
        check(by_strokes("\x92\xa3", "\x92\xa3\x94\xf2") < 0, "張 before 張飛: the shorter first");
        check(by_strokes("\x92\xa3\x94\xf2", "\x92\xa3\xe4\x9a") == 0, "張飛 and 張苞 tie: 飛 and 苞 have 9");
        check(by_strokes("\x81\x7c", "\x82\xed") == 0, "－ and わ tie: neither has a count");
        check(stroke_count(0x5B53) == 3, "孓, which an IME may type (no code of the game's), has 3");
    }

    /* the other lists' cells: places (長 8, 洛 9), items (青 8, 倚 10), 軍團 (孫 10, 曹 11), the rulers of a rank
     * joined by ・ (袁 10, 曹 11; a name alone before the same name joined) */
    {
        static const char *const places[] = {"長安付近", "洛陽付近"}, *const items[] = {"青釭劍", "倚天劍"},
                                  *const units[] = {"孫權軍團", "曹操軍團"}, *const rulers[] = {"袁紹・曹操", "曹操", "曹操・劉備"};
        in_stroke_order(places, 2);
        in_stroke_order(items, 2);
        in_stroke_order(units, 2);
        in_stroke_order(rulers, 3);
        check(by_strokes("\x90\xc2\xf0\x69\x99\x98", "\x98\xdf\x93\x56\x99\x98") < 0,
              "青釭劍 with the game's 外字 F069 before 倚天劍");
    }

    /* paths from Windows come back unchanged: cp932, 字碼表, and run-time codes for the rest */
    {
        static const char *const paths[] = {
            "C:\\Users\\王小明\\Documents", /* all in cp932 */
            "C:\\Users\\陳說\\Documents",   /* 說 from the 字碼表 */
            "D:\\使用者\\ㄅㄆ\xf0\xa0\xae\xb7\\Documents\\KOEI\\35th\\三國志Ⅵ with パワーアップキット\\SAVEDA01.S6",
        };
        for (unsigned i = 0; i < sizeof paths / sizeof paths[0]; i++) {
            u16 w[128], got[128];
            unsigned char b[256];
            unsigned missing;
            int wn = utf8_to_u16(paths[i], w);
            int added = codec_reserve(w, wn);
            int bn = codec_encode(w, wn, b, sizeof b, &missing);
            int gn = codec_decode(b, bn, got, 128, NULL, NULL);
            char what[160];
            snprintf(what, sizeof what, "path %s round trip", paths[i]);
            check(added >= 0 && !missing && gn == wn && !memcmp(got, w, 2 * wn), what);
            int slash_ok = 1;
            for (int j = 0; j < bn; j++)
                if (b[j] >= 0x80) { j++; if (b[j] == 0x5c && (b[j - 1] == 0xeb || b[j - 1] == 0xec || b[j - 1] == 0xef)) slash_ok = 0; }
            check(slash_ok, "run-time codes never end in 5C");
        }
        u16 w[8];
        unsigned char b[16];
        int wn = utf8_to_u16("ㄅ", w);
        check(codec_reserve(w, wn) == 0, "a reserved char keeps its code");
        check(codec_encode(w, wn, b, sizeof b, NULL) == 2 && b[0] == 0xeb && b[1] == 0x40, "first run-time code is EB40");
        wn = utf8_to_u16("王A", w);
        check(codec_reserve(w, wn) == 0, "cp932 chars get no run-time code");
        int total = 0, r = 0;
        for (u16 c = 0xa000; c < 0xa400 && r >= 0; c++) { r = codec_reserve(&c, 1); if (r > 0) total += r; }
        check(r == -1, "the run-time range ends");
        printf("run-time codes: %d more after the paths\n", total);
    }

    printf("%d passed, %d failed\n", g_pass, g_fail);
    return g_fail != 0;
}
