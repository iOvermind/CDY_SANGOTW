"""San1 (PC-98 三國志) pictures with text, redrawn in Traditional Chinese inside PACKDATA.DAT.

  python tools/san1_pictures.py apply DISK_A OUT [PREVIEW_DIR]
  python tools/san1_pictures.py test DISK_A          decode and re-encode every picture, unchanged

Three pictures carry text (img_san1.py renders them): the title (KB 187: スペースキーを押して下さい。 製作：光栄),
the ending (KB 126: 英雄 [name] は見事その志を遂げた。 何かキーを押して下さい。) and the province map (KB 35:
fifteen labels such as 予州, 司隷, 幷州). A picture is re-encoded in the format img_san1.pack_planes reads and must
end before the next 1 KB boundary the original used, since the game loads pictures by KB index.

Line text is the font of pc98_font.py, 16 x 16 at a 20-pixel pitch as the original's (the 640x200 mode
shows each row twice, so it looks tall). Every map label character is the same font's 16 x 16 bitmap, white
on solid red in the cell of KOEI's character, so a label never mixes two faces. A cell is all red: the map's
lines cut KOEI's plates in places (涼州's 氵 sat on one, so it read 京州)."""
import os, struct, sys
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__))
import pc98_text as T
import img_san1 as I
from pc98_font import drawer

BLACK, RED, WHITE = 0, 2, 7


def encode(px, wb, h):
    """PACKDATA bytes of a picture given as palette indices px[y][x] (wb * 8 wide)."""
    planes = [[bytearray(wb) for _ in range(h)] for _ in range(3)]
    for y in range(h):
        for xb in range(wb):
            for k in range(3):
                v = 0
                for i in range(8):
                    if px[y][xb * 8 + i] >> k & 1:
                        v |= 0x80 >> i
                planes[k][y][xb] = v
    out = bytearray(struct.pack('<HH', wb * 8, h))
    for y in range(2):
        for xb in range(wb):
            out += bytes(planes[k][y][xb] for k in range(3))
    stream = [(planes[k][y][xb], planes[k][y - 2][xb]) for y in range(2, h) for xb in range(wb) for k in range(3)]
    i = 0
    while i < len(stream):
        n = 0
        while i + n < len(stream) and n < 256 and stream[i + n][0] == stream[i + n][1]:
            n += 1
        if n >= 2:
            out += bytes([0x96, n & 0xFF])
            i += n
            continue
        v = stream[i][0]
        out += bytes([0x96, 1]) if v == 0x96 else bytes([v])
        i += 1
    return bytes(out)


def pixels(im):
    w, h = im.size
    d = im.tobytes()
    return [bytearray(d[y * w:(y + 1) * w]) for y in range(h)]


def picture(pack, kb):
    s, wb, h, end = I.pack_planes(pack, kb * 1024)
    return pixels(s.image(0, 0, wb, h)), wb, h, end


def put(pack, kb, px, wb, h, end):
    new = encode(px, wb, h)
    room = ((end + 1023) & ~1023) - kb * 1024
    assert len(new) <= room, f'picture at KB {kb}: {len(new)} bytes, room for {room}'
    o = kb * 1024
    pack[o:o + room] = new + bytes(room - len(new))
    assert pixels(I.pack_picture(bytes(pack), o)[0]) == px


PITCH = 20


def line(px, text, x, y, colour=WHITE):
    """text in 16 x 16 cells, PITCH apart, from (x, y), over black."""
    im = Image.new('1', (PITCH * len(text), 16), 1)
    draw = drawer(im)
    for k, c in enumerate(text):
        draw(c, PITCH * k, 0, 16)
    for yy in range(16):
        for xx in range(im.width):
            if x + xx < len(px[0]):
                px[y + yy][x + xx] = BLACK if im.getpixel((xx, yy)) else colour


def label_glyph(c, w):
    """the font's 16 x 16 bitmap of c centred in w columns, rows of booleans."""
    im = Image.new('1', (w, 16), 1)
    drawer(im)(c, 0, 0, w)
    return [[not im.getpixel((x, y)) for x in range(w)] for y in range(16)]


