"""Who speaks each event message: narration, or dialogue with a named speaker.

The event scripts are code in the exe, not data. Each event is a switch over its steps; every step
shows one message and stores the speaker's person id through an out pointer:

    push <part*1000+record>; mov ecx,[ebp-4]; call GET_MESSAGE
    push eax; mov ecx,[ebp+0Ch]; call SHOW
    mov r,[ebp+10h]; mov dword [r], <speaker>
    [call <setter> | push face; push given; push surname; push slot; call SET_PERSON; add esp,10h]
    jmp <end of switch>

speaker -1 is narration. 0..549 indexes the officer table of SNDATAxx.S6. 650..665 is a temporary
slot that the setter fills with a name and face just for this line (文官, 兵士, 南華老仙 ...).

Input is the decrypted Steam image (ImageBase 0x400000, RVA == file offset); the packed exe on disk
cannot be scanned. Usage:
  python3 -I tools/event_speakers.py [dump] [steam_dir] [message.jsonl] [out.tsv]"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
import extract_names

BASE = 0x400000
TEXT = (0x1000, 0x30F000)
GET_MESSAGE = 0x57DA8E
SLOTS = range(650, 666)

STEP = re.compile(rb'\x68(....)\x8b\x4d.\xe8(....)\x50\x8b\x4d\x0c\xe8....'
                  rb'\x8b([\x45\x4d\x55])\x10\xc7([\x00\x01\x02])(....)', re.S)
PERSON = re.compile(rb'\x68(....)(\x6a\x00|\x68....)\x68(....)\x68(....)\xe8....\x83\xc4\x10', re.S)
SETTER_BODY = re.compile(rb'\x55\x8b\xec' + PERSON.pattern + rb'\x5d\xc3', re.S)

def u32(b):
    return int.from_bytes(b, 'little')

def i32(b):
    return int.from_bytes(b, 'little', signed=True)

def cstr(img, va):
    if va == 0:
        return ''
    raw = img[va - BASE:].split(b'\0', 1)[0]
    return raw.decode('cp932', 'replace')

def person(img, m):
    """(slot, name) from a PERSON match: surname + given name, as the setters push them."""
    given = 0 if m.group(2) == b'\x6a\x00' else u32(m.group(2)[1:])
    return u32(m.group(4)), cstr(img, u32(m.group(3))) + cstr(img, given)

def steps(img):
    """Yield (message id, site va, speaker, setter (slot, name, va) or None)."""
    for m in STEP.finditer(img, *TEXT):
        site = m.start() + BASE
        call_end = site + 5 + 3 + 5
        if call_end + i32(m.group(2)) != GET_MESSAGE:
            continue
        if b'\x45\x4d\x55'.index(m.group(3)) != m.group(4)[0]:
            continue
        msg, speaker, tail = u32(m.group(1)), i32(m.group(5)), m.end()
        setter = None
        if img[tail] == 0xE8:
            target = tail + BASE + 5 + i32(img[tail + 1:tail + 5])
            body = SETTER_BODY.match(img, target - BASE)
            if body:
                setter = person(img, PERSON.match(img, target - BASE + 3)) + (target,)
        else:
            inline = PERSON.match(img, tail)
            if inline:
                setter = person(img, inline) + (tail + BASE,)
        yield msg, site, speaker, setter

def officer_names(steam_dir):
    names = {}
    for f in sorted(os.listdir(steam_dir)):
        if f.upper().startswith('SNDATA'):
            for k, (sur, given, _) in enumerate(extract_names.officers(os.path.join(steam_dir, f), extract_names.jp)):
                if sur and k not in names:
                    names[k] = sur + given
    return names

def resolve(speaker, setter, officers):
    """(kind, speaker label, evidence fragment)."""
    if speaker == -1:
        return 'narration', '', 'speaker=-1'
    if speaker in SLOTS:
        if setter and setter[0] == speaker:
            return 'dialogue', setter[1], 'slot=%d set@0x%x' % (speaker, setter[2])
        return 'dialogue', '?', 'slot=%d unset' % speaker
    if speaker in officers:
        return 'dialogue', officers[speaker], 'officer=%d' % speaker
    return 'dialogue', '?', 'person=%d' % speaker

def main(dump, steam_dir, jsonl, outp):
    img = open(dump, 'rb').read()
    officers = officer_names(steam_dir)
    by_record = {}
    for msg, site, speaker, setter in steps(img):
        part, rec = divmod(msg, 1000)
        kind, label, why = resolve(speaker, setter, officers)
        by_record.setdefault((part, rec), []).append((kind, label, '%s case@0x%x' % (why, site)))

    ids = [json.loads(l)['id'] for l in open(jsonl, encoding='utf-8')]
    rows, seen, conflicts = [], set(), 0
    for mid in ids:
        part, rec = int(mid[1:3]), int(mid[5:8])
        found = by_record.get((part, rec))
        if not found:
            continue
        seen.add((part, rec))
        verdicts = {(k, s) for k, s, _ in found}
        if len(verdicts) > 1:
            conflicts += 1
        kind, label = found[0][:2] if len(verdicts) == 1 else ('conflict', ' / '.join(sorted(s or '(narration)' for _, s in verdicts)))
        rows.append((mid, kind, label, '; '.join(e for _, _, e in found)))

    with open(outp, 'w', encoding='utf-8') as o:
        o.write('id\tkind\tspeaker\tevidence\n')
        for r in rows:
            o.write('\t'.join(r) + '\n')

    records = {(int(i[1:3]), int(i[5:8])) for i in ids}
    parts = sorted({p for p, _ in seen})
    print(outp, len(rows), 'messages;', conflicts, 'conflicting records;',
          sum(1 for r in rows if r[2] == '?'), 'unresolved speakers')
    for p in parts:
        have = sum(1 for k in records if k[0] == p)
        got = sum(1 for k in seen if k[0] == p)
        print('  part %02d: %d/%d records' % (p, got, have))
    stray = sorted(k for k in by_record if k not in records)
    if stray:
        print('  steps naming no extracted message:', ' '.join('p%02d-r%03d' % k for k in stray[:20]))

if __name__ == '__main__':
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    args = sys.argv[1:] + [None] * 4
    main(args[0] or os.path.join(root, 'work/dump/san6_dump.bin'),
         args[1] or os.path.join(root, 'original/San6WPK'),
         args[2] or os.path.join(root, 'work/jp/message.jsonl'),
         args[3] or os.path.join(root, 'work/jp/event_speakers.tsv'))
