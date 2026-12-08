"""Render the trial comparison page: Japanese | official TC (CD) | trial TC | difference.
Usage: python3 -I tools/compare_page.py <source.jsonl> <official.jsonl> <translation.jsonl> [judgement.jsonl] <out.html>
judgement.jsonl lines: {"id", "tag": same|wording|meaning|tone, "why"} (optional)."""
import difflib, html, json, sys

def load(p, key='text'):
    return {x['id']: x for x in map(json.loads, open(p, encoding='utf-8'))}

args = sys.argv[1:]
out = args.pop()
findings = ''
if '--findings' in args:
    k = args.index('--findings'); findings = open(args[k + 1], encoding='utf-8').read(); del args[k:k + 2]
src, off, tr = load(args[0]), load(args[1]), load(args[2])
judge = load(args[3]) if len(args) > 3 else {}
NOTES_ZH = {}
if '--notes' in args:
    k = args.index('--notes'); NOTES_ZH = json.load(open(args[k + 1], encoding='utf-8')); del args[k:k + 2]
TAGS = {'same': '幾乎相同', 'wording': '用詞不同', 'meaning': '意思不同', 'tone': '語氣不同'}
KINDS = {'dialogue': '事件對話', 'short': '短句', 'description': '列傳說明'}

def esc(s):
    return html.escape(s).replace('\n', '<br>')

def diff(a, b):
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    left, right = [], []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == 'equal':
            left.append(esc(a[i1:i2])); right.append(esc(b[j1:j2]))
        else:
            if i2 > i1: left.append(f'<del>{esc(a[i1:i2])}</del>')
            if j2 > j1: right.append(f'<ins>{esc(b[j1:j2])}</ins>')
    return ''.join(left), ''.join(right), sm.ratio()

rows, stats = [], {}
for i, (k, s) in enumerate(src.items()):
    o, t = off.get(k, {}).get('text', ''), tr.get(k, {}).get('tc', '')
    ol, tl, r = diff(o, t)
    j = judge.get(k, {})
    tag = j.get('tag', '')
    stats[tag] = stats.get(tag, 0) + 1
    note = NOTES_ZH.get(k) or tr.get(k, {}).get('notes', '')
    rows.append(f'''<tr data-kind="{s['kind']}" data-tag="{tag}">
<td class="id">{i + 1}<br><span>{k}</span><br><span>{KINDS[s['kind']]}</span></td>
<td lang="ja">{esc(s['text'])}</td><td>{ol}</td><td>{tl}{f'<div class="note">譯者註：{esc(note)}</div>' if note else ''}</td>
<td class="tag"><b class="t-{tag}">{TAGS.get(tag, '—')}</b><div>相似度 {r:.0%}</div><div class="why">{esc(j.get('why', ''))}</div></td></tr>''')

summary = '　'.join(f'{TAGS.get(k, "未判讀")} {v}' for k, v in sorted(stats.items()))
buttons = ''.join(f'<button data-f="kind:{k}">{v}</button>' for k, v in KINDS.items()) + \
          ''.join(f'<button data-f="tag:{k}">{v}</button>' for k, v in TAGS.items())
page = f'''<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>三國志Ⅵ 試翻比對</title><style>
:root{{color-scheme:light dark;--line:#8884;--del:#d33a;--ins:#2a7a;--muted:light-dark(#4a4a4a,#b8b8b8)}}
body{{font:15px/1.6 "PingFang TC","Noto Sans TC",system-ui,sans-serif;margin:0 auto;max-width:1400px;padding:24px}}
h1{{font-size:20px;margin:0 0 4px}} p.sub{{margin:0 0 16px;color:var(--muted)}}
nav{{position:sticky;top:0;background:Canvas;padding:8px 0;display:flex;gap:6px;flex-wrap:wrap;border-bottom:1px solid var(--line)}}
button{{font:inherit;padding:4px 10px;border:1px solid var(--line);border-radius:6px;background:none;color:inherit;cursor:pointer}}
button.on{{background:CanvasText;color:Canvas}}
table{{border-collapse:collapse;width:100%}} th,td{{border-bottom:1px solid var(--line);padding:10px 8px;vertical-align:top;text-align:left}}
th{{position:sticky;top:46px;background:Canvas;font-size:13px}}
td:nth-child(2),td:nth-child(3),td:nth-child(4){{width:27%}} td.id{{font-size:12px;color:var(--muted);white-space:nowrap}} td.id span{{font-family:ui-monospace,monospace}}
del{{background:var(--del);text-decoration:none;border-radius:2px}} ins{{background:var(--ins);text-decoration:none;border-radius:2px}}
.tag{{font-size:13px;width:12%}} .why{{color:var(--muted);margin-top:4px}} .note{{font-size:12px;color:var(--muted);margin-top:6px}}
.findings{{border:1px solid var(--line);border-radius:8px;padding:4px 16px;margin:0 0 16px}} .findings h2{{font-size:16px}}
.t-meaning{{color:light-dark(#a3001b,#ff9a9a)}} .t-tone{{color:light-dark(#7a4300,#ffc070)}} .t-wording{{color:light-dark(#14548f,#9ccbff)}}
</style></head><body>
<h1>三國志Ⅵ 試翻比對</h1>
<p class="sub">{len(rows)} 則　{summary}　｜　官方繁中＝光榮台灣 1998 威力加強版光碟；試翻＝只看日文與專名表的獨立翻譯。紅底是官方有、試翻沒有的字，綠底相反。</p>
{f'<section class="findings">{findings}</section>' if findings else ''}
<nav><button data-f="" class="on">全部</button>{buttons}</nav>
<table><thead><tr><th>#</th><th>日文（Steam 版）</th><th>官方繁中</th><th>試翻</th><th>差異</th></tr></thead><tbody>
{''.join(rows)}</tbody></table>
<script>
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>{{
 document.querySelectorAll('nav button').forEach(x=>x.classList.toggle('on',x===b));
 const [k,v]=b.dataset.f.split(':');
 document.querySelectorAll('tbody tr').forEach(r=>r.hidden=!!v&&r.dataset[k]!==v);
}});
</script></body></html>'''
open(out, 'w', encoding='utf-8').write(page)
print(out, len(rows), stats)
