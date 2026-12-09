"""Batches of MESSAGE.S6 for translators: plan them, hand one out, check it, merge it back.

  plan                 split every translatable record into batches of about 300 messages or 9000
                       Japanese characters, in tier order (tools/data/message_parts.tsv), and write
                       tools/data/message_batches.tsv. Records stay whole.
  status               translated / total per batch
  parts                the inventory table of docs/notes/message-parts.md (Markdown)
  emit <batch> [file]  write the batch for a translator (default work/msg_batches/<batch>.jsonl);
                       tc and notes come from the translations already merged
  check <file>         the rules of tools/build_message.py on every row with a tc
  import <file>        check, then merge every row with a tc into tools/data/message_tc/

A batch file is JSONL, one message per row. The translator fills tc (and notes, waive); every other
field is context and is ignored on import:
  id, scope (kind and what the part is), cap (lines x width), speaker (event messages), jp (the
  Japanese with placeholders), names ({03:65}: what it prints), calls ({p00-r000}: what each choice
  prints, or that it is a 語尾 to drop), called_by (this record is a piece: where it goes),
  terms (專名表 and term decisions found in the Japanese)
emit, then import with no change, then emit again gives the same file.

Usage: python3 -I tools/msg_batch.py <command> [args]   (reads original/San6WPK/MESSAGE.S6)"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
import build_message as bm, codetable, msg

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'original', 'San6WPK', 'MESSAGE.S6')
BATCHES = os.path.join(codetable.DATA, 'message_batches.tsv')
OUT = os.path.join(ROOT, 'work', 'msg_batches')
SPEAKERS = os.path.join(ROOT, 'work', 'jp', 'event_speakers.tsv')
MAX_MESSAGES, MAX_CHARS = 450, 12000  # close a batch inside a part past either
PART_MESSAGES, PART_CHARS = 200, 6000  # close it at the end of a part past either
TAIL = 60  # never leave this few messages of a part for the next batch
SLOT_KINDS = [(range(0x01, 0x0B), '武將'), (range(0x0B, 0x15), '都市'), (range(0x15, 0x1F), '勢力'),
              (range(0x1F, 0x20), '皇帝'), (range(0x29, 0x2C), '寶物'), (range(0x33, 0x34), '將軍號'),
              (range(0x3D, 0x3E), '官爵'), (range(0x47, 0x48), '州'), (range(0x51, 0x52), '地名')]
ATTRS = {'65': '名稱（人是姓名，勢力是君主）', '66': '另一種名稱（人是姓加字，勢力是國號）', 'bf': '字'}


def jp_chars(text):
    return len(bm.SPLIT.sub('', bm.TAG.sub('', text)).replace('\n', ''))


def translatable(jp, table):
    """{record: [message ids]} of the records the scope table translates, with their scope."""
    out = {}
    for key in jp:
        scope = bm.scope_of(key, table)
        if scope['kind'] not in bm.UNTRANSLATED:
            out.setdefault(key[:8], []).append(key)
    return out


def ranges(recs, others):
    """['p13-r000..r046', 'p15-r002'] for a sorted list of record ids; a range may span records
    without text, never a record of others (translatable records of other batches)."""
    out = []
    for rec in recs:
        p, r = rec[:3], int(rec[5:8])
        if out and out[-1][0] == p and not any(f'{p}-r{x:03d}' in others for x in range(out[-1][2] + 1, r)):
            out[-1][2] = r
        else:
            out.append([p, r, r])
    return [f'{p}-r{a:03d}' + (f'..r{b:03d}' if b > a else '') for p, a, b in out]


def plan(jp):
    table = bm.scopes()
    recs = translatable(jp, table)
    order = sorted(recs, key=lambda rec: (bm.scope_of(rec + '-m00', table)['tier'], rec))
    batches, cur = [], None
    for i, rec in enumerate(order):
        tier, n = bm.scope_of(rec + '-m00', table)['tier'], len(recs[rec])
        chars = sum(jp_chars(jp[k][2]) for k in recs[rec])
        new_part = rec[:3] != cur['recs'][-1][:3] if cur else True
        tail = sum(len(recs[r]) for r in order[i:] if r[:3] == rec[:3])
        if cur and (tier != cur['tier']
                    or not new_part and tail > TAIL and (cur['n'] >= MAX_MESSAGES or cur['chars'] >= MAX_CHARS)
                    or new_part and (cur['n'] >= PART_MESSAGES or cur['chars'] >= PART_CHARS)):
            cur = None
        if not cur:
            cur = {'tier': tier, 'recs': [], 'n': 0, 'chars': 0}
            batches.append(cur)
        cur['recs'].append(rec)
        cur['n'] += n
        cur['chars'] += chars
    with open(BATCHES, 'w', encoding='utf-8') as o:
        o.write('batch\ttier\tscope\tmessages\tchars\n')
        for i, b in enumerate(batches, 1):
            scope = ' '.join(ranges(b['recs'], recs))
            o.write(f'B{i:03d}\t{b["tier"]}\t{scope}\t{b["n"]}\t{b["chars"]}\n')
    print(f'{len(batches)} batches, {sum(b["n"] for b in batches)} messages -> {BATCHES}')


def load_batches():
    lines = open(BATCHES, encoding='utf-8').read().splitlines()
    assert lines[0] == 'batch\ttier\tscope\tmessages\tchars', lines[0]
    return {l.split('\t')[0]: l.split('\t') for l in lines[1:]}


def batch_ids(batch, jp):
    """Message ids of a batch, in id order."""
    spans = []
    for s in load_batches()[batch][2].split():
        m = re.fullmatch(r'p(\d\d)-r(\d{3})(?:\.\.r(\d{3}))?', s)
        spans.append((int(m[1]), int(m[2]), int(m[3] or m[2])))
    table = bm.scopes()
    return [k for k in jp if any(p == int(k[1:3]) and a <= int(k[5:8]) <= b for p, a, b in spans)
            and bm.scope_of(k, table)['kind'] not in bm.UNTRANSLATED]


def tsv(path, key=0, value=1):
    rows = [l.split('\t') for l in open(path, encoding='utf-8').read().splitlines()[1:] if l]
    return {r[key]: r[value] for r in rows}


class Info:
    """Context for the rows of a batch."""

    def __init__(self, jp, tc):
        self.jp, self.tc = jp, tc
        self.ctx = bm.Context(jp, tc)
        self.nouns = tsv(os.path.join(codetable.DATA, 'proper_nouns.tsv'))
        self.terms = {jp_: tc_ for jp_, tc_ in self.nouns.items() if len(jp_) >= 2 and jp_ != tc_}
        self.terms.update(tsv(os.path.join(codetable.DATA, 'term_decisions.tsv')))
        self.speakers = {}
        if os.path.exists(SPEAKERS):
            for l in open(SPEAKERS, encoding='utf-8').read().splitlines()[1:]:
                key, kind, who, *_ = l.split('\t')
                self.speakers[key] = '旁白' if kind == 'narration' else self.nouns.get(who, who)
        self.callers = {}
        for key, (_, _, text) in jp.items():
            for c in bm.calls(text):
                self.callers.setdefault(c, []).append(key)

    def name(self, ph):
        slot, _, attr = ph[1:-1].partition(':')
        if not attr:
            return '遊戲算出的數值（年、月等）'
        kind = next((k for r, k in SLOT_KINDS if int(slot, 16) in r), '名稱')
        return f'{kind}的{ATTRS.get(attr, "名稱")}'

    def call(self, rec):
        scope = bm.scope_of(rec + '-m00', self.ctx.scopes)
        choices = '｜'.join(self.ctx.text(k).replace('\n', '⏎') for k in self.ctx.records.get(rec, []))
        if scope['kind'] == 'grammar':
            return f'語尾，中文刪掉這個代入、把意思寫進句子：{choices}'
        return f'依說話者選一個：{choices}'

    def row(self, key):
        jp = self.jp[key][2]
        scope = bm.scope_of(key, self.ctx.scopes)
        chars, nlines = self.ctx.caps[key[:3]]
        out = {'id': key, 'scope': f'{scope["kind"]}：{scope["note"]}', 'cap': f'{nlines}行 x {chars}字'}
        if key in self.speakers:
            out['speaker'] = self.speakers[key]
        out['jp'] = jp
        old = self.tc.get(key, {})
        out.update(tc=old.get('tc', ''), notes=old.get('notes', ''))
        if old.get('waive'):
            out['waive'] = old['waive']
        names = {ph: self.name(ph) for ph in re.findall(r'\{[0-9a-f]{2}(?::[0-9a-f]{2})?\}', jp)}
        if names:
            out['names'] = names
        calls = {f'{{{c}}}': self.call(c) for c in bm.calls(jp)}
        if calls:
            out['calls'] = calls
        by = self.callers.get(key[:8])
        if by:
            out['called_by'] = f'{len(by)} 則訊息代入這一筆，例如 ' + '；'.join(
                f'{k}：{self.jp[k][2].replace(chr(10), "⏎")}' for k in by[:2])
        terms = {j: t for j, t in self.terms.items() if j in jp}
        if terms:
            out['terms'] = terms
        return out


def read_rows(path):
    return [json.loads(l) for l in open(path, encoding='utf-8') if l.strip()]


def check_rows(rows, jp, tc):
    """[(id, problem)] for the rows with a tc, judged with the batch merged over tc."""
    merged = dict(tc)
    for row in rows:
        if row.get('tc'):
            merged[row['id']] = {k: row[k] for k in ('id', 'tc', 'notes', 'waive') if row.get(k)}
    ctx = bm.Context(jp, merged)
    table = ctx.scopes
    out = []
    for row in rows:
        if not row.get('tc'):
            continue
        key = row['id']
        if key not in jp:
            out.append((key, 'id: no such message'))
        elif bm.scope_of(key, table)['kind'] in bm.UNTRANSLATED:
            out.append((key, 'scope: not translated'))
        else:
            out += [(key, p) for p in bm.problems(key, merged[key], ctx)]
    return out, merged


def main(cmd, *args):
    jp = msg.messages(SRC, codetable.gaiji())
    tc = bm.load_tc()
    if cmd == 'plan':
        plan(jp)
    elif cmd == 'parts':
        table, batches = bm.scopes(), load_batches()
        print('| part | 內容 | 訊息 | 日文字數 | 層級 | 批次 |\n|---|---|---|---|---|---|')
        for p in sorted({k[:3] for k in jp}):
            keys = [k for k in jp if k.startswith(p)]
            rows = [row for part, _, _, row in table if part == int(p[1:])]
            tiers = sorted({r['tier'] for r in rows})
            what = '；'.join(f'{r["scope"][4:] + " " if len(r["scope"]) > 3 else ""}{r["note"]}' for r in rows)
            ids = [b for b, row in batches.items() if p in row[2]]
            print(f'| {p} | {what} | {len(keys)} | {sum(jp_chars(jp[k][2]) for k in keys)} | {"、".join(tiers)} '
                  f'| {" ".join(ids) or "不翻"} |')
    elif cmd == 'status':
        for b, row in load_batches().items():
            ids = batch_ids(b, jp)
            print(f'{b}\ttier {row[1]}\t{sum(k in tc for k in ids)}/{len(ids)}\t{row[2]}')
    elif cmd == 'emit':
        path = args[1] if len(args) > 1 else os.path.join(OUT, args[0] + '.jsonl')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        info = Info(jp, tc)
        with open(path, 'w', encoding='utf-8') as o:
            for key in batch_ids(args[0], jp):
                o.write(json.dumps(info.row(key), ensure_ascii=False) + '\n')
        print(path)
    elif cmd in ('check', 'import'):
        bad, merged = check_rows(read_rows(args[0]), jp, tc)
        for key, p in bad:
            print(f'{key}\t{p}')
        print(f'# {len(bad)} problem(s)', file=sys.stderr)
        if bad:
            sys.exit(1)
        if cmd == 'import':
            bm.save_tc(merged)
            print(f'{len(merged) - len(tc)} new, {len(merged)} translated', file=sys.stderr)
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main(*sys.argv[1:])
