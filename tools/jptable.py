"""The Japanese of the tables in tools/data, kept out of git.

Every table whose Japanese column holds KOEI's text (TABLES) is committed with each non-empty cell of its
Japanese columns (header jp or jp_*) replaced by a token: ~ and the first 12 hex digits of the SHA-1 of the
cell's UTF-8 text (escapes such as \\n included, as the cell is written). tools/extract_jp.py reads the
text again from the player's own game files and the decrypted exe images, checks it against the token,
and writes work/jp/strings.tsv (token, text). read() gives a table as it was, with the text in place.

  python3 -I tools/jptable.py split <table>...    replace the Japanese cells by their tokens, in place
                                                  (a history filter for old commits can run this too)
  python3 -I tools/jptable.py check               fail if a tracked table in tools/data has Japanese in a
                                                  jp column (other than KEPT)"""
import hashlib, io, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'tools', 'data')
STRINGS = os.path.join(ROOT, 'work', 'jp', 'strings.tsv')
TOKEN = re.compile(r'~[0-9a-f]{12}')
# tools/data tables committed with tokens
TABLES = ('exe_tc.tsv', 'rsrc_tc.tsv', 'launcher_tc.tsv', *(f'launcher_san{n}_tc.tsv' for n in range(1, 6)),
          'san1_tc.tsv', 'san1_kanjif.tsv', 'san2_tc.tsv', 'san2_open_tc.tsv',
          'san3_exe_tc.tsv', 'san3_rsrc_tc.tsv', 'san4_exe_tc.tsv', 'san4_rsrc_tc.tsv',
          'san5_exe_tc.tsv', 'san5_rsrc_tc.tsv',
          # name tables: the Japanese is the key, so its token is the key
          'names_tc.tsv', 'names_officers.tsv', 'san1_names.tsv', 'san2_names.tsv', 'san3_names.tsv',
          'san4_names.tsv', 'san4_names_manual.tsv', 'san5_names.tsv')
# translator aids made from the 繁中光碟版 (tools/build_glossary.py, extract_pairs.py): only in work/
PROPER_NOUNS = os.path.join(ROOT, 'work', 'glossary', 'proper_nouns.tsv')
NAMES_MISC = os.path.join(ROOT, 'work', 'glossary', 'names_misc.tsv')
# the review records of the exe strings and resources, with the official Taiwan text (tools/exe_merge.py,
# rsrc_official.py): only in work/
EXE_REVIEW = os.path.join(ROOT, 'work', 'review', 'exe_review.tsv')
RSRC_REVIEW = os.path.join(ROOT, 'work', 'review', 'rsrc_review.tsv')
# tables whose jp column stays: single terms our decisions name, and the two labels of the title pictures
KEPT = ('term_decisions.tsv', 'image_tc.tsv')


def token(text):
    return '~' + hashlib.sha1(text.encode('utf-8')).hexdigest()[:12]


def jp_columns(header):
    return [i for i, c in enumerate(header.split('\t')) if c == 'jp' or c.startswith('jp_')]


def split(text):
    """The table text with every non-empty Japanese cell replaced by its token, and {token: text}."""
    lines = text.split('\n')
    cols, found = jp_columns(lines[0]), {}
    for n, line in enumerate(lines[1:], 1):
        if not line:
            continue
        cells = line.split('\t')
        for i in cols:
            if cells[i] and not TOKEN.fullmatch(cells[i]):
                found[token(cells[i])] = cells[i]
                cells[i] = token(cells[i])
        lines[n] = '\t'.join(cells)
    return '\n'.join(lines), found


_read = {}


def strings(path=STRINGS):
    """{token: text}; read again only when the file changed."""
    if not os.path.exists(path):
        sys.exit(f'{os.path.relpath(path, ROOT)} is missing: run python3 -I tools/extract_jp.py original work/jp '
                 '(docs/DEVELOPER.md)')
    stamp = os.stat(path).st_mtime_ns
    if _read.get(path, (None,))[0] != stamp:
        with open(path, encoding='utf-8') as f:
            _read[path] = stamp, dict(line.rstrip('\n').split('\t', 1) for line in f if line.strip())
    return dict(_read[path][1])


def read(path):
    """The text of a table with its Japanese cells filled in from work/jp/strings.tsv."""
    with open(path, encoding='utf-8') as f:
        text = f.read()
    header = text.split('\n', 1)[0]
    if not jp_columns(header) or not TOKEN.search(text):
        return text
    known = strings()
    missing = sorted({t for t in TOKEN.findall(text) if t not in known})
    if missing:
        sys.exit(f'{os.path.relpath(path, ROOT)}: {len(missing)} Japanese cells (first {missing[0]}) are not in '
                 'work/jp/strings.tsv: run python3 -I tools/extract_jp.py original work/jp again')
    lines = text.split('\n')
    cols = jp_columns(header)
    for n, line in enumerate(lines[1:], 1):
        if line:
            cells = line.split('\t')
            for i in cols:
                if TOKEN.fullmatch(cells[i]):
                    cells[i] = known[cells[i]]
            lines[n] = '\t'.join(cells)
    return '\n'.join(lines)


def open_(path):
    """read() as a file object, for csv readers and line loops."""
    return io.StringIO(read(path))


def write(path, text):
    """Write a table given with its Japanese: the tokens to path, the text to work/jp/strings.tsv."""
    tokens, found = split(text)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(tokens)
    if found:
        known = strings() if os.path.exists(STRINGS) else {}
        known.update(found)
        save(known)


def save(known, path=STRINGS):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + '.tmp', 'w', encoding='utf-8', newline='') as f:
        f.write(''.join(f'{t}\t{s}\n' for t, s in sorted(known.items())))
    os.replace(path + '.tmp', path)


def check():
    """[problem] for every tracked tools/data table with Japanese text in a jp column."""
    import subprocess
    tracked = subprocess.run(['git', 'ls-files', 'tools/data/*.tsv'], cwd=ROOT, capture_output=True, text=True,
                             check=True).stdout.split()
    out = []
    for path in tracked:
        if os.path.basename(path) in KEPT:
            continue
        lines = open(os.path.join(ROOT, path), encoding='utf-8').read().split('\n')
        cols = jp_columns(lines[0])
        bad = sum(1 for l in lines[1:] if l for i in cols if (c := l.split('\t')[i]) and not TOKEN.fullmatch(c))
        if bad:
            out.append(f'{path}: {bad} Japanese cells; write it with jptable.write() or run jptable.py split')
    return out


if __name__ == '__main__':
    cmd, *paths = sys.argv[1:]
    if cmd == 'check':
        problems = check()
        print('\n'.join(problems) or 'no Japanese in the jp columns of tracked tables')
        sys.exit(1 if problems else 0)
    assert cmd == 'split', __doc__
    for p in paths:
        with open(p, encoding='utf-8') as f:
            tokens, _ = split(f.read())
        with open(p, 'w', encoding='utf-8', newline='') as f:
            f.write(tokens)
