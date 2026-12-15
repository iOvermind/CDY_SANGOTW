"""San1 and San2 (PC-98 三國志, 三國志Ⅱ) officer, province and treasure names, written in Traditional
Chinese with the codes the messages use (pc98_text.py), so a name and a message never disagree about what
a code draws.

  python tools/pc98_names.py GAME extract DISK_A DISK_B TSV          list the names into TSV (jp, tc)
  python tools/pc98_names.py GAME apply DISK_A DISK_B TSV OUT_A OUT_B  write them into copies of the disks

Run apply on disk A after pc98_text.py apply: both add to tools/data/GAME_codes.tsv. Name fields are
fixed-width and NUL-padded. San2 names are Shift-JIS; the characters it draws itself (FONT.DAT) are
only read. San1 names are JIS, low byte first; its KOEI characters (row 0x76) are read off KANJIF.DAT's glyphs
(GAIJI1) and get ordinary codes. Each record's half-width kana reading is printed over or under the name
and, in San1, used to address the player: San1's gets the Chinese name, San2's is emptied (its small font
has kana only). The tc column is filled from the San6 name tables (names_tc.tsv) where the whole name is
there, else character by character from them; a name neither covers is left empty and reported."""
import csv, os, re, sys
from collections import Counter
sys.path.insert(0, os.path.dirname(__file__))
import pc98_text as T
from pc98_font import jis_to_sjis, sjis_to_jis

# (disk, file, first record, record count, record size, name offset, name bytes, reading offset, reading bytes)
SAN1_SCENARIOS = [0x37FDC + k * 12920 for k in range(5)] + [0x12C + k * 22904 for k in range(10)]
TABLES = {
    'san1': [t for b in SAN1_SCENARIOS for t in (
        ('B', 'SAVEDATA', b + 0xFCC, 14, 12, 8, 4, 0, 8),         # provinces
        ('B', 'SAVEDATA', b + 0x1074, 255, 34, 8, 6, 0, 8))] + [   # officers
        ('A', 'SANMAIN.EXE', 0x6AFA, 14, 12, 8, 4, 0, 8),         # the program's own copy of a scenario
        ('A', 'SANMAIN.EXE', 0x6BA2, 256, 34, 8, 6, 0, 8)],
    'san2': [('B', f'SNDATA{n}.CIM', 30, 255, 43, 20, 6, 27, 7) for n in range(1, 7)] + [
        ('A', 'MAIN.EXE', 0x360A2 + 30, 255, 43, 20, 6, 27, 7),    # SNDATA1's copy, the defaults
        ('A', 'MAIN.EXE', 0x39A24, 16, 24, 2, 12, 15, 9),           # treasures
        ('A', 'TAIKI.DAT', 0x25, 418, 46, 0, 6, 7, 7),             # officers waiting to appear (088B:0A2F)
    ],
}
# Other kana readings, emptied: (disk, file, offset, bytes)
KANA = {
    'san1': [],
    'san2': [('A', 'MAIN.EXE', 0x397DE + 7 * k + 3, 4) for k in range(14)] + [  # the provinces' first syllable
        ('A', 'MAIN.EXE', 0x3C508, 3), ('A', 'MAIN.EXE', 0x3DF8A, 3),       # the ｼｭｳ (州) printed after it
        ('A', 'MAIN.EXE', 0x3E3E4, 3),
        ('A', 'MAIN.EXE', 0x40BDE, 4), ('A', 'MAIN.EXE', 0x40BE4, 6),       # 司馬徽, 許子将, 華陀
        ('A', 'MAIN.EXE', 0x40BEC, 3)],
}
READING = {'san1': 'name', 'san2': 'empty'}
# San1 prints an officer's (and a province's) reading under the large name in SANMAIN.EXE 0x192C (0x1977):
# `if (reading_row >= 0) { locate(...); puts(record); }`. Now the reading is the name itself, that line is a
# second copy of it: the `jl` is made a `jmp`. Messages print the reading elsewhere and keep it.
# (disk, file, offset, old bytes, new bytes)
CODE = {
    'san1': [('A', 'SANMAIN.EXE', 0x1D59, bytes.fromhex('837e0a007c13'), bytes.fromhex('837e0a00eb13')),
             ('A', 'SANMAIN.EXE', 0x1DA4, bytes.fromhex('837e0a007c13'), bytes.fromhex('837e0a00eb13'))],
    'san2': [],
}

