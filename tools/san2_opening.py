"""San2 (PC-98 三國志II) opening in Traditional Chinese: OPEN.EXE's strings and the prologue in OPENNING.DAT.

  python tools/san2_opening.py apply DISK_A DISK_B OUT_A OUT_B [PREVIEW]

The prologue is a 1-bit picture, PROLOGUE_W x PROLOGUE_H, at PROLOGUE in OPENNING.DAT: OPEN.EXE reads those
bytes, clears the buffer after them and scrolls it up a row at a time. It is redrawn from
tools/data/san2_prologue_tc.txt (one paragraph a line) in the font of pc98_font.py, COLUMNS a line, a line
every PITCH rows, no line opening with closing punctuation.

tools/data/san2_open_tc.tsv holds OPEN.EXE's strings (offset of the text, Japanese, translation). The five
lines under the portraits are typed out INTRO characters each whatever their end, so they are padded with
full-width spaces; a string after ESC = row column is centred again on the 80-column screen. Characters
Shift-JIS lacks take the game's codes (tools/data/san2_codes.tsv, pc98_text.py)."""
import csv, os, sys
from PIL import Image, ImageOps
sys.path.insert(0, os.path.dirname(__file__))
import jptable
import pc98_text as T
from pc98_font import drawer
from pc98_strdat import NO_START

DATA = os.path.join(os.path.dirname(__file__), 'data')
PROLOGUE, PROLOGUE_W, PROLOGUE_H = 0x604, 304, 540
COLUMNS, PITCH = PROLOGUE_W // 16, 21     # the original: 30 lines 18 apart; the shorter Chinese is spaced out to fill it
INTRO = 27
INTROS = {0x611c, 0x6156, 0x618d, 0x61c4, 0x61fb}


def wrap(paragraph):
    lines, line = [], ''
    for c in paragraph:
        if len(line) == COLUMNS:
            if c in NO_START:
                lines.append(line[:-1])
                line = line[-1]
            else:
                lines.append(line)
                line = ''
        line += c
    return lines + [line]


def prologue():
    with open(os.path.join(DATA, 'san2_prologue_tc.txt'), encoding='utf-8') as f:
        lines = [l for p in f.read().split('\n') if p for l in wrap(p)]
    assert len(lines) * PITCH - 2 <= PROLOGUE_H, f'prologue: {len(lines)} lines'
    im = Image.new('1', (PROLOGUE_W, PROLOGUE_H), 1)
    draw = drawer(im)
    for n, l in enumerate(lines):
        for k, c in enumerate(l):
            draw(c, 16 * k, PITCH * n, 16)
    return ImageOps.invert(im.convert('L')).convert('1')     # ink is a set bit


def strings(exe, codes):
    exe = bytearray(exe)
    with jptable.open_(os.path.join(DATA, 'san2_open_tc.tsv')) as f:
        for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            at, jp, tc = int(r['offset'], 16), T.unescape(r['jp']), T.unescape(r['tc'])
            old = jp.encode('cp932')
            assert exe[at:at + len(old) + 1] == old + b'\0', f'{r["offset"]}: OPEN.EXE does not hold this Japanese'
            if at in INTROS:
                assert len(jp) == INTRO and len(tc) <= INTRO, f'{r["offset"]}: {len(tc)} characters'
                tc += '　' * (INTRO - len(tc))
            new = T.encode('san2', tc, codes)
            assert len(new) <= len(old), f'{r["offset"]}: {len(new)} bytes > {len(old)}'
            exe[at:at + len(old)] = new + b'\0' * (len(old) - len(new))
            if exe[at - 4:at - 2] == b'\x1b=':
                exe[at - 1] = 0x20 + (80 - len(new)) // 2
    return bytes(exe)


def apply(a, b, out_a, out_b, preview=None):
    da, db = T.disk('san2', a), T.disk('san2', b)
    codes = T.load_codes('san2')
    da.write('OPEN.EXE', strings(da.read('OPEN.EXE'), codes))
    T.save_codes('san2', codes)
    im = prologue()
    o = bytearray(db.read('OPENNING.DAT'))
    o[PROLOGUE:PROLOGUE + PROLOGUE_W * PROLOGUE_H // 8] = im.tobytes()
    db.write('OPENNING.DAT', bytes(o))
    for d, p in ((da, out_a), (db, out_b)):
        with open(p, 'wb') as f:
            f.write(d.d)
    if preview:
        im.save(preview)
    print(f'OPEN.EXE strings and prologue -> {out_a}, {out_b}; {len(codes)} own codes')


if __name__ == '__main__':
    {'apply': apply}[sys.argv[1]](*sys.argv[2:])
