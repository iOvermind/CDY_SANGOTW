"""Spike: replace a few opening-event lines with Chinese written in custom SJIS-space codes,
rebuild each part's offset table, and emit message.s6 plus the code table the DLL reads.
Usage: python3 -I tools/build_spike.py <steam message.s6> <out_dir>"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import ls11, msg

EDITS = {  # part 36 is the history-event chain: r000-r025 common opening, then one intro per ruler.
    (36, 0): ['張角因黨錮之禍（宦官排擠清流士人的運動）', '求官無門，日子過得十分貧苦。'],
    (36, 1): ['某日，張角在鉅鹿山中採藥，', '遇見了一位老人。'],
    (36, 2): ['……張角，老夫等你很久了。', '這部書，就傳授給你吧。'],
    (36, 3): ['用這部天書去救助百姓，', '萬萬不可謀求私利，', '否則必遭天譴。'],
    (36, 4): ['是、是！', '請問老人家您是……？'],
    (36, 5): ['……替天行道，救濟萬民吧。', '吾乃南華老仙……'],
    (36, 6): ['張角得了天書，便四處救治', '受疾病所苦的百姓。'],
    (36, 7): ['受張角救治的人，漸漸拜他為師，', '對他的法力崇拜不已。'],
    (36, 8): ['眼下正是天賜良機！', '漢室氣數已盡，', '這是再明白不過的事。'],
    (36, 9): ['三弟說得對。', '天下大亂，百姓正盼著', '我們去解救他們啊！'],
    (36, 10): ['推翻殘害百姓的漢朝，', '開創太平之世，', '這才是我們該走的路！'],
    (36, 11): ['於是張角為了拯救天下蒼生，', '決意起兵反抗漢朝。'],
    (36, 12): ['蒼天已死……', '起事的時候到了！', '集結所有信徒的力量！'],
    (36, 13): ['「黃巾之亂」就此揭開序幕……', '那是光和七年（１８４年）春天的事。'],
    (36, 14): ['黃巾之亂的消息傳到漢朝都城洛陽，', '連把持朝政的宦官「十常侍」也坐立難安。'],
    (36, 15): ['什麼，賊寇造反了！', '立刻去請陛下降詔，', '命何進出兵平亂！'],
    (36, 16): ['要是讓何進立了這份功，', '往後可就麻煩了，這樣妥當嗎？'],
    (36, 17): ['何進說到底不過是個平民出身，', '等利用完了，', '要怎麼收拾他都行。'],
    (36, 18): ['漢朝大將軍何進接到詔書後，', '召集麾下諸將商議對策。'],
    (36, 19): ['可惡的黃巾賊……', '孟德、本初，', '依你們看該如何是好！？'],
    (36, 20): ['事不宜遲。', '就由我們親自上陣，', '統領討伐大軍。'],
    (36, 21): ['嗯、嗯，說得是……', '這樣就萬無一失了吧？'],
    (36, 22): ['敵軍人多勢眾，', '應當向各地刺史、太守', '頒下討伐黃巾的詔令。'],
    (36, 23): ['所幸各地的賊軍', '只是各自為亂，', '彼此並無聯繫。'],
    (36, 24): ['我們就把他們各個擊破，', '慢慢拖垮賊軍。'],
    (36, 25): ['何進一面派使者傳詔給各地諸侯，', '一面親自整軍準備出征。'],
    # widest messages of the part (JP 24-25 chars a line): the 劉焉 and 公孫瓚 intros
    (36, 26): ['劉焉以幽州刺史的身分，赴任薊縣。', '某日，一道命他討伐黃巾的詔書，送到了劉焉手上。'],
    (36, 54): ['公孫瓚以太守的身分，赴任北平。', '某日，一道命他討伐黃巾的詔書，送到了公孫瓚手上。'],
    (26, 1): ['再不趁現在剷除那幫宦官，', '遭殃的就是我了！'],
}
FIRST = 0x8540  # cp932 leaves lead bytes 0x85-0x86 unassigned (0x8740 starts NEC specials), so these codes cannot be real Japanese

def assign(chars):
    table, code = {}, FIRST
    for ch in chars:
        if ch in table:
            continue
        if (code & 0xff) == 0x7f:
            code += 1
        if (code & 0xff) > 0xfc:  # Shift-JIS trail bytes stop at 0xFC
            code = (code & 0xff00) + 0x100 + 0x40
        table[ch] = code
        code += 1
    return table

def records(part):
    n = int.from_bytes(part[:2], 'little')
    offs = [int.from_bytes(part[2 + 2 * i:4 + 2 * i], 'little') for i in range(n)] + [len(part)]
    return [part[offs[i]:offs[i + 1]] for i in range(n)]

def join(recs):
    head = 2 + 2 * len(recs)
    offs, pos = [], head
    for r in recs:
        offs.append(pos)
        pos += len(r)
    assert pos < 0x10000
    return len(recs).to_bytes(2, 'little') + b''.join(o.to_bytes(2, 'little') for o in offs) + b''.join(recs)

src, out = sys.argv[1:3]
os.makedirs(out, exist_ok=True)
data = open(src, 'rb').read()
parts = list(ls11.unpack(data))
table = assign(''.join(''.join(lines) for lines in EDITS.values()))
for (p, r), lines in EDITS.items():
    recs = records(parts[p])
    assert join(recs) == parts[p], p
    recs[r] = b'\n'.join(b'\x01\x22' + b''.join(table[c].to_bytes(2, 'big') for c in line) for line in lines) + b'\x05\x05\x05'
    parts[p] = join(recs)
open(os.path.join(out, 'message.s6'), 'wb').write(ls11.pack(parts, data[0x10:0x110]))
with open(os.path.join(out, 'san6cht.tbl'), 'w', encoding='utf-8', newline='\r\n') as o:
    for ch, code in table.items():
        o.write(f'{code:04X}={ch}\n')
back = list(ls11.unpack(open(os.path.join(out, 'message.s6'), 'rb').read()))
assert back == parts
assert max(table.values()) <= 0x86FC, 'out of unassigned codes'
print(len(EDITS), 'records; table', len(table), 'codes', f'{FIRST:04X}-{max(table.values()):04X}')
