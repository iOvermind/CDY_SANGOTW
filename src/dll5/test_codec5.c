/* Host test of codec.c as the San5 DLL sets it up: the spike 字碼表 (build/san5cht.tbl) and run-time path
 * codes in lead bytes F1-F9. Build and run: sh test_codec5.sh (after build.sh). */
#include <iconv.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "codec.h"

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

static int g_fail, g_pass;

static void check(int ok, const char *what) {
    if (ok) g_pass++;
    else { g_fail++; printf("FAIL %s\n", what); }
}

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

/* The San5 custom ranges (tools/codetable5.py). */
static int usable(unsigned code) {
    unsigned l = code >> 8, t = code & 0xff;
    if (t == 0x7f) return 0;
    return (l == 0x85 && t >= 0x40) || (l == 0x86 && t >= 0x40 && t <= 0xfc) || (l == 0xea && t >= 0xa5 && t <= 0xfc) ||
           (l == 0xeb && t >= 0x40 && t <= 0x9e) || (l == 0xec && t >= 0x9f && t <= 0xfc) || (l == 0xef && t >= 0x40 && t <= 0xfc);
}

int main(int argc, char **argv) {
    if (argc < 2) { fprintf(stderr, "usage: test_codec5 san5cht.tbl\n"); return 2; }
    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror(argv[1]); return 2; }
    char line[256];
    unsigned codes[1024];
    u16 chars[1024];
    int n = 0;
    while (fgets(line, sizeof line, f) && n < 1024) {
        unsigned code;
        char *eq = strchr(line, '=');
        if (!eq || sscanf(line, "%x", &code) != 1) continue;
        eq[1 + strcspn(eq + 1, "\r\n")] = 0;
        u16 w[4];
        utf8_to_u16(eq + 1, w);
        codec_add(code, w[0]);
        codes[n] = code;
        chars[n++] = w[0];
    }
    fclose(f);
    for (int i = 0; i < n; i++) {
        char what[64];
        unsigned char b[2] = {(unsigned char)(codes[i] >> 8), (unsigned char)codes[i]}, back[4], tmp[2];
        u16 got[4];
        snprintf(what, sizeof what, "table %04X in a usable range", codes[i]);
        check(usable(codes[i]), what);
        snprintf(what, sizeof what, "table %04X is not a cp932 character", codes[i]);
        check(!cp932_encode(chars[i], tmp), what);
        snprintf(what, sizeof what, "table %04X decodes and encodes back", codes[i]);
        check(codec_decode(b, 2, got, 4, NULL, NULL) == 1 && got[0] == chars[i] &&
              codec_encode(&chars[i], 1, back, 4, NULL) == 2 && !memcmp(back, b, 2), what);
    }
    printf("%d table entries\n", n);

    /* the test line of p13-r034, as the spike writes it */
    {
        u16 want[64], got[64];
        int wn = utf8_to_u16("啟說錄黃擊戶溫嗎歲檔", want);
        const unsigned char bytes[] = {0x85, 0x40, 0x86, 0xfc, 0xea, 0xa5, 0xea, 0xfc, 0xeb, 0x40,
                                       0xeb, 0x9e, 0xec, 0x9f, 0xec, 0xfc, 0xef, 0x40, 0xef, 0xfc};
        int gn = codec_decode(bytes, sizeof bytes, got, 64, NULL, NULL);
        check(gn == wn && !memcmp(got, want, 2 * wn), "every range decodes");
    }

    /* the save folder bytes of the exe format string at 0x4ADDE0 decodes to the folder a Japanese Windows makes */
    {
        const char *folder = "\\Koei\\35th\\\x8e\x4f\x9a\xa0\x8e\x75\x87\x58 with "
                             "\x83\x70\x83\x8f\x81\x5b\x83\x41\x83\x62\x83\x76\x83\x4c\x83\x62\x83\x67\\SAVEDATA.S5";
        u16 want[64], got[64];
        int wn = utf8_to_u16("\\Koei\\35th\\三國志Ⅴ with パワーアップキット\\SAVEDATA.S5", want);
        int gn = codec_decode((const unsigned char *)folder, (int)strlen(folder), got, 64, NULL, NULL);
        check(gn == wn && !memcmp(got, want, 2 * wn), "save folder decodes to the Unicode name");
    }

    /* run-time path codes: F1-F9, never in a usable range, never ending in 5C, and paths round trip */
    static const unsigned char leads[] = {0xf1, 0xf2, 0xf3, 0xf4, 0xf5, 0xf6, 0xf7, 0xf8, 0xf9};
    codec_runtime_leads(leads, sizeof leads);
    {
        static const char *const paths[] = {
            "C:\\Users\\王小明\\Documents",
            "C:\\Users\\陳說\\Documents", /* 說 is in the spike table at 86FC */
            "D:\\使用者\\ㄅㄆ溫\xf0\xa0\xae\xb7\\Documents\\Koei\\35th\\三國志Ⅴ with パワーアップキット\\SAVEDATA.S5",
        };
        for (unsigned i = 0; i < sizeof paths / sizeof paths[0]; i++) {
            u16 w[128], got[128];
            unsigned char b[256];
            unsigned missing;
            int wn = utf8_to_u16(paths[i], w);
            int added = codec_reserve(w, wn);
            int bn = codec_encode(w, wn, b, sizeof b, &missing);
            int gn = codec_decode(b, bn, got, 128, NULL, NULL);
            char what[200];
            snprintf(what, sizeof what, "path %s round trip", paths[i]);
            check(added >= 0 && !missing && gn == wn && !memcmp(got, w, 2 * wn), what);
        }
        u16 w[8];
        unsigned char b[16];
        int wn = utf8_to_u16("ㄅ", w);
        check(codec_encode(w, wn, b, sizeof b, NULL) == 2 && b[0] == 0xf1 && b[1] == 0x40, "first run-time code is F140");
        int total = 0, r = 0, bad = 0;
        for (u16 c = 0xa000; c < 0xa800 && r >= 0; c++) {
            r = codec_reserve(&c, 1);
            if (r <= 0) continue;
            total += r;
            unsigned char e[2];
            codec_encode(&c, 1, e, 2, NULL);
            unsigned code = e[0] << 8 | e[1];
            if (e[0] < 0xf1 || e[0] > 0xf9 || e[1] == 0x5c || usable(code)) bad++;
        }
        check(!bad, "run-time codes stay in F1-F9, outside the usable ranges, never 5C");
        check(r == -1, "the run-time range ends");
        printf("run-time codes: %d more after the paths\n", total);
    }
    printf("%d passed, %d failed\n", g_pass, g_fail);
    return g_fail != 0;
}
