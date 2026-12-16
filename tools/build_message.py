"""message.s6 in Chinese: the Steam MESSAGE.S6 with every translated message replaced.

Translations live in tools/data/message_tc/pNN.jsonl, one row per message, sorted by id:
  {"id": "p36-r000-m00", "tc": "...", "notes": "...", "waive": ["end-punct"]}
tc is the readable form of tools/msg.py: Chinese text, \\n between lines, and the placeholders of the
Japanese ({03:65}, {p00-r000}, %d ...). A message without a row stays Japanese. Only tc is required.

check() holds every row to these rules:
  placeholders  printf specs (%d %s %u), N[...] tags and raw codes in the Japanese order; slot
                names in any order but all of them; calls may move or be dropped, never added, and a
                call to a p00 grammar piece (語尾, tools/data/message_parts.tsv) must be dropped
  ascii         no ASCII but digits, spaces, placeholders and what the Japanese has
  kana, digits, terms   no kana, no full-width digits, no rejected term (tools/tc_rules.py)
  end-punct     ends in sentence punctuation, unless the scope says no, the message is a piece
                (another record calls it), it ends in a placeholder, or the row waives end-punct
  width         no more lines and no wider line than the part's cap (tools/data/line_caps.tsv), and with
                GAME.balloon (San5) none wider than the balloon where the Japanese fits in it;
                width() counts a name, a raw name print {#02..} or %s/%d as 3, a call as its widest branch, ASCII as 1/2
  scope         no row for a message the scope table leaves untranslated (grammar, reserve)

Usage: python3 -I tools/build_message.py <steam MESSAGE.S6> <out_dir>   writes message.s6, san6cht.tbl
       python3 -I tools/build_message.py --check [<steam MESSAGE.S6>]   rules only
SANGOTW_GAME=san5 checks MESSAGE.S5 with tools/data/san5_message_tc, san5_message_parts.tsv and san5_line_caps.tsv
(tools/games.py); San5's MESSAGE.S5 is written by tools/san5_build.py."""
import json, math, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
import codetable, games, ls11, msg, tc_rules

GAME = games.current()  # SANGOTW_GAME=san5: MESSAGE.S5 (tools/games.py)
TC_DIR = os.path.join(codetable.DATA, GAME.tc_dir)
PARTS = os.path.join(codetable.DATA, GAME.parts)
CAPS = os.path.join(codetable.DATA, GAME.caps)
END_PUNCT = ('。', '！', '？', '」', '』', '…', '）', '〉', '》')
PRINTF = re.compile(r'%[dsu]')
TAG = re.compile(r'N\[[0-9A-Z-]*\]')
SPLIT = re.compile(r'(\{[^{}]*\}|%[dsu])')
UNTRANSLATED = {'grammar', 'reserve'}
# San6 reads MESSAGE.S6 into one 0x8C00-byte buffer (0x465C6A, 0x57DDA0): p00 at 0, always loaded, and the
# part it needs at 0x359D (0x57CB95), the size of the Japanese p00. Unpacking a part is not bounded, so a
# larger one overwrites the heap past the buffer.
# The DLL doubles that buffer (CODE, into exe_tc.h by tools/exe_tc.py; every read is bounded by the size it
# stores), so a part may take what Chinese needs.
BUFFER, P00 = 0x11800, 0x359D
PART = BUFFER - P00
CODE = [(0x65C6B, b'\x00\x8c\x00\x00', BUFFER.to_bytes(4, 'little'))]  # 0x465C6A push 0x8C00


def load_tc(tc_dir=TC_DIR):
    """{id: row} of every translated message."""
    out = {}
    for name in sorted(os.listdir(tc_dir)) if os.path.isdir(tc_dir) else []:
        if not re.fullmatch(r'p\d\d\.jsonl', name):
            continue
        for n, line in enumerate(open(os.path.join(tc_dir, name), encoding='utf-8'), 1):
            row = json.loads(line)
            assert row['id'].startswith(name[:3]) and row['id'] not in out, f'{name}:{n}: {row["id"]}'
            out[row['id']] = row
    return out


def save_tc(rows, tc_dir=TC_DIR):
    """Write {id: row} as one sorted file per part (only parts that have rows)."""
    os.makedirs(tc_dir, exist_ok=True)
    by_part = {}
    for key in sorted(rows):
        by_part.setdefault(key[:3], []).append(rows[key])
    for part, items in by_part.items():
        path = os.path.join(tc_dir, part + '.jsonl')
        with open(path + '.tmp', 'w', encoding='utf-8') as o:
            for row in items:
                o.write(json.dumps({k: row[k] for k in ('id', 'tc', 'notes', 'waive') if row.get(k)},
                                   ensure_ascii=False) + '\n')
        os.replace(path + '.tmp', path)


def texts():
    """The Chinese of every message, in id order, for the 字碼表."""
    return [row['tc'] for _, row in sorted(load_tc().items())]


