"""Count the original Japanese strings that our own shipped files still carry.

  python3 -I tools/scan_jp.py STAGE [EXTRA]

STAGE is a folder tools/spike.sh wrote (San1/, San3/, San6WPK/, ...). Our own files are the ones
tools/data/derived.tsv does not list (DLLs, the launcher proxy, tables, pictures, README); the derived ones
are made on the player's machine from their own files and are skipped. Each string of work/jp/strings.tsv
(tools/extract_jp.py) whose Shift-JIS bytes are 4 or more is searched in every own file, as Shift-JIS and
as UTF-16LE. EXTRA: a text file with more strings, one a line (labels the DLLs once held in their source).
A string with kana is Japanese for certain; one of kanji alone (委任, 三國志) may be our Chinese too, so the
two are counted apart. Prints the strings found, then the counts; exits 1 when a string with kana is found."""
import re
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STRINGS = os.path.join(ROOT, 'work', 'jp', 'strings.tsv')
DERIVED = os.path.join(ROOT, 'tools', 'data', 'derived.tsv')
KANA = re.compile('[\u3041-\u30ff\uff66-\uff9f]')
ESCAPES = {'n': '\n', 't': '\t', 'e': '\x1b', '\\': '\\'}


def unescape(cell):
    out, i = [], 0
    while i < len(cell):
        c = cell[i]
        if c == '\\' and cell[i + 1:i + 4] == 'x1b':
            out.append('\x1b'); i += 4
        elif c == '\\' and cell[i + 1:i + 2] in ESCAPES:
            out.append(ESCAPES[cell[i + 1]]); i += 2
        else:
            out.append(c); i += 1
    return ''.join(out)


def needles(extra=None):
    """[(text, encoding, bytes)] of every string of 4 or more Shift-JIS bytes, and how many were skipped
    (no Shift-JIS form: gaiji)."""
    texts = [unescape(line.split('\t', 1)[1]) for line in open(STRINGS, encoding='utf-8').read().splitlines() if '\t' in line]
    if extra:
        texts += [line for line in open(extra, encoding='utf-8').read().splitlines() if line]
    out, skipped = [], 0
    for text in dict.fromkeys(texts):
        try:
            sj = text.encode('cp932')
        except UnicodeEncodeError:
            skipped += 1
            continue
        if len(sj) >= 4 and any(b >= 0x80 for b in sj):
            out += [(text, 'sjis', sj), (text, 'utf16', text.encode('utf-16-le'))]
    return out, skipped


def own_files(stage):
    derived = {line.split('\t', 1)[0] for line in open(DERIVED, encoding='utf-8').read().splitlines()[1:]}
    for top, _, names in os.walk(stage):
        for n in names:
            rel = os.path.relpath(os.path.join(top, n), stage).replace(os.sep, '/')
            if rel not in derived:
                yield rel


def main(stage, extra=None):
    ns, skipped = needles(extra)
    files = sorted(own_files(stage))
    found = {}
    for rel in files:
        data = open(os.path.join(stage, rel), 'rb').read()
        for text, enc, b in ns:
            n = data.count(b)
            if n:
                found.setdefault(rel, []).append((text, enc, n))
    for rel, hits in found.items():
        for text, enc, n in hits:
            print(f'{rel}\t{enc}\t{n}\t{"kana" if KANA.search(text) else "kanji"}\t{text!r}')
    print(f'{len(ns) // 2} strings searched ({skipped} without a Shift-JIS form skipped) in {len(files)} own files')
    print('file: strings with kana (occurrences), strings of kanji alone (occurrences)')
    totals = [0, 0]
    for rel in files:
        hits = found.get(rel, [])
        kana = [n for text, _, n in hits if KANA.search(text)]
        kanji = [n for text, _, n in hits if not KANA.search(text)]
        totals[0] += len(kana)
        totals[1] += len(kanji)
        print(f'  {rel}: {len(kana)} ({sum(kana)}), {len(kanji)} ({sum(kanji)})')
    print(f'total: {totals[0]} with kana, {totals[1]} of kanji alone')
    return 1 if totals[0] else 0


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:]))
