"""Build the data of the San3 (三國志Ⅲ, Steam) patch from tools/data/san3_*.tsv.

  table <out.tbl>                      the 字碼表 (san3cht.tbl)
  refs <strings.jsonl>                 rewrite tools/data/san3_exe_refs.tsv (references of strings that outgrow their slot)
  header <san3_dump.bin> <out.h>       exe_tc.h for the DLL: the exe strings, the copy sites
                                       (tools/san3_copies.py), and the names of the .data tables
  scedata <San3 folder> <out folder>   SCEDATA1-6.S3 with Chinese names and no readings

The dump is the decrypted San3.exe as mapped in memory (never committed). Names come first in the
字碼表 because save files keep them in the inside encoding: later text must not move their codes.
Readings (half-width katakana) are cleared: on a Chinese Windows the CRT takes A1-DF for lead bytes."""
import os, struct, sys
sys.path.insert(0, os.path.dirname(__file__))
import build_rsrc, codetable, exe_tc, jptable, san3_copies

DATA = codetable.DATA
RSRC = os.path.join(DATA, 'san3_rsrc_tc.tsv')
EXE = os.path.join(DATA, 'san3_exe_tc.tsv')
REFS = os.path.join(DATA, 'san3_exe_refs.tsv')
NAMES = os.path.join(DATA, 'san3_names.tsv')
TEXT = (0x1000, 0xB348E)
PUSHAD = ['edi', 'esi', 'ebp', 'esp', 'ebx', 'edx', 'ecx', 'eax']  # pushad's slots from the stack top
SCENARIOS, OFFICERS, RECORD, FIRST = 6, 531, 62, 0x49C
# .data tables: (first rva, count, record size, name offset, name bytes, reading offset, reading bytes)
TABLES = {'officer': (0xE0980, 600, 0x4C, 0x3B, 7, 0x42, 8),
          'item': (0xEBBA0, 13, 0x18, 0x09, 15, None, 0),
          'city': (0xEBCD8, 46, 0x6C, 0x5D, 7, 0x64, 8),
          'field': (0xED040, 22, 0x1C, 0x0B, 7, 0x12, 10)}


def names():
    """{jp: tc}; jp spells the game's 外字 with gaiji.tsv's characters."""
    rows = [l.split('\t') for l in jptable.read(NAMES).splitlines()]
    assert rows[0][:2] == ['jp', 'tc'], rows[0]
    return {r[0]: r[1] for r in rows[1:]}


def exe_rows():
    return exe_tc.load(EXE) if os.path.exists(EXE) else []


def texts():
    yield from names().values()
    yield from (tc for _, tc in build_rsrc.load_tsv(RSRC).values())
    yield from (tc for _, _, tc in exe_rows())


def table():
    return codetable.build(texts())


def field(data, at, size):
    """The NUL-terminated bytes of a fixed field, and whether a NUL ends them inside it."""
    raw = data[at:at + size]
    return raw.split(b'\0')[0], b'\0' in raw


def decode(raw, gaiji):
    return codetable.decode(raw, gaiji)


def named(data, at, size, gaiji, nm, enc, where):
    raw, _ = field(data, at, size)
    jp = decode(raw, gaiji)
    if jp not in nm:
        sys.exit(f'{where}: no translation for {jp!r} in {NAMES}')
    new = enc(nm[jp])
    if len(new) >= size:
        sys.exit(f'{where}: {nm[jp]!r} takes {len(new)} bytes, the field {size}')
    return raw, new


