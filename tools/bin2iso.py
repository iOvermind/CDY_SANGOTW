"""Convert the MODE1/2352 data track of a raw BIN/CUE dump into a 2048-byte-sector ISO.
Usage: python3 -I tools/bin2iso.py <raw image> <cue> <out.iso>"""
import re, sys

src, cue, out = sys.argv[1:4]
text = open(cue, 'rb').read().decode('big5', 'replace')
# Track 1 ends where track 2's first INDEX begins (mm:ss:ff, 75 frames per second).
m = re.search(r'TRACK 02.*?INDEX 0[01] (\d+):(\d+):(\d+)', text, re.S)
mm, ss, ff = map(int, m.groups())
sectors = (mm * 60 + ss) * 75 + ff
with open(src, 'rb') as f, open(out, 'wb') as o:
    for i in range(sectors):
        raw = f.read(2352)
        if len(raw) < 2352:
            break
        if raw[:12] != b'\x00' + b'\xff' * 10 + b'\x00':
            break  # data track postgap: the rest up to track 2 is not data
        assert raw[15] == 1, f'sector {i} is not MODE1'
        o.write(raw[16:16 + 2048])
print(out, i, 'data sectors of', sectors)
