"""Japanese lettering in the game's sprite containers, redrawn in Traditional Chinese.

A sprite container (TOSHI.S6, ikbkgnd.s6, IKMODE.S6) is a u32 count, then count 16-byte entries
(offset from the end of the table, size, width, height), then raw 8-bit pixels, uncompressed. The game
draws them with the main-map palette (mainspr.S6, a BMP). Each row of tools/data/sprite_tc.tsv names a
file, one or more entries (the label in its states: up, pressed, greyed), the old and new text and a
style. Entry sizes stay as they are: only pixel bytes change, so the table and every offset stay byte
for byte.

How a label is redrawn:
- the old lettering is found by colour (STYLE pred) inside the label area; the other states of a
  button are the first entry's lettering moved by the offset that fits them best (pressed = +1 down);
- it is erased: on a transparent sprite to the transparent index; on a textured plate by exemplar
  inpainting, each hole pixel copied from the plate pixel whose surroundings match best;
- the new text comes from a bitmap strike (the hand-tuned dots, no antialiasing) of Apple LiGothic at
  16 or 24 px, or Apple LiSung at 24 px for the Ming lettering. The duel round numerals and the duel
  panel's 體 are Ming lettering from an outline font instead (NUMERALS; Songti TC by default),
  antialiased and cut at a coverage level, sized and centred to match the untouched 肆 伍.
  The originals use a bold 14-16 dot font with strokes about 2 px wide, so the small labels are built
  in that weight: each glyph's ink is cut out of the strike, narrowed to the original's glyph size by dropping its most redundant columns
  and rows (lines that repeat a neighbour first, lines that would close a 1-px gap or delete a 1-px
  stroke last), and emboldened one pixel right and down except next to a gap of 1 or 2 px, so the counters
  of dense glyphs (擊 擒 謠 參) stay open. The 24 px strike, whose strokes are already 2 px,
  narrowed to 17-18 px gives the larger single glyphs without emboldening. The ink is centred on the old
  lettering, or on its first glyph where the style says so;
- the command and battle buttons are Ming lettering, 儷宋 (LiSong Pro), antialiased: a one-colour face
  and soft edges blended into the plate (GLYPHS, entries with grey), outlined in the dark colour;
- a style's glyph source can be switched (GLYPHS; SANGOTW_GLYPHS below). The 'songti' option draws the
  labels in Songti TC instead of the strikes: each glyph rendered 8x larger, grown by a fraction of a
  pixel, box-averaged down (at the sub-pixel phase whose coverage is most nearly black and white), ink
  from a coverage level, and a pixel left clear where it is a light valley between two inked
  neighbours, so dense glyphs keep their gaps. Sizes and weights per style are measured against the
  originals (stems and bars as in GLYPHS);
- a style with 'add' adds lettering where there was none (the wins board's heading), its colours
  taken from the board's own lettering;
- rows on the same entry build on each other; a row's area column limits it to one label of a large
  sprite;
- face, outline, shadow and highlight take, pixel by pixel, the colour of the nearest original pixel of
  the same part, so gradients, speckle and the greyed state carry over and no new colour appears.
Everything is integer and ordered, so the output is the same on every run.

  python3 -I tools/sprite_images.py <steam dir> <out dir> [<old tc dir>]
writes the changed .S6 files and previews. With the old official Traditional Chinese release's .S6
files, it also checks that no redrawn entry is byte for byte the old release's: those glyphs are a
reference for weight and placement only. Without that directory the check is skipped.
Run with the repo's .venv (Pillow). Fonts: see FONT_DIRS; SANGOTW_FONTS names one more directory.

SANGOTW_GLYPHS picks other glyph sources, for a preview build: 'songti' for every style that offers it,
or style=name pairs, which win over a bare name: SANGOTW_GLYPHS=songti,city=libian (choices: GLYPHS, and
NUMERALS for round; city also offers the clerical fonts baoli, baoli_fit, libian and libian_fit). Unset, the shipped defaults are built.
The city names are 隸變-繁 fitted stroke by stroke (GLYPHS city 'libian_fit'), every one of the 51 drawn again.
SANGOTW_FIT_EACH=square or keep fits each glyph to the box by itself (stretched, or keeping its shape) instead
of one scale for all, for a preview."""
import csv, glob, os, struct, sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import map_lettering

DATA = os.path.join(os.path.dirname(__file__), 'data', 'sprite_tc.tsv')
PALETTE = 'mainspr.S6'
FONT_DIRS = ('/System/Library/Fonts', '/System/Library/Fonts/Supplemental', '/Library/Fonts',
             os.path.expanduser('~/Library/Fonts'), '/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData')
# fonts: (file, family, style). Apple's are macOS system fonts (LiGothic, LiSung, BiauKai: Font Book downloads,
# Songti: preinstalled); Noto Serif TC is SIL OFL 1.1, from github.com/notofonts/noto-cjk (Serif2.003,
# 15_NotoSerifTC.zip): install it, or name its directory in SANGOTW_FONTS
GOTHIC = ('AppleLiGothic-Medium.ttf', 'Apple LiGothic', 'Medium')  # bitmap strikes at 12, 16, 24 px
LISUNG = ('AppleLiSung-Light.ttf', 'Apple LiSung', 'Light')  # bitmap strike at 24 px
BIAUKAI = ('BiauKai.ttc', 'BiauKaiTC', 'Regular')  # 標楷體
SONGTI = ('Songti.ttc', 'Songti TC', 'Regular')  # 宋體-繁
NOTO_SERIF = ('NotoSerifTC-Regular.otf', 'Noto Serif TC', 'Regular')
SONGTI_BOLD = ('Songti.ttc', 'Songti TC', 'Bold')
BAOLI = ('Baoli.ttc', 'Baoli TC', 'Regular')  # 報隸-繁, clerical script
LIBIAN = ('Libian.ttc', 'Libian TC', 'Regular')  # 隸變-繁, clerical script
# pixel fonts drawn on a 12 px grid, no outline smoothing: Fusion Pixel 12px (TakWolf, SIL OFL 1.1) and Cubic 11
# (ACh-K, free to use, modify and distribute); not on macOS, so name their directory in SANGOTW_FONTS
FUSION = ('FusionPixel12_zh_tw.ttf', 'Fusion Pixel 12px Prop zh-TW', 'Regular')
CUBIC = ('Cubic_11.ttf', 'Cubic 11', 'Regular')
LISONG = ('LiSongPro.ttf', 'LiSong Pro', 'Light')  # 儷宋 Pro, Ming
PMINGLIU = ('mingliu.ttc', 'PMingLiU', 'Regular')  # 新細明體: a Windows font, name its directory in SANGOTW_FONTS
MINGLIU = ('mingliu.ttc', 'MingLiU', 'Regular')  # 細明體, the same file
JHENGHEI = ('msjh.ttc', 'Microsoft JhengHei', 'Regular')  # 微軟正黑體, Windows too