# San1's KOEI characters, JIS 0x7620 on, in the order of KANJIF.DAT's first glyphs; each one agrees with the
# officers' kana readings
GAIJI1 = dict(zip(range(0x7620, 0x7672), '袁焉瓚荀彧昱韋曄攸丕瑜翊苞沮郃譚熙蒯蔡瑁琦琮粲傕邕汜賈詡樊稠軫趙'
                                         '岑旻鄧璋沛璝懿龐褚繇糜邈鮑暹雋魏廖雍曠翔騭薛畯闞潘玠虔嶷謖鞏聘歆'
                                         '閻傅逵沙闓禕譙楙姜淮毘琬郝冀兗幷廬廬'))
# San2's own glyphs (FONT.DAT, 117 of 16x16) are drawn for the JIS codes listed at MAIN.EXE 0x39510. Those in
# the level-2 rows are the standard characters; row 0x76 is KOEI's, read off the glyphs
GLYPH_TABLE = 0x39510
ROW76 = dict(zip([0xEB9F + i for i in range(41)], '瓚昱彧郃蒯蔡傕Ⅱ汜詡鄧兗龐繇邈騭畯闞玠顗邢歆闓禕釭琬郝琮♥褚©℗?琦琮?幷璝?彤琬'))


def own_glyphs(game, disks):
    """{code as stored: character} of the characters the game draws itself."""
    if game == 'san1':
        return {bytes([c & 0xFF, c >> 8]): ch for c, ch in GAIJI1.items()}
    main = disks['A'].read('MAIN.EXE')
    out = {}
    for i in range(117):
        hi, lo = main[GLYPH_TABLE + 2 * i + 1], main[GLYPH_TABLE + 2 * i]
        b = jis_to_sjis(hi, lo)
        c = ROW76.get(int.from_bytes(b, 'big')) if hi == 0x76 else b.decode('cp932')
        if c and c != '?':
            out[b] = c
    return out


def decode(game, raw, own):
    if game == 'san1':   # JIS, low byte first; a high bit on the high byte is not part of the code
        return ''.join(own.get(raw[i:i + 2]) or jis_to_sjis(raw[i + 1] & 0x7F, raw[i]).decode('cp932')
                       for i in range(0, len(raw), 2))
    return ''.join(own.get(m.group()) or m.group().decode('cp932')
                   for m in re.finditer(rb'[\x81-\x9f\xe0-\xfc][\x40-\xfc]|.', raw, re.S))


def sjis(game, text, codes, own):
    """text in the Shift-JIS codes the messages use. San2's own glyphs (FONT.DAT) are not used: KOEI's
    bitmaps would stand out among the font's, so those characters get ordinary codes too."""
    return b''.join(T.encode(game, c, codes) for c in text)


def encode(game, text, codes, own, old):
    """text as stored in a name field that held old (San1 keeps the high bits old had)."""
    b = sjis(game, text, codes, own)
    if game == 'san2':
        return b
    out = bytearray()
    for i in range(0, len(b), 2):
        hi, lo = sjis_to_jis(b[i:i + 2])
        out += bytes([lo, hi | (old[i + 1] & 0x80 if i + 1 < len(old) else 0)])
    return bytes(out)


def name_end(game, raw):
    if game == 'san1':   # NUL pairs pad the field
        n = next((i for i in range(0, len(raw), 2) if raw[i:i + 2] == b'\0\0'), len(raw))
        return raw[:n]
    return raw.split(b'\0')[0]


def fields(game, disks):
    """[(disk, file, offset, bytes, (reading offset, reading bytes))] of every non-empty name field."""
    out = []
    for dk, name, first, count, size, at, width, rat, rwidth in TABLES[game]:
        body = disks[dk].read(name)
        for k in range(count):
            o = first + k * size
            raw = name_end(game, body[o + at:o + at + width])
            if raw:
                out.append((dk, name, o + at, raw, (o + rat, rwidth)))
    return out


