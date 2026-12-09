"""Spike: replace a few opening-event lines with Chinese in the inside encoding (tools/codetable.py),
rebuild each part's offset table, and emit message.s6 plus the code table the DLL reads.
Usage: python3 -I tools/build_spike.py <steam message.s6> <out_dir>"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import codetable, ls11, tc_rules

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
    (36, 13): ['「黃巾之亂」就此揭開序幕……', '那是光和七年（184年）春天的事。'],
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
    # part 12 r073-r087: tooltips of the city window's status icons, worded as the 繁中光碟版 has them
    (12, 73): ['可以交易'],
    (12, 74): ['擁立東漢皇帝'],
    (12, 75): ['從屬中'],
    (12, 76): ['可以徵步兵'],
    (12, 77): ['可以徵騎兵'],
    (12, 78): ['可以徵山岳兵'],
    (12, 79): ['可以徵水兵'],
    (12, 80): ['可以徵蠻族兵'],
    (12, 81): ['可以徵鐵騎兵'],
    (12, 82): ['可以徵山越兵'],
    (12, 83): ['帝都'],
    (12, 84): ['焦土'],
    (12, 85): ['異族都市'],
    (12, 86): ['城規模'],
    (12, 87): ['交易都市'],
}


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


def main(src, out):
    bad = [f'{k}: {p}' for k, lines in EDITS.items() for line in lines for p in tc_rules.problems(line)]
    if bad:
        sys.exit('\n'.join(bad))
    os.makedirs(out, exist_ok=True)
    data = open(src, 'rb').read()
    parts = list(ls11.unpack(data))
    table = codetable.table()
    enc = codetable.encoder(table)
    for (p, r), lines in EDITS.items():
        recs = records(parts[p])
        assert join(recs) == parts[p], p
        recs[r] = b'\n'.join(b'\x01\x22' + enc(line) for line in lines) + b'\x05\x05\x05'
        parts[p] = join(recs)
    open(os.path.join(out, 'message.s6'), 'wb').write(ls11.pack(parts, data[0x10:0x110]))
    codetable.write(table, os.path.join(out, 'san6cht.tbl'))
    back = list(ls11.unpack(open(os.path.join(out, 'message.s6'), 'rb').read()))
    assert back == parts
    for (p, r), lines in EDITS.items():  # the DLL's view of each edited record is the Chinese we wrote
        text = codetable.decode(records(back[p])[r], table)
        assert text == '\n'.join('\x01\x22' + line for line in lines) + '\x05\x05\x05', (p, r, text)
    print(len(EDITS), 'records;', codetable.stats(table))


if __name__ == '__main__':
    main(*sys.argv[1:3])
