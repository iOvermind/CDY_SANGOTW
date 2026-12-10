"""San2 (PC-98 三國志Ⅱ) officer and treasure names, written in Traditional Chinese with the codes the
messages use (pc98_text.py), so a name and a message never disagree about what a code draws.

  python tools/pc98_names.py san2 extract DISK_A DISK_B TSV          list the names into TSV (jp, tc)
  python tools/pc98_names.py san2 apply DISK_A DISK_B TSV OUT_A OUT_B  write them into copies of the disks

Run apply on disk A after pc98_text.py apply: both add to tools/data/san2_codes.tsv. Name fields are
fixed-width and NUL-padded. The kana readings (KANA) are emptied. A character the game draws itself (FONT.DAT) keeps that code. The tc column is filled from the San6 name
tables (names_tc.tsv) where the whole name is there, else character by character from them; a name
neither covers is left empty and reported."""
import csv, os, re, sys
from collections import Counter
sys.path.insert(0, os.path.dirname(__file__))
import pc98_text as T
from pc98_font import jis_to_sjis

# (disk, file, first record, record count, record size, name offset, name bytes)
TABLES = {
    'san2': [('B', f'SNDATA{n}.CIM', 30, 255, 43, 20, 6) for n in range(1, 7)] + [
        ('A', 'MAIN.EXE', 0x360A2 + 30, 255, 43, 20, 6),   # SNDATA1's copy, the defaults
        ('A', 'MAIN.EXE', 0x39A24, 16, 24, 2, 12),          # treasures
    ],
}

# Half-width kana readings, same layout. San2 prints them in a small font of its own that has kana only,
# so a Chinese name there comes out as garbage: they are emptied.
KANA = {
    'san2': [('B', f'SNDATA{n}.CIM', 30, 255, 43, 27, 7) for n in range(1, 7)] + [
        ('A', 'MAIN.EXE', 0x360A2 + 30, 255, 43, 27, 7),
        ('A', 'MAIN.EXE', 0x39A24, 16, 24, 15, 9),          # treasures
        ('A', 'MAIN.EXE', 0x397DE, 14, 7, 3, 4),            # the 14 provinces' first syllable
        ('A', 'MAIN.EXE', 0x3C508, 1, 0, 0, 3),             # the ｼｭｳ (州) printed after it
        ('A', 'MAIN.EXE', 0x3DF8A, 1, 0, 0, 3),
        ('A', 'MAIN.EXE', 0x3E3E4, 1, 0, 0, 3),
        ('A', 'MAIN.EXE', 0x40BDE, 1, 0, 0, 4),             # 司馬徽, 許子将, 華陀
        ('A', 'MAIN.EXE', 0x40BE4, 1, 0, 0, 6),
        ('A', 'MAIN.EXE', 0x40BEC, 1, 0, 0, 3),
    ],
}


# San2's own glyphs (FONT.DAT, 117 of 16x16) are drawn for the JIS codes listed at MAIN.EXE 0x39510. Those in
# the level-2 rows are the standard characters; row 0x76 is KOEI's, read off the glyphs
GLYPH_TABLE = 0x39510
ROW76 = dict(zip([0xEB9F + i for i in range(41)], '瓚昱彧郃蒯蔡傕Ⅱ汜詡鄧兗龐繇邈騭畯闞玠顗邢歆闓禕釭琬郝琮♥褚©℗?琦琮?幷璝?彤琬'))


def own_glyphs(main):
    """{code: character} of the glyphs the game draws itself."""
    out = {}
    for i in range(117):
        hi, lo = main[GLYPH_TABLE + 2 * i + 1], main[GLYPH_TABLE + 2 * i]
        b = jis_to_sjis(hi, lo)
        c = ROW76.get(int.from_bytes(b, 'big')) if hi == 0x76 else b.decode('cp932')
        if c and c != '?':
            out[b] = c
    return out


