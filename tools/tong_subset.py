"""The glyphs of 通格像素黑體 (Tong Pixel Sans 14, SIL OFL 1.1, github.com/fontpixel/tong-pixel-sans) that the
map city names of 三國志Ⅳ, Ⅴ and Ⅵ and San4's 「三國英雄列傳」 plate use, copied into tools/data/fonts/tong_pixel_sans/glyphs.txt.

The font's sources are plain text: glyphs/<group>/<page>xx.txt, a block per character (code point line,
status line, then a Han glyph's 13 rows of 13 dots, set at x 1-13, y 0-12 of a 14x14 cell). The TC group
is the Taiwan form; a line `U+XXXX c = U+YYYY.SC` is an alias to another group's identical glyph. The copy
keeps, for each character, its code point line and its 13 rows.

  python3 -I tools/tong_subset.py <tong-pixel-sans checkout> <commit>"""
import csv, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'data', 'fonts', 'tong_pixel_sans', 'glyphs.txt')
# the names lists: (file, column holding the Traditional Chinese, kinds column, kind)
NAMES = [('san4_names.tsv', 'tc', 'kind'), ('san5_names.tsv', 'tc', 'kind'), ('names_tc.tsv', 'tc', 'kinds')]
EXTRA = '安定弘農'   # on San4's map though not San4 cities
PLATE = '三國英雄列傳'  # San4's title plate (tools/san4_plate.py)


def chars():
    out = set(EXTRA + PLATE)
    for name, tc, kind in NAMES:
        with open(os.path.join(HERE, 'data', name), encoding='utf-8') as f:
            out |= {c for r in csv.DictReader(f, delimiter='\t') if 'city' in r[kind].split(',') for c in r[tc]}
    return sorted(out)


def rows(repo, ch):
    cp, group = ord(ch), 'TC'
    while True:
        with open(os.path.join(repo, 'glyphs', group, '%Xxx.txt' % (cp >> 8)), encoding='utf-8') as f:
            lines = f.read().split('\n')
        i = next(k for k, l in enumerate(lines) if l.startswith('U+%04X ' % cp))
        if ' = U+' not in lines[i]:
            break
        group = lines[i].split(' = U+')[1].split('.')[1]
    cell = lines[i + 2:i + 15]
    assert all(len(r) == 13 and set(r) <= {'.', '#'} for r in cell) and lines[i + 15][:1] in ('', '#', '@'), ch
    return cell


def main(repo, commit):
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        f.write('# Tong Pixel Sans 14 (通格像素黑體), TC glyphs, github.com/fontpixel/tong-pixel-sans %s\n' % commit)
        f.write('# SIL Open Font License 1.1 (OFL.txt). 13x13 dots a glyph, written by tools/tong_subset.py\n')
        for ch in chars():
            f.write('\nU+%04X %s\n' % (ord(ch), ch) + '\n'.join(rows(repo, ch)) + '\n')
    print('%d glyphs -> %s' % (len(chars()), OUT))


if __name__ == '__main__':
    main(*sys.argv[1:3])