def scopes(path=PARTS):
    """[(part, first record, last record, row)] in file order; a record range is pNN-rAAA..rBBB."""
    lines = open(path, encoding='utf-8').read().splitlines()
    assert lines[0] == 'scope\tkind\ttier\tend_punct\tnote', lines[0]
    out = []
    for line in lines[1:]:
        scope, kind, tier, end_punct, note = line.split('\t')
        m = re.fullmatch(r'p(\d\d)(?:-r(\d{3})(?:\.\.r(\d{3}))?)?', scope)
        assert m and end_punct in ('yes', 'no'), line
        part, a, b = int(m[1]), int(m[2] or 0), int(m[3] or m[2] or 999)
        out.append((part, a, b, {'scope': scope, 'kind': kind, 'tier': tier, 'end_punct': end_punct == 'yes',
                                 'note': note}))
    return out


def scope_of(key, table):
    """The narrowest scope row that holds message key."""
    p, r = int(key[1:3]), int(key[5:8])
    hits = [(b - a, row) for part, a, b, row in table if part == p and a <= r <= b]
    assert hits, key
    return min(hits, key=lambda h: h[0])[1]


def caps(path=CAPS):
    rows = [l.split('\t') for l in open(path, encoding='utf-8').read().splitlines()[1:]]
    return {p: (int(c), int(n)) for p, c, n in rows}


def box(text):
    """The window a message is drawn in, told by its Japanese line count: 'line' (1-2 lines: prompts and
    reports), 'face' (3 lines: the face dialog), 'tall' (4 or more: descriptions)."""
    n = text.count('\n') + 1
    return 'line' if n <= 2 else 'face' if n == 3 else 'tall'


def cap_key(key, ctx):
    """Which row of the caps table holds key's cap: its part, or with GAME.caps_by_box its narrowest
    scope and box (scope/box), so each kind of window has the cap of the longest Japanese of that kind.
    With GAME.caps_by_scope (San4, whose window goes by part, not by line count) its narrowest scope."""
    if getattr(GAME, 'caps_by_scope', False):
        return scope_of(key, ctx.scopes)['scope']
    if not getattr(GAME, 'caps_by_box', False):
        return key[:3]
    return f"{scope_of(key, ctx.scopes)['scope']}/{box(ctx.jp[key][2])}"


def calls(text):
    return re.findall(r'\{(p\d\d-r\d\d\d)\}', text)


class Context:
    """What check() needs to know about the whole file: the Japanese, the translations, the scopes."""

    def __init__(self, jp, tc):
        self.jp, self.tc, self.scopes, self.caps = jp, tc, scopes(), caps()
        self.records = {}
        for key, (_, _, text) in jp.items():
            self.records.setdefault(key[:8], []).append(key)
        self.called = {c for _, _, text in jp.values() for c in calls(text)}
        self._width = {}

    def text(self, key):
        row = self.tc.get(key)
        return row['tc'] if row else self.jp[key][2]

    def call_width(self, rec, depth=0):
        """The widest line a call to record rec can print."""
        if (rec, depth) not in self._width:
            lines = [l for key in self.records.get(rec, []) for l in self.text(key).split('\n')]
            self._width[rec, depth] = max((width(l, self, depth + 1) for l in lines), default=0) if depth < 4 else 0
        return self._width[rec, depth]


def width(line, ctx=None, depth=0):
    """Display width of one line in full-width cells."""
    w = 0.0
    for piece in SPLIT.split(TAG.sub('', line)):
        if not piece:
            continue
        if piece.startswith('{p') and ctx:
            w += ctx.call_width(piece[1:-1], depth)
        elif piece.startswith('{#02'):  # a name print kept raw (San4 02 ss 30 64: a person's city)
            w += 3
        elif piece.startswith('{#') or (piece.startswith('{p') and not ctx):
            continue
        elif msg.PLACEHOLDER.fullmatch(piece) or PRINTF.fullmatch(piece):
            w += 3
        else:
            w += sum(0.5 if ord(c) < 0x80 else 1 for c in piece)
    return math.ceil(w)