def decode(raw, own):
    return ''.join(own.get(m.group()) or m.group().decode('cp932')
                   for m in re.finditer(rb'[\x81-\x9f\xe0-\xfc][\x40-\xfc]|.', raw, re.S))


def encode(game, text, codes, own):
    back = {c: b for b, c in own.items()}
    return b''.join(back[c] if c in back else T.encode(game, c, codes) for c in text)


def fields(game, disks):
    """[(disk, file, offset, bytes)] of every non-empty name field."""
    out = []
    for dk, name, first, count, size, at, width in TABLES[game]:
        body = disks[dk].read(name)
        for k in range(count):
            o = first + k * size + at
            raw = body[o:o + width].split(b'\0')[0]
            if raw:
                out.append((dk, name, o, raw))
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


def guess(jp, whole, chars, own):
    if jp in whole:
        return whole[jp]
    if all(c in chars or T.native('san2', c) or c in own.values() for c in jp):
        return ''.join(chars.get(c, c) for c in jp)
    return ''


def extract(game, a, b, tsv):
    disks = {'A': T.disk(game, a), 'B': T.disk(game, b)}
    done = {}
    if os.path.exists(tsv):
        with open(tsv, encoding='utf-8') as f:
            done = {r['jp']: r['tc'] for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)}
    whole, chars = known()
    found = fields(game, disks)
    own = own_glyphs(disks['A'].read('MAIN.EXE'))
    seen = Counter(decode(raw, own) for *_, raw in found)
    rows = [(jp, done.get(jp) or guess(jp, whole, chars, own), n) for jp, n in sorted(seen.items())]
    with open(tsv, 'w', encoding='utf-8', newline='') as f:
        f.write('jp\ttc\tcount\n')
        for jp, tc, n in rows:
            f.write(f'{jp}\t{tc}\t{n}\n')
    empty = [jp for jp, tc, _ in rows if not tc]
    print(f'{len(rows)} names, {len(empty)} without tc -> {tsv}')
    print(' '.join(empty))


def apply(game, a, b, tsv, out_a, out_b):
    disks = {'A': T.disk(game, a), 'B': T.disk(game, b)}
    with open(tsv, encoding='utf-8') as f:
        tc = {r['jp']: r['tc'] for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)}
    codes = T.load_codes(game)
    found = fields(game, disks)
    own = own_glyphs(disks['A'].read('MAIN.EXE'))
    bodies = {}
    for dk, name, o, raw in found:
        jp = decode(raw, own)
        assert tc.get(jp), f'{name} {o:#x}: no tc for {jp}'
        body = bodies.setdefault((dk, name), bytearray(disks[dk].read(name)))
        new = encode(game, tc[jp], codes, own)
        assert len(new) <= len(raw), f'{jp} -> {tc[jp]}: {len(new)} bytes > {len(raw)}'
        body[o:o + len(raw)] = new + b'\0' * (len(raw) - len(new))
    blanked = 0
    for dk, name, first, count, size, at, width in KANA[game]:
        body = bodies.setdefault((dk, name), bytearray(disks[dk].read(name)))
        for k in range(count):
            o = first + k * size + at
            kana = bytes(body[o:o + width]).split(b'\0')[0]
            assert all(0xA1 <= c <= 0xDF for c in kana), f'{name} {o:#x}: {kana} is not a kana reading'
            body[o:o + len(kana)] = bytes(len(kana))
            blanked += bool(kana)
    for (dk, name), body in bodies.items():
        disks[dk].write(name, bytes(body))
    T.save_codes(game, codes)
    for dk, path in (('A', out_a), ('B', out_b)):
        with open(path, 'wb') as f:
            f.write(disks[dk].d)
    print(f'{len(tc)} names into {len(bodies)} files, {blanked} kana readings emptied, {len(codes)} own codes -> {out_a} {out_b}')


if __name__ == '__main__':
    game, cmd = sys.argv[1], sys.argv[2]
    {'extract': extract, 'apply': apply}[cmd](game, *sys.argv[3:])
