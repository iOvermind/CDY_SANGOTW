"""Officer, force, place, title and treasure names of the data files, in Chinese.

The names live in fixed-width fields of the scenario files (SNDATAxx.S6), the tutorial saves
(sslgsdxx.s6, the same tables after a 0x4A-byte save header) and the registered officers (NBDATA.S6).
Each field holds Shift-JIS text (the game's 外字 F0xx included), a NUL and padding; the kana reading
that follows a name is a separate field and stays Japanese. tools/data/names_tc.tsv maps every name
text to its Chinese form, written in the inside encoding (tools/codetable.py). A translation of the
same byte length replaces the text alone; any other length is written as text, NUL and NUL padding,
and must leave room for the NUL.

Usage: python3 -I tools/build_names.py <steam_dir> <out_dir>
         writes the patched files, san6cht.tbl, names_changes.tsv (file, offset, kind, jp, tc) and
         names_review.html, after decoding every written field back to its Chinese.
       python3 -I tools/build_names.py --extract <steam_dir> <cd_dir>
         rewrites names_tc.tsv from the 繁中光碟版 scenario files (the official names), with
         tools/data/name_fixes.tsv applied; rows already in the file keep their tc and note."""
import collections, html, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import codetable

TSV = os.path.join(codetable.DATA, 'names_tc.tsv')
HEAD = 'jp\ttc\tkinds\tnote'
# (kind, offset of the first field, record stride, record count, field width) in SNDATAxx.S6
SCENARIO = [('surname', 0x17D04, 650, 650, 6), ('given', 0x17D0A, 650, 650, 6),
            ('courtesy', 0x17D10, 650, 650, 6), ('force', 0x7EF68, 0xC0, 27, 10),
            ('city', 0x803A8, 0x68, 51, 6), ('province', 0x81860, 0x16, 14, 6),
            ('site', 0x81994, 0x1E, 117, 8), ('title', 0x8274A, 0x50, 56, 6),
            ('item', 0x838CA, 0x22, 80, 15), ('emperor', 0x87F88, 0, 1, 10)]
SAVE_HEADER = 0x4A
SAVE = [(k, off + SAVE_HEADER, stride, n, w) for k, off, stride, n, w in SCENARIO]
REGISTERED = [('surname', 0, 650, 100, 6), ('given', 6, 650, 100, 6), ('courtesy', 12, 650, 100, 6)]
# Records whose 16-bit check word sums the first byte of the name (mod 0xFFFF): kind -> offset of the
# word from the field. Sites (港・關): 0x6383C8 adds id + two shorts + name[0]; the loader 0x63842E
# rejects the scenario (「劇本資料」資料中發現錯誤) when it differs. Other tables' checks don't read names
# (the official CD's SNDATA differs from the Japanese only here outside the name fields).
CHECKED = {'site': 0x1C}


def layout(name):
    """The field tables of a data file, or None for a file without names."""
    up = name.upper()
    if up.startswith('SNDATA') and up.endswith('.S6'):
        return SCENARIO
    if up.startswith('SSLGSD') and up.endswith('.S6'):
        return SAVE
    if up == 'NBDATA.S6':
        return REGISTERED
    return None


def fields(data, tables):
    """(kind, offset, width, text bytes) of every field; text ends at the NUL, trailing spaces cut."""
    for kind, first, stride, count, width in tables:
        for k in range(count):
            at = first + k * stride
            yield kind, at, width, data[at:at + width].split(b'\0')[0].rstrip(b' ')


def load(path=TSV):
    """{jp: tc}"""
    lines = open(path, encoding='utf-8').read().splitlines()
    assert lines[0] == HEAD, lines[0]
    out = {}
    for n, line in enumerate(lines[1:], 2):
        jp, tc, *_ = line.split('\t')
        assert jp not in out, f'line {n}: duplicate {jp}'
        out[jp] = tc
    return out


def texts():
    """The Chinese of every row, for the 字碼表."""
    return list(load().values())


