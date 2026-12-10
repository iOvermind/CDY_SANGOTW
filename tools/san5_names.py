"""Names of San5 (三國志Ⅴ PK, Steam San5WPK) in Traditional Chinese: officers, cities and items.

Where they live (docs/notes/san5pk-survey.md):
  SNDATA.S5, TAIKI.S5   officer records: name 9 bytes (姓名 in one field, NUL padded), then the half-width
                        reading; city records: name 5 bytes, then the reading. The files are not compressed.
  San5WPK.exe .data     a copy of the officer and city tables in the same layout, where the game's 外字 is
                        written as ・ (・艾 is 鄧艾: the reading tells which), and the two item
                        tables at 0x4BFA60 and 0x4C00A0 (32 items each: 16-byte records, name at +3, 13 bytes).
A record is a name field followed by NULs and a reading of half-width katakana (A6-DF), then NUL: that is
how they are found, here and in the exe. 外字 codes EB9F-EBFA read through tools/data/san5_gaiji.tsv.

tools/data/san5_names.tsv (jp, tc, kind, note) holds every name: jp spells the 外字 as its character.
Readings stay (待辦 1: kept in the data; the game draws them through the DLL like any other text).

  draft                        rewrite san5_names.tsv: known names from the San6 and San3 tables, the rest
                               from MANUAL below (each with a source when it departs from the Japanese)
  build <out dir> [tbl]        write <out>/san5cht/SNDATA.S5 and TAIKI.S5 with Chinese names, and print
                               the exe patches (used by the DLL header)
  check                        every name found has a row"""
import collections, json, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
import codetable

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GAME = os.path.join(ROOT, 'original', 'San5WPK')
DATA = codetable.DATA
NAMES = os.path.join(DATA, 'san5_names.tsv')
GAIJI = os.path.join(DATA, 'san5_gaiji.tsv')
FILES = ('SNDATA.S5', 'TAIKI.S5')
BASE, DATA_RVA, DATA_SIZE = 0x400000, 0xB6000, 0x2AA60
ITEMS, ITEM_COUNT, ITEM_SIZE, ITEM_NAME = (0x4BFA60, 0x4C00A0), 32, 16, (3, 13)
FIELD = {9: 'officer', 5: 'city'}
RECORD = re.compile(rb'(?<![\x81-\xfc])((?:[\x81-\x9f\xe0-\xfc][\x40-\xfc]){1,4})(\x00+)([\xa6-\xdf][\xa1-\xdf ]{0,10})\x00')

# Names the San6 and San3 tables do not have. Sources for every change from the Japanese spelling.
MANUAL = {
    '予章': ('豫章', '《漢書·地理志》豫章郡；予為日文簡寫'), '廬陵': ('廬陵', ''), '鄱陽': ('鄱陽', ''),
    '司馬徽': ('司馬徽', ''), '南華老仙': ('南華老仙', ''), '于吉': ('于吉', ''), '管輅': ('管輅', ''),
    '紫虚上人': ('紫虛上人', ''), '杜遠': ('杜遠', ''), '龔景': ('龔景', ''), '許子将': ('許子將', ''),
    '華佗': ('華佗', ''), '左慈': ('左慈', ''), '喬玄': ('喬玄', '演義第一回作喬玄（史書作橋玄），照演義'),
    '傅肜': ('傅肜', ''), '左賢王': ('左賢王', ''), '土安': ('土安', ''), '奚泥': ('奚泥', ''), '李鵬': ('李鵬', ''),
    '王真': ('王真', ''), '胡烈': ('胡烈', ''), '全懌': ('全懌', ''), '裴秀': ('裴秀', ''), '師纂': ('師纂', ''),
    '牽弘': ('牽弘', ''), '党均': ('黨均', '演義第一百十五回作黨均；党為日文簡寫'), '馬邈': ('馬邈', ''),
    '楊済': ('楊濟', ''), '張象': ('張象', ''),
    '蘆植': ('盧植', '原作誤作蘆植；《後漢書·盧植傳》'),
    '鉄蒺藜骨朶': ('鐵蒺藜骨朵', '外字（exe 寫成・）為蒺'),
}


def gaiji():
    rows = [l.split('\t') for l in open(GAIJI, encoding='utf-8').read().splitlines()[1:]]
    return {int(r[0], 16): r[1] for r in rows}


def decode(raw, g):
    out, i = '', 0
    while i < len(raw):
        c = raw[i]
        if (0x81 <= c <= 0x9F or 0xE0 <= c <= 0xFC) and i + 1 < len(raw):
            code = c << 8 | raw[i + 1]
            out += g.get(code) or raw[i:i + 2].decode('cp932')
            i += 2
        else:
            out += raw[i:i + 1].decode('cp932')
            i += 1
    return out


