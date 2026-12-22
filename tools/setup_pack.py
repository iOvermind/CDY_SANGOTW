"""The installer's payload: our own files and one patch per game, appended to the stub in the layout
src/setup/setup.c reads.
    python3 -I tools/setup_pack.py pack <stub.exe> <stage dir> <patch dir> <out.exe>
    python3 -I tools/setup_pack.py unpack <setup.exe> <dir>
pack takes each game folder of <stage dir> (tools/spike.sh's layout). A file that tools/data/derived.tsv
lists is made from the player's own file, so it goes in as that game's patch, <patch dir>/<game>.sgp
(tools/patch_build.py build), never as itself. Every other file must be one of ours (OWN) and goes in as it
is, as "San6WPK/winmm.dll"; anything else stops the build, so no original file slips in. Files at the top
of <stage dir> are skipped. unpack writes each entry to <dir>/<path>.

Layout: entries { u16 path_len; char path[path_len] (UTF-8); u32 size; u8 data[size]; }, then the trailer
{ char magic[8] = "SANGOTW2"; u32 count; u32 first_entry_offset; }. A path with no '/' is a patch,
"<game folder>.sgp"; any other is a file to install, relative to steamapps\\common."""
import os
import re
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TSV = os.path.join(ROOT, 'tools', 'data', 'derived.tsv')
MAGIC = b'SANGOTW2'
OWN = re.compile(r'(winmm\.dll|ddraw\.dll|winspool\.drv|san\dcht\.tbl|san\dzy\.txt|README\.txt)$', re.I)


def derived():
    with open(TSV, encoding='utf-8') as f:
        return {l.split('\t')[0].lower() for l in list(f)[1:] if l.strip()}


def pack(stub, stage, patches, out):
    made = derived()
    entries, bad = [], []
    for game in sorted(os.listdir(stage)):
        if not os.path.isdir(os.path.join(stage, game)):
            continue
        sgp = os.path.join(patches, game + '.sgp')
        if any(p.split('/')[0].lower() == game.lower() for p in made):
            entries.append((game + '.sgp', open(sgp, 'rb').read()))
        for top, dirs, files in os.walk(os.path.join(stage, game)):
            dirs.sort()
            for name in sorted(files):
                path = os.path.join(top, name)
                rel = os.path.relpath(path, stage).replace(os.sep, '/')
                if rel.lower() in made:
                    continue
                if not OWN.match(name):
                    bad.append(rel)
                entries.append((rel, open(path, 'rb').read()))
    if bad:
        sys.exit('not ours and not in tools/data/derived.tsv:\n  ' + '\n  '.join(bad))
    with open(out, 'wb') as o:
        o.write(open(stub, 'rb').read())
        first = o.tell()
        for rel, data in entries:
            r = rel.encode('utf-8')
            o.write(struct.pack('<H', len(r)) + r + struct.pack('<I', len(data)) + data)
        o.write(MAGIC + struct.pack('<II', len(entries), first))
    patches_n = sum('/' not in rel for rel, _ in entries)
    print(f'{out}: {len(entries) - patches_n} files, {patches_n} patches')


def unpack(exe, dest):
    blob = open(exe, 'rb').read()
    magic, count, at = struct.unpack('<8sII', blob[-16:])
    assert magic == MAGIC, 'no payload'
    for _ in range(count):
        n = struct.unpack_from('<H', blob, at)[0]
        rel = blob[at + 2:at + 2 + n].decode('utf-8')
        size = struct.unpack_from('<I', blob, at + 2 + n)[0]
        at += 2 + n + 4
        path = os.path.join(dest, *rel.split('/'))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, 'wb').write(blob[at:at + size])
        at += size
    assert at == len(blob) - 16, 'trailing bytes'
    print(f'{exe}: {count} entries')


if __name__ == '__main__':
    if sys.argv[1:2] == ['pack'] and len(sys.argv) == 6:
        pack(*sys.argv[2:])
    elif sys.argv[1:2] == ['unpack'] and len(sys.argv) == 4:
        unpack(*sys.argv[2:])
    else:
        sys.exit(__doc__)
