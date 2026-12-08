/* The inside encoding: every byte string inside the game is Shift-JIS (cp932) plus the 字碼表 codes of
 * san6cht.tbl (tools/codetable.py). These functions convert between it and UTF-16 at the Windows text
 * boundary. They hold no Windows calls, so tests can build them on any host. */
#ifndef CODEC_H
#define CODEC_H

typedef unsigned short u16;

/* Supplied by the host: one cp932 character. */
int cp932_decode(const unsigned char *s, int n, u16 *out, int cap); /* UTF-16 units, <= 0 if invalid */
int cp932_encode(u16 c, unsigned char out[2]);                     /* bytes, 0 if cp932 lacks c */

void codec_add(unsigned code, unsigned cp); /* table entry: inside code -> Unicode code point */

/* Bytes -> UTF-16. Writes at most cap - 1 units: a character starts only while 3 units are free, so a
 * NUL always fits. dx_in (one spacing per byte, ExtTextOutA) is optional; dx_out receives one spacing
 * per unit. Returns units written. */
int codec_decode(const unsigned char *s, int n, u16 *out, int cap, const int *dx_in, int *dx_out);

/* UTF-16 -> bytes. Writes at most cap bytes and never splits a character. A character with neither a
 * cp932 code nor a table entry becomes the fallback ？ (81 48); *missing, if given, receives the first
 * such code point (0 if none). Returns bytes written; with out NULL, returns the full encoded length. */
#define CODEC_FALLBACK 0x8148
int codec_encode(const u16 *w, int n, unsigned char *out, int cap, unsigned *missing);

#endif
