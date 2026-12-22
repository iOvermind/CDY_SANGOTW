/* Applies the patches of tools/patch_build.py: decode the source, run the delta ops, encode again.
   Every encoder here is a port of the Python one that built the release files, so the output is the same
   to the byte: LS11 (tools/ls11.py), NPK (tools/san4_pictures.py), the PC-98 BIN resource
   (tools/pc98_fd.py), San1's PACKDATA pictures (tools/san1_pictures.py, tools/img_san1.py) and the .bmp and
   .ico files made of resources (tools/patch_build.py bmp_file, ico_file). */
#include "patch.h"

#include <stdlib.h>
#include <string.h>

typedef unsigned char u8;

static uint32_t le16(const u8 *p) { return p[0] | p[1] << 8; }
static uint32_t le32(const u8 *p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }
static uint32_t be32(const u8 *p) { return (uint32_t)p[0] << 24 | p[1] << 16 | p[2] << 8 | p[3]; }
static void put32le(u8 *p, uint32_t v) { p[0] = v; p[1] = v >> 8; p[2] = v >> 16; p[3] = v >> 24; }
static void put32be(u8 *p, uint32_t v) { p[0] = v >> 24; p[1] = v >> 16; p[2] = v >> 8; p[3] = v; }

const char *sg_strerror(int code)
{
    switch (code) {
    case SG_OK: return "ok";
    case SG_EFORMAT: return "patch file damaged";
    case SG_ESOURCE: return "source is not the Steam file";
    case SG_ENOMEM: return "out of memory";
    case SG_EDECODE: return "source does not decode";
    case SG_EOUTPUT: return "output differs from the expected one";
    }
    return "unknown error";
}

/* ---- growable buffer ---- */

typedef struct { u8 *d; size_t n, cap; int bad; } buf;

static void reserve(buf *b, size_t more)
{
    if (b->bad || b->n + more <= b->cap)
        return;
    size_t cap = b->cap ? b->cap : 4096;
    while (cap < b->n + more)
        cap *= 2;
    u8 *d = realloc(b->d, cap);
    if (!d) { b->bad = 1; return; }
    b->d = d;
    b->cap = cap;
}

static void put(buf *b, const void *p, size_t n)
{
    reserve(b, n);
    if (!b->bad) { memcpy(b->d + b->n, p, n); b->n += n; }
}

static void put1(buf *b, u8 v) { put(b, &v, 1); }

/* ---- SHA-256 ---- */

static const uint32_t K256[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};

#define ROR(x, n) ((x) >> (n) | (x) << (32 - (n)))