def patch(data, tables, names, table, enc):
    """(patched bytes, [(offset, kind, jp, tc)], [errors])"""
    out, changes, errors = bytearray(data), [], []
    for kind, at, width, raw in fields(data, tables):
        if not raw:
            continue
        jp = codetable.decode(raw, table)
        tc = names.get(jp)
        if tc is None:
            errors.append(f'{at:06X} {kind} {jp!r}: no row in names_tc.tsv')
            continue
        if tc == jp:
            continue
        new = enc(tc)
        if len(new) > len(raw) and len(new) >= width:
            errors.append(f'{at:06X} {kind} {jp}→{tc}: {len(new)} bytes, field holds {width - 1}')
            continue
        out[at:at + len(new)] = new
        if len(new) < len(raw):  # the game pads names with spaces after the NUL
            out[at + len(new):at + len(raw) + 1] = b'\0' + b' ' * (len(raw) - len(new))
        elif len(new) > len(raw):
            out[at + len(new)] = 0
        if kind in CHECKED:
            ck = at + CHECKED[kind]
            word = int.from_bytes(out[ck:ck + 2], 'little')
            word = (word - raw[0] + new[0]) % 0xFFFF
            out[ck:ck + 2] = word.to_bytes(2, 'little')
        changes.append((at, kind, jp, tc))
    return bytes(out), changes, errors


def verify(data, new, tables, changes, table):
    """Every changed field reads back as its Chinese, and no byte outside the fields changed."""
    got = {at: codetable.decode(raw, table) for _, at, _, raw in fields(new, tables)}
    errors = [f'{at:06X}: reads back {got[at]!r}, not {tc!r}' for at, _, _, tc in changes if got[at] != tc]
    inside = bytearray(len(data))
    for kind, at, width, _ in fields(data, tables):
        inside[at:at + width] = b'\1' * width
        if kind in CHECKED:
            inside[at + CHECKED[kind]:at + CHECKED[kind] + 2] = b'\1\1'
    for kind, at, _, raw in fields(new, tables):
        if kind in CHECKED and raw:
            ck = at + CHECKED[kind]
            want = (int.from_bytes(data[ck:ck + 2], 'little') - data[at] + raw[0]) % 0xFFFF
            if int.from_bytes(new[ck:ck + 2], 'little') != want:
                errors.append(f'{at:06X} {kind}: check word not updated')
    outside = [i for i in range(len(data)) if data[i] != new[i] and not inside[i]]
    return errors + [f'byte {i:06X} outside the name fields changed' for i in outside[:1]]


def main(steam, out):
    names, table = load(), codetable.table()
    enc = codetable.encoder(table)
    os.makedirs(out, exist_ok=True)
    rows, errors = [], []
    for name in sorted(os.listdir(steam)):
        tables = layout(name)
        if tables is None:
            continue
        data = open(os.path.join(steam, name), 'rb').read()
        new, changes, why = patch(data, tables, names, table, enc)
        errors += [f'{name} {w}' for w in why + verify(data, new, tables, changes, table)]
        open(os.path.join(out, name), 'wb').write(new)
        rows += [(name, at, kind, jp, tc) for at, kind, jp, tc in changes]
    if errors:
        sys.exit('\n'.join(errors))
    codetable.write(table, os.path.join(out, 'san6cht.tbl'))
    with open(os.path.join(out, 'names_changes.tsv'), 'w', encoding='utf-8') as f:
        f.write('file\toffset\tkind\tjp\ttc\n' + ''.join(f'{n}\t{a:06X}\t{k}\t{j}\t{t}\n' for n, a, k, j, t in rows))
    review(rows, os.path.join(out, 'names_review.html'))
    files = len({r[0] for r in rows})
    print(f'{len(rows)} fields changed in {files} files; {codetable.stats(table)}', file=sys.stderr)


def review(rows, path):
    """One line per distinct jp → tc, with how many fields and files it changes."""
    per = collections.defaultdict(lambda: [set(), 0, set()])
    for name, _, kind, jp, tc in rows:
        p = per[(jp, tc)]
        p[0].add(kind)
        p[1] += 1
        p[2].add(name)
    body = ''.join(f'<tr><td>{html.escape(jp)}</td><td>{html.escape(tc)}</td><td>{"、".join(sorted(k))}</td>'
                   f'<td>{n}</td><td>{len(f)}</td></tr>' for (jp, tc), (k, n, f) in sorted(per.items()))
    with open(path, 'w', encoding='utf-8') as f:
        f.write(f'''<!DOCTYPE html><html lang="zh-Hant"><meta charset="utf-8"><title>資料檔專名審閱</title>
<style>body{{font-family:"PMingLiU","Noto Serif TC",serif;margin:1em}}table{{border-collapse:collapse;font-size:14px}}
td,th{{border:1px solid #ccc;padding:2px 6px}}th{{background:#eee;position:sticky;top:0}}</style>
<h1>劇本資料的人名、地名與寶物名</h1><p>{len(per)} 種改寫，共 {len(rows)} 個欄位。讀音（假名）欄不改。</p>
<table><tr><th>日文</th><th>繁中</th><th>欄位</th><th>欄位數</th><th>檔案數</th></tr>{body}</table></html>''')


