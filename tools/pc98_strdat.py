"""San1 (PC-98 三國志) province descriptions: STRING.DAT, 15 Shift-JIS texts of up to 512 bytes from 0x400,
lines ended by \\n, a paragraph opening with two spaces. The box shows 18 columns but its border covers part
of the 18th, which the original's narrow kana hid: lines here are 17 columns.

  python tools/pc98_strdat.py apply DISK_A TSV OUT

TSV columns: index, province, tc (paragraphs separated by \\n). The paragraphs are wrapped to COLUMNS
here, no line opening with closing punctuation; a text may have no more lines than the original. Characters
Shift-JIS lacks get codes from tools/data/san1_codes.tsv (pc98_text.py). The original's KOEI characters
(SJIS EB9F on: 冀兗幷廬渤彭淮襄, USKCG.SYS) are not used."""
import csv, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import pc98_text as T

FIRST, SIZE, COUNT, COLUMNS = 0x400, 512, 15, 17
NO_START = set('，。、；：）」』？！')


def wrap(paragraph):
    """lines of at most COLUMNS full-width columns, the first indented by two half-width spaces."""
    lines, line, width = [], '  ', 1
    for c in paragraph:
        if width == COLUMNS:
            if c in NO_START:          # carry the line's last character down with it
                lines.append(line[:-1])
                line, width = line[-1], 1
            else:
                lines.append(line)
                line, width = '', 0
        line += c
        width += 1
    return lines + [line]


def apply(a, tsv, out):
    disk = T.disk('san1', a)
    body = bytearray(disk.read('STRING.DAT'))
    codes = T.load_codes('san1')
    with open(tsv, encoding='utf-8') as f:
        rows = list(csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE))
    assert len(rows) == COUNT
    for r in rows:
        o = FIRST + SIZE * int(r['index'])
        old_lines = bytes(body[o:o + SIZE]).split(b'\0')[0].count(b'\n') + 1
        lines = [l for p in r['tc'].split('\\n') for l in wrap(p)]
        assert len(lines) <= old_lines, f"{r['province']}: {len(lines)} lines, the original has {old_lines}"
        new = b'\n'.join(T.encode('san1', l, codes) for l in lines)
        assert len(new) < SIZE, f"{r['province']}: {len(new)} bytes"
        body[o:o + SIZE] = new + bytes(SIZE - len(new))
    disk.write('STRING.DAT', bytes(body))
    T.save_codes('san1', codes)
    with open(out, 'wb') as f:
        f.write(disk.d)
    print(f'{len(rows)} province texts, {len(codes)} own codes -> {out}')


if __name__ == '__main__':
    assert sys.argv[1] == 'apply'
    apply(*sys.argv[2:])
