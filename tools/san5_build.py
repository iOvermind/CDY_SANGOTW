"""Build the San5 (三國志Ⅴ PK, Steam San5WPK) Chinese data that the proxy winmm.dll loads from <game>\\san5cht\\.

  MESSAGE.S5   every message of tools/data/san5_message_tc in Chinese (tools/build_message.py rules, run
               with SANGOTW_GAME=san5); the rest keep their Japanese bytes. p00 stays within its
               Japanese size and every other part within the rest of the game's buffer (BUFFER below).
  SNDATA.S5    officer and city names (tools/san5_names.py)
  TAIKI.S5
  san5cht.tbl  the 字碼表 (tools/codetable5.py) for every Chinese character cp932 lacks: the translations'
               and the 外字 the game kept in FONT.S5, which the DLL now draws with the Chinese font
and, for the DLL build (src/dll/build.sh san5), exe_tc.h: the exe strings of tools/data/san5_exe_tc.tsv (in
place, or relocated through tools/data/san5_exe_refs.tsv) and the name tables and item names of the .data.

Names come first in the 字碼表: save files keep them in the inside encoding, so later text must not move
their codes. Then the 外字, the exe strings and the messages.

Menu lines that the game lays out by width keep the width of the Japanese: the title menu (p13 r006-r012)
is centred with spaces, the scenario list (p13 r020-r030) padded on the right.

  data <out dir>                  san5cht/ (MESSAGE.S5, SNDATA.S5, TAIKI.S5, san5cht.tbl) under out dir
  refs <strings.jsonl>            rewrite tools/data/san5_exe_refs.tsv (references of strings that outgrow their slot)
  header <san5_dump.bin> <out.h>  exe_tc.h for the DLL
The repo's .venv (pefile) runs it."""
import json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
os.environ['SANGOTW_GAME'] = 'san5'
import build_message as bm, codetable, codetable5, exe_tc, ls11, msg, san5_exe, san5_names, san5_spike, zhuyin

SRC = bm.GAME.src
REFS = os.path.join(bm.codetable.DATA, 'san5_exe_refs.tsv')
TEXT = (0x1000, 0xAA000)
# The game reads MESSAGE.S5 into one 0x4000-byte buffer (0x49113F): p00 at 0, always loaded, and the part
# it needs at 0x159E (0x476210), the size of the Japanese p00. So p00 may not grow and any other part may
# take the rest.
# The DLL doubles that buffer (CODE: push 0x4000 -> push 0x8000; every read is bounded by the size it
# stores), so a part may take what Chinese needs.
BUFFER, P00 = 0x8000, 0x159E
PART = BUFFER - P00
CODE = [(0x91143, b'\x00\x40\x00\x00', b'\x00\x80\x00\x00')]  # 0x491142 push 0x4000 (0x491140: message buffer)
CENTRE = range(6, 13)    # p13: 新しくゲームを始める ...
LEFT = range(20, 31)     # p13: 184年 １月 黄巾の乱 ...


def cells(text):
    """Screen width in half-width cells of plain text."""
    return sum(1 if ord(c) < 0x80 else 2 for c in text)


def fit(key, tc, jp):
    """tc padded to the width of jp for the menu lines laid out by width."""
    p, r = int(key[1:3]), int(key[5:8])
    if p != 13 or (r not in CENTRE and r not in LEFT):
        return tc
    t, room = tc.strip(' '), cells(jp)
    assert cells(t) <= room, f'{key}: {t!r} is wider than the Japanese'
    if r in LEFT:
        return t + ' ' * (room - cells(t))
    left = (room - cells(t)) // 2
    return ' ' * left + t + ' ' * (room - cells(t) - left)


