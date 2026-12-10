"""Names of San4 (三國志Ⅳ PK, Steam San4WPK) in Traditional Chinese: officers, cities, items, and the
officers of the two bonus files (信長之野望 NBDATA.NOB, 水滸傳 NBDATA.SUI).

San4 lays its names out as San5 does (docs/notes/san4pk-survey.md), and FONT.S4 is FONT.S5, so the record
pattern, the 外字 table and the decoding are tools/san5_names.py's:
  SNDATA.S4, TAIKI.S4   officer name 9 bytes, city 5, item 13; each NUL padded, then a half-width reading
  NBDATA.NOB/.SUI       117 officers each, the same 9-byte fields
  San4WPK.exe .data     the officer table (0x4DC8A0) and the city table (0x4F2090), the 外字 written as ・
tools/data/san4_names.tsv (jp, tc, kind, note) holds every name; san4_names_manual.tsv the ones no other
table has.

  draft                 rewrite san4_names.tsv: San5's table first, then the other known tables, then MANUAL
  build <out dir> [tbl] write <out>/san4cht/ SNDATA.S4, TAIKI.S4, NBDATA.NOB, NBDATA.SUI with Chinese names
  check                 every name found has a row"""
import collections, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
import codetable, san5_names

ROOT = san5_names.ROOT
GAME = os.path.join(ROOT, 'original', 'San4WPK')
DATA = codetable.DATA
NAMES = os.path.join(DATA, 'san4_names.tsv')
FILES = ('SNDATA.S4', 'TAIKI.S4', 'NBDATA.NOB', 'NBDATA.SUI')
EXE = ((0xDA000, 0xA7004),)  # .data
FIELD = {9: 'officer', 5: 'city', 13: 'item'}
RECORD = re.compile(rb'(?<![\x81-\xfc])((?:[\x81-\x9f\xe0-\xfc][\x40-\xfc]){1,6})(\x00+)([\xa6-\xdf][\xa1-\xdf ]{0,12})\x00')

# Names no other table has (the bonus officers among them): tools/data/san4_names_manual.tsv (jp, tc, note),
# a source for every change beyond the shinjitai -> 正體字 of 待辦 12 (戰國 names keep their spelling;
# 水滸 names the novel's).
MANUAL = {r[0]: (r[1], r[2]) for r in (l.split('\t') for l in
          open(os.path.join(DATA, 'san4_names_manual.tsv'), encoding='utf-8').read().splitlines()[1:])}


def fields(data, g, base=0):
    out = []
    for m in RECORD.finditer(data):
        size = len(m[1]) + len(m[2])
        if size in FIELD:
            out.append((base + m.start(), size, FIELD[size], san5_names.decode(m[1], g), m[3].decode('cp932'), m[1]))
    return out


def records(image=None):
    """{source: [(offset, size, kind, jp, raw)]}; exe offsets are rvas, its ・ resolved by the reading."""
    g = san5_names.gaiji()
    out, by_reading = {}, collections.defaultdict(set)
    for f in FILES:
        found = fields(open(os.path.join(GAME, f), 'rb').read(), g)
        out[f] = [(o, s, k, jp, raw) for o, s, k, jp, _, raw in found]
        for _, _, k, jp, reading, _ in found:
            by_reading[k, reading].add(jp)
    if image is None:
        image = open(os.path.join(ROOT, 'work', 'dump', 'san4_dump.bin'), 'rb').read()
    exe = []
    for rva, size in EXE:
        for o, s, k, jp, reading, raw in fields(image[rva:rva + size], g, rva):
            if '・' in jp:
                pat = re.compile('^' + re.escape(jp).replace('・', '[' + ''.join(g.values()) + ']') + '$')
                hits = [n for n in by_reading[k, reading] if pat.match(n)]
                assert len(hits) == 1, (jp, reading, hits)
                jp = hits[0]
            exe.append((o, s, k, jp, raw))
    out['exe'] = exe
    return out


def known():
    out = dict(san5_names.load())
    for jp, tc in san5_names.known().items():
        out.setdefault(jp, tc)
    return out


def load():
    rows = [l.split('\t') for l in open(NAMES, encoding='utf-8').read().splitlines()]
    assert rows[0] == ['jp', 'tc', 'kind', 'note'], rows[0]
    return {r[0]: r[1] for r in rows[1:]}


def draft():
    recs, k = records(), known()
    order = collections.OrderedDict()
    for src in FILES + ('exe',):
        for _, _, kind, jp, _ in recs[src]:
            order.setdefault(jp, (kind, src))
    rows, missing = ['jp\ttc\tkind\tnote'], []
    for jp, (kind, src) in order.items():
        tc, note = MANUAL[jp] if jp in MANUAL else (k.get(jp), '')
        if not tc:
            missing.append(f'{jp}({src})')
            continue
        rows.append(f'{jp}\t{tc}\t{kind}\t{note}')
    if missing:
        sys.exit(f'{len(missing)} without a translation: ' + ' '.join(missing))
    open(NAMES, 'w', encoding='utf-8').write('\n'.join(rows) + '\n')
    print(f'{len(rows) - 1} names -> {NAMES}', file=sys.stderr)


def patches(enc, image=None):
    """{source: [(offset, size, jp bytes, tc bytes)]}; tc always leaves room for a NUL."""
    recs, nm = records(image), load()
    out = {}
    for src, items in recs.items():
        for o, size, kind, jp, raw in items:
            new = enc(nm[jp])
            assert len(new) < size, f'{src} {o:X}: {nm[jp]} takes {len(new)} bytes of {size}'
            out.setdefault(src, []).append((o, size, raw, new))
    return out


def build(out, tbl=None, enc=None):
    import codetable5
    table = codetable.load(tbl) if tbl else None
    enc = enc or codetable5.encoder(table or codetable5.build(load().values()))
    p = patches(enc)
    os.makedirs(os.path.join(out, 'san4cht'), exist_ok=True)
    for f in FILES:
        data = bytearray(open(os.path.join(GAME, f), 'rb').read())
        for o, size, _, new in p[f]:
            data[o:o + size] = new.ljust(size, b'\0')
        open(os.path.join(out, 'san4cht', f), 'wb').write(data)
    print(f"{sum(len(v) for v in p.values())} name fields ({', '.join(f'{k} {len(v)}' for k, v in p.items())})",
          file=sys.stderr)
    return p


if __name__ == '__main__':
    cmd, *args = sys.argv[1:]
    if cmd == 'draft':
        draft()
    elif cmd == 'build':
        build(*args)
    elif cmd == 'check':
        nm = load()
        miss = {r[3] for v in records().values() for r in v if r[3] not in nm}
        print(' '.join(sorted(miss)) or 'ok')
        sys.exit(1 if miss else 0)
