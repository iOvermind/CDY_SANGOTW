"""Files in a PC-98 2HD floppy image (raw 1024-byte sectors, FAT12, root directory only), read and rewritten
in place: a file keeps its size and clusters, so the image keeps its size and layout. A new file goes into
the first free directory entry and clusters; the files there stay where they are.

San1 and San2 keep their game disks this way inside the emulator exe (see docs/notes/san1-survey.md,
san2-survey.md); the decoded images are what the emulator boots."""
import struct


class Disk:
    def __init__(self, data, geometry=None):
        """geometry (bytes a sector, sectors a cluster, reserved, FATs, root entries, sectors a FAT) for a
        disk whose boot sector has no BIOS parameter block (San2's KOEI DOS disks: (1024, 1, 1, 2, 192, 2))."""
        self.d = bytearray(data)
        if geometry:
            bps, spc, res, nf, nroot, spf = geometry
        else:
            bps, spc, res, nf, nroot, _tot, _med, spf = struct.unpack_from('<HBHBHHBH', self.d, 11)
        self.bps, self.spc = bps, spc
        self.fats = [(res + k * spf) * bps for k in range(nf)]
        self.fat = bytes(self.d[res * bps:(res + spf) * bps])
        self.root = (res + nf * spf) * bps
        self.nroot = nroot
        self.data = self.root + nroot * 32

    def _next(self, c):
        v = struct.unpack_from('<H', self.fat, c * 3 // 2)[0]
        return v >> 4 if c & 1 else v & 0xFFF

    def _chain(self, c):
        out = []
        while 2 <= c < 0xFF0:
            out.append(c)
            c = self._next(c)
        return out

    def entries(self):
        """{name: (first cluster, size)} of the root directory's files."""
        out = {}
        for i in range(self.nroot):
            e = self.d[self.root + i * 32:self.root + i * 32 + 32]
            if e[0] == 0:
                break
            if e[0] == 0xE5 or e[11] & 0x18:
                continue
            name = e[:8].rstrip().decode('cp932') + ('.' + e[8:11].rstrip().decode('cp932') if e[8:11].strip() else '')
            out[name] = struct.unpack_from('<H', e, 26)[0], struct.unpack_from('<I', e, 28)[0]
        return out

    def _spans(self, name):
        cl, size = self.entries()[name]
        n = self.spc * self.bps
        spans, left = [], size
        for c in self._chain(cl):
            at = self.data + (c - 2) * n
            spans.append((at, min(n, left)))
            left -= n
            if left <= 0:
                break
        return spans

    def read(self, name):
        return b''.join(bytes(self.d[a:a + n]) for a, n in self._spans(name))

    def write(self, name, body):
        """Replace a file's bytes; the new body must be exactly as long as the old."""
        spans = self._spans(name)
        assert len(body) == sum(n for _, n in spans), f'{name}: size changed'
        k = 0
        for a, n in spans:
            self.d[a:a + n] = body[k:k + n]
            k += n

    def add(self, name, body):
        """A new file in the root directory: name as 8.3, its clusters the first free ones."""
        assert name not in self.entries(), f'{name}: already there'
        base, _, ext = name.partition('.')
        n = self.spc * self.bps
        count = len(self.fat) * 2 // 3
        clusters = (len(self.d) - self.data) // n + 2
        free = [c for c in range(2, min(count, clusters)) if self._next(c) == 0][:max(1, -(-len(body) // n))]
        assert len(free) * n >= len(body), f'{name}: {len(body)} bytes, disk full'
        fat = bytearray(self.fat)
        for k, c in enumerate(free):
            v = free[k + 1] if k + 1 < len(free) else 0xFFF
            old = struct.unpack_from('<H', fat, c * 3 // 2)[0]
            new = (old & 0x000F) | (v << 4) if c & 1 else (old & 0xF000) | v
            struct.pack_into('<H', fat, c * 3 // 2, new)
            self.d[self.data + (c - 2) * n:self.data + (c - 1) * n] = body[k * n:(k + 1) * n].ljust(n, b'\0')
        self.fat = bytes(fat)
        for at in self.fats:
            self.d[at:at + len(fat)] = fat
        slot = next(i for i in range(self.nroot) if self.d[self.root + i * 32] in (0, 0xE5))
        e = base.ljust(8).encode('ascii') + ext.ljust(3).encode('ascii') + bytes([0x20]) + bytes(14)
        e += struct.pack('<HI', free[0], len(body))
        self.d[self.root + slot * 32:self.root + slot * 32 + 32] = e
