"""Data files and the DLL header of the 三國志Ⅳ PK (San4WPK) patch. San4's text engine is San5's
(docs/notes/san4pk-survey.md), so the inside encoding is San5's: cp932 plus codetable5's custom codes.

The exe strings come from tools/data/san4_exe_tc.tsv (tools/san5_exe.py with SANGOTW_GAME=san4), the names
from san4_names.tsv; both go in the DLL header, the names also into the data files.

  python3 -I tools/san4_build.py data <out>            <out>/san4cht/ MESSAGE.S4, SNDATA.S4, TAIKI.S4, NBDATA.*;
                                                       <out>/san4cht.tbl
  python3 -I tools/san4_build.py header <dump> <out.h> exe_tc.h: exe strings and the exe's name fields
  python3 -I tools/san4_build.py refs <strings.jsonl>  rewrite tools/data/san4_exe_refs.tsv"""
import os, sys
os.environ['SANGOTW_GAME'] = 'san4'
sys.path.insert(0, os.path.dirname(__file__))
import build_message as bm, codetable, codetable5, exe_tc, ls11, msg4, san4_names, san5_exe, san5_names, zhuyin

REFS = os.path.join(codetable.DATA, 'san4_exe_refs.tsv')
TEXT = san5_exe.TEXT
GAME = os.path.join(os.path.dirname(__file__), '..', 'original', 'San4WPK')
# The game keeps p00 at 0 of a 0x36B0-byte buffer (0x498DF1) and the part in use at 0x16CF (0x48BB10). It
# unpacks a part with no bound into its 0x2774-byte scratch buffer (0x498E5A), then copies it there. So p00
# may not outgrow the Japanese, and the others may hold 0x36B0 - 0x16CF bytes: p09 took all but 84.
# The DLL doubles the message buffer (CODE: push 0x36B0 -> push 0x6D60; every read is bounded by the size it
# stores), so a part may take the scratch buffer's 0x2774 bytes.
BUFFER, P00, SCRATCH = 0x6D60, 0x16CF, 0x2774
PART = min(BUFFER - P00, SCRATCH)
CODE = [(0x98DF2, b'\xb0\x36\x00\x00', BUFFER.to_bytes(4, 'little'))]  # 0x498DF1 push 0x36B0
# PREMSG.S4 (the endings) is loaded into the p00 place (0x48F3F9); tools/games.py profile san4pre
PREMSG_TC = os.path.join(codetable.DATA, 'san4_premsg_tc')


def exe_rows():
    return san5_exe.load() if os.path.exists(san5_exe.TSV) else []


def texts():
    """The translation, in the order its characters get custom codes."""
    return (sorted(set(san4_names.load().values())) + sorted(san5_names.gaiji().values())
            + [t for _, _, t in exe_rows()] + [row['tc'] for _, row in sorted(bm.load_tc().items())]
            + [row['tc'] for _, row in sorted(bm.load_tc(PREMSG_TC).items())])


def pins():
    """The translation's codes as they were before cp932's extensions got codes of their own (save files keep
    names in this encoding): those codes stay, every new one comes after."""
    return codetable5.build(texts(), has=codetable.in_cp932)


def table():
    """The 字碼表 and the 注音選字 candidates."""
    return zhuyin.table(texts(), pins())


def calls(parts):
    """The p00 records that some record calls (01 43 id, id < 1000)."""
    return {i for recs in parts for rec in recs for seg in rec.split(msg4.END) for kind, b in msg4.tokens(seg)
            if kind == 'call' and int.from_bytes(b[2:4], 'little') < 1000 for i in [int.from_bytes(b[2:4], 'little')]}


def premsg(enc):
    """PREMSG.S4 bytes with the translated endings."""
    src = os.path.join(GAME, 'PREMSG.S4')
    parts = msg4.parts(src)
    by_record = {}
    for key, row in bm.load_tc(PREMSG_TC).items():
        p, r, m = (int(x) for x in key[1:].replace('-r', ' ').replace('-m', ' ').split())
        by_record.setdefault((p, r), {})[m] = row['tc']
    for (p, r), texts in by_record.items():
        parts[p][r] = msg4.rebuild(parts[p][r], texts, enc)
    assert len(msg4.part(parts[0])) <= P00, f'PREMSG.S4 {len(msg4.part(parts[0]))} bytes, holds {P00}'
    return msg4.pack(parts, msg4.dictionary(src)), len(by_record)


def messages(enc, tc):
    """MESSAGE.S4 bytes with every translated message in Chinese. p00 is full in the Japanese, and Chinese
    drops the 語尾 and particles it holds: a p00 record that the Japanese calls and no record calls any more
    becomes one empty message, which makes room for the pieces Chinese keeps."""
    src = os.path.join(GAME, 'MESSAGE.S4')
    parts = msg4.parts(src)
    by_record = {}
    for key, row in tc.items():
        p, r, m = (int(x) for x in key[1:].replace('-r', ' ').replace('-m', ' ').split())
        by_record.setdefault((p, r), {})[m] = row['tc']
    called = calls(parts)
    for (p, r), texts in by_record.items():
        parts[p][r] = msg4.rebuild(parts[p][r], texts, enc)
    emptied = called - calls(parts)
    for r in emptied:
        parts[0][r] = msg4.END
    sizes = [len(msg4.part(rs)) for rs in parts]
    over = [f'p{k:02d} {n} bytes' for k, n in enumerate(sizes) if n > (P00 if k == 0 else PART)]
    assert not over, f'parts too large (p00 holds {P00}, the others {PART}): ' + ', '.join(over)
    blob = msg4.pack(parts, msg4.dictionary(src))
    assert [msg4.records(x) for x in ls11.unpack(blob)] == parts, 'round trip'
    return blob, {f'p00-r{r:03d}' for r in emptied}