def big5(raw):
    """CD field text. The ETEN rows C6-C8 (kana) decode as HKSCS has them; a code in the Big5 user area
    becomes 〔XXXX〕."""
    out, i = [], 0
    while i < len(raw):
        if raw[i] < 0x80:
            out.append(chr(raw[i]))
            i += 1
            continue
        pair = raw[i:i + 2]
        try:
            out.append(pair.decode('big5hkscs' if 0xC6 <= pair[0] <= 0xC8 else 'cp950'))
        except UnicodeDecodeError:
            out.append(f'〔{pair.hex().upper()}〕')
        i += 2
    return ''.join(out)


def cd_names(cd, tables, fixes):
    """{offset: text} of the CD file's fields. A fix applies to surname and given name joined, as
    name_fixes.tsv writes whole names (孔冑 → 孔伷), and to every other field alone."""
    text = {at: big5(raw) for _, at, _, raw in fields(cd, tables)}

    def fix(t):
        for bad, good in fixes:
            t = t.replace(bad, good)
        return t

    for kind, at, _, _ in fields(cd, tables):
        if kind == 'surname':
            sur, given = text[at], text[at + 6]
            whole = fix(sur + given)
            text[at], text[at + 6] = whole[:len(sur)], whole[len(sur):]
        elif kind != 'given':
            text[at] = fix(text[at])
    return text


def extract(steam, cd):
    """names_tc.tsv from the scenario files both sides have; other files add rows with an empty tc."""
    fixes = [l.split('\t')[:2] for l in open(os.path.join(codetable.DATA, 'name_fixes.tsv'), encoding='utf-8')
             .read().splitlines()[1:] if l]
    table = codetable.gaiji()
    seen = collections.defaultdict(collections.Counter)
    kinds = collections.defaultdict(set)
    for name in sorted(os.listdir(steam)):
        tables = layout(name)
        if tables is None:
            continue
        data = open(os.path.join(steam, name), 'rb').read()
        cd_path = os.path.join(cd, name.upper())
        other = None
        if tables is SCENARIO and os.path.exists(cd_path):
            other = cd_names(open(cd_path, 'rb').read(), tables, fixes)
        for kind, at, width, raw in fields(data, tables):
            if not raw:
                continue
            jp = codetable.decode(raw, table)
            kinds[jp].add(kind)
            if other is not None:
                seen[jp][other[at]] += 1
            else:
                seen[jp]
    old = {}
    if os.path.exists(TSV):
        for line in open(TSV, encoding='utf-8').read().splitlines()[1:]:
            jp, tc, _, note = line.split('\t')
            old[jp] = (tc, note)
    with open(TSV, 'w', encoding='utf-8') as f:
        f.write(HEAD + '\n')
        for jp in sorted(seen):
            ranked = seen[jp].most_common()
            tc, note = ranked[0][0] if ranked else '', ''
            if len(ranked) > 1:
                note = '光碟版另有 ' + '、'.join(f'{t}（{n}）' for t, n in ranked[1:])
            tc, note = old.get(jp, (tc, note))
            f.write(f'{jp}\t{tc}\t{",".join(sorted(kinds[jp]))}\t{note}\n')
    empty = [jp for jp in seen if not seen[jp] and not old.get(jp, ('',))[0]]
    print(f'{len(seen)} names; {len(empty)} without a CD form: {" ".join(empty)}', file=sys.stderr)


if __name__ == '__main__':
    if sys.argv[1] == '--extract':
        extract(*sys.argv[2:4])
    else:
        main(*sys.argv[1:3])
