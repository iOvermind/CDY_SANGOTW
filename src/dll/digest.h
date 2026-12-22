/* The DLLs know the original bytes they replace only by length and digest, so they carry none of the
 * game's text: FNV-1a, 32 bits (tools/exe_tc.py fnv1a). A digest only confirms the bytes found at a known
 * address and length are the Steam release's, so a chance match (1 in 2^32) needs the wrong exe version
 * to put other bytes of the same length at that address. tools/check_digests.py checks every digest a
 * build emits against the original files. */
#ifndef DIGEST_H
#define DIGEST_H
#include <stddef.h>

static unsigned long fnv1a(const void *p, size_t n) {
    const unsigned char *b = p;
    unsigned long h = 2166136261u;
    while (n--) h = ((h ^ *b++) * 16777619u) & 0xFFFFFFFFu;
    return h;
}
#endif