def data(out):
    jp = msg4.messages(bm.GAME.src, bm.GAME.gaiji())
    tc = bm.load_tc()
    bad = bm.check(jp, tc)
    if bad:
        sys.exit('\n'.join(f'{k}\t{p}' for k, p in bad))
    t, chars = table()
    enc = codetable5.encoder(t)
    os.makedirs(os.path.join(out, 'san4cht'), exist_ok=True)
    path = os.path.join(out, 'san4cht', 'MESSAGE.S4')
    blob, emptied = messages(enc, tc)
    open(path, 'wb').write(blob)
    back = msg4.messages(path, t)
    kept = lambda keys: {k for k in keys if k[:8] not in emptied}
    assert set(back) == kept(jp) and all(back[k][2] == tc[k]['tc'] for k in kept(tc)), 'messages read back differently'
    blob, n = premsg(enc)
    open(os.path.join(out, 'san4cht', 'PREMSG.S4'), 'wb').write(blob)
    print(f'{n} endings in PREMSG.S4 in Chinese', file=sys.stderr)
    san4_names.build(out, None, enc)
    codetable5.write(t, os.path.join(out, 'san4cht.tbl'))
    zhuyin.write(chars, os.path.join(out, 'san4zy.txt'))
    print(f'{len(tc)} of {len(jp)} messages in Chinese; {len(emptied)} p00 pieces no longer used emptied; '
          f'{len(t)} custom codes of {len(codetable5.CUSTOM)}',
          file=sys.stderr)


def header(dump, out):
    image = open(dump, 'rb').read()
    enc = codetable5.encoder(table()[0])
    refs = exe_tc.load_refs(REFS) if os.path.exists(REFS) else {}
    inplace, relocs, sites, errors = [], [], [], []
    for rva, jp, tc in exe_rows():
        old, size, new, why = exe_tc.problems(image, rva, jp, tc, enc, refs, TEXT)
        errors += [f'{rva:06X} {jp!r}: {w}' for w in why]
        if len(new) <= size:
            inplace.append(f'    {{0x{rva:06x}, {size + 1}, {exe_tc.c_digest(old)}, {exe_tc.c_bytes(new)}}},')
        else:
            relocs.append(f'    {{0x{rva:06x}, {len(sites)}, {len(refs[rva])}, {exe_tc.c_digest(old)}, {exe_tc.c_bytes(new)}}},')
            sites += [f'0x{site:06x}' for site, _, _ in refs[rva]]
    n_exe = len(inplace)
    for rva, size, raw, new in san4_names.patches(enc, image)['exe']:
        if image[rva:rva + len(raw)] != raw:
            errors.append(f'{rva:06X}: name field differs from the image')
        if new != raw:
            inplace.append(f'    {{0x{rva:06x}, {size}, {exe_tc.c_digest(raw)}, {exe_tc.c_bytes(new)}}},')
    errors += [f'code at {rva:06X} differs from the image' for rva, jp, _ in CODE if image[rva:rva + len(jp)] != jp]
    if errors:
        sys.exit('\n'.join(errors))
    with open(out, 'w') as f:
        f.write('/* Generated by tools/san4_build.py from tools/data/san4_exe_tc.tsv, san4_exe_refs.tsv, san4_names.tsv. */\n')
        f.write('/* {rva, slot bytes with NUL, original length, its digest (src/dll/digest.h), tc bytes} */\n')
        f.write('static const ExeString g_exe_strings[] = {\n' + '\n'.join(inplace or ['    {0}']) + '\n};\n')
        f.write('/* {rva, first site, site count, original length, its digest, tc bytes} */\n')
        f.write('static ExeReloc g_exe_relocs[] = {\n' + '\n'.join(relocs or ['    {0}']) + '\n};\n')
        f.write('static const DWORD g_exe_sites[] = {' + ', '.join(sites or ['0']) + '};\n')
        f.write(f'#define NEXERELOC {len(relocs)}\n')
        f.write('/* {rva, length, jp bytes, tc bytes}: .text rewritten after SteamStub decrypts it */\n#define CODE_PATCHES 1\n')
        f.write('static const CodePatch g_code_patches[] = {\n' + '\n'.join(
            f'    {{0x{rva:06x}, {len(jp)}, {exe_tc.c_bytes(jp)}, {exe_tc.c_bytes(tc)}}},' for rva, jp, tc in CODE) + '\n};\n')
        f.write(f'#define NCODEPATCHES {len(CODE)}\n')
    print(f'{n_exe} exe strings in place, {len(relocs)} relocated through {len(sites)} references, '
          f'{len(inplace) - n_exe} name fields', file=sys.stderr)


if __name__ == '__main__':
    cmd, *args = sys.argv[1:]
    if cmd == 'refs':
        exe_tc.write_refs(args[0], san5_exe.TSV, REFS, codetable5.encoder(table()[0]))
    else:
        {'data': data, 'header': header}[cmd](*args)