def exe_image():
    import pefile  # the repo's .venv
    return pefile.PE(os.path.join(GAME, 'San5WPK.exe')).get_memory_mapped_image()


def fields(data, g, base=0):
    """[(offset, size, kind, jp, reading, raw)] of the name records in data."""
    out = []
    for m in RECORD.finditer(data):
        size = len(m[1]) + len(m[2])
        if size in FIELD:
            out.append((base + m.start(), size, FIELD[size], decode(m[1], g), m[3].decode('cp932'), m[1]))
    return out


def records(image=None):
    """{source: [(offset, size, kind, jp, raw)]}; exe offsets are rvas, its ・ names resolved by their reading;
    raw is the field's bytes as they are (the exe's ・ included)."""
    g = gaiji()
    out, by_reading = {}, collections.defaultdict(set)
    for f in FILES:
        found = fields(open(os.path.join(GAME, f), 'rb').read(), g)
        out[f] = [(o, s, k, jp, raw) for o, s, k, jp, _, raw in found]
        for _, _, k, jp, reading, _ in found:
            by_reading[k, reading].add(jp)
    image = image if image is not None else exe_image()
    exe = []
    for o, s, k, jp, reading, raw in fields(image[DATA_RVA:DATA_RVA + DATA_SIZE], g, DATA_RVA):
        if '・' in jp:
            pat = re.compile('^' + re.escape(jp).replace('・', '[' + ''.join(g.values()) + ']') + '$')
            hits = [n for n in by_reading[k, reading] if pat.match(n)]
            assert len(hits) == 1, (jp, reading, hits)
            jp = hits[0]
        exe.append((o, s, k, jp, raw))
    for first in ITEMS:
        for n in range(ITEM_COUNT):
            o = first - BASE + n * ITEM_SIZE + ITEM_NAME[0]
            raw = bytes(image[o:o + ITEM_NAME[1]].split(b'\0')[0])
            exe.append((o, ITEM_NAME[1], 'item', decode(raw, g).replace('・', '蒺'), raw))  # 鉄・藜骨朶
    out['exe'] = exe
    return out


def known():
    out = {}
    for f in ('proper_nouns.tsv', 'san3_names.tsv', 'san2_names.tsv', 'san1_names.tsv', 'names_tc.tsv'):
        for l in open(os.path.join(DATA, f), encoding='utf-8').read().splitlines()[1:]:
            p = l.split('\t')
            out.setdefault(p[0], p[1])
    for l in open(os.path.join(DATA, 'names_officers.tsv'), encoding='utf-8').read().splitlines()[1:]:
        p = l.split('\t')
        out.setdefault(p[0] + p[1], p[3] + p[4])
    return out


def load():
    rows = [l.split('\t') for l in open(NAMES, encoding='utf-8').read().splitlines()]
    assert rows[0] == ['jp', 'tc', 'kind', 'note'], rows[0]
    return {r[0]: r[1] for r in rows[1:]}


def draft():
    recs, k = records(), known()
    order = collections.OrderedDict()
    for src in ('SNDATA.S5', 'TAIKI.S5', 'exe'):
        for _, _, kind, jp, _ in recs[src]:
            order.setdefault(jp, kind)
    rows, missing = ['jp\ttc\tkind\tnote'], []
    for jp, kind in order.items():
        tc, note = MANUAL[jp] if jp in MANUAL else (k.get(jp), '')
        if not tc:
            missing.append(jp)
            continue
        rows.append(f'{jp}\t{tc}\t{kind}\t{note}')
    if missing:
        sys.exit('no translation: ' + ' '.join(missing))
    open(NAMES, 'w', encoding='utf-8').write('\n'.join(rows) + '\n')
    print(f'{len(rows) - 1} names -> {NAMES}', file=sys.stderr)


def patches(enc, image=None):
    """{source: [(offset, size, jp bytes, tc bytes)]} for every name field; tc always leaves room for a NUL."""
    recs, nm = records(image), load()
    out = {}
    for src, items in recs.items():
        for o, size, kind, jp, raw in items:
            new = enc(nm[jp])
            assert len(new) < size, f'{src} {o:X}: {nm[jp]} takes {len(new)} bytes of {size}'
            out.setdefault(src, []).append((o, size, raw, new))
    return out


def build(out, tbl=None):
    import codetable5
    table = codetable.load(tbl) if tbl else None
    enc = codetable5.encoder(table or codetable5.build(load().values()))
    p = patches(enc)
    os.makedirs(os.path.join(out, 'san5cht'), exist_ok=True)
    for f in FILES:
        data = bytearray(open(os.path.join(GAME, f), 'rb').read())
        for o, size, _, new in p[f]:
            data[o:o + size] = new.ljust(size, b'\0')
        open(os.path.join(out, 'san5cht', f), 'wb').write(data)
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
