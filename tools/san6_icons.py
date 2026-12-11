"""The 新規/変更/削除/血縁 buttons of 登録武将 and 登録アイテム are 32x32 icons (LoadIconA 299, 300, 304, 324),
16 colours in the exe: white lettering with a black edge on a one-colour plate. The lettering is erased to
the plate and redrawn as the San6 battle buttons are (sprite_images: 儷宋 at their size and settings, white
face from coverage aa, a black ring all round, the edge from coverage grey blended into what lies under it).
The soft edge needs more than 16 colours, so the new icons are 32-bit with the original's transparency.
Writes <out>/icon<id>.ico and appends them to <out>/bitmaps.rc.
Usage: .venv/bin/python -I tools/san6_icons.py <Steam dump> <out dir> [preview.png]"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(__file__))
import rsrc, sprite_images

RT_ICON, RT_GROUP_ICON = 3, 14
TEXT = {299: '新增', 300: '變更', 304: '刪除', 324: '血緣'}  # the official words (照官方)
WHITE, BLACK = (255, 255, 255), (0, 0, 0)
STYLE = sprite_images.glyph_style(sprite_images.STYLE['battle'])
N8 = [(i, j) for i in (-1, 0, 1) for j in (-1, 0, 1) if i or j]


def icon(group, res):
    w, h, cc, _, pl, bc, _, iid = struct.unpack_from('<BBBBHHIH', group, 6)
    assert struct.unpack_from('<H', group, 4)[0] == 1 and (w, h, bc) == (32, 32, 4)
    return res[(RT_ICON, iid)]


def redraw(b, text):
    """(32x32 RGB rows, 32x32 opaque flags) of the icon with text in place of its lettering."""
    hdr = struct.unpack_from('<I', b, 0)[0]
    pal = [tuple(b[hdr + 4 * i:hdr + 4 * i + 3][::-1]) for i in range(16)]
    xor, and_ = hdr + 64, hdr + 64 + 512
    idx = [[(b[xor + (31 - y) * 16 + x // 2] >> (0 if x % 2 else 4)) & 15 for x in range(32)] for y in range(32)]
    opaque = [[not (b[and_ + (31 - y) * 4 + x // 8] & (0x80 >> (x % 8))) for x in range(32)] for y in range(32)]
    plate_row = idx[5]                                   # the plate's first row, under no lettering
    ink = [(x, y) for y in range(6, 27) for x in range(32) if idx[y][x] != plate_row[x]]
    for x, y in ink:
        idx[y][x] = plate_row[x]
    rgb = [[pal[i] for i in row] for row in idx]
    face = sprite_images.text_mask(text, STYLE)
    (cx, cy), (ox, oy) = sprite_images.bbox_centre2(face), sprite_images.bbox_centre2(set(ink))
    dx, dy = (ox - cx) // 2, (oy - cy) // 2
    face = {(x + dx, y + dy) for x, y in face}
    ring = {(x + i, y + j) for x, y in face for i, j in N8} - face
    assert all(0 <= x < 32 and 1 <= y < 31 for x, y in face | ring), text
    for x, y in ring:
        rgb[y][x], opaque[y][x] = BLACK, True
    for x, y in face:
        rgb[y][x], opaque[y][x] = WHITE, True
    cov = {(x + dx, y + dy): v for (x, y), v in sprite_images.coverage(text, STYLE).items()}
    for (x, y), v in sorted(cov.items(), key=lambda p: (p[0][1], p[0][0])):
        if (x, y) not in face and v >= STYLE['grey'] and 0 <= x < 32 and 0 <= y < 32:
            rgb[y][x] = tuple(u + (f - u) * v // STYLE['aa'] for u, f in zip(rgb[y][x], WHITE))
    return rgb, opaque


def ico(rgb, opaque):
    """A one-image .ico: 32x32, 32-bit BGRA plus the AND mask."""
    bmp = struct.pack('<IiiHHIIiiII', 40, 32, 64, 1, 32, 0, 32 * 32 * 4 + 128, 0, 0, 0, 0)
    for y in range(31, -1, -1):
        bmp += b''.join(bytes((r_[2], r_[1], r_[0], 255 if o else 0)) for r_, o in zip(rgb[y], opaque[y]))
    for y in range(31, -1, -1):
        bits = 0
        for x in range(32):
            if not opaque[y][x]:
                bits |= 1 << (31 - x)
        bmp += struct.pack('>I', bits)
    return struct.pack('<HHH', 0, 1, 1) + struct.pack('<BBBBHHII', 32, 32, 0, 0, 1, 32, len(bmp), 22) + bmp


def main(dump, out, preview=None):
    res = {(t, n): b for t, n, _, b in rsrc.PE(open(dump, 'rb').read(), True).resources()
           if t in (RT_ICON, RT_GROUP_ICON)}
    lines, shots = [], []
    for n, text in TEXT.items():
        path = os.path.join(out, f'icon{n}.ico')
        open(path, 'wb').write(ico(*redraw(icon(res[(RT_GROUP_ICON, n)], res), text)))
        lines.append(f'{n} ICON "icon{n}.ico"')
        shots.append(path)
    with open(os.path.join(out, 'bitmaps.rc'), 'a') as f:
        f.write('\n'.join(lines) + '\n')
    if preview:
        from PIL import Image
        ims = [Image.open(p).convert('RGBA') for p in shots]
        sheet = Image.new('RGBA', (len(ims) * 36 - 4, 32), (255, 255, 255, 255))
        for k, im in enumerate(ims):
            sheet.alpha_composite(im, (k * 36, 0))
        sheet.resize((sheet.width * 4, 128), Image.NEAREST).save(preview)
    print(len(lines), 'button icons redrawn')


if __name__ == '__main__':
    main(*sys.argv[1:])
