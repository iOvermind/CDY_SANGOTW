"""The 新規/変更/削除/血縁 buttons of 登録武将 and 登録アイテム are 32x32 icons (LoadIconA 299, 300, 304, 324),
16 colours in the exe: white lettering with a black edge on a one-colour plate. The lettering is erased to
the plate; the icon stays 4-bit with its palette and transparency, so the file differs from the original
only where the Japanese was. The DLL draws the Chinese at run time (san6cht.c, letter()) as on the toolbars
with white faces: the game's text face (細明體) from its bitmap strikes, white, a black ring all round, at the
largest of 16-12 px at which all four fit, each centred on the old lettering (labels in icon_labels.h).
Writes <out>/<id>.ico (the RT_ICON image behind a one-entry ICONDIR).
Usage: .venv/bin/python -I tools/san6_icons.py <Steam dump> <out dir> <labels.h> [preview.png]"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(__file__))
import rsrc, sprite_images, san6_toolbars

RT_ICON, RT_GROUP_ICON = 3, 14
TEXT = {299: '新增', 300: '變更', 304: '刪除', 324: '血緣'}  # the official words (照官方)
BOX = (0, 1, 32, 31)  # the rows and columns the lettering may take


def icon(group, res):
    w, h, cc, _, pl, bc, _, iid = struct.unpack_from('<BBBBHHIH', group, 6)
    assert struct.unpack_from('<H', group, 4)[0] == 1 and (w, h, bc) == (32, 32, 4)
    return res[(RT_ICON, iid)]


def erase(b):
    """(the icon image b with its lettering erased, twice the old ink's centre, the palette, the 32x32
    colour indices, opaque flags)."""
    hdr = struct.unpack_from('<I', b, 0)[0]
    pal = [tuple(b[hdr + 4 * i:hdr + 4 * i + 3][::-1]) for i in range(16)]
    assert (0, 0, 0) in pal and (255, 255, 255) in pal  # the DLL draws in these two
    xor, and_ = hdr + 64, hdr + 64 + 512
    idx = [[(b[xor + (31 - y) * 16 + x // 2] >> (0 if x % 2 else 4)) & 15 for x in range(32)] for y in range(32)]
    opaque = [[not (b[and_ + (31 - y) * 4 + x // 8] & (0x80 >> (x % 8))) for x in range(32)] for y in range(32)]
    plate_row = idx[5]                                   # the plate's first row, under no lettering
    ink = [(x, y) for y in range(6, 27) for x in range(32) if idx[y][x] != plate_row[x]]
    assert all(opaque[y][x] for x, y in ink)
    out = bytearray(b)
    for x, y in ink:
        idx[y][x] = plate_row[x]
        p = xor + (31 - y) * 16 + x // 2
        out[p] = out[p] & 0xf0 | plate_row[x] if x % 2 else out[p] & 0x0f | plate_row[x] << 4
    return bytes(out), sprite_images.bbox_centre2(set(ink)), pal, idx, opaque


def main(dump, out, h_path, preview=None):
    res = {(t, n): b for t, n, _, b in rsrc.PE(open(dump, 'rb').read(), True).resources()
           if t in (RT_ICON, RT_GROUP_ICON)}
    os.makedirs(out, exist_ok=True)
    rows, shots = [], []
    for n, text in TEXT.items():
        b = icon(res[(RT_GROUP_ICON, n)], res)
        new, (cx, cy), pal, idx, opaque = erase(b)
        open(os.path.join(out, f'{n}.ico'), 'wb').write(
            struct.pack('<HHH', 0, 1, 1) + struct.pack('<BBBBHHII', 32, 32, 16, 0, 1, 4, len(new), 22) + new)
        rows.append(('RT_GROUP_ICON', n, BOX + (cx, cy, 1, text)))
        shots.append((pal, idx, opaque, rows[-1][2]))
    san6_toolbars.header(rows, 'ICON_LABELS', h_path)
    if preview:
        from PIL import Image
        face = san6_toolbars.preview_font()
        before = [[[pal[v] for v in r] for r in idx] for pal, idx, _, _ in shots]
        rgbs = [[list(r) for r in g] for g in before]
        px = san6_toolbars.letter(rgbs, [label for *_, label in shots], face)
        sheet = Image.new('RGB', (len(shots) * 36 - 4, 32), (255, 255, 255))
        for k, ((_, _, opaque, _), old, rgb) in enumerate(zip(shots, before, rgbs)):
            for y in range(32):
                for x in range(32):
                    if opaque[y][x] or rgb[y][x] != old[y][x]:
                        sheet.putpixel((k * 36 + x, y), rgb[y][x])
        sheet.resize((sheet.width * 4, 128), Image.NEAREST).save(preview)
        print(f'preview at {px} px', file=sys.stderr)
    print(len(rows), 'button icons erased')


if __name__ == '__main__':
    main(*sys.argv[1:])
