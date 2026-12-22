"""San5 spike 1: a MESSAGE.S5 with a few test lines in Chinese, the 字碼表 that draws them, and the exe
strings the DLL rewrites in memory. It proves that Chinese reaches the screen through the proxy
winmm.dll before any real translation starts.

The test characters are pinned to the first and last code of each custom range (tools/codetable5.py),
so one screenshot shows whether every range draws. Every other character is cp932.

Checks, all asserted before anything is written:
  - each replaced message renders back to its test line with the table
  - a menu or scenario line keeps the screen width of the Japanese (a single-byte kana counts as 2 cells,
    its voicing mark as none: the engine draws them as one full-width kana)
  - a changed part is no larger than the Japanese one (the game may load parts into fixed buffers)
  - every other record and every other part is byte-for-byte the original, and the untouched parts keep
    their original compressed bytes in the new file

Usage: python3 -I tools/san5_spike.py <steam MESSAGE.S5> <out_dir>
       writes out_dir/MESSAGE.S5, out_dir/san5cht.tbl, out_dir/exe_tc5.h"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import codetable5, exe_tc, ls11, msg

# Characters outside cp932, one at each end of each custom range.
PINS = {
    0x8540: '啟', 0x86FC: '說',  # 85 40 - 86 FC
    0xEAA5: '錄', 0xEAFC: '黃',  # EA A5 - EA FC
    0xEB40: '擊', 0xEB9E: '戶',  # EB 40 - EB 9E
    0xEC9F: '溫', 0xECFC: '嗎',  # EC 9F - EC FC
    0xEF40: '歲', 0xEFFC: '檔',  # EF 40 - EF FC
}

# (message id, test line, keep the width of the Japanese)
MESSAGES = [
    # title menu: 新しくゲームを始める / データをロードする / 武将データを登録する
    ('p13-r006-m00', ' ' * 10 + '開啟新遊戲' + ' ' * 10, True),
    ('p13-r007-m00', ' ' * 11 + '讀取存檔' + ' ' * 11, True),
    ('p13-r008-m00', ' ' * 9 + '登錄武將資料' + ' ' * 9, True),
    # scenario list: 184年 １月 黄巾の乱 / 189年 12月 洛陽炎上
    ('p13-r020-m00', '184年 １月 黃巾之亂   ', True),
    ('p13-r021-m00', '189年 12月 火燒洛陽   ', True),
    # それでは／ゲームスタートです: every pinned code, then plain kanji, ASCII and digits
    ('p13-r034-m00', '啟說錄黃擊戶溫嗎歲檔\n遊戲開始！ABC xyz 0123', False),
    # {01:c8}様、今月の命令を終了しますか？ (ending the month's commands): a name slot
    ('p18-r001-m00', '{01:c8}大人，結束本月命令嗎？', False),
]

# (address, Japanese, test text): .rdata strings drawn by the game's text engine
EXE = [
    (0x4AC1D8, 'モード\nレベル\n登録武将\n', '模　式\n難易度\n登錄武將\n'),  # game settings labels
    (0x4ADF08, '選択君主 ０人', '已選君主 ０人'),                            # ruler selection
]
IMAGE_BASE = 0x400000


def cells(body):
    """Screen width of the literal text in a message body, in half-width cells."""
    n = 0
    for kind, code in msg.tokens(body):
        if kind != 'lit':
            continue
        data, i = code[2:], 0
        while i < len(data):
            b = data[i]
            if b == 0x1B:
                i += 2
            elif msg.lead(b):
                n, i = n + 2, i + 2
            elif b in (0xDE, 0xDF) and i and 0xA6 <= data[i - 1] <= 0xDD:
                i += 1  # a voicing mark joins the kana before it
            else:
                n, i = n + (2 if 0xA1 <= b <= 0xDF else 1), i + 1
    return n


def table():
    return codetable5.build([tc for _, tc, _ in MESSAGES] + [tc for _, _, tc in EXE], PINS)


def edit(recs, table):
    """{(part, record): new record bytes}."""
    enc = codetable5.encoder(table)
    out = {}
    for key, tc, same_width in MESSAGES:
        p, r, m = int(key[1:3]), int(key[5:8]), int(key[10:12])
        segs = (out.get((p, r)) or recs[p][r]).split(msg.END)
        head, body = msg.split(segs[m])
        new = msg.encode(tc, enc)
        assert msg.render(new, table) == tc, (key, msg.render(new, table))
        if same_width:
            assert cells(new) == cells(body), f'{key}: {cells(new)} cells, Japanese {cells(body)}'
        segs[m] = head + new
        out[(p, r)] = msg.END.join(segs)
    return out


def pack_keep(data, parts, changed):
    """LS11 bytes of parts, reusing the original compressed blob of every part not in changed."""
    dic = data[0x10:0x110]
    old = [data[off:off + csize] for csize, _, off in ls11.entries(data)]
    blobs = []
    for k, p in enumerate(parts):
        if k not in changed:
            blobs.append(old[k])
            continue
        b = ls11.encode(p, dic)
        assert ls11.decode(b, len(p), dic) == p
        blobs.append(b if len(b) < len(p) else p)
    head = bytearray()
    off = 0x110 + 12 * len(parts) + 4
    for p, b in zip(parts, blobs):
        head += len(b).to_bytes(4, 'big') + len(p).to_bytes(4, 'big') + off.to_bytes(4, 'big')
        off += len(b)
    return data[:0x110] + bytes(head) + bytes(4) + b''.join(blobs)


def verify(src, new, changed, table):
    """Assert the rules of the module docstring on the new file."""
    a, b = list(ls11.unpack(src)), list(ls11.unpack(new))
    assert len(a) == len(b) and src[:0x110] == new[:0x110]
    ea, eb = list(ls11.entries(src)), list(ls11.entries(new))
    parts_changed = {p for p, _ in changed}
    for k in range(len(a)):
        if k not in parts_changed:
            assert a[k] == b[k], f'part {k} differs'
            assert src[ea[k][2]:ea[k][2] + ea[k][0]] == new[eb[k][2]:eb[k][2] + eb[k][0]], f'part {k} blob'
            continue
        assert len(b[k]) <= len(a[k]), f'part {k} grew from {len(a[k])} to {len(b[k])} bytes'
        ra, rb = msg.records(a[k]), msg.records(b[k])
        assert len(ra) == len(rb)
        for r in range(len(ra)):
            assert (ra[r] == rb[r]) != ((k, r) in changed), f'p{k:02d}-r{r:03d}'
    texts = {}
    for key, tc, _ in MESSAGES:
        p, r, m = int(key[1:3]), int(key[5:8]), int(key[10:12])
        texts[key] = msg.render(msg.split(msg.records(b[p])[r].split(msg.END)[m])[1], table)
        assert texts[key] == tc, key
    return sum(len(msg.records(x)) for x in a), len(a) - len(parts_changed)


def c_bytes(b):
    return '"' + ''.join(f'\\{x:03o}' for x in b) + '"'


def exe_header(table):
    enc = codetable5.encoder(table)
    lines = ['/* generated by tools/san5_spike.py: .rdata strings rewritten in memory */']
    lines.append('static const ExeString g_exe_strings[] = {')
    for va, jp, tc in EXE:
        j, t = jp.encode('cp932'), enc(tc)
        assert len(t) <= len(j), (hex(va), len(t), len(j))
        lines.append(f'    {{0x{va - IMAGE_BASE:06X}, {len(j) + 1}, {exe_tc.c_digest(j)}, {c_bytes(t)}}},')
    lines.append('};')
    return '\n'.join(lines) + '\n'


def main(src_path, out_dir):
    src = open(src_path, 'rb').read()
    recs = [msg.records(p) for p in ls11.unpack(src)]
    t = table()
    changed = edit(recs, t)
    for (p, r), rec in changed.items():
        recs[p][r] = rec
    parts = [msg.join(rs) for rs in recs]
    new = pack_keep(src, parts, {p for p, _ in changed})
    n_recs, kept = verify(src, new, set(changed), t)
    os.makedirs(out_dir, exist_ok=True)
    open(os.path.join(out_dir, 'MESSAGE.S5'), 'wb').write(new)
    codetable5.write(t, os.path.join(out_dir, 'san5cht.tbl'))
    open(os.path.join(out_dir, 'exe_tc5.h'), 'w').write(exe_header(t))
    print(f'{len(MESSAGES)} messages in {len(changed)} records replaced; {n_recs - len(changed)} records and '
          f'{kept} of {len(recs)} parts byte-for-byte original; {len(t)} table entries; '
          f'{len(src)} -> {len(new)} bytes', file=sys.stderr)


if __name__ == '__main__':
    main(*sys.argv[1:3])
