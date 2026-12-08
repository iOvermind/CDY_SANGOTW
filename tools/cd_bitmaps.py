"""Take the toolbar bitmaps from the 繁中光碟版 exe, which already carry the official Chinese labels, and
emit them as resources for the proxy DLL. The CD's bitmaps have the same ids, sizes and toolbar layouts as
the Steam exe's (checked here), so the DLL can serve them in place of the Japanese ones.
Usage: python3 -I tools/cd_bitmaps.py <CD SAN6.EXE> <steam dump> <out dir>   writes <out>/bitmaps.rc"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(__file__))
import rsrc

TOOLBARS = (125, 146, 147, 148, 151, 170, 175, 215, 291, 293, 375)  # RT_TOOLBAR ids; each has a same-id bitmap
RT_BITMAP, RT_TOOLBAR = 2, 241

def table(pe):
    return {(t, n): b for t, n, _, b in pe.resources() if t in (RT_BITMAP, RT_TOOLBAR)}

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
open(os.path.join(out, 'bitmaps.rc'), 'w').write('LANGUAGE 0x04, 0x01\n' + '\n'.join(lines) + '\n')
print(len(lines), 'toolbar bitmaps from the CD')
