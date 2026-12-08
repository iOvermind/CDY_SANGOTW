"""Every Shift-JIS string in the .rdata and .data of a San6 exe image, with its slot and its references.

A string is a NUL-terminated run that decodes (cp932, or big5 for the 繁中光碟版), holds a non-ASCII
character, no control or private-use character, and at least 2 bytes. When the run's first byte has no
reference but a later character does, the string starts there (the run began with other data). Its
slot is the bytes it may grow into in place: up to the next 4-byte boundary while the bytes stay NUL
(the compiler pads each literal).

A reference is a dword equal to the string's VA in .text, .rdata or .data, classified as:

  push      68 imm32                          the string's address is pushed
  mov-imm   B8+r imm32 / C7 /0 ... imm32       the address is loaded into a register or stored
  lea       8D /r with a bare disp32           the address is computed
  pointer   an aligned dword in .rdata/.data   a pointer table entry
  refused   anything else: an operand that reads the string's bytes, an indexed address, an
            unaligned data dword, a dword in .text not inside one instruction of the linear sweep
  none      the bytes only look like the VA: the dword starts at an instruction boundary of the
            linear sweep, or it is a relative branch target; not counted as a reference

Only push, mov-imm, lea and pointer references may be redirected to a relocated string. For push and
mov-imm the first call within the next 12 instructions is recorded (`call`), to tell what the string
is used for (an import name, or the callee's RVA).

Needs capstone (.venv). Usage:
  .venv/bin/python tools/extract_exe_strings.py <san6_dump.bin> <out.jsonl>
  .venv/bin/python tools/extract_exe_strings.py --cd <SAN6.EXE> <out.jsonl>   (file offsets mapped to RVAs)"""
import bisect, json, re, struct, sys
import capstone

BASE = 0x400000


class Image:
    """A PE as its memory image (RVA == offset); a file on disk is mapped section by section."""

    def __init__(self, data, mapped):
        pe = struct.unpack_from('<I', data, 0x3C)[0]
        n, opt = struct.unpack_from('<H', data, pe + 6)[0], struct.unpack_from('<H', data, pe + 20)[0]
        self.sections = {}
        img = bytearray(data if mapped else struct.unpack_from('<I', data, pe + 24 + 56)[0])
        for i in range(n):
            name, vs, va, rs, ra = struct.unpack_from('<8sIIII', data, pe + 24 + opt + 40 * i)
            name = name.rstrip(b'\0').decode()
            if not mapped:
                img[va:va + min(vs, rs)] = data[ra:ra + min(vs, rs)]
            # only the initialized bytes count: past them .data is zero-filled at load
            self.sections[name] = (va, va + min(vs, rs))
        self.d = bytes(img)
        imp_rva = struct.unpack_from('<I', data, pe + 24 + 104)[0]
        self.iat = self._iat(imp_rva)

    def _iat(self, o):
        out = {}
        while True:
            ilt, _, _, name, iat = struct.unpack_from('<IIIII', self.d, o)
            if not name:
                return out
            t, k = ilt or iat, 0
            while (v := struct.unpack_from('<I', self.d, t + 4 * k)[0]):
                fn = '#%d' % (v & 0xFFFF) if v & 0x80000000 else self.d[v + 2:self.d.index(b'\0', v + 2)].decode()
                out[BASE + iat + 4 * k] = fn
                k += 1
            o += 20

    def section(self, rva):
        return next((n for n, (a, b) in self.sections.items() if a <= rva < b), None)


def texty(t):
    for c in t:
        o = ord(c)
        if o < 0x20 and c not in '\n\r\t' or 0x7F <= o <= 0x9F or 0xE000 <= o <= 0xF8FF or c == '�':
            return False
    return True


def runs(img, codec):
    """[(rva, bytes)] NUL-terminated runs in .rdata/.data that decode and hold non-ASCII."""
    out = []
    for name in ('.rdata', '.data'):
        a, b = img.sections[name]
        for m in re.finditer(rb'[^\0]+', img.d[a:b]):
            raw = m.group()
            if not all(x < 0x80 for x in raw):
                out.append((a + m.start(), raw))
    return out


def boundaries(raw, codec):
    """Offsets of character starts in raw, or None if it does not decode."""
    out, i = [], 0
    lead = (lambda x: 0x81 <= x <= 0x9F or 0xE0 <= x <= 0xFC) if codec == 'cp932' else (lambda x: 0x81 <= x <= 0xFE)
    while i < len(raw):
        out.append(i)
        i += 2 if lead(raw[i]) else 1
    return out if i == len(raw) else None


def slot(d, rva, n):
    """Bytes available for the string in place, its NUL excluded."""
    end = rva + n + 1
    while end % 4 and d[end] == 0:
        end += 1
    return end - rva - 1