# The duel round numerals 壹 貳 參 stand next to the untouched originals 肆 伍, a bold Ming face about 20x19 px
# with 2 px stems and 1 px bars. Each candidate below draws them in one font: px: size, at which the font's
# own 肆 伍 come out as large as the originals'; aa: antialiased coverage (0-255) from which a pixel is ink.
# 'gothic' is the earlier build (the LiGothic 24 px strike narrowed to 18 px). STYLE round 'glyphs' picks one.
NUMERALS = {
    'gothic': dict(px=24, cell=(18, 18, '', 0)),
    'biaukai': dict(font=BIAUKAI, px=24, aa=128),
    'noto': dict(font=NOTO_SERIF, px=20, aa=128),
    'songti': dict(font=SONGTI, px=21, aa=96),
    'lisong': dict(font=LISONG, px=20, adv=0, grow=2, aa=160, grey=256),  # hard edges: transparent sprite
}

# Other glyph sources per style, chosen by SANGOTW_GLYPHS (a STYLE's own 'glyphs' is its default: the
# buttons use 'lisong', 儷宋, user's choice 2026-12-09). Entries with grey: coverage(), px: em size, adv:
# glyph origins this far apart, grow: outline grown by grow/8 px, aa: coverage from which a pixel is face (one
# colour, the old face's commonest), grey: coverage from which an edge pixel blends the face colour into what
# lies under it, in the nearest palette colour. 'songti': Songti TC through
# hinted(): px: em size; pitch: glyph origins this far apart; grow: the outline grown by grow/8 px; aa:
# coverage (0-255) from which a pixel is ink; valley: a pixel under this coverage stays clear where both
# neighbours across it (left and right, or above and below) are ink-level and darker. Fitted to each
# style's original Japanese labels (stem: mean width of horizontal ink runs up to 4 px, bar: of vertical
# runs; original | this):
def ming(px, adv, grow, grey=48):
    """The four Ming/kai candidates at one size (BiauKai draws small: 1 px larger; LiSong Light: 1 grow more).
    grey=256: hard edges (a transparent sprite has nothing to blend into)."""
    return {'songti_aa': dict(font=SONGTI, px=px, adv=adv, grow=grow, aa=160, grey=grey),
            'lisong': dict(font=LISONG, px=px, adv=adv, grow=grow + 1, aa=160, grey=grey),
            'biaukai': dict(font=BIAUKAI, px=px + 1, adv=adv, grow=grow, aa=160, grey=grey),
            'noto': dict(font=NOTO_SERIF, px=px, adv=adv, grow=grow, aa=160, grey=grey)}


GLYPHS = {
    # the map's city names are clerical-looking 1-px dots, ~14x12.5 a glyph (h: em height, squashed). Besides
    # Songti, two clerical (隸書) fonts. City sizes are fitted to the 45 untouched names (譙 襄陽 ...) as each font
    # draws them: overlap with the originals Songti 0.35, Baoli 0.39, Libian 0.44
    'city': {'songti': dict(font=SONGTI, px=16, h=14, pitch=16, grow=0, aa=96, valley=192),    # 1.37 1.28 | 1.38 1.38
             'baoli': dict(font=BAOLI, px=16, h=21, pitch=16, grow=0, aa=192, valley=192),     # 1.37 1.28 | 1.51 1.41
             'libian': dict(font=LIBIAN, px=18, h=18, pitch=16, grow=1, aa=160, valley=192),   # 1.37 1.28 | 1.43 1.31
             # stroke by stroke (tools/glyph_fit.py): 1 px strokes on the centre lines, in the original's 14x13 box
             'libian_fit': dict(font=LIBIAN, fit=(14, 13), pitch=16),
             'baoli_fit': dict(font=BAOLI, fit=(14, 13), pitch=16),
             'fusion': dict(font=FUSION, px=12, track=2), 'cubic': dict(font=CUBIC, px=12, track=2),
             # 通格像素黑體 (Tong Pixel Sans 14, SIL OFL 1.1; tools/map_lettering.py), as San4's and San5's map
             # names (user's choice 2026-12-11): 13x13 dots used as they are, 16 px apart, the name centred
             # across the old ink, its top on this row (the old tops are mostly row 2, the bottoms 13 or 14)
             'tong': dict(tong=2)},
    'command': {'songti': dict(font=SONGTI, px=14, pitch=14, grow=2, aa=128, valley=192),      # 1.56 1.46 | 1.73 1.62
                'fusion': dict(font=FUSION, px=12, cell=(12, None, 'x', 14)),
                'cubic': dict(font=CUBIC, px=12, cell=(12, None, 'x', 14)),
                'songti_aa': dict(font=SONGTI, px=14, adv=14, grow=1, aa=160, grey=48),
                'lisong': dict(font=LISONG, px=14, adv=14, grow=2, aa=160, grey=48),
                'biaukai': dict(font=BIAUKAI, px=15, adv=14, grow=1, aa=160, grey=48),
                'noto': dict(font=NOTO_SERIF, px=14, adv=14, grow=1, aa=160, grey=48),
                'pmingliu': dict(font=PMINGLIU, px=14, adv=14, grow=1, aa=160, grey=48),
                'mingliu': dict(font=MINGLIU, px=14, adv=14, grow=1, aa=160, grey=48),
                'jhenghei': dict(font=JHENGHEI, px=14, adv=14, grow=1, aa=160, grey=48)},
    'battle': {'songti': dict(font=SONGTI, px=15, pitch=15, grow=2, aa=128, valley=192),       # 1.82 1.63 | 1.84 1.52
               'fusion': dict(font=FUSION, px=12, cell=(13, None, 'xy', 15)),
               'cubic': dict(font=CUBIC, px=12, cell=(13, None, 'xy', 15)),
               'songti_aa': dict(font=SONGTI, px=15, adv=15, grow=1, aa=160, grey=48),
               'lisong': dict(font=LISONG, px=16, adv=16, grow=1, aa=160, grey=48),
               'biaukai': dict(font=BIAUKAI, px=16, adv=15, grow=1, aa=160, grey=48),
               'noto': dict(font=NOTO_SERIF, px=15, adv=15, grow=1, aa=160, grey=48),
               'pmingliu': dict(font=PMINGLIU, px=15, adv=15, grow=1, aa=160, grey=48),
               'mingliu': dict(font=MINGLIU, px=15, adv=15, grow=1, aa=160, grey=48),
               'jhenghei': dict(font=JHENGHEI, px=15, adv=15, grow=1, aa=160, grey=48)},
    'key': {'songti': dict(font=SONGTI_BOLD, px=19, pitch=0, grow=1, aa=128, valley=192),      # 2.27 1.58 | 1.88 1.63
            **ming(19, 0, 2),
            'songti_thin': dict(font=SONGTI, px=19, adv=0, grow=0, aa=160, grey=48)},  # user's choice 2026-12-10
    'banner': {'songti': dict(font=SONGTI, px=27, pitch=27, grow=1, aa=128, valley=192),       # 1.91 1.53 | 1.96 1.48
               **ming(26, 27, 2)},
    'duel': {**ming(16, 16, 2, grey=256),
             **{k: dict(font=f, px=16, adv=16, grow=2, aa=160, grey=256)
                for k, f in (('pmingliu', PMINGLIU), ('mingliu', MINGLIU), ('jhenghei', JHENGHEI))},
             'songti': dict(font=SONGTI, px=16, pitch=16, grow=2, aa=128, valley=192),         # 1.92 1.65 | 1.89 1.66
             'fusion': dict(font=FUSION, px=12, cell=(None, None, 'xy', 14)),
             'cubic': dict(font=CUBIC, px=12, cell=(None, None, 'xy', 14))},
    # 體力 on the duel panel: blue face, dark ring, on stone
    'stat': {'songti': dict(font=SONGTI, px=21, aa=96),  # user's choice 2026-12-10 (bevelled, strokes as struck)
             **{f'{k}{g}': dict(v, grow=g, thick='xy') for g in (0, 1, 2) for k, v in ming(21, 21, 0, grey=256).items()
                if k in ('songti_aa', 'lisong', 'biaukai')}},
}

