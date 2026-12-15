#include "codec.h"

static unsigned g_table[65536]; /* inside code -> Unicode code point, 0 = not in the table */
static u16 g_rev[65536];        /* BMP code point -> inside code from the table, 0 = none */
static struct { unsigned cp; u16 code; } g_astral[256];
static int g_nastral;

void codec_add(unsigned code, unsigned cp) {
    if (code > 0xffff || !cp) return;
    g_table[code] = cp;
    if (cp < 0x10000) {
        if (!g_rev[cp]) g_rev[cp] = (u16)code;
    } else if (g_nastral < (int)(sizeof g_astral / sizeof g_astral[0])) {
        g_astral[g_nastral].cp = cp;
        g_astral[g_nastral++].code = (u16)code;
    }
}

static int is_lead(unsigned char b) { return (b >= 0x81 && b <= 0x9f) || (b >= 0xe0 && b <= 0xfc); }

int codec_decode(const unsigned char *s, int n, u16 *out, int cap, const int *dx_in, int *dx_out) {
    int k = 0;
    for (int i = 0; i < n && k + 2 < cap;) {
        int step = (is_lead(s[i]) && i + 1 < n) ? 2 : 1;
        unsigned cp = step == 2 ? g_table[(s[i] << 8) | s[i + 1]] : 0;
        int units;
        if (cp >= 0x10000) {
            out[k] = (u16)(0xd800 + ((cp - 0x10000) >> 10));
            out[k + 1] = (u16)(0xdc00 + ((cp - 0x10000) & 0x3ff));
            units = 2;
        } else if (cp) {
            out[k] = (u16)cp;
            units = 1;
        } else {
            units = cp932_decode(s + i, step, out + k, cap - k);
            if (units <= 0) { out[k] = '?'; units = 1; }
        }
        if (dx_in) {
            dx_out[k] = dx_in[i] + (step == 2 ? dx_in[i + 1] : 0);
            for (int u = 1; u < units; u++) dx_out[k + u] = 0;
        }
        k += units;
        i += step;
    }
    return k;
}

static unsigned astral_code(unsigned cp) {
    for (int i = 0; i < g_nastral; i++)
        if (g_astral[i].cp == cp) return g_astral[i].code;
    return 0;
}

int codec_encode(const u16 *w, int n, unsigned char *out, int cap, unsigned *missing) {
    int k = 0;
    if (missing) *missing = 0;
    for (int i = 0; i < n; i++) {
        unsigned char b[2];
        int len = 0;
        unsigned code = 0, cp = w[i];
        if (cp >= 0xd800 && cp < 0xdc00 && i + 1 < n && w[i + 1] >= 0xdc00 && w[i + 1] < 0xe000) {
            cp = 0x10000 + ((cp - 0xd800) << 10) + (w[++i] - 0xdc00);
            code = astral_code(cp);
        } else if (!(code = g_rev[cp])) { /* the table first: San4 and San5 give some cp932 characters codes */
            len = cp932_encode((u16)cp, b);
        }
        if (!len) {
            if (!code) {
                code = CODEC_FALLBACK;
                if (missing && !*missing) *missing = cp;
            }
            b[0] = (unsigned char)(code >> 8);
            b[1] = (unsigned char)code;
            len = 2;
        }
        if (out) {
            if (k + len > cap) break;
            for (int j = 0; j < len; j++) out[k + j] = b[j];
        }
        k += len;
    }
    return k;
}

static unsigned char g_leads[16] = {0xeb, 0xec, 0xef};
static unsigned g_nleads = 3, g_lead, g_trail = 0x40;

void codec_runtime_leads(const unsigned char *leads, int n) {
    if (n < 0) n = 0;
    if (n > (int)sizeof g_leads) n = (int)sizeof g_leads;
    for (int i = 0; i < n; i++) g_leads[i] = leads[i];
    g_nleads = (unsigned)n;
    g_lead = 0;
    g_trail = 0x40;
}

/* Next free run-time code, or 0 once the run-time leads are used up. */
static unsigned next_runtime_code(void) {
    while (g_lead < g_nleads) {
        unsigned t = g_trail++;
        if (t > 0xfc) { g_lead++; g_trail = 0x40; continue; }
        if (t == 0x5c || (t > 0x7e && t < 0xa1)) continue;
        return (unsigned)g_leads[g_lead] << 8 | t;
    }
    return 0;
}

int codec_reserve(const u16 *w, int n) {
    int added = 0;
    for (int i = 0; i < n; i++) {
        unsigned cp = w[i], have;
        unsigned char b[2];
        if (cp >= 0xd800 && cp < 0xdc00 && i + 1 < n && w[i + 1] >= 0xdc00 && w[i + 1] < 0xe000) {
            cp = 0x10000 + ((cp - 0xd800) << 10) + (w[++i] - 0xdc00);
            have = astral_code(cp);
        } else {
            have = g_rev[cp] || cp932_encode((u16)cp, b);
        }
        if (have) continue;
        unsigned code = next_runtime_code();
        if (!code) return -1;
        codec_add(code, cp);
        added++;
    }
    return added;
}