def messages(table, jp, tc):
    """MESSAGE.S5 bytes with every translated message in Chinese."""
    enc = codetable5.encoder(table)
    data = open(SRC, 'rb').read()
    recs = [msg.records(p) for p in ls11.unpack(data)]
    changed = set()
    for key, row in tc.items():
        p, r, m = (int(x) for x in key[1:].replace('-r', ' ').replace('-m', ' ').split())
        segs = recs[p][r].split(msg.END)
        text = fit(key, row['tc'], jp[key][2])
        segs[m] = msg.split(segs[m])[0] + msg.encode(text, enc)
        recs[p][r] = msg.END.join(segs)
        changed.add(p)
    parts = [msg.join(rs) for rs in recs]
    old = list(ls11.unpack(data))
    over = [f'p{k:02d} {len(parts[k])} bytes' for k in changed if len(parts[k]) > (P00 if k == 0 else PART)]
    assert not over, f'parts too large (p00 holds {P00}, the others {PART}): ' + ', '.join(over)
    return san5_spike.pack_keep(data, parts, changed)


def exe_rows():
    return san5_exe.load() if os.path.exists(san5_exe.TSV) else []


def texts():
    names = san5_names.load()
    tc = bm.load_tc()
    return (sorted(set(names.values())) + sorted(bm.GAME.gaiji().values())
            + [t for _, _, t in exe_rows()] + [row['tc'] for _, row in sorted(tc.items())])


def table():
    """The 字碼表 and the 注音選字 candidates. The codes as they were before cp932's extensions got codes of
    their own stay (save files keep names in this encoding); every new one comes after."""
    t = texts()
    return zhuyin.table(t, codetable5.build(t, has=codetable.in_cp932))


def data(out):
    jp = msg.messages(SRC, bm.GAME.gaiji())
    tc = bm.load_tc()
    bad = bm.check(jp, tc)
    if bad:
        sys.exit('\n'.join(f'{k}\t{p}' for k, p in bad))
    t, chars = table()
    patches = san5_names.patches(codetable5.encoder(t))
    d = os.path.join(out, 'san5cht')
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, 'MESSAGE.S5'), 'wb').write(messages(t, jp, tc))
    back = msg.messages(os.path.join(d, 'MESSAGE.S5'), t)
    assert set(back) == set(jp)
    assert all(back[k][2] == fit(k, tc[k]['tc'], jp[k][2]) for k in tc), 'round trip'
    for f in san5_names.FILES:
        raw = bytearray(open(os.path.join(san5_names.GAME, f), 'rb').read())
        for o, size, _, new in patches[f]:
            raw[o:o + size] = new.ljust(size, b'\0')
        open(os.path.join(d, f), 'wb').write(raw)
    codetable5.write(t, os.path.join(d, 'san5cht.tbl'))
    zhuyin.write(chars, os.path.join(out, 'san5zy.txt'))
    print(f'{len(tc)} of {len(jp)} messages in Chinese; {sum(len(patches[f]) for f in san5_names.FILES)} name '
          f'fields; {len(t)} custom codes of {len(codetable5.CUSTOM)}', file=sys.stderr)


def header(dump, out):
    image = open(dump, 'rb').read()
    t = table()[0]
    enc = codetable5.encoder(t)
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
    for rva, size, raw, new in san5_names.patches(enc, image)['exe']:
        if image[rva:rva + len(raw)] != raw:
            errors.append(f'{rva:06X}: name field differs from the image')
        if new != raw:
            inplace.append(f'    {{0x{rva:06x}, {size}, {exe_tc.c_digest(raw)}, {exe_tc.c_bytes(new)}}},')
    if errors:
        sys.exit('\n'.join(errors))
    with open(out, 'w') as f:
        f.write('/* Generated by tools/san5_build.py from tools/data/san5_exe_tc.tsv, san5_exe_refs.tsv, san5_names.tsv. */\n')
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
    for rva, jp, _ in CODE:
        assert image[rva:rva + len(jp)] == jp, f'code at {rva:06X} differs'
    print(f'{n_exe} exe strings in place, {len(relocs)} relocated through {len(sites)} references, '
          f'{len(inplace) - n_exe} name fields', file=sys.stderr)


if __name__ == '__main__':
    cmd, *args = sys.argv[1:]
    if cmd == 'refs':
        exe_tc.write_refs(args[0], san5_exe.TSV, REFS, codetable5.encoder(table()[0]))
    else:
        {'data': data, 'header': header}[cmd](*args)
