/* Test driver for patch.c (macOS / POSIX).
     test_patch apply PATCHDIR ORIGINAL TARGETS   make every output of each PATCHDIR/<game>.sgp from ORIGINAL/<game>/
                                                  and compare its SHA-256 with TARGETS/<game>/<output>
     test_patch resource EXE TYPE NAME            size and SHA-256 of a resource */
#include "patch.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static unsigned char *slurp(const char *path, size_t *n)
{
    FILE *f = fopen(path, "rb");
    unsigned char *d = NULL;
    long len;
    if (!f)
        return NULL;
    if (!fseek(f, 0, SEEK_END) && (len = ftell(f)) >= 0 && !fseek(f, 0, SEEK_SET) &&
        (d = malloc(len ? (size_t)len : 1)) && fread(d, 1, (size_t)len, f) != (size_t)len) {
        free(d);
        d = NULL;
    }
    *n = d ? (size_t)len : 0;
    fclose(f);
    return d;
}

static void hex(const unsigned char *h, char *s)
{
    int i;
    for (i = 0; i < 32; i++)
        sprintf(s + 2 * i, "%02x", h[i]);
}

static double now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec / 1e9;
}

static int apply(const char *pdir, const char *orig, const char *targets)
{
    static const char *games[] = {"San1", "San2", "San3", "San4WPK", "San5WPK", "San6WPK"};
    char path[4096];
    int g, total = 0, matched = 0;
    for (g = 0; g < 6; g++) {
        size_t plen, i;
        sg_patch p;
        double spent = 0, cpu = 0;
        int ok = 0, rc;
        snprintf(path, sizeof path, "%s/%s.sgp", pdir, games[g]);
        unsigned char *blob = slurp(path, &plen);
        if (!blob)
            continue; /* a patch for this game is not in PATCHDIR */
        if ((rc = sg_parse(blob, plen, &p))) {
            printf("%s: cannot read %s\n", games[g], path);
            free(blob);
            total++;
            continue;
        }
        for (i = 0; i < p.count; i++) {
            const sg_entry *e = &p.entries[i];
            size_t sn, on, tn;
            unsigned char *out, sha[32], tsha[32];
            snprintf(path, sizeof path, "%s/%s/%s", orig, games[g], e->src_path);
            unsigned char *src = slurp(path, &sn);
            snprintf(path, sizeof path, "%s/%s/%s", targets, games[g], e->out_path);
            unsigned char *tgt = slurp(path, &tn);
            double t0 = now();
            clock_t c0 = clock();
            rc = src ? sg_make(e, src, sn, &out, &on) : SG_ESOURCE;
            cpu += (double)(clock() - c0) / CLOCKS_PER_SEC;
            spent += now() - t0;
            total++;
            if (!rc && tgt) {
                sg_sha256(out, on, sha);
                sg_sha256(tgt, tn, tsha);
            }
            if (!rc && tgt && !memcmp(sha, tsha, 32)) {
                ok++;
            } else {
                char a[65] = "-", b[65] = "-";
                if (!rc) hex(sha, a);
                if (tgt) hex(tsha, b);
                printf("  %s/%s: %s (%s vs %s)\n", games[g], e->out_path, sg_strerror(rc), a, b);
            }
            if (!rc)
                free(out);
            free(src);
            free(tgt);
        }
        printf("%s: %d of %u outputs match, sg_make %.3f s CPU, %.3f s wall\n", games[g], ok, p.count, cpu, spent);
        matched += ok;
        sg_free(&p);
        free(blob);
    }
    printf("%d of %d SHA-256 match\n", matched, total);
    return total && matched == total ? 0 : 1;
}

int main(int argc, char **argv)
{
    if (argc == 5 && !strcmp(argv[1], "apply"))
        return apply(argv[2], argv[3], argv[4]);
    if (argc == 5 && !strcmp(argv[1], "resource")) {
        size_t n, size;
        const unsigned char *d;
        unsigned char *exe = slurp(argv[2], &n), sha[32];
        char s[65];
        if (!exe || sg_resource(exe, n, argv[3], argv[4], &d, &size)) {
            printf("no resource\n");
            return 1;
        }
        sg_sha256(d, size, sha);
        hex(sha, s);
        printf("%zu %s\n", size, s);
        free(exe);
        return 0;
    }
    fprintf(stderr, "usage: test_patch apply PATCHDIR ORIGINAL TARGETS | resource EXE TYPE NAME\n");
    return 2;
}
