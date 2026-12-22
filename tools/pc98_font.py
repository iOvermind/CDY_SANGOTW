"""The PC-98 character ROM as a 2048x2048 1-bit BMP (the layout NP2kai reads as font.bmp and the San1/San2
emulator builds in memory), every glyph drawn in one Traditional Chinese font.

  python tools/pc98_font.py OUT.bmp CODES.tsv [CODES.tsv ...]

Layout: ANK 8x16 in the top 16 rows, x = code * 8; kanji 16x16 at x = (JIS first byte - 0x20) * 16,
y = JIS second byte * 16; ink is a 0 bit. A code drawn: its own Shift-JIS character, or the character
CODES (sjis, char) gives it. Every glyph, kana and Latin too, is GNU Unifont's (tools/data/fonts/unifont,
SIL OFL 1.1) as it stands in Unifont's 16 rows: the game draws its text with 細明體 on Windows, but the
disks' KANJIF.DAT, San1's pictures and San2's prologue carry these glyphs."""
import csv, functools, gzip, os, sys
from PIL import Image, ImageDraw

UNIFONT = os.path.join(os.path.dirname(__file__), 'data', 'fonts', 'unifont', 'unifont-18.0.02.hex.gz')
CENTRED = '、。，．'    # Unifont sets these at the foot of the cell, Taiwan in its middle
DOUBLED = '―…‥'       # Unifont's are 8 wide: in a 16-wide cell each column is drawn twice, so a run of them joins


def jis_to_sjis(hi, lo):
    s1 = (hi + 1) // 2 + (0x70 if hi <= 0x5E else 0xB0)
    s2 = lo + (0x1F if hi % 2 else 0x7E)
    if hi % 2 and s2 >= 0x7F:
        s2 += 1
    return bytes([s1, s2])


def sjis_to_jis(b):
    s1, s2 = b
    hi = (s1 - (0x70 if s1 <= 0x9F else 0xB0)) * 2 - 1
    if s2 >= 0x9F:
        return hi + 1, s2 - 0x7E
    return hi, s2 - (0x20 if s2 >= 0x80 else 0x1F)


def own_codes(codes_tsv):
    """{(JIS hi, lo): character} of a game's own codes."""
    with open(codes_tsv, encoding='utf-8') as f:
        return {sjis_to_jis(bytes.fromhex(r['sjis'])): r['char']
                for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)}


@functools.cache
def unifont():
    """{code point: hex bitmap} of every Unifont glyph."""
    with gzip.open(UNIFONT, 'rt', encoding='ascii') as f:
        return {int(c, 16): b for c, b in (l.rstrip('\n').split(':') for l in f)}


def ink(ch):
    """the (column, row) of each ink dot of ch in its Unifont cell, 8 or 16 wide and 16 high."""
    bits = unifont().get(ord(ch))
    if bits is None:
        sys.exit(f'U+{ord(ch):04X} {ch} is not in Unifont')
    w = len(bits) // 4
    return [(x, y) for y in range(16) for x in range(w)
            if int(bits[y * w // 4:(y + 1) * w // 4], 16) >> (w - 1 - x) & 1]


def drawer(im):
    """draw(ch, x, y, w): ch in black on the 1-bit image im, its ink centred across a w x 16 cell at (x, y),
    on Unifont's rows (CENTRED: centred down the cell too; DOUBLED: twice as wide)."""
    d = ImageDraw.Draw(im)

    def draw(ch, x, y, w):
        dots = ink(ch)
        if w == 16 and ch in DOUBLED:
            dots = [(2 * c + k, r) for c, r in dots for k in (0, 1)]
        if not dots:
            return
        xs, ys = [c for c, _ in dots], [r for _, r in dots]
        ox = x + (w - (max(xs) + 1 - min(xs))) // 2 - min(xs)
        oy = y + ((16 - (max(ys) + 1 - min(ys))) // 2 - min(ys) if ch in CENTRED else 0)
        d.point([(ox + c, oy + r) for c, r in dots], fill=0)
    return draw


def build(out, *codes_tsvs):
    own = {k: v for t in codes_tsvs for k, v in own_codes(t).items()}
    im = Image.new('1', (2048, 2048), 1)
    draw = drawer(im)

    for c in range(0x20, 0x7F):
        draw(chr(c), c * 8, 0, 8)
    for c in range(0xA1, 0xE0):
        draw(bytes([c]).decode('cp932'), c * 8, 0, 8)
    for hi in range(0x21, 0x7F):
        for lo in range(0x21, 0x7F):
            ch = own.get((hi, lo))
            if ch is None:
                try:
                    ch = jis_to_sjis(hi, lo).decode('cp932')
                except UnicodeDecodeError:
                    continue
            draw(ch, (hi - 0x20) * 16, lo * 16, 16)
    # the ROM's half-width rows: JIS 29xx is ASCII, 2Axx the katakana from A1, 2Bxx ASCII again, each in the
    # left half of its cell (San2 draws its digits from here)
    for hi, base in ((0x29, 0), (0x2A, 0x80), (0x2B, 0)):
        for lo in range(0x21, 0x7F):
            code = base + lo
            if 0x21 <= code < 0x7F or 0xA1 <= code < 0xE0:
                im.paste(im.crop((code * 8, 0, code * 8 + 8, 16)), ((hi - 0x20) * 16, lo * 16))
    im.save(out)


if __name__ == '__main__':
    build(*sys.argv[1:])
