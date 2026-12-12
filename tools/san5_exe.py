"""The Japanese strings of San5WPK.exe (三國志Ⅴ PK, Steam) and their translation batches; with
SANGOTW_GAME=san4, of San4WPK.exe (三國志Ⅳ PK: the same engine, tools/data/san4_exe_tc.tsv).

The input is extract_exe_strings.py's output for the decrypted image (strings jsonl) and the image itself
(work/dump/san5_dump.bin, never committed). Kept: strings of .rdata/.data that the code references and
that hold a non-ASCII character, outside the name and item tables (tools/san5_names.py writes those).

Caps follow the longest Japanese of the same kind, never the string's own length:
  group   the strings that belong to one screen: those of one pointer table (a run of aligned pointers to
          strings, records of up to 32 bytes apart), else those referenced from one function (the nearest call target at or before the
          reference). A string in several groups takes the narrowest.
  cap     the widest Japanese line and the most lines in its group (width: full-width 1, ASCII and
          half-width kana 1/2, a format directive 2).
  bytes   a string whose every reference can be redirected (push, mov imm32, lea disp32, aligned pointer)
          may outgrow its slot; any other must fit its slot (max_bytes).

  draft <strings.jsonl> <dump> <outdir> [N]   N batch files B1..BN.jsonl (rva, jp, group, cap, max_bytes, tc, notes)
  check <batch.jsonl>...                      each row's problems
  merge <batch.jsonl>...                      write tools/data/san5_exe_tc.tsv (rva, jp, tc)

Rows a translator leaves with an empty tc stay Japanese: that is how bytes that only look like text
(pointers, tables) are kept out."""
import bisect, json, os, re, struct, sys
sys.path.insert(0, os.path.dirname(__file__))
import importlib, games, tc_rules

DATA = os.path.join(os.path.dirname(__file__), 'data')
# The game: SANGOTW_GAME=san4 for San4WPK.exe (the same engine); San5 otherwise.
GAME = games.PROFILES.get(os.environ.get('SANGOTW_GAME', ''), games.PROFILES['san5'])
GAME = GAME if hasattr(GAME, 'exe') else games.PROFILES['san5']
NAMES = importlib.import_module(GAME.exe.names)
TSV = os.path.join(DATA, GAME.exe.tsv)
RELOCATABLE = {'push', 'mov-imm', 'lea', 'pointer'}
FMT = re.compile(r'%[-+ #0-9.]*l?[a-zA-Z]')
KANA = re.compile('[぀-ヿｦ-ﾟ]')
HALF_PUNCT = re.compile(r'[!?,;]')
TEXT, BASE = GAME.exe.text, 0x400000
TABLE_GAP = 0x20  # pointers this close are one table (arrays of records hold one pointer every 12 or 16 bytes)


def width(line):
    return sum(0.5 if ord(c) < 0x80 or 0xFF61 <= ord(c) <= 0xFF9F else 1 for c in FMT.sub('ＸＸ', line))


def size(text):
    return sum(1 if ord(c) < 0x80 else 2 for c in text)


def call_targets(img):
    """Sorted rvas that some E8 rel32 in .text calls: the function starts."""
    out = set()
    lo, hi = TEXT[0], TEXT[0] + TEXT[1]
    for i in range(lo, hi - 5):
        if img[i] == 0xE8:
            t = i + 5 + struct.unpack_from('<i', img, i + 1)[0]
            if lo <= t < hi:
                out.add(t)
    return sorted(out)


def kept(row, names):
    return (any(x['kind'] != 'none' for x in row['refs']) and re.search(r'[^\x00-\x7f]', row['text'])
            and int(row['rva'], 16) not in names and not re.search('ゴシック|ｺﾞｼｯｸ|明朝|書体|Koei', row['text']))


def groups(rows, img):
    """{rva: [group key]} for every kept row."""
    funcs = call_targets(img)
    ptr_rows = {}
    for r in rows:
        for x in r['refs']:
            if x['kind'] == 'pointer':
                ptr_rows.setdefault(int(x['site'], 16), r['rva'])
    tables, start, prev = {}, None, None
    for site in sorted(ptr_rows):
        start = start if prev is not None and site - prev <= TABLE_GAP else site
        tables[site] = f'T{start:06X}'
        prev = site
    out = {}
    for r in rows:
        keys = set()
        for x in r['refs']:
            site = int(x['site'], 16)
            if x['kind'] == 'pointer':
                keys.add(tables[site])
            elif x['kind'] != 'none':
                k = bisect.bisect_right(funcs, site) - 1
                keys.add(f'F{funcs[k]:06X}' if k >= 0 else 'F?')
        out[r['rva']] = sorted(keys)
    return out


