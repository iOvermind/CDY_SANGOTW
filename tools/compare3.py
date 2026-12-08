"""Side-by-side page: Japanese | official TC | trial v1 | trial v2.
Usage: python3 -I tools/compare3.py <src.jsonl> <official.jsonl> <v1.jsonl> <v2.jsonl> <out.html>"""
import html, json, sys
L = lambda p: {x['id']: x for x in map(json.loads, open(p, encoding='utf-8'))}
src, off, v1, v2 = L(sys.argv[1]), L(sys.argv[2]), L(sys.argv[3]), L(sys.argv[4])
e = lambda s: html.escape(s).replace('\n', '<br>')
KIND = {'dialogue': '事件對話', 'short': '短句', 'description': '列傳說明'}
rows = ''.join(
    f'<tr><td class="id">{i + 1}<br>{k}<br>{KIND[s["kind"]]}</td><td lang="ja">{e(s["text"])}</td>'
    f'<td>{e(off[k]["text"])}</td><td>{e(v1[k]["tc"])}</td>'
    f'<td>{e(v2[k]["tc"])}{f"<div class=n>譯者註：{e(v2[k][chr(110)+chr(111)+chr(116)+chr(101)+chr(115)])}</div>" if v2[k]["notes"] else ""}</td></tr>'
    for i, (k, s) in enumerate(src.items()))
open(sys.argv[5], 'w', encoding='utf-8').write(f'''<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>三國志Ⅵ 試翻第二版比對</title><style>
:root{{color-scheme:light dark;--line:#8884;--muted:light-dark(#4a4a4a,#b8b8b8)}}
body{{font:15px/1.6 "PingFang TC","Noto Sans TC",system-ui,sans-serif;margin:0 auto;max-width:1500px;padding:24px}}
h1{{font-size:20px;margin:0 0 4px}} p{{color:var(--muted);margin:0 0 16px}}
table{{border-collapse:collapse;width:100%}} th,td{{border-bottom:1px solid var(--line);padding:10px 8px;vertical-align:top;text-align:left}}
th{{position:sticky;top:0;background:Canvas;font-size:13px}} td{{width:22%}} td.id{{width:8%;font-size:12px;color:var(--muted)}}
td:last-child{{background:light-dark(#f2f7ff,#16202c)}} .n{{font-size:12px;color:var(--muted);margin-top:6px}}
</style></head><body><h1>三國志Ⅵ 試翻第二版比對</h1>
<p>{len(src)} 則。第二版照新版風格指南（docs/translation-style.md）翻譯，同樣只看日文與專名表。第 2 則（何進）是指南裡的範例，不列入評估。</p>
<table><thead><tr><th>#</th><th>日文</th><th>官方繁中</th><th>試翻第一版</th><th>試翻第二版</th></tr></thead><tbody>{rows}</tbody></table></body></html>''')
print(sys.argv[5], len(src))