def label(px, c, x, y, w):
    """replace the label cell at (x, y), w x 16, with c, white on red."""
    g = label_glyph(c, w)
    for yy in range(16):
        for xx in range(w):
            px[y + yy][x + xx] = WHITE if g[yy][xx] else RED


def clear(px, x0, y0, x1, y1):
    for y in range(y0, y1):
        for x in range(x0, x1):
            px[y][x] = BLACK


def edits(pack):
    """{kb: pixels} of the pictures redrawn."""
    out = {}
    px, wb, h, end = picture(pack, 187)               # title
    clear(px, 0, 184, 640, 200)
    line(px, '請按空白鍵。', 0, 184)
    line(px, '製作：光榮', 500, 184)
    out[187] = (px, wb, h, end)
    px, wb, h, end = picture(pack, 126)               # ending; the name goes in the gap after 英雄
    clear(px, 0, 184, 37, 200)
    clear(px, 74, 184, 640, 200)
    line(px, '英雄', 0, 184)
    line(px, '終於實現了他的大志。', 74, 184)
    line(px, '請按任意鍵。', 400, 184)
    out[126] = (px, wb, h, end)
    px, wb, h, end = picture(pack, 35)                # province map
    for c, x, y, w in LABELS:
        label(px, c, x, y, w)
    out[35] = (px, wb, h, end)
    return out


# every character on the map's labels: character, left, top, width of the cell of the character it replaces.
# A label is a red plate 16 rows high (司隸's 15, so its cells start a row above) and 31 to 34 wide with two
# characters; the second's cell starts where KOEI's second character does. 并 for 幷: Taiwan's standard
# form, and the one the game's text uses.
LABELS = [
    ('涼', 17, 20, 15), ('州', 32, 20, 16),
    ('代', 121, 20, 16), ('州', 137, 20, 15),
    ('幽', 225, 20, 16), ('州', 241, 20, 15),
    ('并', 129, 45, 16), ('州', 145, 45, 15),
    ('冀', 181, 45, 16), ('州', 197, 45, 15),
    ('青', 272, 47, 17), ('州', 289, 47, 15),
    ('兗', 185, 63, 16), ('州', 201, 63, 15),
    ('司', 127, 68, 17), ('隸', 144, 68, 17),
    ('徐', 249, 70, 16), ('州', 265, 70, 15),
    ('雍', 57, 80, 16), ('州', 73, 80, 15),
    ('豫', 193, 81, 16), ('州', 209, 81, 15),
    ('揚', 201, 112, 16), ('州', 217, 112, 15),
    ('荊', 108, 125, 17), ('州', 125, 125, 15),
    ('益', 33, 130, 16), ('州', 49, 130, 15),
    ('交', 160, 174, 17), ('州', 177, 174, 15),
]


def apply(a, out, preview=None):
    disk = T.disk('san1', a)
    pack = bytearray(disk.read('PACKDATA.DAT'))
    for kb, (px, wb, h, end) in edits(bytes(pack)).items():
        put(pack, kb, px, wb, h, end)
        if preview:
            im = I.pack_picture(bytes(pack), kb * 1024)[0]
            im.resize((im.width * (2 if im.width < 640 else 1), im.height * 2), Image.NEAREST).save(
                os.path.join(preview, f'pack_{kb:03d}.png'))
    disk.write('PACKDATA.DAT', bytes(pack))
    with open(out, 'wb') as f:
        f.write(disk.d)
    print(f'3 pictures redrawn -> {out}')


def test(a):
    pack = bytearray(T.disk('san1', a).read('PACKDATA.DAT'))
    n = 0
    for kb, _ in I.pack_pictures(bytes(pack)):
        px, wb, h, end = picture(bytes(pack), kb)
        put(pack, kb, px, wb, h, end)
        n += 1
    print(f'{n} pictures re-encoded unchanged')


if __name__ == '__main__':
    {'apply': apply, 'test': test}[sys.argv[1]](*sys.argv[2:])
