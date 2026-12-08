"""Render glyphs of the San6 gaiji font (S6GAIJI.TTE) to a labelled contact sheet.
Shift-JIS F040.. maps to U+E000.. (Windows EUDC). Usage:
.venv/bin/python -I tools/gaiji_sheet.py <TTE> <first_sjis_hex> <last_sjis_hex> <out.png>"""
import sys
from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import DecomposingRecordingPen
from PIL import Image, ImageDraw

def sjis_to_pua(code):
    lead, trail = code >> 8, code & 0xff
    return 0xE000 + (lead - 0xF0) * 188 + trail - 0x40 - (trail >= 0x80)

def pua_to_sjis(u):
    row, col = divmod(u - 0xE000, 188)
    return ((0xF0 + row) << 8) | (0x40 + col + (col >= 0x3f))

def polygons(font, name, size, em):
    pen = DecomposingRecordingPen(font.getGlyphSet())
    font.getGlyphSet()[name].draw(pen)
    polys, cur = [], []
    sc = lambda p: (p[0] * size / em, size - p[1] * size / em)
    for op, args in pen.value:
        if op == 'moveTo':
            cur = [sc(args[0])]
        elif op in ('lineTo', 'curveTo', 'qCurveTo'):
            cur += [sc(a) for a in args if a is not None]
        elif op in ('closePath', 'endPath'):
            if len(cur) > 2:
                polys.append(cur)
            cur = []
    return polys

if __name__ == '__main__':
    font = TTFont(sys.argv[1])
    cmap, em = font.getBestCmap(), font['head'].unitsPerEm
    lo, hi = int(sys.argv[2], 16), int(sys.argv[3], 16)
    codes = [c for c in range(lo, hi + 1) if 0x40 <= (c & 0xff) <= 0xfc and (c & 0xff) != 0x7f]
    G, cols = 96, 12
    rows = (len(codes) + cols - 1) // cols
    img = Image.new('L', (cols * G, rows * (G + 18)), 255)
    d = ImageDraw.Draw(img)
    for k, code in enumerate(codes):
        x, y = (k % cols) * G, (k // cols) * (G + 18)
        d.text((x + 4, y), f'{code:04X}', fill=0)
        name = cmap.get(sjis_to_pua(code))
        if not name:
            continue
        g = Image.new('1', (G - 16, G - 16), 0)
        for poly in polygons(font, name, G - 16, em):
            layer = Image.new('1', g.size, 0)
            ImageDraw.Draw(layer).polygon(poly, fill=1)
            g = Image.frombytes('1', g.size, bytes(a ^ b for a, b in zip(g.tobytes(), layer.tobytes())))  # even-odd fill
        img.paste(Image.eval(g.convert('L'), lambda v: 255 - v), (x + 8, y + 16))
    img.save(sys.argv[4])
    print(sys.argv[4], len(codes))
