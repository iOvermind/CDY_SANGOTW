#ifndef DISKS_H
#define DISKS_H
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define MAX_DISKS 8
#define FD_HEADER 13
#define D88_SIZE_AT 0x1C
#define D88_HEADER 0x2B0

static uint32_t u32_at(const unsigned char *p) {
    return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24;
}

static uint32_t disk_crc(const unsigned char *p, size_t n) {
    static uint32_t table[256];
    if (!table[1])
        for (uint32_t i = 0; i < 256; i++) {
            uint32_t c = i << 24;
            for (int k = 0; k < 8; k++) c = c << 1 ^ (c & 0x80000000u ? 0x04C11DB7u : 0);
            table[i] = c;
        }
    uint32_t c = 0xFFFFFFFFu;
    while (n--) c = c << 8 ^ table[c >> 24 ^ *p++];
    return ~c;
}

static void fd_decrypt(unsigned char *p, size_t n, unsigned char seed) {
    uint32_t e = seed;
    unsigned turn = seed >> 2 & 7;
    unsigned char previous = seed;
    for (size_t i = 0; i < n; i++) {
        e = ((e << 12) + 0x24D69) % 0xAE529;
        uint32_t c = e << 8, high = (uint32_t)((uint64_t)c * 0x77F2655B >> 32);
        unsigned char x = p[i] ^ (unsigned char)((((c - high) >> 1) + high) >> 19);
        unsigned char y = (unsigned char)(x << turn | x >> (8 - turn));
        turn = x >> 2 & 7;
        p[i] = y ^ previous;
        previous = y;
    }
}

static size_t fd_inflate(const unsigned char *in, size_t n, unsigned char *out, size_t cap) {
    unsigned char ring[4096] = {0};
    unsigned at = 0xFEE, flags = 0;
    size_t i = 0, k = 0;
    while (k < cap && i < n) {
        flags >>= 1;
        if (!(flags & 0x100)) {
            flags = in[i++] | 0xFF00;
            if (i >= n) break;
        }
        if (flags & 1) {
            ring[at] = out[k++] = in[i++];
            at = (at + 1) & 0xFFF;
            continue;
        }
        if (i + 1 >= n) break;
        unsigned from = in[i] | (in[i + 1] & 0xF0) << 4, length = (in[i + 1] & 0xF) + 3;
        i += 2;
        for (unsigned j = 0; j < length && k < cap; j++) {
            ring[at] = out[k++] = ring[(from + j) & 0xFFF];
            at = (at + 1) & 0xFFF;
        }
    }
    return k;
}

static int fd_disk_crcs(const unsigned char *fd, size_t n, unsigned char key_xor, uint32_t crcs[MAX_DISKS]) {
    if (n <= FD_HEADER || u32_at(fd) != 1) return 0;
    size_t size = u32_at(fd + 4), packed = n - FD_HEADER;
    if (size > 64u << 20) return 0;
    unsigned char *body = malloc(packed), *disks = malloc(size ? size : 1);
    int count = 0;
    if (body && disks) {
        memcpy(body, fd + FD_HEADER, packed);
        fd_decrypt(body, packed, (unsigned char)~(0xFF ^ key_xor ^ fd[12]));
        if (fd_inflate(body, packed, disks, size) == size && disk_crc(disks, size) == u32_at(fd + 8))
            for (size_t at = 0; count < MAX_DISKS && size - at >= D88_HEADER;) {
                size_t length = u32_at(disks + at + D88_SIZE_AT);
                if (length < D88_HEADER || length > size - at) break;
                crcs[count++] = disk_crc(disks + at, length);
                at += length;
            }
    }
    free(body);
    free(disks);
    return count;
}
#endif
