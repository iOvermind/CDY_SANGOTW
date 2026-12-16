"""注音選字 data (docs/adr/0003): the candidates of a game's name picker, each with its readings and strokes.

Candidates are the Han characters of the game's translation, the 4808 常用國字 (tools/data/common4808.txt),
every character cp932 has, and as many of Big5's other level 1 characters as the custom codes left hold;
only those with a 全字庫 reading (tools/data/zhuyin.tsv). A reading is kept as its symbols in 注音 order and a
tone digit (1-5, 5 the light tone). Lines go by reading in ㄅㄆㄇㄈ order, a shorter syllable before the
longer ones it begins (ㄓ before ㄓㄚ), tone 1 to 5; within a reading the translation's characters come
first, most used first, then the other 常用國字 in CNS order, the cp932 ones, the Big5 ones.

The DLL reads <tag>zy.txt, UTF-8, one line per character and reading: reading TAB char TAB strokes.

  python3 -I tools/zhuyin.py <game>     prints the counts for san4 or san5
  python3 -I tools/zhuyin.py strokes <out.h>     writes 三國志Ⅵ's table of strokes"""
import collections, os, sys

DATA = os.path.join(os.path.dirname(__file__), 'data')
ORDER = 'ㄅㄆㄇㄈㄉㄊㄋㄌㄍㄎㄏㄐㄑㄒㄓㄔㄕㄖㄗㄘㄙㄧㄨㄩㄚㄛㄜㄝㄞㄟㄠㄡㄢㄣㄤㄥㄦ'
TONES = {'ˊ': '2', 'ˇ': '3', 'ˋ': '4', '˙': '5'}
SYMBOLS = ORDER + 'ˊˇˋ˙'  # the characters the picker shows besides the candidates (the first tone is a blank)


def han(ch):
    return '㐀' <= ch <= '鿿' or '豈' <= ch <= '﫿'


def normal(reading):
    """'˙ㄌㄜ' -> 'ㄌㄜ5', 'ㄓㄤˇ' -> 'ㄓㄤ3', 'ㄓㄤ' -> 'ㄓㄤ1'."""
    tone = '5' if reading.startswith('˙') else TONES.get(reading[-1], '1')
    body = reading.strip('˙ˊˇˋ')
    assert body and all(c in ORDER for c in body), reading
    return body + tone


def readings():
    """{char: ([normal readings in source order], strokes)}"""
    out = {}
    rows = [l.split('\t') for l in open(os.path.join(DATA, 'zhuyin.tsv'), encoding='utf-8').read().splitlines()]
    assert rows[0] == ['char', 'reading', 'strokes'], rows[0]
    for ch, r, s in rows[1:]:
        if not han(ch):
            continue
        rs, _ = out.setdefault(ch, ([], int(s)))
        n = normal(r)
        if n not in rs:
            rs.append(n)
    return out


def common():
    return [l.strip() for l in open(os.path.join(DATA, 'common4808.txt'), encoding='utf-8') if l.strip()]


def big5_common():
    """Big5's level 1 Han characters (A440-C67E), in its order: by strokes, then radical."""
    out = []
    for lead in range(0xA4, 0xC7):
        for trail in list(range(0x40, 0x7F)) + list(range(0xA1, 0xFF)):
            try:
                ch = bytes([lead, trail]).decode('big5')
            except UnicodeDecodeError:
                continue
            if han(ch):
                out.append(ch)
    return out


def candidates(texts, free, room):
    """The candidate characters in their order: the translation's, most used first; the other 常用國字; every
    other character with a reading that costs no custom code (free(ch)); then up to room Big5 level 1
    characters that do."""
    have = readings()
    used = collections.Counter(ch for t in texts for ch in t if han(ch) and ch in have)
    out = [ch for ch, _ in sorted(used.items(), key=lambda kv: -kv[1])]
    seen = set(out)
    for ch in common() + sorted(ch for ch in have if free(ch)):
        if ch in have and ch not in seen:
            out.append(ch), seen.add(ch)
    extra = [ch for ch in big5_common() if ch in have and ch not in seen and not free(ch)]
    return out + extra[:room]


def key(reading):
    return [ORDER.index(c) for c in reading[:-1]], reading[-1]


def lines(chars):
    """[(reading, char, strokes)] in the picker's order, for the candidates in their order."""
    have = readings()
    rank = {ch: i for i, ch in enumerate(chars)}
    rows = [(r, ch, have[ch][1]) for ch in rank for r in have[ch][0]]
    return sorted(rows, key=lambda row: (key(row[0]), rank[row[1]]))


def write(chars, path):
    with open(path, 'w', encoding='utf-8', newline='\r\n') as o:
        for r, ch, s in lines(chars):
            o.write(f'{r}\t{ch}\t{s}\n')



def table(texts, pins):
    """(字碼表, candidates) for a game of tools/codetable5.py: the translation's texts, pinned codes kept, then
    the 注音 symbols and the candidates, which come last so that adding them moves no code the translation has;
    the custom codes left go to Big5 level 1 characters cp932 lacks."""
    import codetable5
    base = codetable5.build(texts + [SYMBOLS] + candidates(texts, codetable5.in_cp932, 0), pins)
    chars = candidates(texts, codetable5.in_cp932, len(codetable5.CUSTOM) - len(base))
    return codetable5.build(texts + [SYMBOLS] + chars, pins), chars


def strokes_header(path):
    """三國志Ⅵ has no picker, only lists sorted by strokes: its DLL gets every Han character's count as a C
    array (src/dll/strokes.h), from the first character to the last, 0 for one without."""
    have = readings()
    first, last = min(map(ord, have)), max(map(ord, have))
    counts = [have[chr(c)][1] if chr(c) in have else 0 for c in range(first, last + 1)]
    with open(path, 'w', encoding='utf-8') as o:
        o.write(f'/* tools/zhuyin.py strokes: the strokes of U+{first:04X} to U+{last:04X} (tools/data/zhuyin.tsv, '
                '全字庫), 0 for none */\n')
        o.write(f'#define STROKES_FIRST 0x{first:04X}\nstatic const unsigned char g_strokes[] = {{\n')
        for i in range(0, len(counts), 40):
            o.write(','.join(map(str, counts[i:i + 40])) + ',\n')
        o.write('};\n')


if __name__ == '__main__':
    if sys.argv[1] == 'strokes':
        strokes_header(sys.argv[2])
        sys.exit()
    import importlib
    os.environ['SANGOTW_GAME'] = sys.argv[1]
    sys.path.insert(0, os.path.dirname(__file__))
    b = importlib.import_module(f'{sys.argv[1]}_build')
    c = b.candidates()
    left = [ch for ch in big5_common() if ch in readings() and ch not in set(c) and not b.codetable5.in_cp932(ch)]
    print(f'{len(c)} candidates, {len(lines(c))} lines; Big5 level 1 left out: {len(left)}')
    print(''.join(left))
