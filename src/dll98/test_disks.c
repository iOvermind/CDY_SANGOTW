#include <stdio.h>
#include "disks.h"

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    FILE *f = fopen(argv[1], "rb");
    if (!f) return 2;
    fseek(f, 0, SEEK_END);
    size_t n = (size_t)ftell(f);
    rewind(f);
    unsigned char *fd = malloc(n);
    if (!fd || fread(fd, 1, n, f) != n) return 2;
    fclose(f);
    uint32_t crcs[MAX_DISKS];
    int count = fd_disk_crcs(fd, n, (unsigned char)strtoul(argv[2], NULL, 16), crcs);
    for (int i = 0; i < count; i++) printf("%08x\n", crcs[i]);
    fd[n / 2] ^= 1;
    if (fd_disk_crcs(fd, n, (unsigned char)strtoul(argv[2], NULL, 16), crcs)) return 1;
    return count ? 0 : 1;
}