MIN_PIECE = 5
N8 = ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1))
# px: strike size; bold: 1 widens strokes by 1px to the right; track: extra advance; font: other than GOTHIC;
# cell (instead of bold and track): the bold small-label build, (w, h, embolden, advance): each glyph's ink
# narrowed to at most w x h (None: as struck), emboldened along embolden ('x', 'xy' or ''), glyphs advance
# pixels apart from ink start to ink start;
# font, px, aa: an outline font antialiased at px, ink from coverage aa; glyphs: such a font from fonts
# (NUMERALS, GLYPHS);
# centre_on: the ink box centred on that of these entries (their mean); at: the ink centred here (twice the
# centre); add: nothing is erased, the found lettering only lends its colours;
# pred: which pixels of the original are lettering face; area: x0 y0 x1 y1 where it is looked for;
# anchor 'first': the new ink is centred on the old lettering's first glyph (its leftmost run of columns),
# not on the whole lettering;
# face 'rows': face colour by row (a clean vertical gradient) instead of from the nearest original pixel;
# window, reach: inpainting patch radius and search radius;
# bg: 'clear' (transparent sprite) or 'plate' (inpainted); parts: drawn around the face, in this order,
# each (name, offsets from face pixels, test on original pixels to sample its colours from);
# erase: dilation of the old lettering that is erased on a plate; keep 'common': pixels identical across
# the row's sibling entries (wings around a numeral) stay. On a plate, siblings are entries painted on the
# same plate (戦争 and 戦闘): where their lettering is not, they give the plate under ours.
STYLE = {
    # city names on the strategy map: yellow 16-dot glyphs, 1 px strokes as in the original
    # (隸變 fitted, one scale for all 51: user's choice 2026-12-15, to try in the game)
    'city': dict(px=16, bold=0, glyphs='libian_fit', fonts=GLYPHS['city'], pred='opaque', bg='clear', parts=()),
    # command panel buttons, 32x32 framed stone: light face with a dark drop shadow. The originals are
    # 13 px wide glyphs, 2 px stems and 1-2 px bars, 27 px for two. The Chinese glyphs are denser and hide a
    # drop shadow on the textured stone, so they get a dark outline all round (user's choice 2026-12-11)
    'command': dict(px=16, cell=(12, None, 'x', 14), glyphs='lisong', fonts=GLYPHS['command'], pred='light', area=(2, 6, 29, 26), bg='plate', erase=1,
                    parts=(('ring', N8, 'dark'),), at=(31, 31), line=(31, '軍事')),
    # battle buttons, 32x32 striped plate between two colour bars: 14 px glyphs, 2 px strokes, 29 px for two
    'battle': dict(px=16, cell=(13, None, 'xy', 15), glyphs='lisong', fonts=GLYPHS['battle'], pred='light', area=(1, 4, 31, 28), bg='plate', erase=1,
                   parts=(('ring', N8, 'dark'),), at=(31, 31), line=(31, '軍事')),  # outlined like the command buttons
    # 24x24 beige key with one dark 17 px glyph
    'key': dict(px=24, cell=(17, 17, '', 0), glyphs='songti_thin', fonts=GLYPHS['key'], pred='darkface', area=(3, 3, 21, 22), bg='plate', erase=0, parts=()),
    # 64x32 mode banners (軍議 国政 戦争 戦闘): white 24-dot face, dark outline, drop shadow; all three ink
    # boxes centred at (31.5, 14.5), the bottom on the originals' (26), not each original's own face centre
    'banner': dict(px=24, bold=0, glyphs='lisong', fonts=GLYPHS['banner'], at=(63, 29), pred='light', area=(2, 0, 63, 31), bg='plate', erase=2, reach=40,
                   parts=(('ring', N8, 'dark'), ('shadow', ((2, 2), (1, 2), (2, 1)), 'dark'))),
    # duel command captions: white face, black outline; 15 px glyphs with 2 px strokes, 1 px apart
    'duel': dict(px=16, cell=(None, None, 'xy', 16), glyphs='lisong', fonts=GLYPHS['duel'], pred='opaque-light', bg='clear',
                 parts=(('ring', N8, 'dark'),)),
    # duel round numerals between two wings: gold face (each entry its own colours: 壱 弐 orange, 参
    # yellow), dark outline; one glyph in the font NUMERALS[glyphs], its ink box centred on the
    # centre of 肆 and 伍 (centre_on; a half-pixel tie goes to the middle of the gap between the wings)
    'round': dict(glyphs='songti', fonts=NUMERALS, centre_on=(11, 12), pred='opaque-light', bg='clear', keep='common', face='rows',
                  parts=(('ring', N8, 'dark'),)),
    # 勝ち抜き戦 wins board: red Ming face lit from the left, shadow right and below, on stone. The count
    # word follows the number in the box, so it stands where the original's first glyph (人) stands
    'wall': dict(px=24, bold=1, face='rows', font=LISUNG, pred='red',
                 area=(270, 112, 356, 146), bg='plate', erase=2, window=3, reach=18, anchor='first',
                 parts=(('hilite', ((-1, 0),), 'light'), ('shadow', ((1, 0), (2, 0), (0, 1), (1, 1)), 'dark'))),
    # the wins board's heading 戰勝人數 above the number box, where the old official release has one (centre
    # 215.5, 47 there): the board's own lettering (人抜き) and colours, added on the bare stone
    'wallhead': dict(px=24, bold=1, face='rows', font=LISUNG, pred='red', area=(270, 112, 356, 146), bg='plate',
                     add=1, at=(431, 94), parts=(('hilite', ((-1, 0),), 'light'), ('shadow', ((1, 0), (2, 0), (0, 1), (1, 1)), 'dark'))),
    # duel status panel (ikbkgnd 7) 体力 label, twice: blue Ming lettering with a dark outline on a stone plate;
    # only 体 is redrawn (the row's area), 力 stays
    'stat': dict(glyphs='songti', fonts=GLYPHS['stat'], face='bevel', pred='blue', bg='plate', erase=1, parts=(('ring', N8, 'dark'),)),
}


