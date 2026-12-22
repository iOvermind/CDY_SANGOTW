/* Patches that make the Traditional Chinese files from the player's own Steam files (tools/patch_build.py
   documents the file format and the codecs). Portable C: no I/O here, the caller reads and writes files. */
#ifndef SANGOTW_PATCH_H
#define SANGOTW_PATCH_H

#include <stddef.h>
#include <stdint.h>

enum { SG_RAW, SG_LS11, SG_NPK, SG_PC98, SG_BMP, SG_ICO };
enum { SG_OK, SG_EFORMAT, SG_ESOURCE, SG_ENOMEM, SG_EDECODE, SG_EOUTPUT };

typedef struct {
    const char *out_path;           /* relative to the game folder, '/' between folders */
    const char *src_path;           /* the file to read, relative to the game folder */
    const char *res_type, *res_name; /* "" when the source is the file itself */
    int codec;
    const unsigned char *src_sha;   /* 32 bytes: SHA-256 of the source file or resource */
    const unsigned char *out_sha;   /* 32 bytes: SHA-256 of the output */
    uint32_t out_size;
    uint32_t dec_size_;             /* the rest is for sg_make */
    uint32_t nparts_, npics_, ops_len_;
    const unsigned char *parts_, *pics_, *ops_;
} sg_entry;

typedef struct {
    uint32_t count;
    sg_entry *entries;
} sg_patch;

/* Parse a patch held in memory; the entries point into it, so keep it until sg_free. */
int sg_parse(const unsigned char *patch, size_t len, sg_patch *out);
void sg_free(sg_patch *p);

/* Make an entry's output from its source file's bytes (the whole file, also for a resource source).
   *out is malloc'd. Fails with SG_ESOURCE when the source is not the Steam file, SG_EOUTPUT when the
   result's SHA-256 is not the expected one. */
int sg_make(const sg_entry *e, const unsigned char *src, size_t src_len, unsigned char **out, size_t *out_len);

/* SG_OK when a source file's bytes are the Steam file's (or hold its resource), else SG_ESOURCE. */
int sg_check_source(const sg_entry *e, const unsigned char *src, size_t src_len);

/* The bytes of resource (type, name), first language, in a PE file as on disk. A type or name of
   decimal digits is an ID ("2" is RT_BITMAP), anything else a name. *data points into pe. */
int sg_resource(const unsigned char *pe, size_t len, const char *type, const char *name,
                const unsigned char **data, size_t *size);

void sg_sha256(const unsigned char *d, size_t n, unsigned char out[32]);
const char *sg_strerror(int code);

#endif
