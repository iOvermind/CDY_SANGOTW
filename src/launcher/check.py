"""Check a built proxy winspool.drv against the launcher, beyond the text that tools/check_rsrc.py checks:
- it is a 32-bit DLL that imports only system DLLs and the UCRT API sets that Windows 10 ships (the game's
  winmm.dll proxy has the same), no libgcc or other DLL that the game folder lacks;
- it exports every name of libwinspool.a (forwards.S) and every winspool function the launcher and the
  game import;
- it carries no bitmap: each Chinese button bitmap and the background 200 (logo subtitle) is a file
  <name>.bmp in the bitmap folder, a BITMAPFILEHEADER and then the exe's resource size with the exe's
  BITMAPINFOHEADER, and different pixels; LINKMG (my GAMECITY) and the other bitmaps are left to the exe.
Usage: python3 -I check.py <San6WPK_Launcher.exe> <San6WPK.exe> <winspool.drv> <winspool.def> <bmp dir> [keep]
       (keep: the background 200 is left to the exe, as for San1 and San2)"""
import os, re, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'tools'))
import rsrc
from launcher_bitmaps import BACKGROUND, LABELS, STATES

SYSTEM = {'kernel32.dll', 'user32.dll', 'msvcrt.dll', 'gdi32.dll', 'advapi32.dll'}


def main(launcher, game, dll, deffile, folder, background='title'):
    exe, ours = rsrc.open_image(launcher), rsrc.open_image(dll)
    errors = []
    machine = struct.unpack_from('<H', ours.d, struct.unpack_from('<I', ours.d, 0x3c)[0] + 4)[0]
    if machine != 0x14c:
        errors.append(f'machine {machine:#x}, not i386')
    deps = {d.lower() for d in ours.imports()}
    errors += [f'imports {d}, not a system DLL' for d in deps - SYSTEM if not d.startswith('api-ms-win-crt-')]

    exported = {n for n, _ in ours.exports() if n}
    want = set(re.findall(r'^    (\w+) = fw_', open(deffile).read(), re.M))
    for path in (launcher, game):
        want |= {n for d, names in rsrc.open_image(path).imports().items() if d.lower() == 'winspool.drv'
                 for n in names}
    errors += [f'export {n} missing' for n in sorted(want - exported)]

    bms = {n: b for t, n, _, b in exe.resources() if t == 2}
    errors += [f'bitmap {n} is in the DLL' for t, n, _, _ in ours.resources() if t == 2]
    expect = {name + s for name in LABELS for s in STATES} | ({BACKGROUND} if background != 'keep' else set())
    files = {f[:-4] for f in os.listdir(folder) if f.endswith('.bmp')}
    mine = {}
    for res in sorted(expect, key=str):
        path = os.path.join(folder, f'{res}.bmp')
        if not os.path.exists(path):
            errors.append(f'{path} missing')
            continue
        f = open(path, 'rb').read()
        b = mine[res] = f[14:]
        if f[:2] != b'BM' or struct.unpack_from('<I', f, 2)[0] != len(f):
            errors.append(f'{path}: no BITMAPFILEHEADER')
        elif len(b) != len(bms[res]) or b[:40] != bms[res][:40]:
            errors.append(f'bitmap {res}: header or size differs from the exe')
        elif b == bms[res]:
            errors.append(f'bitmap {res}: same pixels as the exe')
    errors += [f'{folder}/{n}.bmp should not be there' for n in files - {str(e) for e in expect}]

    print(f'{len(exported)} exports ({len(want)} required), {len(mine)} bitmap files, imports: {" ".join(sorted(deps))}')
    if errors:
        sys.exit('\n'.join(errors) + f'\n{len(errors)} problems')
    print('ok')


if __name__ == '__main__':
    main(*sys.argv[1:])