# ---- container -------------------------------------------------------------------------------------

def read_container(data):
    n, = struct.unpack_from('<I', data)
    base = 4 + 16 * n
    entries = []
    for i in range(n):
        off, size, w, h = struct.unpack_from('<4I', data, 4 + 16 * i)
        assert size == w * h and base + off + size <= len(data), (i, off, size, w, h)
        entries.append((base + off, w, h))
    return entries


def palette(steam):
    im = Image.open(os.path.join(steam, PALETTE))
    assert im.mode == 'P'
    p = im.getpalette()[:768]
    return [tuple(p[3 * i:3 * i + 3]) for i in range(256)]


class Sprite:
    def __init__(self, data, entry, pal):
        self.at, self.w, self.h = entry
        self.px = list(data[self.at:self.at + self.w * self.h])
        self.pal = pal

    def __getitem__(self, xy):
        return self.px[xy[1] * self.w + xy[0]]

    def __setitem__(self, xy, v):
        self.px[xy[1] * self.w + xy[0]] = v

    def inside(self, xy):
        return 0 <= xy[0] < self.w and 0 <= xy[1] < self.h

    def rgb(self, xy):
        return self.pal[self[xy]]

    def lum(self, xy):
        r, g, b = self.rgb(xy)
        return (3 * r + 6 * g + b) // 10

    def copy(self):
        s = object.__new__(Sprite)
        s.__dict__.update(self.__dict__)
        s.px = list(self.px)
        return s

    def image(self, clear=None):
        im = Image.new('RGB', (self.w, self.h))
        im.putdata([(48, 48, 48) if k == clear else self.pal[k] for k in self.px])
        return im


# ---- glyphs ------------------------------------------------------------------------------------------

def font(spec, px):
    file, family, style = spec
    dirs = FONT_DIRS + ((os.environ['SANGOTW_FONTS'],) if os.environ.get('SANGOTW_FONTS') else ())
    for d in dirs:
        for path in sorted(glob.glob(os.path.join(d, file))):
            for index in range(32 if path.endswith('.ttc') else 1):
                try:
                    f = ImageFont.truetype(path, px, index=index)
                except OSError:
                    break
                if f.getname() == (family, style):
                    return f
    sys.exit(f'font {family} {style} ({file}) not found; on macOS download it in Font Book, or set SANGOTW_FONTS')


def outline(text, st):
    """Set of (x, y) ink pixels of text in an outline font: antialiased, a pixel is ink from coverage aa."""
    px = st['px']
    f = font(st['font'], px)
    im = Image.new('L', ((px + st.get('track', 0)) * len(text) + px, px * 2), 0)
    d = ImageDraw.Draw(im)
    for k, c in enumerate(text):
        d.text((k * (px + st.get('track', 0)), 0), c, font=f, fill=255)
    a = im.load()
    return {(x, y) for y in range(im.height) for x in range(im.width) if a[x, y] >= st['aa']}


SS = 8  # hinted(): supersampling


