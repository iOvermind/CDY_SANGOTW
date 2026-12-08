"""Extract the readable text of every message in a San6 MESSAGE.S6 as JSONL.
Ids are p<part>-r<record>-m<message>, the same on the Steam and CD sides.
Usage: python3 -I tools/extract_msg.py <MESSAGE.S6> sjis|big5 <out.jsonl>"""
import json, os, sys, unicodedata
sys.path.insert(0, os.path.dirname(__file__))
import msg

END = b'\x05\x05\x05'
GAIJI = {int(l.split('\t')[0], 16): l.split('\t')[1]
         for l in open(os.path.join(os.path.dirname(__file__), 'data', 'gaiji.tsv'), encoding='utf-8').read().splitlines()[1:]}

def sjis_char(r, i):
    b = r[i]
    if (0x81 <= b <= 0x9f or 0xe0 <= b <= 0xef) and i + 1 < len(r) and 0x40 <= r[i + 1] <= 0xfc and r[i + 1] != 0x7f:
        try:
            return r[i:i + 2].decode('cp932'), 2
        except UnicodeDecodeError:
            return None, 1
    if b == 0xf0 and i + 1 < len(r) and 0x40 <= r[i + 1] <= 0xfc:  # gaiji (EUDC); unknown codes stay visible as 〔F0xx〕
        code = (b << 8) | r[i + 1]
        return GAIJI.get(code, '〔%04X〕' % code), 2
    if 0xa1 <= b <= 0xdf:  # the engine draws these single bytes as hiragana
        k = unicodedata.normalize('NFKC', bytes([b]).decode('cp932'))
        return ''.join(chr(ord(ch) - 0x60) if 'ァ' <= ch <= 'ヶ' else ch for ch in k), 1
    return None, 1

def big5_char(r, i):
    b = r[i]
    if 0xa1 <= b <= 0xf9 and i + 1 < len(r) and (0x40 <= r[i + 1] <= 0x7e or 0xa1 <= r[i + 1] <= 0xfe):
        try:
            return r[i:i + 2].decode('big5hkscs'), 2
        except UnicodeDecodeError:
            return None, 1
    return None, 1

def text_of(m, char):
    out, i = [], 0
    while i < len(m):
        if m[i] == 0x0a:
            out.append('\n'); i += 1; continue
        if m[i] == 0x02 and i + 2 < len(m) and m[i + 2] == 0x65:
            out.append('{%02x}' % m[i + 1]); i += 3; continue
        ch, n = char(m, i)
        if ch is not None:
            out.append(ch)
        i += n
    s = ''.join(out).strip('\n')
    return s if any(not c.isspace() and c not in '{}' for c in s) else ''

def fix_kana_dakuten(s):
    # "か" + "゛" (from half-width ﾞ) -> "が"
    return unicodedata.normalize('NFC', s.replace('゛', '゙').replace('゜', '゚'))

if __name__ == '__main__':
    path, enc, outp = sys.argv[1:4]
    char = sjis_char if enc == 'sjis' else big5_char
    n = 0
    with open(outp, 'w', encoding='utf-8') as o:
        for k, part in enumerate(msg.load(path)):
            for j, rec in enumerate(part):
                for m_i, m in enumerate(rec.split(END)):
                    t = text_of(m, char)
                    if enc == 'sjis':
                        t = fix_kana_dakuten(t)
                    if t:
                        o.write(json.dumps({'id': f'p{k:02d}-r{j:03d}-m{m_i:02d}', 'text': t}, ensure_ascii=False) + '\n'); n += 1
    print(outp, n, 'messages')
