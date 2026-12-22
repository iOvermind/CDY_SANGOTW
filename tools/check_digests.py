"""Check every digest a DLL build carries against the original files it stands for (src/dll/digest.h).

  python3 -I tools/check_digests.py header <exe_tc.h> <dump.bin>
      each string {rva, slot, length, digest, tc} and relocated string: the dump's bytes at rva, length
      long, have the digest and a NUL after them; each copy site: the bytes from start to end have it.
  python3 -I tools/check_digests.py ui <san98cht.c> <exe>...
      each label of g_ui {length, digest, tc}: some text of the exes (UTF-16LE, or Shift-JIS) of that many
      characters has the digest of its UTF-16LE bytes.
  python3 -I tools/check_digests.py labels <san98cht.c> <exe>...
      prints the exes' Japanese of each g_ui label, one a line (tools/scan_jp.py EXTRA).
  python3 -I tools/check_digests.py digest <text>
      the {length, digest} of a label for g_ui.
Prints what it checked; exits 1 on the first set with a digest that matches nothing."""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from exe_tc import fnv1a

NUM = r'(-?0x[0-9a-fA-F]+|-?\d+)'
STR = r'"((?:[^"\\]|\\.)*)"'


def c_string(s):
    return bytes(int(h, 16) for h in re.findall(r'\\x([0-9a-f]{2})', s))


def array(text, name):
    m = re.search(r'\b' + name + r'\[\] = \{\n(.*?)\n\};', text, re.S)
    return [line.strip() for line in m.group(1).split('\n')] if m else []


def header(path, dump):
    text, image = open(path).read(), open(dump, 'rb').read()
    bad, n = [], 0
    for kind, pattern in (('g_exe_strings', rf'\{{{NUM}, {NUM}, {NUM}, {NUM}, {STR}\}},'),
                          ('g_exe_relocs', rf'\{{{NUM}, {NUM}, {NUM}, {NUM}, {NUM}, {STR}\}},')):
        for line in array(text, kind):
            if line == '{0}':
                continue
            m = re.fullmatch(pattern, line)
            if not m:
                sys.exit(f'{path}: {kind}: cannot read {line!r}')
            g = m.groups()
            rva, size, digest = int(g[0], 0), int(g[-3], 0), int(g[-2], 0)
            n += 1
            if fnv1a(image[rva:rva + size]) != digest or image[rva + size] != 0:
                bad.append(f'{kind} {rva:06X}: the dump\'s {size} bytes do not have digest {digest:08X}')
    copies = 0
    for line in array(text, 'g_copy_sites'):
        if line == '{0}':
            continue
        m = re.fullmatch(rf'\{{{NUM}, {NUM}, {NUM}, {NUM}, {NUM}, {NUM}, {NUM}, {NUM}, {STR}, {NUM}, {STR}\}},', line)
        if not m:
            sys.exit(f'{path}: g_copy_sites: cannot read {line!r}')
        start, end, digest = int(m.group(1), 0), int(m.group(2), 0), int(m.group(10), 0)
        copies += 1
        if fnv1a(image[start:end]) != digest:
            bad.append(f'copy site {start:06X}: the dump\'s bytes to {end:06X} do not have digest {digest:08X}')
    print(f'{path}: {n} strings and {copies} copy sites checked against {dump}, {len(bad)} wrong')
    return bad


def texts(path):
    """The runs of text in an exe: UTF-16LE (either alignment) and Shift-JIS."""
    data = open(path, 'rb').read()
    out = []
    for k in (0, 1):
        out += re.findall(r'[ -~ -⁯※　-鿿＀-￯]{2,}',
                          data[k:len(data) - (len(data) - k) % 2].decode('utf-16-le', 'replace'))
    for run in re.findall(rb'(?:[\x81-\x9f\xe0-\xfc][\x40-\x7e\x80-\xfc]|[\x20-\x7e])+', data):
        out.append(run.decode('cp932', 'ignore'))
    return out


def ui(source, exes, show=False):
    m = re.search(r'g_ui\[\] = \{\n(.*?)\n\};', open(source, encoding='utf-8').read(), re.S)
    labels = [(int(a, 0), int(b, 0)) for a, b in re.findall(rf'\{{{NUM}, {NUM}, L"', m.group(1))]
    runs = [t for e in exes for t in texts(e)]
    want = {n for n, _ in labels}
    seen = {}
    for t in runs:
        for n in want:
            for i in range(len(t) - n + 1):
                seen.setdefault((n, fnv1a(t[i:i + n].encode('utf-16-le'))), t[i:i + n])
    bad = [f'g_ui label of {n} characters, digest {d:08X}: in none of {", ".join(exes)}'
           for n, d in labels if (n, d) not in seen]
    if show:
        print('\n'.join(seen[k] for k in labels if k in seen))
    else:
        print(f'{source}: {len(labels)} labels checked against {", ".join(exes)}, {len(bad)} wrong')
    return bad


def main(cmd, *args):
    if cmd == 'digest':
        text = args[0]
        print(f'{{{len(text)}, 0x{fnv1a(text.encode("utf-16-le")):08x}, L"..."}}')
        return 0
    bad = header(*args) if cmd == 'header' else ui(args[0], args[1:], cmd == 'labels')
    if bad:
        print('\n'.join(bad[:20]), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:]))
