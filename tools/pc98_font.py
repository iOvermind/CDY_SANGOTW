"""The PC-98 character ROM as a 2048x2048 1-bit BMP (the layout NP2kai reads as font.bmp and the San1/San2
emulator builds in memory), every glyph drawn in one Traditional Chinese font.

  python tools/pc98_font.py OUT.bmp CODES.tsv [CODES.tsv ...]

Layout: ANK 8x16 in the top 16 rows, x = code * 8; kanji 16x16 at x = (JIS first byte - 0x20) * 16,
y = JIS second byte * 16; ink is a 0 bit. A code drawn: its own Shift-JIS character, or the character
CODES (sjis, char) gives it. Characters come from the font's 16 px bitmap strike (Apple LiGothic, a
preview stand-in: the game will draw with 細明體 on Windows); kana and symbols it lacks come from
Hiragino."""
import csv, os, sys
from PIL import Image, ImageDraw
from fontTools.ttLib import TTFont
sys.path.insert(0, os.path.dirname(__file__))
from sprite_images import font, GOTHIC

HIRAGINO = ('ヒラギノ角ゴシック W3.ttc', 'Hiragino Sans', 'W3')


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


def drawer(im):
    """draw(ch, x, y, w): ch in black on the 1-bit image im, centred in a w x 16 cell at (x, y)."""
    tc, ja = font(GOTHIC, 16), font(HIRAGINO, 16)
    has = set(TTFont(tc.path, fontNumber=getattr(tc, 'index', 0)).getBestCmap())
    d = ImageDraw.Draw(im)
    d.fontmode = '1'

    def draw(ch, x, y, w):
        f = tc if ord(ch) in has else ja
        g = Image.new('L', (32, 32), 0)
        gd = ImageDraw.Draw(g)
        gd.fontmode = '1'
        gd.text((0, 0), ch, font=f, fill=255)
        box = g.getbbox()
        if not box:
            return
        gw = box[2] - box[0]
        asc = f.getmetrics()[0]
        ox = x + (w - gw) // 2 - box[0]
        oy = y + (14 - asc)
        d.text((ox, oy), ch, font=f, fill=0)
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
