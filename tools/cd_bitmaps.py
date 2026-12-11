"""Take the toolbar bitmaps from the 繁中光碟版 exe, which already carry the official Chinese labels, and
emit them as resources for the proxy DLL. The CD's bitmaps have the same ids, sizes and toolbar layouts as
the Steam exe's (checked here), so the DLL can serve them in place of the Japanese ones.
Usage: python3 -I tools/cd_bitmaps.py <CD SAN6.EXE> <steam dump> <out dir>   writes <out>/bitmaps.rc"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(__file__))
import rsrc

TOOLBARS = (125, 146, 147, 148, 151, 170, 175, 215, 291, 293, 375)  # RT_TOOLBAR ids; each has a same-id bitmap
RT_BITMAP, RT_TOOLBAR = 2, 241
RT_ICON, RT_GROUP_ICON = 3, 14
# The 新規/変更/削除/血縁 buttons of 登録武将 and 登録アイテム are icons (LoadIconA); the CD's read 新增 變更 刪除 血緣.
ICONS = (299, 300, 304, 324)

def table(pe):
    return {(t, n): b for t, n, _, b in pe.resources() if t in (RT_BITMAP, RT_TOOLBAR, RT_ICON, RT_GROUP_ICON)}

def dims(b):
    return struct.unpack_from('<iiHH', b, 4)

cd_exe, dump, out = sys.argv[1:4]
cd = table(rsrc.PE(open(cd_exe, 'rb').read(), False))
steam = table(rsrc.PE(open(dump, 'rb').read(), True))
os.makedirs(out, exist_ok=True)
lines = []
for n in TOOLBARS:
    assert cd[(RT_TOOLBAR, n)] == steam[(RT_TOOLBAR, n)], f'toolbar {n} layout differs'
    b = cd[(RT_BITMAP, n)]
    assert dims(b) == dims(steam[(RT_BITMAP, n)]), f'bitmap {n} size differs'
    hdr, = struct.unpack_from('<I', b, 0)
    bpp = struct.unpack_from('<H', b, 14)[0]
    colors = struct.unpack_from('<I', b, 32)[0] or (1 << bpp if bpp <= 8 else 0)
    off = 14 + hdr + 4 * colors
    path = os.path.join(out, f'tb{n}.bmp')
    open(path, 'wb').write(b'BM' + struct.pack('<IHHI', 14 + len(b), 0, 0, off) + b)
    lines.append(f'{n} BITMAP "tb{n}.bmp"')
def images(group, res):
    """[(width, height, colors, planes, bits, icon bytes)] of an icon group."""
    n, = struct.unpack_from('<H', group, 4)
    out = []
    for k in range(n):
        w, h, cc, _, pl, bc, _, iid = struct.unpack_from('<BBBBHHIH', group, 6 + 14 * k)
        out.append((w, h, cc, pl, bc, res[(RT_ICON, iid)]))
    return out

for n in ICONS:
    ims, old = images(cd[(RT_GROUP_ICON, n)], cd), images(steam[(RT_GROUP_ICON, n)], steam)
    assert [i[:5] for i in ims] == [i[:5] for i in old], f'icon {n} formats differ'
    at, head, body = 6 + 16 * len(ims), struct.pack('<HHH', 0, 1, len(ims)), b''
    for w, h, cc, pl, bc, b in ims:
        head += struct.pack('<BBBBHHII', w, h, cc, 0, pl, bc, len(b), at + len(body))
        body += b
    open(os.path.join(out, f'icon{n}.ico'), 'wb').write(head + body)
    lines.append(f'{n} ICON "icon{n}.ico"')
open(os.path.join(out, 'bitmaps.rc'), 'w').write('LANGUAGE 0x04, 0x01\n' + '\n'.join(lines) + '\n')
print(len(lines), 'toolbar bitmaps and button icons from the CD')
