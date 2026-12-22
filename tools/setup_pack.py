"""Append a stage folder to the installer stub, in the layout src/setup/setup.c reads.
    python3 -I tools/setup_pack.py <stub.exe> <stage dir> <out.exe>
Every file under <stage dir>/<game folder>/ goes in, as "San6WPK/message.s6"; files at the top are skipped."""
import os
import struct
import sys

stub, stage, out = sys.argv[1:]
with open(out, "wb") as o:
    o.write(open(stub, "rb").read())
    first, count = o.tell(), 0
    for top, dirs, files in os.walk(stage):
        dirs.sort()
        if top == stage:
            continue
        for name in sorted(files):
            path = os.path.join(top, name)
            rel = os.path.relpath(path, stage).replace(os.sep, "/").encode("utf-8")
            data = open(path, "rb").read()
            o.write(struct.pack("<H", len(rel)) + rel + struct.pack("<I", len(data)) + data)
            count += 1
    o.write(b"SANGOTW1" + struct.pack("<II", count, first))
print(f"{out}: {count} files")