def header(dump, out):
    image = open(dump, 'rb').read()
    t = table()
    enc, gaiji, nm = codetable.encoder(t), codetable.gaiji(), names()
    refs = exe_tc.load_refs(REFS) if os.path.exists(REFS) else {}
    copies = san3_copies.load()
    copied = {s['rva'] for s in copies}
    inplace, relocs, sites, errors, encoded = [], [], [], [], {}
    for rva, jp, tc in exe_rows():
        old, size, new, why = exe_tc.problems(image, rva, jp, tc, enc, refs, TEXT)
        encoded[f'{rva:06X}'] = new
        if f'{rva:06X}' in copied and rva not in refs:  # only the copy stubs read it
            why = [w for w in why if 'no verified references' not in w]
            if len(new) > size:
                errors += [f'{rva:06X} {jp!r}: {w}' for w in why]
                continue
        errors += [f'{rva:06X} {jp!r}: {w}' for w in why]
        if len(new) <= size:
            inplace.append(f'    {{0x{rva:06x}, {size + 1}, {exe_tc.c_digest(old)}, {exe_tc.c_bytes(new)}}},')
        else:
            relocs.append(f'    {{0x{rva:06x}, {len(sites)}, {len(refs[rva])}, {exe_tc.c_digest(old)}, {exe_tc.c_bytes(new)}}},')
            sites += [f'0x{site:06x}' for site, _, _ in refs[rva]]
    count = 0
    for kind, (first, n, rec, at, size, rat, rsize) in TABLES.items():
        for k in range(n):
            base = first + k * rec
            if not image[base + at]:
                continue
            raw, new = named(image, base + at, size, gaiji, nm, enc, f'{kind} {k}')
            if new != raw:
                inplace.append(f'    {{0x{base + at:06x}, {size}, {exe_tc.c_digest(raw)}, {exe_tc.c_bytes(new)}}},')
                count += 1
            if rat is not None:
                reading, ended = field(image, base + rat, rsize)
                if reading and ended:
                    inplace.append(f'    {{0x{base + rat:06x}, {rsize}, {exe_tc.c_digest(reading)}, ""}},')
                    count += 1
    stubs = []
    for c in copies:
        if c['rva'] not in encoded:
            errors.append(f"copy site {c['start']:06X}: {c['rva']} has no translation")
            continue
        if len(c['keep']) > 48 or c['end'] - c['start'] < 5:
            errors.append(f"copy site {c['start']:06X}: {len(c['keep'])} kept bytes, {c['end'] - c['start']} to overwrite")
        if image[c['start']:c['end']] != c['orig']:
            errors.append(f"copy site {c['start']:06X}: the image differs from {san3_copies.SITES}")
        reg, disp = c['dst'].split(' ') if c['dst'].startswith('abs') else (c['dst'][:3], c['dst'][3:])
        reg = -1 if reg == 'abs' else PUSHAD.index(reg)
        disp = int(disp, 16) if reg < 0 else int(disp)
        lo = int(c['buffer'][4:], 16) if c['buffer'] in san3_copies.CAPACITY else 0
        hi = lo + san3_copies.CAPACITY[c['buffer']] if lo else 0
        stubs.append(f"    {{0x{c['start']:06x}, 0x{c['end']:06x}, 0x{c['resume']:06x}, {reg}, {disp}, 0x{lo:06x}, "
                     f"0x{hi:06x}, {len(c['keep'])}, {exe_tc.c_bytes(c['keep'])}, 0x{exe_tc.fnv1a(c['orig']):08x}, "
                     f"{exe_tc.c_bytes(encoded[c['rva']])}}},")
    if errors:
        sys.exit('\n'.join(errors))
    with open(out, 'w') as f:
        f.write('/* Generated by tools/san3_build.py from tools/data/san3_exe_tc.tsv, san3_exe_refs.tsv, san3_names.tsv. */\n')
        f.write('/* {rva, slot bytes with NUL, original length, its digest (src/dll/digest.h), tc bytes} */\n')
        f.write('static const ExeString g_exe_strings[] = {\n' + '\n'.join(inplace) + '\n};\n')
        f.write('/* {rva, first site, site count, original length, its digest, tc bytes} */\n')
        f.write('static ExeReloc g_exe_relocs[] = {\n' + '\n'.join(relocs or ['    {0}']) + '\n};\n')
        f.write('static const DWORD g_exe_sites[] = {' + ', '.join(sites or ['0']) + '};\n')
        f.write(f'#define NEXERELOC {len(relocs)}\n')
        f.write('/* {start, end, resume, pushad slot of the destination register or -1, displacement or buffer rva,\n'
                ' * buffer rva and end (0: not known), kept bytes, kept instructions, digest of the original bytes, tc bytes} */\n')
        f.write('#define COPY_SITES 1\n')
        f.write('static CopySite g_copy_sites[] = {\n' + '\n'.join(stubs or ['    {0}']) + '\n};\n')
        f.write(f'#define NCOPYSITES {len(stubs)}\n')
    print(f'{len(inplace) - count} exe strings in place, {len(relocs)} relocated through {len(sites)} references, '
          f'{len(stubs)} copy sites, {count} name and reading fields', file=sys.stderr)


def scedata(src, out):
    enc, gaiji, nm = codetable.encoder(table()), codetable.gaiji(), names()
    os.makedirs(out, exist_ok=True)
    for s in range(1, SCENARIOS + 1):
        name = f'SCEDATA{s}.S3'
        data = bytearray(open(os.path.join(src, name), 'rb').read())
        assert data[0] == 5, f'{name}: version {data[0]}'
        for k in range(OFFICERS):
            at = FIRST + k * RECORD
            if not data[at]:
                continue
            _, new = named(data, at, 7, gaiji, nm, enc, f'{name} officer {k}')
            data[at:at + 7] = new.ljust(7, b'\0')
            data[at + 7:at + 15] = bytes(8)
        with open(os.path.join(out, name), 'wb') as f:
            f.write(data)
    print(f'{SCENARIOS} scenarios -> {out}', file=sys.stderr)


if __name__ == '__main__':
    cmd, *args = sys.argv[1:]
    if cmd == 'table':
        t = table()
        codetable.write(t, args[0])
        print(codetable.stats(t), file=sys.stderr)
    elif cmd == 'refs':
        done = san3_copies.handled(san3_copies.load())
        served = lambda rva, x: any(s <= int(x.get('at', x['site']), 16) < e for s, e in done.get(f'{rva:06X}', []))
        exe_tc.write_refs(args[0], EXE, REFS, codetable.encoder(table()), served)
    else:
        {'header': header, 'scedata': scedata}[cmd](*args)