def caps(rows, grp):
    """{group: (widest line, most lines)} of the Japanese."""
    out = {}
    for r in rows:
        lines = r['text'].rstrip('\n').split('\n')
        w, n = max(width(l) for l in lines), len(lines)
        for g in grp[r['rva']]:
            a, b = out.get(g, (0, 0))
            out[g] = (max(a, w), max(b, n))
    return out


def relocatable(row):
    refs = [x for x in row['refs'] if x['kind'] != 'none']
    return bool(refs) and not row['inner_refs'] and all(x['kind'] in RELOCATABLE for x in refs)


def name_rvas(img):
    out = set()
    for o, s, *_ in NAMES.records(img)['exe']:
        out.update(range(o, o + s))
    return out


def draft(strings, dump, outdir, n=3):
    img = open(dump, 'rb').read()
    names = name_rvas(img)
    rows = [r for r in map(json.loads, open(strings, encoding='utf-8')) if kept(r, names)]
    grp = groups(rows, img)
    cap = caps(rows, grp)
    out = []
    for r in rows:
        w, lines = min(cap[g] for g in grp[r['rva']])
        out.append({'rva': r['rva'], 'jp': r['text'], 'group': ' '.join(grp[r['rva']]),
                    'cap': f'{lines}行 x {w:g}字', 'max_bytes': None if relocatable(r) else r['slot'] - 1,
                    'tc': '', 'notes': ''})
    os.makedirs(outdir, exist_ok=True)
    n = int(n)
    step = -(-len(out) // n)
    for i in range(n):
        with open(os.path.join(outdir, f'B{i + 1}.jsonl'), 'w', encoding='utf-8') as f:
            for r in out[i * step:(i + 1) * step]:
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
    print(f'{len(out)} rows in {n} batches -> {outdir}', file=sys.stderr)


def problems(row):
    jp, tc = row['jp'], row['tc']
    if not tc:
        return []
    out = []
    if FMT.findall(jp) != FMT.findall(tc):
        out.append(f'format directives {FMT.findall(tc)} != {FMT.findall(jp)}')
    if KANA.search(tc):
        out.append('kana: ' + ''.join(sorted(set(KANA.findall(tc)))))
    if HALF_PUNCT.search(FMT.sub('', tc)):
        out.append('half-width punctuation')
    if jp.endswith('\n') != tc.endswith('\n'):
        out.append('keep the trailing newline as in the Japanese')
    out += tc_rules.problems(tc)
    if row.get('max_bytes') is not None and size(tc) > row['max_bytes']:
        out.append(f'{size(tc)} bytes, the slot holds {row["max_bytes"]}')
    lines_cap, w_cap = re.fullmatch(r'(\d+)行 x ([\d.]+)字', row['cap']).groups()
    lines = tc.rstrip('\n').split('\n')
    if len(lines) > int(lines_cap):
        out.append(f'{len(lines)} lines, cap {lines_cap}')
    wide = [l for l in lines if width(l) > float(w_cap)]
    if wide:
        out.append(f'line wider than {w_cap}: {wide[0]!r}')
    return out


def check(*paths):
    total = 0
    for path in paths:
        for line in open(path, encoding='utf-8'):
            row = json.loads(line)
            for p in problems(row):
                print(f'{os.path.basename(path)} {row["rva"]} {row["jp"]!r}: {p}')
                total += 1
    print(f'# {total} problem(s)')
    return total


def merge(*batches):
    out = ['rva\tjp\ttc']
    esc = lambda s: s.replace('\n', '\\n').replace('\t', '\\t')
    for path in batches:
        for line in open(path, encoding='utf-8'):
            r = json.loads(line)
            assert not problems(r), (r['rva'], problems(r))
            if r['tc'] and r['tc'] != r['jp']:
                out.append(f"{r['rva']}\t{esc(r['jp'])}\t{esc(r['tc'])}")
    with open(TSV, 'w', encoding='utf-8') as f:
        f.write('\n'.join(out) + '\n')
    print(f'{len(out) - 1} rows -> {TSV}', file=sys.stderr)


def load():
    """[(rva, jp, tc)] of tools/data/san5_exe_tc.tsv."""
    un = lambda s: s.replace('\\n', '\n').replace('\\t', '\t').replace('\\x1b', '\x1b')
    rows = [l.split('\t') for l in open(TSV, encoding='utf-8').read().splitlines()[1:]]
    return [(int(a, 16), un(b), un(c)) for a, b, c in rows]


if __name__ == '__main__':
    cmd, *args = sys.argv[1:]
    r = {'draft': draft, 'check': check, 'merge': merge}[cmd](*args)
    sys.exit(1 if cmd == 'check' and r else 0)