def dword_sites(img, targets):
    """{va: [site rva]} for every dword equal to a target VA, at any offset of .text/.rdata/.data."""
    sites = {va: [] for va in targets}
    for name in ('.text', '.rdata', '.data'):
        a, b = img.sections[name]
        for k in range(4):
            n = (b - a - k) // 4
            for j, (v,) in enumerate(struct.iter_unpack('<I', img.d[a + k:a + k + 4 * n])):
                if v in sites:
                    sites[v].append(a + k + 4 * j)
    for v in sites.values():
        v.sort()
    return sites


class Code:
    def __init__(self, img):
        self.img = img
        a, b = img.sections['.text']
        md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
        code, starts, off = img.d[a:b], [], 0
        while off < len(code):  # linear sweep; an undecodable byte is skipped
            n = 0
            for addr, size, _, _ in md.disasm_lite(code[off:], a + off):
                starts.append(addr)
                n += size
            off += n or 1
        self.starts = starts
        self.md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)

    def insn(self, rva):
        return next(self.md.disasm(self.img.d[rva:rva + 16], BASE + rva), None)

    def classify(self, site):
        """(kind, instruction text, instruction rva) for a .text dword at site."""
        i = bisect.bisect_right(self.starts, site) - 1
        start = self.starts[i]
        if start == site:
            return 'none', 'dword starts at an instruction boundary', start
        ins = self.insn(start)
        if ins is None or start + ins.size < site + 4:
            return 'refused', 'not inside one instruction', start
        text = f'{ins.mnemonic} {ins.op_str}'
        enc, last4 = ins.bytes, site - start == ins.size - 4
        if ins.mnemonic == 'call' or ins.mnemonic.startswith('j'):
            if enc[0] in (0xE8, 0xE9) or enc[0] == 0x0F and 0x80 <= enc[1] <= 0x8F:
                return 'none', text, start
        if enc[0] == 0x68 and ins.size == 5 and last4:
            return 'push', text, start
        if 0xB8 <= enc[0] <= 0xBF and ins.size == 5 and last4:
            return 'mov-imm', text, start
        if enc[0] == 0xC7 and last4 and (enc[1] >> 3) & 7 == 0:
            return 'mov-imm', text, start
        if enc[0] == 0x8D and last4 and enc[1] & 0xC7 == 0x05:
            return 'lea', text, start
        return 'refused', text, start

    def next_call(self, rva):
        """What the first call within 12 instructions after rva calls: an import name or 'sub_RVA'."""
        for ins in list(self.md.disasm(self.img.d[rva:rva + 96], BASE + rva))[1:13]:
            if ins.mnemonic != 'call':
                continue
            b = ins.bytes
            if b[0] == 0xE8:
                return 'sub_%06X' % (ins.address + ins.size + struct.unpack_from('<i', b, 1)[0] - BASE)
            if b[:2] == b'\xff\x15':
                va = struct.unpack_from('<I', b, 2)[0]
                return self.img.iat.get(va, '[%08X]' % va)
            return ins.op_str
        return None


def references(img, code, sites):
    out = []
    for s in sites:
        sec = img.section(s)
        ref = {'site': f'{s:06X}', 'section': sec}
        if sec == '.text':
            kind, how, at = code.classify(s)
            ref.update(kind=kind, insn=how, at=f'{at:06X}')
            if kind in ('push', 'mov-imm'):
                ref['call'] = code.next_call(at)
        else:
            ref.update(kind='pointer' if s % 4 == 0 else 'refused', insn='aligned dword' if s % 4 == 0 else 'unaligned data dword')
        out.append(ref)
    return out


def extract(img, codec):
    """[{rva, section, jp, bytes, slot, xrefs, refs}]"""
    found = []
    for rva, raw in runs(img, codec):
        starts = boundaries(raw, codec)
        if starts is None:
            continue
        found.append((rva, raw, starts))
    sites = dword_sites(img, [BASE + rva + k for rva, _, starts in found for k in starts])
    code = Code(img)
    out = []
    for rva, raw, starts in found:
        real = lambda k: [s for s in sites[BASE + rva + k] if img.section(s) != '.text' or code.classify(s)[0] != 'none']
        k = 0
        if not real(0):
            k = next((k for k in starts if real(k)), 0)
        body = raw[k:]
        t = body.decode(codec, 'replace')
        if len(body) < 2 or all(x < 0x80 for x in body) or not texty(t):
            continue
        refs = references(img, code, sites[BASE + rva + k])
        inner = sum(len(real(j)) for j in starts if j > k)
        out.append({'rva': f'{rva + k:06X}', 'section': img.section(rva + k), 'text': t, 'bytes': len(body),
                    'slot': slot(img.d, rva + k, len(body)), 'xrefs': sum(r['kind'] != 'none' for r in refs),
                    'inner_refs': inner, 'refs': refs})
    return out


def main(*args):
    cd = args[0] == '--cd'
    path, out = args[1:] if cd else args
    img = Image(open(path, 'rb').read(), mapped=not cd)
    rows = extract(img, 'big5' if cd else 'cp932')
    with open(out, 'w', encoding='utf-8') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    print(f'{len(rows)} strings, {sum(1 for r in rows if r["xrefs"])} referenced', file=sys.stderr)


if __name__ == '__main__':
    main(*sys.argv[1:])
