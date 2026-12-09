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

/* Gives every character of w that has no inside code a code of its own for this run, so a path from
 * Windows (say a user name outside cp932 and the 字碼表) comes back unchanged through the A file
 * functions. Codes come from the run-time lead bytes (by default EB, EC and EF, which cp932 leaves
 * empty), with trail bytes that cp950 also accepts and never 5C ('\\'). Returns how many it added, or
 * -1 once the range is full. */
int codec_reserve(const u16 *w, int n);

/* Replaces the run-time lead bytes; call before the first codec_reserve. San5 uses F1-F9, because its
 * 字碼表 already takes EB, EC and EF (docs/notes/san5pk-survey.md). At most 16 leads. */
void codec_runtime_leads(const unsigned char *leads, int n);

#endif