def known():
    """{jp: tc} for whole names from the San6 tables, and {jp char: tc char} learnt from them."""
    path = os.path.join(T.DATA, 'names_tc.tsv')
    with open(path, encoding='utf-8') as f:
        whole = {r['jp']: r['tc'] for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)}
    pairs = Counter((a, b) for jp, tc in whole.items() if len(jp) == len(tc) for a, b in zip(jp, tc))
    chars = {}
    for (a, b), _ in pairs.most_common():
        chars.setdefault(a, b)
    return whole, chars


def guess(game, jp, whole, chars, own):
    if jp in whole:
        return whole[jp]
    if all(c in chars or T.native(game, c) or c in own.values() for c in jp):
        return ''.join(chars.get(c, c) for c in jp)
    return ''


def load(game, a, b):
    disks = {'A': T.disk(game, a), 'B': T.disk(game, b)}
    return disks, own_glyphs(game, disks)


def extract(game, a, b, tsv):
    disks, own = load(game, a, b)
    done = {}
    if os.path.exists(tsv):
        with open(tsv, encoding='utf-8') as f:
            done = {r['jp']: r['tc'] for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)}
    whole, chars = known()
    seen = Counter(decode(game, raw, own) for _, _, _, raw, _ in fields(game, disks))
    rows = [(jp, done.get(jp) or guess(game, jp, whole, chars, own), n) for jp, n in sorted(seen.items())]
    with open(tsv, 'w', encoding='utf-8', newline='') as f:
        f.write('jp\ttc\tcount\n')
        for jp, tc, n in rows:
            f.write(f'{jp}\t{tc}\t{n}\n')
    empty = [jp for jp, tc, _ in rows if not tc]
    print(f'{len(rows)} names, {len(empty)} without tc -> {tsv}')
    print(' '.join(empty))


def apply(game, a, b, tsv, out_a, out_b):
    disks, own = load(game, a, b)
    with open(tsv, encoding='utf-8') as f:
        tc = {r['jp']: r['tc'] for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)}
    codes = T.load_codes(game)
    bodies = {}

    def body(dk, name):
        return bodies.setdefault((dk, name), bytearray(disks[dk].read(name)))

    def kana(bd, o, width):
        k = bytes(bd[o:o + width]).split(b'\0')[0]
        assert all(0xA1 <= c <= 0xDF for c in k), f'{o:#x}: {k} is not a kana reading'
        return len(k)

    for dk, name, o, raw, (ro, rw) in fields(game, disks):
        jp = decode(game, raw, own)
        assert tc.get(jp), f'{name} {o:#x}: no tc for {jp}'
        bd = body(dk, name)
        new = encode(game, tc[jp], codes, own, raw)
        assert len(new) <= len(raw), f'{jp} -> {tc[jp]}: {len(new)} bytes > {len(raw)}'
        bd[o:o + len(raw)] = new + b'\0' * (len(raw) - len(new))
        if rw:
            kana(bd, ro, rw)
            r = sjis(game, tc[jp], codes, own) if READING[game] == 'name' else b''
            assert len(r) <= rw, f'{tc[jp]}: {len(r)} bytes > reading {rw}'
            bd[ro:ro + rw] = r + b'\0' * (rw - len(r))
    for dk, name, o, width in KANA[game]:
        bd = body(dk, name)
        n = kana(bd, o, width)
        bd[o:o + n] = bytes(n)
    for dk, name, o, old, new in CODE[game]:
        bd = body(dk, name)
        assert bd[o:o + len(old)] == old, f'{name} {o:#x}: not the code expected'
        bd[o:o + len(new)] = new
    for (dk, name), bd in bodies.items():
        disks[dk].write(name, bytes(bd))
    T.save_codes(game, codes)
    for dk, path in (('A', out_a), ('B', out_b)):
        with open(path, 'wb') as f:
            f.write(disks[dk].d)
    print(f'{len(tc)} names into {len(bodies)} files ({READING[game]} readings), {len(codes)} own codes '
          f'-> {out_a} {out_b}')


if __name__ == '__main__':
    game, cmd = sys.argv[1], sys.argv[2]
    {'extract': extract, 'apply': apply}[cmd](game, *sys.argv[3:])