static void sha_block(uint32_t h[8], const u8 *p)
{
    uint32_t w[64], a, b, c, d, e, f, g, k, t1, t2;
    int i;
    for (i = 0; i < 16; i++)
        w[i] = be32(p + 4 * i);
    for (i = 16; i < 64; i++) {
        uint32_t s0 = ROR(w[i - 15], 7) ^ ROR(w[i - 15], 18) ^ w[i - 15] >> 3;
        uint32_t s1 = ROR(w[i - 2], 17) ^ ROR(w[i - 2], 19) ^ w[i - 2] >> 10;
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    a = h[0]; b = h[1]; c = h[2]; d = h[3]; e = h[4]; f = h[5]; g = h[6]; k = h[7];
    for (i = 0; i < 64; i++) {
        t1 = k + (ROR(e, 6) ^ ROR(e, 11) ^ ROR(e, 25)) + ((e & f) ^ (~e & g)) + K256[i] + w[i];
        t2 = (ROR(a, 2) ^ ROR(a, 13) ^ ROR(a, 22)) + ((a & b) ^ (a & c) ^ (b & c));
        k = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
    }
    h[0] += a; h[1] += b; h[2] += c; h[3] += d; h[4] += e; h[5] += f; h[6] += g; h[7] += k;
}

void sg_sha256(const unsigned char *d, size_t n, unsigned char out[32])
{
    uint32_t h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    u8 tail[128];
    size_t i, full = n & ~(size_t)63, rest = n - full;
    uint64_t bits = (uint64_t)n * 8;
    for (i = 0; i < full; i += 64)
        sha_block(h, d + i);
    memset(tail, 0, sizeof tail);
    if (rest)
        memcpy(tail, d + full, rest);
    tail[rest] = 0x80;
    size_t tl = rest < 56 ? 64 : 128;
    for (i = 0; i < 8; i++)
        tail[tl - 1 - i] = (u8)(bits >> (8 * i));
    for (i = 0; i < tl; i += 64)
        sha_block(h, tail + i);
    for (i = 0; i < 8; i++) {
        out[4 * i] = h[i] >> 24; out[4 * i + 1] = h[i] >> 16; out[4 * i + 2] = h[i] >> 8; out[4 * i + 3] = h[i];
    }
}

/* ---- PE resources (tools/rsrc.py, a file on disk) ---- */

typedef struct { const u8 *d; size_t n; uint32_t opt, nsec, secs; } pe_t;

static int pe_off(const pe_t *pe, uint32_t rva, size_t need, size_t *off)
{
    uint32_t i;
    for (i = 0; i < pe->nsec; i++) {
        const u8 *s = pe->d + pe->secs + 40 * i + 8;
        uint32_t vsize = le32(s), va = le32(s + 4), rawsize = le32(s + 8), raw = le32(s + 12);
        uint32_t span = vsize > rawsize ? vsize : rawsize;
        if (va <= rva && rva - va < span) {
            size_t o = (size_t)raw + (rva - va);
            if (o > pe->n || pe->n - o < need)
                return 0;
            *off = o;
            return 1;
        }
    }
    return 0;
}

/* label of a directory entry equals want (an ID in decimal, or a name) */
static int pe_label(const pe_t *pe, uint32_t root, uint32_t v, const char *want)
{
    if (!(v & 0x80000000u)) {
        const char *c = want;
        uint32_t id = 0;
        if (!*c)
            return 0;
        for (; *c; c++) {
            if (*c < '0' || *c > '9')
                return 0;
            id = id * 10 + (*c - '0');
        }
        return id == v;
    }
    size_t o, k, len;
    if (!pe_off(pe, root + (v & 0x7fffffff), 2, &o))
        return 0;
    len = le16(pe->d + o);
    if (len != strlen(want) || !pe_off(pe, root + (v & 0x7fffffff), 2 + 2 * len, &o))
        return 0;
    for (k = 0; k < len; k++)
        if (le16(pe->d + o + 2 + 2 * k) != (u8)want[k])
            return 0;
    return 1;
}

/* the entry of a table whose label is want (want NULL: the first), 0 if none */
static int pe_find(const pe_t *pe, uint32_t root, uint32_t table, const char *want, uint32_t *entry)
{
    size_t o;
    uint32_t k, count;
    if (!pe_off(pe, root + table, 16, &o))
        return 0;
    count = le16(pe->d + o + 12) + le16(pe->d + o + 14);
    if (!pe_off(pe, root + table, 16 + 8 * (size_t)count, &o))
        return 0;
    for (k = 0; k < count; k++) {
        uint32_t name = le32(pe->d + o + 16 + 8 * k), e = le32(pe->d + o + 20 + 8 * k);
        if (!want || pe_label(pe, root, name, want)) {
            *entry = e;
            return 1;
        }
    }
    return 0;
}

int sg_resource(const unsigned char *d, size_t n, const char *type, const char *name,
                const unsigned char **data, size_t *size)
{
    pe_t pe;
    uint32_t p, optsize, root, e1, e2, e3;
    size_t o;
    if (n < 0x40 || (p = le32(d + 0x3c)) > n - 24 || d[p] != 'P' || d[p + 1] != 'E')
        return SG_EDECODE;
    pe.d = d;
    pe.n = n;
    pe.nsec = le16(d + p + 6);
    optsize = le16(d + p + 20);
    pe.opt = p + 24;
    pe.secs = pe.opt + optsize;
    if ((size_t)pe.secs + 40 * (size_t)pe.nsec > n || pe.opt + 2 > n)
        return SG_EDECODE;
    uint32_t dirs = pe.opt + (le16(d + pe.opt) == 0x20b ? 112 : 96);
    if (dirs + 24 > n)
        return SG_EDECODE;
    root = le32(d + dirs + 16);
    if (!root || !pe_find(&pe, root, 0, type, &e1) || !(e1 & 0x80000000u) ||
        !pe_find(&pe, root, e1 & 0x7fffffff, name, &e2) || !(e2 & 0x80000000u) ||
        !pe_find(&pe, root, e2 & 0x7fffffff, NULL, &e3) || (e3 & 0x80000000u) ||
        !pe_off(&pe, root + e3, 8, &o))
        return SG_EDECODE;
    uint32_t rva = le32(d + o), sz = le32(d + o + 4);
    if (!pe_off(&pe, rva, sz, &o))
        return SG_EDECODE;
    *data = d + o;
    *size = sz;
    return SG_OK;
}

/* ---- LS11 (tools/ls11.py) ---- */

typedef struct { const u8 *d; size_t n, i; int k, bad; } bits_in;

static uint32_t bit_in(bits_in *b)
{
    if (b->i >= b->n) { b->bad = 1; return 0; }
    uint32_t v = b->d[b->i] >> (7 - b->k) & 1;
    if (++b->k == 8) { b->k = 0; b->i++; }
    return v;
}

static uint32_t code_in(bits_in *b)
{
    uint32_t a = 0, c = 0, v;
    int count = 0, k;
    do {
        v = bit_in(b);
        a = a << 1 | v;
        count++;
    } while (v && !b->bad && count < 30);
    if (count >= 30) b->bad = 1;
    for (k = 0; k < count; k++)
        c = c << 1 | bit_in(b);
    return a + c;
}

static int ls11_part(const u8 *blob, size_t csize, size_t size, const u8 *dic, u8 *out)
{
    bits_in b = {blob, csize, 0, 0, 0};
    size_t o = 0;
    while (o < size && !b.bad) {
        uint32_t c = code_in(&b);
        if (c < 256) {
            out[o++] = dic[c];
            continue;
        }
        uint32_t back = c - 256, n = code_in(&b) + 3;
        if (!back || back > o)
            return 0;
        while (n-- && o < size) {
            out[o] = out[o - back];
            o++;
        }
    }
    return !b.bad;
}

/* the decoded parts one after another */
static int ls11_unpack(const u8 *d, size_t n, buf *out)
{
    size_t p = 0x110, first;
    if (n < 0x11c || memcmp(d, "LS11", 4))
        return 0;
    first = be32(d + 0x118);
    if (first > n)
        return 0;
    for (; p + 12 <= first; p += 12) {
        uint32_t csize = be32(d + p), size = be32(d + p + 4), off = be32(d + p + 8);
        if (!csize && !size)
            break;
        if (off > n || n - off < csize)
            return 0;
        reserve(out, size);
        if (out->bad)
            return 0;
        if (csize == size)
            memcpy(out->d + out->n, d + off, size);
        else if (!ls11_part(d + off, csize, size, d + 0x10, out->d + out->n))
            return 0;
        out->n += size;
    }
    return 1;
}

typedef struct { buf *b; uint32_t acc; int n; } bits_out;

static void bits_put(bits_out *w, uint32_t v, int count)
{
    int k;
    for (k = count - 1; k >= 0; k--) {
        w->acc = w->acc << 1 | (v >> k & 1);
        if (++w->n == 8) { put1(w->b, (u8)w->acc); w->acc = 0; w->n = 0; }
    }
}

static void code_put(bits_out *w, uint32_t v)
{
    int n = 1;
    while (v > (1u << (n + 1)) - 3)
        n++;
    bits_put(w, (1u << n) - 2, n);
    bits_put(w, v - ((1u << n) - 2), n);
}

#define LS_HASH 65536

static uint32_t key3(const u8 *p) { return (uint32_t)p[0] << 16 | p[1] << 8 | p[2]; }
static uint32_t hash3(uint32_t k) { return (k * 0x9E3779B1u) >> 16 & (LS_HASH - 1); }

/* ls11.encode(): the 64 latest places with the same 3 bytes, newest first, within 4096 back */
static int ls11_encode(const u8 *d, size_t len, const u8 inv[256], buf *out)
{
    int32_t *head = malloc(LS_HASH * sizeof *head), *prev = malloc((len ? len : 1) * sizeof *prev);
    bits_out w = {out, 0, 0};
    size_t i = 0, k;
    if (!head || !prev) { free(head); free(prev); return 0; }
    for (k = 0; k < LS_HASH; k++)
        head[k] = -1;
    while (i < len) {
        size_t best_len = 0, best_back = 0, step;
        if (i + 3 <= len) {
            uint32_t key = key3(d + i);
            int32_t j = head[hash3(key)];
            int seen = 0;
            for (; j >= 0 && seen < 64; j = prev[j]) {
                if (i - j > 4096)
                    break;
                if (key3(d + j) != key)
                    continue;
                seen++;
                size_t n = 3;
                while (n < 256 && i + n < len && d[j + n] == d[i + n])
                    n++;
                if (n > best_len) { best_len = n; best_back = i - j; }
            }
        }
        if (best_len >= 3) {
            code_put(&w, 256 + (uint32_t)best_back);
            code_put(&w, (uint32_t)best_len - 3);
            step = best_len;
        } else {
            code_put(&w, inv[d[i]]);
            step = 1;
        }
        for (k = i; k < i + step; k++)
            if (k + 3 <= len) {
                uint32_t h = hash3(key3(d + k));
                prev[k] = head[h];
                head[h] = (int32_t)k;
            }
        i += step;
    }
    if (w.n)
        put1(out, (u8)(w.acc << (8 - w.n)));
    free(head);
    free(prev);
    return !out->bad;
}

/* ls11.pack() */
static int ls11_pack(const u8 *d, const u8 *sizes, uint32_t nparts, const u8 *dic, buf *out)
{
    u8 inv[256], seen[256] = {0};
    buf *blobs = calloc(nparts ? nparts : 1, sizeof *blobs);
    uint32_t k, off;
    size_t at = 0;
    int ok = blobs != NULL;
    for (k = 256; k-- > 0;) {
        inv[dic[k]] = (u8)k;
        seen[dic[k]] = 1;
    }
    for (k = 0; k < 256; k++)
        ok &= seen[k];
    for (k = 0; ok && k < nparts; k++) {
        uint32_t n = le32(sizes + 4 * k);
        ok = ls11_encode(d + at, n, inv, &blobs[k]);
        if (ok && blobs[k].n >= n) {
            blobs[k].n = 0;
            put(&blobs[k], d + at, n);
            ok = !blobs[k].bad;
        }
        at += n;
    }
    if (ok) {
        u8 e[12];
        put(out, "LS11", 4);
        reserve(out, 12);
        if (!out->bad) { memset(out->d + out->n, 0, 12); out->n += 12; }
        put(out, dic, 256);
        off = 0x110 + 12 * nparts + 4;
        for (k = 0; k < nparts; k++) {
            put32be(e, (uint32_t)blobs[k].n);
            put32be(e + 4, le32(sizes + 4 * k));
            put32be(e + 8, off);
            put(out, e, 12);
            off += (uint32_t)blobs[k].n;
        }
        memset(e, 0, 4);
        put(out, e, 4);
        for (k = 0; k < nparts; k++)
            put(out, blobs[k].d, blobs[k].n);
        ok = !out->bad;
    }
    for (k = 0; blobs && k < nparts; k++)
        free(blobs[k].d);
    free(blobs);
    return ok;
}

/* ---- NPK pictures (tools/img_san4.py npk, tools/san4_pictures.py encode) ---- */

static int npk_decode(const u8 *d, size_t n, uint32_t W, uint32_t h, u8 *out)
{
    uint32_t w4 = W / 4, y, flags = 0;
    size_t q = 0, o, size = (size_t)W * h;
    for (y = 0; y < h; y++) {
        uint32_t x = 0;
        o = (size_t)y * W;
        while (x < w4) {
            if (!(flags & 0xff00)) {
                if (q >= n) return 0;
                flags = d[q++] | 0xff00;
            }
            if (!(flags & 1)) {
                if (q + 2 > n || o + 4 > size) return 0;
                uint32_t a = d[q], b = d[q + 1], k;
                q += 2;
                for (k = 0; k < 4; k++) {
                    out[o++] = (b >> 3 & 1) | (b >> 6 & 2) | (a >> 1 & 4) | (a >> 4 & 8);
                    a = a << 1 & 0xff;
                    b = b << 1 & 0xff;
                }
                x++;
            } else {
                if (q >= n) return 0;
                uint32_t c = d[q++], m = (c & 31) + 1, back = (c >> 5 & 3) * 4 + 4, k;
                if (c & 0x80)
                    back *= W / 4;
                if (o + 4 * m > size) return 0;
                for (k = 0; k < 4 * m; k++, o++)
                    out[o] = o >= back ? out[o - back] : 0;
                x += m;
            }
            flags >>= 1;
        }
    }
    return 1;
}

static int npk_encode(const u8 *px, uint32_t W, uint32_t h, buf *out)
{
    uint32_t w4 = W / 4, y, x, k;
    uint32_t *units = malloc(((size_t)w4 * h + 1) * sizeof *units);
    uint32_t *cost = malloc((w4 + 1) * sizeof *cost);
    u8 *cn = malloc(w4 + 1), *cc = malloc(w4 + 1), *sm = malloc(w4 + 1), *scode = malloc(w4 + 1);
    size_t flag_at = 0, items = 0, i;
    int ok = units && cost && cn && cc && sm && scode;
    for (i = 0; ok && i < (size_t)w4 * h; i++)
        units[i] = (uint32_t)px[4 * i] << 24 | px[4 * i + 1] << 16 | px[4 * i + 2] << 8 | px[4 * i + 3];
    for (y = 0; ok && y < h; y++) {
        size_t row = (size_t)y * w4;
        for (x = 0; x < w4; x++) {
            size_t ix = row + x;
            uint32_t best = 0;
            u8 code = 0;
            for (k = 0; k < 4; k++) {
                int rows;
                for (rows = 0; rows < 2; rows++) {
                    size_t back = (k + 1) * (rows ? w4 : 1);
                    uint32_t n = 0;
                    if (ix < back)
                        continue;
                    while (n < 32 && x + n < w4 && units[ix + n - back] == units[ix + n])
                        n++;
                    if (n > best) { best = n; code = (u8)(k << 5 | (rows ? 0x80 : 0)); }
                }
            }
            cn[x] = (u8)best;
            cc[x] = code;
        }
        cost[w4] = 0;
        for (x = w4; x-- > 0;) {        /* costs in eighths: a literal 2.125 bytes, a copy 1.125 */
            uint32_t m;
            cost[x] = cost[x + 1] + 17;
            sm[x] = 0;
            for (m = 1; m <= cn[x]; m++)
                if (cost[x + m] + 9 < cost[x]) { cost[x] = cost[x + m] + 9; sm[x] = (u8)m; scode[x] = cc[x]; }
        }
        for (x = 0; x < w4;) {
            if (items % 8 == 0) { flag_at = out->n; put1(out, 0); }
            if (out->bad) { ok = 0; break; }
            if (sm[x]) {
                out->d[flag_at] |= 1 << (items % 8);
                put1(out, scode[x] | (sm[x] - 1));
                x += sm[x];
            } else {
                uint32_t a = 0, b = 0, j, v = units[row + x];
                for (j = 0; j < 4; j++) {
                    uint32_t p = v >> (24 - 8 * j) & 0xff, s = 3 - j;
                    a |= (p >> 3 & 1) << (4 + s) | (p >> 2 & 1) << s;
                    b |= (p >> 1 & 1) << (4 + s) | (p & 1) << s;
                }
                put1(out, (u8)a);
                put1(out, (u8)b);
                x++;
            }
            items++;
        }
    }
    free(units); free(cost); free(cn); free(cc); free(sm); free(scode);
    return ok && !out->bad;
}

/* ---- San1 PACKDATA pictures (tools/img_san1.py pack_planes, tools/san1_pictures.py encode) ---- */

static int san1_decode(const u8 *d, size_t n, uint32_t W, uint32_t h, u8 *out)
{
    uint32_t wb = W / 8, y, x, k, run = 0;
    size_t p = 4, row = wb;
    u8 *pl[3];
    if (n < 4 || le16(d) / 8 != wb || le16(d + 2) != h || !wb || wb > 80 || h < 2 || h > 400)
        return 0;
    pl[0] = malloc(3 * (size_t)wb * h);
    if (!pl[0])
        return 0;
    pl[1] = pl[0] + (size_t)wb * h;
    pl[2] = pl[1] + (size_t)wb * h;
    for (y = 0; y < 2; y++)
        for (x = 0; x < wb; x++)
            for (k = 0; k < 3; k++) {
                if (p >= n) goto fail;
                pl[k][y * row + x] = d[p++];
            }
    for (y = 2; y < h; y++)
        for (x = 0; x < wb; x++) {
            size_t o = y * row + x;
            for (k = 0; k < 3; k++) {
                if (run) {
                    run--;
                    pl[k][o] = pl[k][o - 2 * row];
                    continue;
                }
                if (p >= n) goto fail;
                u8 a = d[p++];
                if (a != 0x96) { pl[k][o] = a; continue; }
                if (p >= n) goto fail;
                u8 c = d[p++];
                if (c == 1) { pl[k][o] = 0x96; continue; }
                run = (c ? c : 256) - 1;
                pl[k][o] = pl[k][o - 2 * row];
            }
        }
    for (y = 0; y < h; y++)
        for (x = 0; x < wb; x++) {
            size_t o = y * row + x;
            for (k = 0; k < 8; k++) {
                u8 m = 0x80 >> k;
                out[(size_t)y * W + x * 8 + k] = (pl[0][o] & m ? 1 : 0) | (pl[1][o] & m ? 2 : 0) | (pl[2][o] & m ? 4 : 0);
            }
        }
    free(pl[0]);
    return 1;
fail:
    free(pl[0]);
    return 0;
}

static int san1_encode(const u8 *px, uint32_t W, uint32_t h, buf *out)
{
    uint32_t wb = W / 8, y, x, k, i;
    size_t total = 3 * (size_t)wb * h, s, at;
    u8 *pl = malloc(total ? total : 1), head[4];
    if (!pl || h < 2)
        return free(pl), 0;
    /* plane k of row y, byte x at pl[(y * wb + x) * 3 + k]: the order of the stream */
    for (y = 0; y < h; y++)
        for (x = 0; x < wb; x++)
            for (k = 0; k < 3; k++) {
                u8 v = 0;
                for (i = 0; i < 8; i++)
                    if (px[(size_t)y * W + x * 8 + i] >> k & 1)
                        v |= 0x80 >> i;
                pl[((size_t)y * wb + x) * 3 + k] = v;
            }
    head[0] = (u8)W; head[1] = (u8)(W >> 8); head[2] = (u8)h; head[3] = (u8)(h >> 8);
    put(out, head, 4);
    put(out, pl, 6 * (size_t)wb);
    at = 6 * (size_t)wb;
    for (s = at; s < total;) {
        size_t n = 0;
        while (s + n < total && n < 256 && pl[s + n] == pl[s + n - at])
            n++;
        if (n >= 2) {
            u8 r[2] = {0x96, (u8)n};
            put(out, r, 2);
            s += n;
            continue;
        }
        if (pl[s] == 0x96) {
            u8 r[2] = {0x96, 1};
            put(out, r, 2);
        } else
            put1(out, pl[s]);
        s++;
    }
    free(pl);
    return !out->bad;
}

/* ---- PC-98 BIN resources (tools/pc98_fd.py) ---- */

static uint32_t crc_table[256];

static uint32_t crc32_msb(const u8 *d, size_t n)
{
    uint32_t c = 0xffffffffu;
    size_t i;
    if (!crc_table[1]) {
        uint32_t k, j;
        for (k = 0; k < 256; k++) {
            uint32_t v = k << 24;
            for (j = 0; j < 8; j++)
                v = v & 0x80000000u ? v << 1 ^ 0x04C11DB7u : v << 1;
            crc_table[k] = v;
        }
    }
    for (i = 0; i < n; i++)
        c = c << 8 ^ crc_table[(c >> 24) ^ d[i]];
    return ~c;
}

static u8 seed(const u8 *key, size_t keylen, u8 salt)
{
    u8 a = 0;
    size_t k;
    if (keylen) {
        a = 0xff;
        for (k = 0; k < keylen; k++)
            a ^= key[k];
    }
    return (u8)~(a ^ salt);
}

static void keystream_xor(u8 *b, size_t n, u8 s)
{
    uint32_t e = s;
    size_t i;
    for (i = 0; i < n; i++) {
        e = (uint32_t)((((uint64_t)e << 12) + 0x24D69) % 0xAE529);
        uint32_t c = e << 8;
        uint32_t hi = (uint32_t)(((uint64_t)c * 0x77F2655Bu) >> 32);
        c = ((c - hi) >> 1) + hi;
        b[i] ^= (u8)(c >> 19);
    }
}

static void decrypt(u8 *b, size_t n, const u8 *key, size_t keylen, u8 salt)
{
    u8 s = seed(key, keylen, salt), r, p;
    size_t i;
    keystream_xor(b, n, s);
    r = (s >> 2) & 7;
    for (i = 0; i < n; i++) {
        u8 x = b[i];
        b[i] = r ? (u8)(x << r | x >> (8 - r)) : x;
        r = (x >> 2) & 7;
    }
    p = s;
    for (i = 0; i < n; i++) {
        u8 x = b[i];
        b[i] = x ^ p;
        p = x;
    }
}

static void encrypt(u8 *b, size_t n, const u8 *key, size_t keylen, u8 salt)
{
    u8 s = seed(key, keylen, salt), prev = s, r;
    size_t i;
    for (i = 0; i < n; i++)
        prev = b[i] = b[i] ^ prev;
    r = (s >> 2) & 7;
    for (i = 0; i < n; i++) {
        u8 y = b[i], x = r ? (u8)(y >> r | y << (8 - r)) : y;
        b[i] = x;
        r = (x >> 2) & 7;
    }
    keystream_xor(b, n, s);
}

/* pc98_fd.unpack_blob */
static int bin_unpack(const u8 *blob, size_t n, const u8 *key, size_t keylen, buf *out)
{
    u8 ring[4096];
    size_t i = 0, len;
    uint32_t size, flags = 0, r = 0xFEE;
    u8 *src;
    if (n < 13)
        return 0;
    size = le32(blob + 4);
    len = n - 13;
    src = malloc(len ? len : 1);
    if (!src)
        return 0;
    memcpy(src, blob + 13, len);
    decrypt(src, len, key, keylen, blob[12]);
    memset(ring, 0, sizeof ring);
    reserve(out, size);
    while (!out->bad && out->n < size && i < len) {
        flags >>= 1;
        if (!(flags & 0x100)) {
            flags = src[i++] | 0xff00;
            if (i >= len) break;
        }
        if (flags & 1) {
            u8 c = src[i++];
            out->d[out->n++] = c;
            ring[r] = c;
            r = (r + 1) & 0xfff;
        } else {
            if (i + 2 > len) break;
            uint32_t pos = src[i] | (src[i + 1] & 0xf0) << 4, m = (src[i + 1] & 0xf) + 3, k;
            i += 2;
            for (k = 0; k < m && out->n < size; k++) {
                u8 c = ring[(pos + k) & 0xfff];
                out->d[out->n++] = c;
                ring[r] = c;
                r = (r + 1) & 0xfff;
            }
        }
    }
    free(src);
    return !out->bad && out->n == size && crc32_msb(out->d, size) == le32(blob + 8);
}

/* pc98_fd.pack_blob: LZSS of literals only, encrypted */
static int bin_pack(const u8 *d, size_t n, const u8 *key, size_t keylen, u8 salt, buf *out)
{
    u8 head[13];
    size_t i, body;
    put32le(head, 1);
    put32le(head + 4, (uint32_t)n);
    put32le(head + 8, crc32_msb(d, n));
    head[12] = salt;
    put(out, head, 13);
    body = out->n;
    for (i = 0; i < n; i += 8) {
        size_t m = n - i < 8 ? n - i : 8;
        put1(out, (u8)((1u << m) - 1));
        put(out, d + i, m);
    }
    if (out->bad)
        return 0;
    encrypt(out->d + body, out->n - body, key, keylen, salt);
    return 1;
}

/* the key, from BIN/CFG: its bytes from 4 up to a 0 */
static int pc98_key(const u8 *exe, size_t n, buf *cfg, size_t *keylen)
{
    const u8 *res;
    size_t size, k;
    if (sg_resource(exe, n, "BIN", "CFG", &res, &size) || !bin_unpack(res, size, NULL, 0, cfg) || cfg->n < 4)
        return 0;
    for (k = 4; k < cfg->n && cfg->d[k]; k++)
        ;
    if (k == cfg->n)
        return 0;
    *keylen = k - 4;
    return 1;
}

/* ---- the bmp and ico codecs: a resource as the file it would be on disk ---- */

static int bmp_make(const u8 *dib, size_t n, buf *out)
{
    u8 h[14] = {'B', 'M'};
    uint32_t hsz, bpp, colours;
    if (n < 40 || (hsz = le32(dib)) < 40 || hsz > n)
        return 0;
    bpp = le16(dib + 14);
    colours = le32(dib + 32);
    if (!colours && bpp <= 8)
        colours = 1u << bpp;
    put32le(h + 2, (uint32_t)(14 + n));
    put32le(h + 10, 14 + hsz + (hsz == 40 && le32(dib + 16) == 3 ? 12 : 0) + 4 * colours);
    put(out, h, 14);
    put(out, dib, n);
    return !out->bad;
}

/* the ICON resource (type 3) a GROUP_ICON entry names */
static int icon_image(const u8 *pe, size_t pn, uint32_t id, const u8 **img, size_t *size)
{
    char s[8];
    int i = sizeof s - 1;
    s[i] = 0;
    do s[--i] = (char)('0' + id % 10); while (id /= 10);
    return !sg_resource(pe, pn, "3", s + i, img, size);
}

static int ico_make(const u8 *pe, size_t pn, const u8 *g, size_t n, buf *out)
{
    uint32_t count, k, at;
    const u8 *img;
    size_t size;
    u8 head[16];
    if (n < 6 || n < 6 + 14 * (size_t)(count = le16(g + 4)))
        return 0;
    put(out, g, 6);
    for (at = 6 + 16 * count, k = 0; k < count; k++, at += (uint32_t)size) {
        if (!icon_image(pe, pn, le16(g + 6 + 14 * k + 12), &img, &size))
            return 0;
        memcpy(head, g + 6 + 14 * k, 8);
        put32le(head + 8, (uint32_t)size);
        put32le(head + 12, at);
        put(out, head, 16);
    }
    for (k = 0; k < count; k++) {
        icon_image(pe, pn, le16(g + 6 + 14 * k + 12), &img, &size);
        put(out, img, size);
    }
    return !out->bad;
}

/* The source's bytes (the file, its resource, or the file the bmp or ico codec makes of it) whose SHA-256
   the patch holds. *data points into file or into made. */
static int source_bytes(const sg_entry *e, const u8 *file, size_t file_len, buf *made, const u8 **data, size_t *n)
{
    u8 sha[32];
    *data = file;
    *n = file_len;
    if (*e->res_type && sg_resource(file, file_len, e->res_type, e->res_name, data, n))
        return SG_ESOURCE;
    if (e->codec == SG_BMP || e->codec == SG_ICO) {
        if (!(e->codec == SG_BMP ? bmp_make(*data, *n, made) : ico_make(file, file_len, *data, *n, made)))
            return made->bad ? SG_ENOMEM : SG_ESOURCE;
        *data = made->d;
        *n = made->n;
    }
    sg_sha256(*data, *n, sha);
    return memcmp(sha, e->src_sha, 32) ? SG_ESOURCE : SG_OK;
}

int sg_check_source(const sg_entry *e, const unsigned char *file, size_t file_len)
{
    buf made = {0};
    const u8 *data;
    size_t n;
    int err = source_bytes(e, file, file_len, &made, &data, &n);
    free(made.d);
    return err;
}

/* ---- patch file ---- */

typedef struct { const u8 *d; size_t n, p; int bad; } rd;

static const u8 *take(rd *r, size_t n)
{
    if (r->bad || r->n - r->p < n) { r->bad = 1; return NULL; }
    r->p += n;
    return r->d + r->p - n;
}

static uint32_t rd32(rd *r) { const u8 *p = take(r, 4); return p ? le32(p) : 0; }

static const char *rdstr(rd *r)
{
    const u8 *p = take(r, 2), *s;
    if (!p) return "";
    s = take(r, le16(p) + 1);
    if (!s || s[le16(p)]) { r->bad = 1; return ""; }
    return (const char *)s;
}

int sg_parse(const unsigned char *patch, size_t len, sg_patch *out)
{
    rd r = {patch, len, 0, 0};
    uint32_t i, k;
    const u8 *m = take(&r, 8);
    out->count = 0;
    out->entries = NULL;
    if (!m || memcmp(m, "SGTWPAT1", 8))
        return SG_EFORMAT;
    out->count = rd32(&r);
    if (r.bad || out->count > len)
        return SG_EFORMAT;
    out->entries = calloc(out->count ? out->count : 1, sizeof *out->entries);
    if (!out->entries)
        return SG_ENOMEM;
    for (i = 0; i < out->count && !r.bad; i++) {
        sg_entry *e = &out->entries[i];
        const u8 *c;
        e->out_path = rdstr(&r);
        e->src_path = rdstr(&r);
        e->res_type = rdstr(&r);
        e->res_name = rdstr(&r);
        c = take(&r, 1);
        e->codec = c ? *c : -1;
        e->src_sha = take(&r, 32);
        e->out_sha = take(&r, 32);
        e->out_size = rd32(&r);
        e->dec_size_ = rd32(&r);
        if (e->codec == SG_LS11) {
            e->nparts_ = rd32(&r);
            e->parts_ = take(&r, 4 * (size_t)e->nparts_);
        }
        e->npics_ = rd32(&r);
        e->pics_ = r.d + r.p;
        for (k = 0; k < e->npics_ && !r.bad; k++) {
            const u8 *h = take(&r, 9);
            if (h && (h[0] != 1 && h[0] != 2))
                r.bad = 1;
            if (h)
                take(&r, 8 * (size_t)le32(h + 5));
        }
        e->ops_len_ = rd32(&r);
        e->ops_ = take(&r, e->ops_len_);
        if (e->codec < SG_RAW || e->codec > SG_ICO)
            r.bad = 1;
    }
    if (r.bad || r.p != len) {
        sg_free(out);
        return SG_EFORMAT;
    }
    return SG_OK;
}

void sg_free(sg_patch *p)
{
    free(p->entries);
    p->entries = NULL;
    p->count = 0;
}

typedef struct { uint32_t kind, w, h, nspans; const u8 *spans; } pic;

static pic pic_at(const u8 **p)
{
    pic q;
    q.kind = (*p)[0];
    q.w = le16(*p + 1);
    q.h = le16(*p + 3);
    q.nspans = le32(*p + 5);
    q.spans = *p + 9;
    *p += 9 + 8 * (size_t)q.nspans;
    return q;
}

static int spans_ok(const pic *q, size_t n, size_t *room)
{
    uint32_t k;
    *room = 0;
    for (k = 0; k < q->nspans; k++) {
        uint32_t o = le32(q->spans + 8 * k), m = le32(q->spans + 8 * k + 4);
        if (o > n || n - o < m)
            return 0;
        *room += m;
    }
    return 1;
}

static uint64_t varint(const u8 *ops, size_t n, size_t *p, int *bad)
{
    uint64_t v = 0;
    int s = 0;
    for (;;) {
        if (*p >= n || s > 56) { *bad = 1; return 0; }
        u8 x = ops[(*p)++];
        v |= (uint64_t)(x & 0x7f) << s;
        s += 7;
        if (!(x & 0x80))
            return v;
    }
}

static int run_ops(const sg_entry *e, const u8 *src, size_t sn, u8 *out)
{
    size_t p = 0, o = 0, cur = 0;
    int bad = 0;
    while (p < e->ops_len_ && !bad) {
        uint64_t v = varint(e->ops_, e->ops_len_, &p, &bad), n = v >> 1;
        if (bad || n > e->dec_size_ - o)
            return 0;
        if (v & 1) {
            if (n > e->ops_len_ - p)
                return 0;
            memcpy(out + o, e->ops_ + p, n);
            p += n;
            cur += n;
        } else {
            uint64_t z = varint(e->ops_, e->ops_len_, &p, &bad);
            int64_t d = z & 1 ? -(int64_t)((z + 1) >> 1) : (int64_t)(z >> 1);
            int64_t at = (int64_t)cur + d;
            if (bad || at < 0 || (uint64_t)at > sn || sn - (uint64_t)at < n)
                return 0;
            memcpy(out + o, src + at, n);
            cur = (size_t)at + n;
        }
        o += n;
    }
    return !bad && o == e->dec_size_;
}

int sg_make(const sg_entry *e, const unsigned char *file, size_t file_len, unsigned char **out, size_t *out_len)
{
    const u8 *data = file, *pp;
    size_t n = file_len, keylen = 0, pixels = 0, room, at;
    buf cont = {0}, cfg = {0}, res = {0}, body = {0}, made = {0};
    u8 sha[32], *dec = NULL, salt = 0;
    uint32_t k;
    int err;
    *out = NULL;
    *out_len = 0;
    if ((err = source_bytes(e, file, file_len, &made, &data, &n)))
        goto done;
    err = SG_EDECODE;

    /* the source decoded: the file's bytes, its pictures' spans zeroed, then their pixels */
    if (e->codec == SG_LS11) {
        if (!ls11_unpack(data, n, &cont))
            goto done;
    } else if (e->codec == SG_PC98) {
        if (!pc98_key(file, file_len, &cfg, &keylen) || !bin_unpack(data, n, cfg.d + 4, keylen, &cont))
            goto done;
        salt = data[12];
    } else
        put(&cont, data, n);
    size_t clen = cont.n;
    for (pp = e->pics_, k = 0; k < e->npics_; k++) {
        pic q = pic_at(&pp);
        pixels += (size_t)q.w * q.h;
    }
    reserve(&cont, pixels);
    if (cont.bad) { err = SG_ENOMEM; goto done; }
    for (pp = e->pics_, k = 0; k < e->npics_; k++) {
        pic q = pic_at(&pp);
        uint32_t s;
        if (!spans_ok(&q, clen, &room))
            goto done;
        body.n = 0;
        for (s = 0; s < q.nspans; s++)
            put(&body, cont.d + le32(q.spans + 8 * s), le32(q.spans + 8 * s + 4));
        if (body.bad || !(q.kind == 1 ? npk_decode : san1_decode)(body.d, body.n, q.w, q.h, cont.d + cont.n))
            goto done;
        cont.n += (size_t)q.w * q.h;
        for (s = 0; s < q.nspans; s++)
            memset(cont.d + le32(q.spans + 8 * s), 0, le32(q.spans + 8 * s + 4));
    }

    dec = malloc(e->dec_size_ ? e->dec_size_ : 1);
    if (!dec) { err = SG_ENOMEM; goto done; }
    if (!run_ops(e, cont.d, cont.n, dec)) { err = SG_EFORMAT; goto done; }

    /* the output: pictures encoded over their spans, then the container */
    if (e->dec_size_ < pixels)
        goto done;
    clen = e->dec_size_ - pixels;
    at = clen;
    for (pp = e->pics_, k = 0; k < e->npics_; k++) {
        pic q = pic_at(&pp);
        uint32_t s;
        size_t b = 0;
        if (!spans_ok(&q, clen, &room))
            goto done;
        body.n = 0;
        if (!(q.kind == 1 ? npk_encode : san1_encode)(dec + at, q.w, q.h, &body) || body.n > room)
            goto done;
        at += (size_t)q.w * q.h;
        for (s = 0; s < q.nspans; s++) {
            size_t o = le32(q.spans + 8 * s), m = le32(q.spans + 8 * s + 4), c = 0;
            if (b < body.n)
                c = body.n - b < m ? body.n - b : m;
            memcpy(dec + o, body.d + b, c);
            memset(dec + o + c, 0, m - c);
            b += c;
        }
    }
    if (e->codec == SG_LS11) {
        uint64_t sum = 0;
        for (k = 0; k < e->nparts_; k++)
            sum += le32(e->parts_ + 4 * k);
        if (sum != clen || n < 0x110 || !ls11_pack(dec, e->parts_, e->nparts_, data + 0x10, &res))
            goto done;
    } else if (e->codec == SG_PC98) {
        if (!bin_pack(dec, clen, cfg.d + 4, keylen, salt, &res))
            goto done;
    } else {
        res.d = dec;
        res.n = clen;
        dec = NULL;
    }
    sg_sha256(res.d, res.n, sha);
    if (res.n != e->out_size || memcmp(sha, e->out_sha, 32)) {
        err = SG_EOUTPUT;
        goto done;
    }
    *out = res.d;
    *out_len = res.n;
    res.d = NULL;
    err = SG_OK;
done:
    free(made.d);
    free(cont.d);
    free(cfg.d);
    free(body.d);
    free(res.d);
    free(dec);
    return err;
}
