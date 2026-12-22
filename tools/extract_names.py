"""Build the officer part of the 專名表 from the scenario files (SNDATAxx.S6).
Each officer record is 650 bytes from 0x17D04: surname, given name, courtesy name, 6 bytes each.
Steam side is Shift-JIS with F0xx gaiji; CD side is Big5. Names are proper nouns, so the CD side
may be read freely. Usage: python3 -I tools/extract_names.py <steam_dir> <cd_dir> <out.tsv>"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import jptable

BASE, STRIDE, COUNT, FIELD = 0x17D04, 650, 550, 6
HERE = os.path.dirname(__file__)
GAIJI = {int(l.split('\t')[0], 16): l.split('\t')[1]
         for l in open(os.path.join(HERE, 'data', 'gaiji.tsv'), encoding='utf-8').read().splitlines()[1:]}

def field(raw):
    return raw.split(b'\0')[0].rstrip(b' ')

def jp(raw):
    out, i = [], 0
    while i < len(raw):
        pair = raw[i:i + 2]
        if pair[0] == 0xF0:
            out.append(GAIJI.get(int.from_bytes(pair, 'big'), '〔%s〕' % pair.hex().upper()))
        else:
            out.append(pair.decode('cp932', 'replace'))
        i += 2
    return ''.join(out)

def tc(raw):
    out, i = [], 0
    while i < len(raw):
        pair = raw[i:i + 2]
        lead = pair[0]
        user_area = 0xFA <= lead or 0x81 <= lead <= 0xA0 or (lead == 0xC6 and pair[1] >= 0xA1) or 0xC7 <= lead <= 0xC8
        out.append('〔%s〕' % pair.hex().upper() if user_area else pair.decode('big5', 'replace'))
        i += 2
    return ''.join(out)

def officers(path, dec):
    d = open(path, 'rb').read()
    for k in range(COUNT):
        p = BASE + k * STRIDE
        yield tuple(dec(field(d[p + j * FIELD:p + (j + 1) * FIELD])) for j in range(3))

if __name__ == '__main__':
    steam, cd, outp = sys.argv[1:4]
    rows = {}
    for name in sorted(os.listdir(steam)):
        if not name.upper().startswith('SNDATA'):
            continue
        q = os.path.join(cd, name.upper())
        if not os.path.exists(q):
            continue
        for k, (a, b) in enumerate(zip(officers(os.path.join(steam, name), jp), officers(q, tc))):
            if a[0]:
                rows.setdefault((a, b), set()).add(name.upper()[6:8])
    jptable.write(outp, 'jp_surname\tjp_given\tjp_courtesy\ttc_surname\ttc_given\ttc_courtesy\tscenarios\n' +
                  ''.join('\t'.join(a + b + (','.join(sorted(sc)),)) + '\n' for (a, b), sc in sorted(rows.items(), key=lambda r: r[0])))
    print(outp, len(rows), 'distinct pairs')
