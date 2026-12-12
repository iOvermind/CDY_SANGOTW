/* Filters for a picture enlarged by a whole number (San5's window, src/dll/san6cht.c). Pure C, no Windows. */
#ifndef FILTER_H
#define FILTER_H
#include <stdint.h>

enum {
    F_BLEND = 1,  /* a checkerboard dither becomes the mean of its two colours */
    F_SMOOTH = 2, /* edges enlarged by Scale2x / Scale3x (AdvanceMAME's rules; 4x is 2x twice) */
    F_CRT = 4,    /* dark scan lines between the picture's rows, each pixel glowing into its neighbours */
};

/* margin of source pixels around the rectangle the filters read */
#define FILTER_MARGIN 2

/* src: bw x bh pixels 0x00RRGGBB, rows top-down; the rectangle x, y, w, h inside it (with FILTER_MARGIN
 * pixels around it where the picture has them). out: (w * s) x (h * s) pixels, rows top-down. tmp: room
 * for filter_tmp(bw, bh) pixels. s is 1 to 4. */
void filter_rect(const uint32_t *src, int bw, int bh, int x, int y, int w, int h, int s, int flags, uint32_t *out,
                 uint32_t *tmp);
long filter_tmp(int bw, int bh);

#endif