def problems(key, row, ctx):
    """Rule failures of one translated row."""
    tc, jp = row['tc'], ctx.jp[key][2]
    scope = scope_of(key, ctx.scopes)
    out = []
    if scope['kind'] in UNTRANSLATED:
        return [f'scope: {scope["scope"]} is {scope["kind"]}, not translated']
    if getattr(GAME, 'msg', None) == 'msg4' and tc[:1].isascii() and tc[:1].isdigit():  # no lead-in after the head
        head = ctx.jp[key][0]
        if games.msg().split(head + tc[:1].encode())[0] != head:
            out.append('digit: the head ends in a number, so a half-width digit here is read into it; write it full-width')
    bad = [b for b in re.findall(r'\{[^{}]*\}|[{}]', tc) if not msg.PLACEHOLDER.fullmatch(b)]
    if bad:
        out.append(f'placeholder: not a placeholder {bad}')
    for name, pat in (('printf', PRINTF), ('tag', TAG), ('raw', re.compile(r'\{#[0-9a-f]+\}'))):
        if pat.findall(tc) != pat.findall(jp):
            out.append(f'placeholder: {name} {pat.findall(tc)} != Japanese {pat.findall(jp)}')
    slots = re.compile(r'\{[0-9a-f]{2}(?::[0-9a-f]{2})?\}')
    if sorted(slots.findall(tc)) != sorted(slots.findall(jp)):
        out.append(f'placeholder: names {sorted(slots.findall(tc))} != Japanese {sorted(slots.findall(jp))}')
    left = calls(jp)
    for c in calls(tc):
        if c in left:
            left.remove(c)
        else:
            out.append(f'placeholder: call {{{c}}} not in the Japanese (or used more often)')
        if scope_of(c + '-m00', ctx.scopes)['kind'] == 'grammar':
            out.append(f'placeholder: {{{c}}} is a grammar piece; write it into the Chinese and drop it')
    plain = SPLIT.sub('', TAG.sub('', tc))
    allowed = set(SPLIT.sub('', TAG.sub('', jp))) | set('0123456789 \n')
    stray = sorted({c for c in plain if ord(c) < 0x80 and c not in allowed})
    if stray:
        out.append(f'ascii: {stray} (use full-width punctuation)')
    if tc_rules.KANA.search(tc):
        out.append(f'kana: {tc_rules.KANA.findall(tc)}')
    out += tc_rules.problems(tc)
    t = tc.rstrip()
    end_ok = (not scope['end_punct'] or key[:8] in ctx.called or 'end-punct' in row.get('waive', [])
              or t.endswith(END_PUNCT) or re.search(r'(\{[^{}]*\}|%[dsu])$', t))
    if not end_ok:
        out.append(f'end-punct: ends in {tc.rstrip()[-6:]!r}')
    chars, nlines = ctx.caps[cap_key(key, ctx)]
    balloon = getattr(GAME, 'balloon', None)
    if balloon and max(width(l, ctx) for l in ctx.jp[key][2].split('\n')) <= balloon:
        chars = min(chars, balloon)
    lines = tc.split('\n')
    widest = max(width(l, ctx) for l in lines)
    if len(lines) > nlines or widest > chars:
        out.append(f'width: {len(lines)} lines, widest {widest} (cap {nlines} x {chars})')
    return out


def check(jp, tc):
    """[(id, problem)] over every translated row."""
    ctx = Context(jp, tc)
    out = [(key, 'id: no such message in ' + os.path.basename(GAME.src)) for key in tc if key not in jp]
    for key, row in sorted(tc.items()):
        if key in jp:
            out += [(key, p) for p in problems(key, row, ctx)]
    return out


def build(src, out_dir):
    assert GAME.name == 'san6', 'San5 builds its MESSAGE.S5 in tools/san5_build.py'
    table = codetable.table()
    enc = codetable.encoder(table)
    jp = msg.messages(src, codetable.gaiji())
    tc = load_tc()
    bad = check(jp, tc)
    if bad:
        sys.exit('\n'.join(f'{k}\t{p}' for k, p in bad))
    data = open(src, 'rb').read()
    parts = list(ls11.unpack(data))
    for p, part in enumerate(parts):
        recs = msg.records(part)
        for r, rec in enumerate(recs):
            segs = rec.split(msg.END)
            for m, seg in enumerate(segs):
                row = tc.get(f'p{p:02d}-r{r:03d}-m{m:02d}')
                if row:
                    segs[m] = msg.split(seg)[0] + msg.encode(row['tc'], enc)
            recs[r] = msg.END.join(segs)
        parts[p] = msg.join(recs)
    over = [f'p{k:02d} {len(part)} bytes' for k, part in enumerate(parts) if len(part) > (PART if k else P00)]
    assert not over, f'parts too large (p00 holds {P00}, the others {PART}): ' + ', '.join(over)
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, 'message.s6')
    open(path, 'wb').write(ls11.pack(parts, data[0x10:0x110]))
    codetable.write(table, os.path.join(out_dir, 'san6cht.tbl'))
    assert list(ls11.unpack(open(path, 'rb').read())) == parts
    back = msg.messages(path, table)  # what the DLL will draw: our Chinese, and the Japanese elsewhere
    assert set(back) == set(jp) and all(back[k][2] == tc[k]['tc'] for k in tc), 'round trip'
    assert all(back[k][:2] == jp[k][:2] for k in jp if k not in tc), 'untranslated message changed'
    print(f'{len(tc)} of {len(jp)} messages in Chinese; {codetable.stats(table)}', file=sys.stderr)


if __name__ == '__main__':
    if sys.argv[1] == '--check':
        bad = check(games.msg().messages(sys.argv[2] if len(sys.argv) > 2 else GAME.src, GAME.gaiji()), load_tc())
        print('\n'.join(f'{k}\t{p}' for k, p in bad))
        print(f'# {len(bad)} problem(s)', file=sys.stderr)
        sys.exit(1 if bad else 0)
    build(*sys.argv[1:3])
