"""Draw dialogs before and after tools/data/dialog_geometry.tsv (the exe's layout, then the official one
with our fixes), side by side, at 144 DPI: control frames, and text laid out with dialog_fit's 新細明體
metrics (細明體 for figures, as the DLL draws them) and clipped the way Windows clips it. Glyph shapes come
from Songti TC (macOS has no 新細明體), so only the widths are faithful. Moved controls are outlined in red.
Usage: python3 tools/dialog_fit.py <san6_dump.bin> --render <out dir> <dialog>...   (needs Pillow)"""
import dataclasses, os
from PIL import Image, ImageDraw, ImageFont
import dialog_fit as fit

DPI = 144
GLYPHS = '/System/Library/Fonts/Supplemental/Songti.ttc'
FACE, EDGE, DARK, LIGHT, RED = (236, 233, 216), (160, 160, 160), (64, 64, 64), (255, 255, 255), (220, 0, 0)


def text(img, font, glyphs, box, s, align):
    """s in box (left, top, right, bottom), vertically centered, clipped to box."""
    l, t, r, b = box
    if r <= l or b <= t:
        return
    layer = Image.new('RGBA', (r - l, b - t), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    w = font.px(s)
    x = {'left': 0, 'center': (r - l - w) // 2, 'right': r - l - w}[align]
    y = (b - t - font.by) // 2 + font.ppem * 820 // 1024  # baseline: ascent 820 of 1024
    for ch in s:
        d.text((x, y), ch, font=glyphs, fill=(0, 0, 0, 255), anchor='ls')
        x += font.advance(ch)
    img.paste(layer, (l, t), layer)


def draw(layout, texts, rects, changed):
    font = fit.Font(layout.face, layout.points, DPI)
    glyphs = ImageFont.truetype(GLYPHS, font.ppem, index=5)
    px = lambda r: (font.to_px(r[0]), r[1] * font.by // 8, font.to_px(r[0] + r[2]), (r[1] + r[3]) * font.by // 8)
    _, _, w, h = px(layout.rect)
    img = Image.new('RGB', (w - font.to_px(layout.rect[0]) + 1, h + 1), FACE)
    d = ImageDraw.Draw(img)
    for c in layout.controls:
        l, t, r, b = px(rects[c.index])
        k, s = fit.kind(c), fit.shown(texts[c.index], c.style, c.cls)
        if fit.is_group(c):
            y = t + font.by // 2
            d.rectangle((l, y, r - 1, b - 1), outline=EDGE)
            cap = font.px(s) + 4
            d.rectangle((l + 6, t, l + 6 + cap, t + font.by), fill=FACE)
            text(img, font, glyphs, (l + 8, t, l + 8 + font.px(s), t + font.by), s, 'left')
        elif k == 'push':
            d.rectangle((l, t, r - 1, b - 1), fill=FACE, outline=DARK)
            d.line((l, t, r - 2, t), fill=LIGHT)
            d.line((l, t, l, b - 2), fill=LIGHT)
            text(img, font, glyphs, (l + 3, t + 2, r - 3, b - 2), s, 'center')
        elif k == 'check':
            box = font.ppem * 13 // 12
            top = (t + b - box) // 2
            if c.style & fit.BS_TYPE in (4, 9):
                d.ellipse((l, top, l + box, top + box), fill=LIGHT, outline=DARK)
            else:
                d.rectangle((l, top, l + box, top + box), fill=LIGHT, outline=DARK)
            text(img, font, glyphs, (l + font.ppem * 16 // 12, t, r, b), s, 'left')
        elif k == 'static':
            align = {1: 'center', 2: 'right'}.get(c.style & fit.SS_TYPE, 'left')
            lines = s.split('\n')
            # figures in 細明體 where the text fits on one line in it, as the DLL draws them
            f = font.fixed() if fit.figures(c, s) and len(lines) == 1 and font.fixed().px(s) <= r - l else font
            for n, line in enumerate(lines):
                if c.style & fit.SS_CENTERIMAGE:
                    top = (t + b - font.by * len(lines)) // 2 + n * font.by
                else:
                    top = t + n * font.by
                text(img, f, glyphs, (l, max(t, top), r, min(b, top + font.by)), line, align)
        else:
            d.rectangle((l, t, r - 1, b - 1), outline=EDGE)
        if c.index in changed:
            d.rectangle((l - 1, t - 1, r, b), outline=RED)
    return img


def main(image, outdir, names):
    os.makedirs(outdir, exist_ok=True)
    geometry = fit.load_geometry()
    for name, layout, texts in fit.dialogs(image):
        if str(name) not in names:
            continue
        moves = {i: r for i, (_, r) in geometry.get(name, {}).items()}
        orig = [c.rect for c in layout.controls]
        before = draw(layout, texts, orig, {})
        after = draw(dataclasses.replace(layout, rect=moves.pop(None, layout.rect)), texts,
                     [moves.get(i, r) for i, r in enumerate(orig)], moves)
        out = Image.new('RGB', (before.width + after.width + 24, max(before.height, after.height) + 28), LIGHT)
        ImageDraw.Draw(out).text((4, 4), f'dialog {name}: before | after (144 DPI)', fill=(0, 0, 0),
                                 font=ImageFont.truetype(GLYPHS, 16, index=5))
        out.paste(before, (0, 28))
        out.paste(after, (before.width + 24, 28))
        path = os.path.join(outdir, f'dialog_{name}.png')
        out.save(path)
        print(path)