def hinted(text, st):
    """Set of (x, y) ink pixels of text in an outline font at a small size (see GLYPHS)."""
    px, ss = st['px'], SS
    f = font(st['font'], px * ss)
    out = set()
    for k, c in enumerate(text):
        n = 2 * px
        big = Image.new('L', ((n + 1) * ss, (n + 1) * ss), 0)
        ImageDraw.Draw(big).text((ss, ss), c, font=f, fill=255)
        assert big.getbbox(), f'{c}: not in the font'
        if st['grow']:
            big = big.filter(ImageFilter.MaxFilter(2 * st['grow'] + 1))
        best = None
        for oy in range(ss):  # the phase with the least grey: strokes land on whole pixels
            for ox in range(ss):
                sm = big.resize((n, n * st.get('h', px) // px), Image.BOX, box=(ox, oy, ox + n * ss, oy + n * ss))
                grey = sum(min(v, 255 - v) for v in sm.tobytes())
                if best is None or grey < best[0]:
                    best = (grey, sm)
        a = best[1].load()
        g = lambda x, y: a[x, y] if 0 <= x < n and 0 <= y < best[1].height else 0
        for y in range(best[1].height):
            for x in range(n):
                v = g(x, y)
                valley = v < st['valley'] and any(
                    min(g(x - dx, y - dy), g(x + dx, y + dy)) >= max(st['aa'], v + 1) for dx, dy in ((1, 0), (0, 1)))
                if v >= st['aa'] and not valley:
                    out.add((k * st['pitch'] + x, y))
    return out


def fitted(text, st):
    """Set of (x, y) ink pixels of text fitted stroke by stroke into st['fit'] (tools/glyph_fit.py): one
    scale for every glyph of the style's texts, stretched to the box like the original's square glyphs."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import glyph_fit
    f = font(st['font'], max(st['fit']) * glyph_fit.K)
    each = os.environ.get('SANGOTW_FIT_EACH', st.get('each', ''))
    if each:  # each glyph fills the box by itself, as the original's hand-drawn glyphs do
        return {(k * st['pitch'] + x, y) for k, c in enumerate(text)
                for x, y in glyph_fit.small(c, f, glyph_fit.fit(c, f, st['fit'], square=each == 'square'), st['fit'])[0]}
    key = (st['font'], st['fit'])
    if key not in FIT_SCALE:
        chars = ''.join(r['tc'] for r in csv.DictReader(open(DATA, encoding='utf-8'), delimiter='\t')
                        if r['style'] == st.get('style_name', 'city'))
        FIT_SCALE[key] = glyph_fit.fit(chars, f, st['fit'], square=True)
    return {(k * st['pitch'] + x, y) for k, c in enumerate(text)
            for x, y in glyph_fit.small(c, f, FIT_SCALE[key], st['fit'])[0]}


FIT_SCALE = {}


def strike(text, st, advance):
    """Set of (x, y) ink pixels of text, from the font's bitmap strike (no antialiasing)."""
    px = st['px']
    f = font(st.get('font', GOTHIC), px)
    im = Image.new('L', (advance * len(text) + px + 8, px * 2), 0)
    d = ImageDraw.Draw(im)
    d.fontmode = '1'
    for k, c in enumerate(text):
        d.text((k * advance, 0), c, font=f, fill=255)
    a = im.load()
    # the strikes are binary: anything else means the outline was rasterised instead
    assert all(a[x, y] in (0, 255) for y in range(im.height) for x in range(im.width)), f'no bitmap strike at {px}px'
    return {(x, y) for y in range(im.height) for x in range(im.width) if a[x, y]}


def line_cost(g, c):
    """What dropping column c of the grid g (rows of booleans) loses: a 1-px gap that closes (3), a 1-px
    stroke that vanishes (2), a 2-px run that thins to 1 (1); a column that repeats a neighbour costs 0."""
    cost = 0
    for row in g:
        v, left, right = row[c], c > 0 and row[c - 1], c + 1 < len(row) and row[c + 1]
        if v != left and v != right:
            cost += 2 if v else 3
        elif v:
            a = c
            while a > 0 and row[a - 1]:
                a -= 1
            b = c
            while b + 1 < len(row) and row[b + 1]:
                b += 1
            cost += b - a == 1
    return cost


def narrow(g, w):
    """g with its cheapest columns dropped until it is at most w wide (ties: nearest the middle, then left)."""
    while w is not None and len(g[0]) > w:
        n = len(g[0])
        c = min(range(n), key=lambda c: (line_cost(g, c), abs(2 * c - (n - 1)), c))
        g = [row[:c] + row[c + 1:] for row in g]
    return g


def embolden(pts, axes):
    """Widen strokes by one pixel right ('x') and then down ('y'), except where the gap to the next stroke
    is 1 or 2 px: there the stroke stays as struck, so dense parts keep their 1-px gaps and do not clog."""
    for ax in axes:
        dx, dy = (1, 0) if ax == 'x' else (0, 1)
        pts = pts | {(x + dx, y + dy) for x, y in pts
                     if all((x + k * dx, y + k * dy) not in pts for k in (1, 2, 3))}
    return pts


def glyph_style(st):
    """The style with its chosen glyph source's settings."""
    return {**st, **st['fonts'][st['glyphs']]} if 'glyphs' in st else st


def coverage(text, st):
    """{(x, y): coverage 1-255} of text in an outline font: drawn SS x larger, grown by grow/SS px, box-averaged
    down; glyphs adv px apart."""
    px, n = st['px'], 2 * st['px']
    f = font(st['font'], px * SS)
    out = {}
    for k, c in enumerate(text):
        big = Image.new('L', (n * SS, n * SS), 0)
        ImageDraw.Draw(big).text((0, 0), c, font=f, fill=255)
        assert big.getbbox(), f'{c}: not in the font'
        if st['grow']:
            big = big.filter(ImageFilter.MaxFilter(2 * st['grow'] + 1))
        a = big.resize((n, n), Image.BOX).load()
        out.update({(k * st['adv'] + x, y): a[x, y] for y in range(n) for x in range(n) if a[x, y]})
    return out


def text_mask(text, st):
    """Set of (x, y) ink pixels of text in the style's weight."""
    st = glyph_style(st)
    if 'tong' in st:
        g = map_lettering.font()
        return {(map_lettering.PITCH * k + x, y) for k, c in enumerate(text) for x, y in g[c]}
    if 'thick' in st:  # strokes widened to 2 px, so a bevelled face has a lit and a shaded side
        return embolden(text_mask(text, {k: v for k, v in st.items() if k not in ('thick', 'glyphs')}), st['thick'])
    if 'grey' in st:
        return {p for p, v in coverage(text, st).items() if v >= st['aa']}
    if 'fit' in st:
        return fitted(text, st)
    if 'pitch' in st:
        return hinted(text, st)
    if 'aa' in st:
        return outline(text, st)
    if 'cell' not in st:
        pts = strike(text, st, st['px'] + st.get('track', 0))
        if st['bold']:
            pts |= {(x + 1, y) for x, y in pts}
        return pts
    w, h, axes, advance = st['cell']
    out = set()
    for k, c in enumerate(text):
        ink = strike(c, st, 0)
        assert ink, f'{c}: not in the font'
        xs, ys = [x for x, _ in ink], [y for _, y in ink]
        g = [[(x, y) in ink for x in range(min(xs), max(xs) + 1)] for y in range(min(ys), max(ys) + 1)]
        g = narrow(g, w)
        g = [list(r) for r in zip(*narrow([list(r) for r in zip(*g)], h))]
        # glyphs share the strike's baseline: rows keep their place, columns start at the ink
        top = min(ys)
        out |= {(k * advance + x, top + y) for y, row in enumerate(g) for x, v in enumerate(row) if v}
    return embolden(out, axes)


def first_glyph(face):
    """The face pixels of the leftmost run of columns that hold face pixels."""
    cols = {x for x, _ in face}
    x = min(cols)
    while x + 1 in cols:
        x += 1
    return {p for p in face if p[0] <= x}


def bbox_centre2(pts):
    xs, ys = [x for x, _ in pts], [y for _, y in pts]
    return min(xs) + max(xs), min(ys) + max(ys)  # twice the centre, to stay in integers


def outside(face):
    """Pixels around face reachable from beyond its box without crossing it (4-connected): not counters."""
    xs, ys = [x for x, _ in face], [y for _, y in face]
    x0, y0, x1, y1 = min(xs) - 2, min(ys) - 2, max(xs) + 2, max(ys) + 2
    seen, stack = set(), [(x0, y0)]
    while stack:
        p = stack.pop()
        if p in seen or p in face or not (x0 <= p[0] <= x1 and y0 <= p[1] <= y1):
            continue
        seen.add(p)
        stack += [(p[0] + 1, p[1]), (p[0] - 1, p[1]), (p[0], p[1] + 1), (p[0], p[1] - 1)]
    return seen


def parts_of(face, parts):
    """Face plus the parts drawn around it; a part named 'outer' leaves the counters open."""
    out, used = {'face': set(face)}, set(face)
    for name, offs, _ in parts:
        s = {(x + dx, y + dy) for x, y in face for dx, dy in offs} - used
        if name == 'outer':
            s &= outside(face)
        out[name] = s
        used |= s
    return out


# ---- original lettering ------------------------------------------------------------------------------

def clear_index(sp):
    border = [sp[x, y] for x in range(sp.w) for y in (0, sp.h - 1)] + [sp[x, y] for y in range(sp.h) for x in (0, sp.w - 1)]
    k = max(set(border), key=lambda v: (border.count(v), -v))
    assert sp.pal[k] == (255, 0, 255), f'transparent index {k} is not magenta'
    return k


def is_face(sp, xy, pred, clear):
    k = sp[xy]
    if pred == 'opaque':
        return k != clear
    if pred == 'opaque-light':
        return k != clear and sp.lum(xy) >= 110
    if pred == 'light':
        return sp.lum(xy) > 150
    if pred == 'darkface':
        return sp.lum(xy) < 110
    if pred == 'blue':
        r, g, b = sp.rgb(xy)
        return b > r + 50 and b > 90
    if pred == 'red':
        r, g, b = sp.rgb(xy)
        return r > g + 50 and r > 90
    raise ValueError(pred)


def part_test(sp, xy, test):
    return {'dark': sp.lum(xy) < 80, 'light': sp.lum(xy) > 150}[test]


def area_of(st, sp):
    return st.get('area', (0, 0, sp.w, sp.h))


def find_face(sp, st, clear, keep):
    """Lettering face pixels; on a plate, light specks of the texture (pieces under MIN_PIECE pixels) are not."""
    x0, y0, x1, y1 = area_of(st, sp)
    pts = {(x, y) for y in range(y0, y1) for x in range(x0, x1)
           if (x, y) not in keep and is_face(sp, (x, y), st['pred'], clear)}
    if st['bg'] != 'plate':
        return pts
    out, seen = set(), set()
    for p in sorted(pts, key=lambda p: (p[1], p[0])):
        if p in seen:
            continue
        piece, stack = set(), [p]
        while stack:
            q = stack.pop()
            if q in seen or q not in pts:
                continue
            seen.add(q)
            piece.add(q)
            stack += [(q[0] + dx, q[1] + dy) for dx, dy in N8]
        if len(piece) >= MIN_PIECE:
            out |= piece
    return out


def best_offset(sp, face, st):
    """Offset of the reference face that fits this state: face pixels lighter (or darker) than the rest."""
    x0, y0, x1, y1 = area_of(st, sp)
    sign = -1 if st['pred'] == 'darkface' else 1
    best = None
    for off in ((0, 0), (0, 1), (1, 1), (1, 0), (-1, 0), (0, -1)):
        f = {(x + off[0], y + off[1]) for x, y in face}
        f = {p for p in f if sp.inside(p)}
        rest = [(x, y) for y in range(y0, y1) for x in range(x0, x1) if (x, y) not in f]
        score = sign * (sum(sp.lum(p) for p in f) * len(rest) - sum(sp.lum(p) for p in rest) * len(f))
        if best is None or score > best[0]:
            best = (score, off)
    return best[1]


# ---- erase -------------------------------------------------------------------------------------------

def dilate(pts, r, sp):
    for _ in range(r):
        pts = pts | {(x + dx, y + dy) for x, y in pts for dx, dy in N8}
    return {p for p in pts if sp.inside(p)}


def inpaint(sp, hole, window=2, reach=12):
    """Exemplar fill: hole pixels, those with the most known neighbours first, each copied from the known
    pixel whose (2*window+1)^2 surroundings best match the target's known surroundings (RGB SSD)."""
    known = [[(x, y) not in hole for x in range(sp.w)] for y in range(sp.h)]
    rgb = [[sp.pal[sp[x, y]] for x in range(sp.w)] for y in range(sp.h)]
    source = [[known[y][x] for x in range(sp.w)] for y in range(sp.h)]  # only original pixels are copied
    todo = set(hole)
    win = [(dx, dy) for dy in range(-window, window + 1) for dx in range(-window, window + 1) if dx or dy]

    def nknown(p):
        return sum(1 for dx, dy in N8 if sp.inside((p[0] + dx, p[1] + dy)) and known[p[1] + dy][p[0] + dx])

    while todo:
        front = max(nknown(p) for p in todo)
        layer = sorted((p for p in todo if nknown(p) == front), key=lambda p: (p[1], p[0]))
        for tx, ty in layer:
            ref = [(dx, dy, rgb[ty + dy][tx + dx]) for dx, dy in win
                   if 0 <= tx + dx < sp.w and 0 <= ty + dy < sp.h and known[ty + dy][tx + dx]]
            best = None
            for sy in range(max(0, ty - reach), min(sp.h, ty + reach + 1)):
                for sx in range(max(0, tx - reach), min(sp.w, tx + reach + 1)):
                    if not source[sy][sx]:
                        continue
                    err = n = 0
                    for dx, dy, c in ref:
                        x, y = sx + dx, sy + dy
                        if 0 <= x < sp.w and 0 <= y < sp.h and known[y][x]:
                            d = rgb[y][x]
                            err += (d[0] - c[0]) ** 2 + (d[1] - c[1]) ** 2 + (d[2] - c[2]) ** 2
                            n += 1
                    if n * 2 < len(ref):
                        continue
                    key = (err * 64 // n + 4096 // n, abs(sx - tx) + abs(sy - ty))
                    if best is None or key < best[0]:
                        best = (key, sx, sy)
            assert best, f'nothing to copy near {tx},{ty}'
            _, sx, sy = best
            sp[tx, ty] = sp[sx, sy]
            rgb[ty][tx] = rgb[sy][sx]
            known[ty][tx] = True
            todo.discard((tx, ty))


# ---- draw --------------------------------------------------------------------------------------------

def nearest_colour(cands, p):
    """Index of the candidate pixel nearest to p (cands: list of (x, y, index), scan order breaks ties)."""
    return min(cands, key=lambda c: (c[0] - p[0]) ** 2 + (c[1] - p[1]) ** 2)[2]


def hole_of(sp, st, face0):
    """Pixels erased on a plate: the old lettering with its outline and shadow, dilated."""
    hole = set()
    for pts in parts_of(face0, st['parts']).values():
        hole |= pts
    return dilate(hole, st['erase'], sp)


def row_colour(cands, y):
    """The commonest index (lowest on a tie) of the candidate row nearest to y: a clean vertical gradient."""
    row = min({c[1] for c in cands}, key=lambda r: (abs(r - y), r))
    ks = [c[2] for c in cands if c[1] == row]
    return min(set(ks), key=lambda k: (-ks.count(k), k))


def edge_key(face, p):
    """Which of p's four neighbours (left, right, up, down) lie outside the face: the side of the stroke p is on."""
    x, y = p
    return tuple(q not in face for q in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)))


def bevel_colours(face, cands):
    """{edge_key: commonest index} over the old face: a stroke's lit and shaded sides, as the original paints them."""
    by = {}
    for x, y, k in cands:
        by.setdefault(edge_key(face, (x, y)), []).append(k)
    return {key: min(set(ks), key=lambda k: (-ks.count(k), k)) for key, ks in by.items()}


def bevel_colour(table, key, fallback):
    """The colour of the nearest edge key the old face has (fewest differing sides; ties: lowest index)."""
    return table[key] if key in table else min(table.items(), key=lambda kv: (sum(a != b for a, b in zip(kv[0], key)), kv[1]),
                                 default=(None, fallback))[1]


def flat_colour(cands):
    """The commonest index (lowest on a tie) of the old lettering face: one colour for the whole face."""
    ks = [c[2] for c in cands]
    return min(set(ks), key=lambda k: (-ks.count(k), k))


def shift(c2, p2, t4=None):
    """Pixels to move ink whose box centre is c2 (twice the centre) so that it sits at p2 (twice the centre;
    halves round down). With t4 (four times the centre) it sits as near t4 as whole pixels allow, a tie
    going to the side nearer p2."""
    if t4 is None:
        return (p2 - c2) // 2
    d = (t4 - 2 * c2) // 4
    return min((d, d + 1), key=lambda d: (abs(2 * (c2 + 2 * d) - t4), abs(c2 + 2 * d - p2), d))


def redraw(orig, st, text, face0, clear, keep, place, donors=(), base=None, quarter=None):
    """orig with the lettering face0 replaced by text, ink centred at place (twice the centre; quarter: see
    shift). base: the sprite to draw into, if not orig (an earlier row already changed it). donors:
    (sprite, hole) of entries drawn on the very same plate; where their lettering is not, their pixels are
    the plate itself. A style with 'add' erases nothing: face0 only lends its colours, moved onto the new ink."""
    out = (base or orig).copy()
    gst = glyph_style(st)
    new = text_mask(text, st)
    if 'tong' in gst:  # the em boxes placed, not the ink: centred across the old ink, the top row fixed
        xs = [x for x, _ in face0]
        dx = (min(xs) + max(xs) + 1 - (map_lettering.PITCH * (len(text) - 1) + map_lettering.EM)) // 2
        dy = gst['tong']
    else:
        cx, cy = bbox_centre2(new)
        if 'line' in st:  # one vertical place for the whole bar: the reference text's ink centred, shared
            cy = bbox_centre2(text_mask(st['line'][1], st))[1]
        dx, dy = shift(cx, place[0], quarter and quarter[0]), shift(cy, place[1], quarter and quarter[1])
    new = {(x + dx, y + dy) for x, y in new}

    old = parts_of(face0, st['parts'])
    mx = my = 0
    if st.get('add'):  # colours sampled as if the old lettering stood where the new one goes
        (ox, oy), (nx, ny) = bbox_centre2(face0), bbox_centre2(new)
        mx, my = (nx - ox) // 2, (ny - oy) // 2
    samples = {'face': [(x + mx, y + my, orig[x, y]) for x, y in sorted(face0, key=lambda p: (p[1], p[0]))]}
    for name, _, test in st['parts']:
        samples[name] = [(x + mx, y + my, orig[x, y]) for x, y in sorted(old[name], key=lambda p: (p[1], p[0]))
                         if orig.inside((x, y)) and (x, y) not in keep and part_test(orig, (x, y), test)]
        assert samples[name], f'no {name} pixels to take colours from'

    if st.get('add'):
        pass
    elif st['bg'] == 'clear':
        x0, y0, x1, y1 = area_of(st, orig)
        for y in range(y0, y1):
            for x in range(x0, x1):
                if (x, y) not in keep:
                    out[x, y] = clear
    else:
        hole = hole_of(orig, st, face0)
        for sib, sib_hole in donors:
            for p in sorted(hole - sib_hole):
                out[p] = sib[p]
            hole &= sib_hole
        inpaint(out, hole, st.get('window', 2), st.get('reach', 12))

    bevel = bevel_colours(face0, samples['face']) if st.get('face') == 'bevel' else None
    parts = parts_of(new, st['parts'])
    for name in [n for n, _, _ in reversed(st['parts'])] + ['face']:
        for p in sorted(parts[name], key=lambda p: (p[1], p[0])):
            if out.inside(p) and p not in keep:
                if name == 'face' and st.get('face') == 'bevel':
                    out[p] = bevel_colour(bevel, edge_key(new, p), flat_colour(samples['face']))
                elif name == 'face' and st.get('face') == 'rows':
                    out[p] = row_colour(samples['face'], p[1])
                elif name == 'face' and 'grey' in gst:
                    out[p] = flat_colour(samples['face'])
                else:
                    out[p] = nearest_colour(samples[name], p)
            elif not out.inside(p) and name == 'face':
                sys.exit(f'{text}: glyph pixel {p} outside the {orig.w}x{orig.h} sprite')
    if 'grey' in gst:  # the glyph edge: face colour blended into what lies under it, in any palette colour
        face = orig.pal[flat_colour(samples['face'])]
        used = [k for k in range(256) if orig.pal[k] != (255, 0, 255)]
        cov = {(x + dx, y + dy): v for (x, y), v in coverage(text, gst).items()}
        for p in sorted(cov, key=lambda p: (p[1], p[0])):
            if p not in new and cov[p] >= gst['grey'] and out.inside(p) and p not in keep:
                under = out.pal[out[p]]
                t = [u + (f - u) * cov[p] // gst['aa'] for u, f in zip(under, face)]
                out[p] = min(used, key=lambda k: (sum((a - b) ** 2 for a, b in zip(out.pal[k], t)), k))
    out.ink = new
    return out


# ---- table -------------------------------------------------------------------------------------------

def rows():
    with open(DATA, encoding='utf-8') as f:
        return [r for r in csv.DictReader(f, delimiter='\t') if r['file'] and not r['file'].startswith('#')]


def not_old_tc(name, body, entries, ids, old_tc):
    """No redrawn entry may be byte for byte the old official release's; skipped without its files."""
    path = old_tc and os.path.join(old_tc, name)
    if not path or not os.path.isfile(path):
        print(f'{name}: no old release copy, byte check against it skipped', file=sys.stderr)
        return
    old = open(path, 'rb').read()
    old_entries = read_container(old)
    for i in ids:
        at, w, h = entries[i]
        o_at, o_w, o_h = old_entries[i]
        assert body[at:at + w * h] != old[o_at:o_at + o_w * o_h], f'{name} #{i} is the old release\'s pixels'


def common(data, entries, pal, i, others, clear):
    """Pixels of entry i identical in every entry of others (the wings around a numeral)."""
    ref = Sprite(data, entries[i], pal)
    sib = [Sprite(data, entries[int(j)], pal) for j in others]
    return {(x, y) for y in range(ref.h) for x in range(ref.w)
            if ref[x, y] != clear and all(s[x, y] == ref[x, y] for s in sib)}


def glyph_choice():
    """SANGOTW_GLYPHS as {style: name}; a bare name applies to every style that offers it."""
    spec, out = os.environ.get('SANGOTW_GLYPHS', ''), {}
    for item in filter(None, spec.split(',')):
        if '=' in item:
            style, name = item.split('=', 1)
            assert name in STYLE[style].get('fonts', GLYPHS.get(style, {})), f'SANGOTW_GLYPHS: {style} has no {name}'
            out[style] = name
        else:
            for style, st in STYLE.items():
                if item in st.get('fonts', GLYPHS.get(style, {})):
                    out.setdefault(style, item)
    return out


def style_of(r):
    st = STYLE[r['style']]
    pick = glyph_choice().get(r['style'])
    if pick:
        st = {**st, 'fonts': st.get('fonts', GLYPHS.get(r['style'])), 'glyphs': pick}
    if r['area']:
        st = {**st, 'area': tuple(int(v) for v in r['area'].split())}
    return st


def draw_row(name, data, body, entries, pal, r, st):
    """Redraw the entries of row r (analysed on the original data, drawn over body as it stands);
    returns (entry, original sprite, new sprite, state offset, transparent index) for each."""
    ids = [int(v) for v in r['entries'].split()]
    sprites = [Sprite(data, entries[i], pal) for i in ids]
    ref = sprites[0]
    clear = clear_index(ref) if st['bg'] == 'clear' else None
    keep = set()
    if st.get('keep') == 'common':
        keep = common(data, entries, pal, ids[0], r['siblings'].split(), clear)
    face = find_face(ref, st, clear, keep)
    assert face, f'{name} {ids[0]}: no lettering found'
    donors = []
    if st['bg'] == 'plate' and r['siblings']:
        hole = hole_of(ref, st, face)
        for i in r['siblings'].split():
            sib = Sprite(data, entries[int(i)], pal)
            sib_hole = dilate(hole_of(sib, st, find_face(sib, st, clear, keep)), 1, sib)  # and its fringe
            both = [(x, y) for y in range(ref.h) for x in range(ref.w) if (x, y) not in hole | sib_hole]
            same = sum(ref[p] == sib[p] for p in both)
            assert same * 10 >= len(both) * 9, f'{name} {ids[0]} and {i} are not on the same plate ({same}/{len(both)})'
            donors.append((sib, sib_hole))
    place = st['at'] if 'at' in st else bbox_centre2(first_glyph(face) if st.get('anchor') == 'first' else face)
    if 'line' in st:  # every button of the bar on one line, not on its own original's (they differ by 1 px)
        place = (place[0], st['line'][0])
    quarter = None
    if 'centre_on' in st:
        # the mean ink box centre of the untouched numerals (four times); a tie goes to the wings' middle
        group = [ids[0]] + [int(i) for i in r['siblings'].split()]
        cs = [bbox_centre2(find_face(Sprite(data, entries[j], pal), st, clear,
                                     common(data, entries, pal, j, [k for k in group if k != j], clear)))
              for j in st['centre_on']]
        assert len(cs) == 2
        quarter = (cs[0][0] + cs[1][0], cs[0][1] + cs[1][1])
        place = bbox_centre2(keep)
    out = []
    for i, sp in zip(ids, sprites):
        off = (0, 0) if sp is ref else best_offset(sp, face, st)
        f = {(x + off[0], y + off[1]) for x, y in face if sp.inside((x + off[0], y + off[1]))}
        new = redraw(sp, st, r['tc'], f, clear, keep, (place[0] + 2 * off[0], place[1] + 2 * off[1]),
                     donors if sp is ref else (), Sprite(bytes(body), entries[i], pal), quarter)
        body[sp.at:sp.at + sp.w * sp.h] = bytes(new.px)
        if quarter:
            ink = new.ink
            (x2, y2), (w, h) = bbox_centre2(ink), (max(x for x, _ in ink) - min(x for x, _ in ink) + 1,
                                                    max(y for _, y in ink) - min(y for _, y in ink) + 1)
            print(f'{name} #{i}: {w}x{h} ink centred at {x2 / 2}, {y2 / 2}; target {quarter[0] / 4}, '
                  f'{quarter[1] / 4} (mean of #{st["centre_on"][0]}, #{st["centre_on"][1]}), wings {place[0] / 2}, '
                  f'{place[1] / 2}', file=sys.stderr)
        out.append((i, sp, new, off, clear))
    return out


def build(steam, out, old_tc=None):
    pal = palette(steam)
    os.makedirs(out, exist_ok=True)
    by_file = {}
    for r in rows():
        by_file.setdefault(r['file'], []).append(r)
    for name, rs in by_file.items():
        data = open(os.path.join(steam, name), 'rb').read()
        entries = read_container(data)
        body = bytearray(data)
        shots, redrawn = [], []
        for r in rs:
            st = style_of(r)
            for i, sp, new, off, clear in draw_row(name, data, body, entries, pal, r, st):
                redrawn.append(i)
                before, after = sp.image(clear), new.image(clear)
                if r['area'] or 'at' in st:  # a label on a large sprite: only around it
                    x0, y0, x1, y1 = st['area'] if r['area'] else (0, 0, sp.w, sp.h)
                    box = (max(0, x0 - 8), max(0, y0 - 8), min(sp.w, x1 + 8), min(sp.h, y1 + 8))
                    before, after = before.crop(box), after.crop(box)
                shots.append((f'{i} {r["jp"]}>{r["tc"]}', before, after))
                print(f'{name} #{i}: {r["jp"]} -> {r["tc"]} (offset {off})', file=sys.stderr)
        assert len(body) == len(data) and body[:entries[0][0]] == data[:entries[0][0]]
        not_old_tc(name, body, entries, redrawn, old_tc)
        with open(os.path.join(out, name), 'wb') as f:
            f.write(body)
        preview(shots, os.path.join(out, f'preview_{name}.png'))


def preview(shots, path, zoom=3):
    """Before (left) and after (right) of every changed entry, at zoom x."""
    gap = 4
    cw = max(b.width for _, b, _ in shots) * zoom
    rows = []
    for label, before, after in shots:
        h = before.height * zoom
        row = Image.new('RGB', (cw * 2 + gap * 3, h + gap), (255, 255, 255))
        row.paste(before.resize((before.width * zoom, h), Image.NEAREST), (gap, 0))
        row.paste(after.resize((after.width * zoom, h), Image.NEAREST), (cw + gap * 2, 0))
        rows.append(row)
    cols = max(1, min(4, 2400 // rows[0].width))
    per = (len(rows) + cols - 1) // cols
    colw, colh = rows[0].width, [sum(r.height for r in rows[c * per:(c + 1) * per]) for c in range(cols)]
    sheet = Image.new('RGB', (colw * cols, max(colh)), (255, 255, 255))
    for c in range(cols):
        y = 0
        for r in rows[c * per:(c + 1) * per]:
            sheet.paste(r, (c * colw, y))
            y += r.height
    sheet.save(path)


if __name__ == '__main__':
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    build(*sys.argv[1:])
