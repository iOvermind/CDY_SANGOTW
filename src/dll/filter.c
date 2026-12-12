/* See filter.h. Scale2x/Scale3x are written from the published rules (AdvanceMAME, scale2x.it). */
#include "filter.h"

static uint32_t at(const uint32_t *p, int w, int h, int x, int y) {
    x = x < 0 ? 0 : x >= w ? w - 1 : x;
    y = y < 0 ? 0 : y >= h ? h - 1 : y;
    return p[y * w + x];
}

static uint32_t mean(uint32_t a, uint32_t b) {
    return ((a & 0xFEFEFE) >> 1) + ((b & 0xFEFEFE) >> 1) + (a & b & 0x010101);
}

/* The pixel of a checkerboard (its four neighbours one colour, itself another) takes the mean of the two. */
static void blend(const uint32_t *src, int w, int h, uint32_t *out) {
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            uint32_t e = src[y * w + x], l = at(src, w, h, x - 1, y), r = at(src, w, h, x + 1, y);
            uint32_t u = at(src, w, h, x, y - 1), d = at(src, w, h, x, y + 1);
            int board = l == r && u == d && l == u && e != l && x > 0 && y > 0 && x < w - 1 && y < h - 1;
            out[y * w + x] = board ? mean(e, l) : e;
        }
}

/* Scale2x of the whole w x h picture into out (2w x 2h). */
static void scale2x(const uint32_t *p, int w, int h, uint32_t *out) {
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            uint32_t E = p[y * w + x], B = at(p, w, h, x, y - 1), D = at(p, w, h, x - 1, y);
            uint32_t F = at(p, w, h, x + 1, y), H = at(p, w, h, x, y + 1);
            uint32_t *o = out + (2 * y) * (2 * w) + 2 * x;
            int on = B != H && D != F;
            o[0] = on && D == B ? D : E;
            o[1] = on && B == F ? F : E;
            o[2 * w] = on && D == H ? D : E;
            o[2 * w + 1] = on && H == F ? F : E;
        }
}

/* Scale3x of one pixel into the 3x3 block at o (row stride ow). */
static void scale3x_px(const uint32_t *p, int w, int h, int x, int y, uint32_t *o, int ow) {
    uint32_t A = at(p, w, h, x - 1, y - 1), B = at(p, w, h, x, y - 1), C = at(p, w, h, x + 1, y - 1);
    uint32_t D = at(p, w, h, x - 1, y), E = p[y * w + x], F = at(p, w, h, x + 1, y);
    uint32_t G = at(p, w, h, x - 1, y + 1), H = at(p, w, h, x, y + 1), I = at(p, w, h, x + 1, y + 1);
    uint32_t e[9];
    for (int i = 0; i < 9; i++) e[i] = E;
    if (B != H && D != F) {
        if (D == B) e[0] = D;
        if ((D == B && E != C) || (B == F && E != A)) e[1] = B;
        if (B == F) e[2] = F;
        if ((D == B && E != G) || (D == H && E != A)) e[3] = D;
        if ((B == F && E != I) || (H == F && E != C)) e[5] = F;
        if (D == H) e[6] = D;
        if ((D == H && E != I) || (H == F && E != G)) e[7] = H;
        if (H == F) e[8] = F;
    }
    for (int i = 0; i < 9; i++) o[(i / 3) * ow + i % 3] = e[i];
}

long filter_tmp(int bw, int bh) { return (long)bw * bh * (1 + 4 + 16); }

/* Dark rows between the picture's rows; each pixel lends an eighth to either side. */
static void crt(uint32_t *o, int ow, int oh, int s) {
    static const int weight[5][4] = {{256}, {256}, {256, 160}, {256, 256, 150}, {232, 256, 256, 150}};
    for (int y = 0; y < oh; y++) {
        uint32_t *row = o + y * ow, prev = row[0];
        int k = weight[s][y % s];
        for (int x = 0; x < ow; x++) {
            uint32_t c = row[x], n = row[x + 1 < ow ? x + 1 : x], v = 0;
            for (int sh = 0; sh < 24; sh += 8) {
                int ch = (6 * ((c >> sh) & 255) + ((prev >> sh) & 255) + ((n >> sh) & 255)) / 8;
                ch = ch * k * 9 / (256 * 8); /* the dark rows cost light: the rest a little brighter */
                v |= (uint32_t)(ch > 255 ? 255 : ch) << sh;
            }
            prev = c;
            row[x] = v;
        }
    }
}

void filter_rect(const uint32_t *src, int bw, int bh, int x, int y, int w, int h, int s, int flags, uint32_t *out,
                 uint32_t *tmp) {
    const uint32_t *p = src;
    if (flags & F_BLEND) {
        blend(src, bw, bh, tmp);
        p = tmp;
    }
    int ow = w * s;
    uint32_t *big = tmp + (long)bw * bh;
    if ((flags & F_SMOOTH) && s == 3) {
        for (int j = 0; j < h; j++)
            for (int i = 0; i < w; i++) scale3x_px(p, bw, bh, x + i, y + j, out + (3 * j) * ow + 3 * i, ow);
    } else if ((flags & F_SMOOTH) && (s == 2 || s == 4)) {
        scale2x(p, bw, bh, big);
        int bw2 = 2 * bw, bh2 = 2 * bh;
        const uint32_t *q = big;
        if (s == 4) {
            scale2x(big, bw2, bh2, big + (long)bw2 * bh2);
            q = big + (long)bw2 * bh2;
            bw2 *= 2;
        }
        for (int j = 0; j < h * s; j++)
            for (int i = 0; i < ow; i++) out[j * ow + i] = q[(long)(y * s + j) * bw2 + x * s + i];
    } else {
        for (int j = 0; j < h * s; j++)
            for (int i = 0; i < ow; i++) out[j * ow + i] = p[(y + j / s) * bw + x + i / s];
    }
    if ((flags & F_CRT) && s >= 2) crt(out, ow, h * s, s);
}
