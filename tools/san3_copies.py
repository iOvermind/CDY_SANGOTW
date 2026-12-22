"""Copies of San3.exe strings the compiler inlined with the original's length, and how the DLL replaces them.

MSVC turns strcpy/strcat of a string constant into a fixed-length copy: `mov ecx, n; mov esi, str;
rep movsd; movsw; movsb`, or loads of the string's dwords stored one by one (the `refused` references of
extract_exe_strings.py). Either copies the original's bytes whatever the string holds. The DLL overwrites
each such block with a jump to a stub that copies the whole translation to the same destination, runs the
block's other instructions, and jumps back; a translation is then capped by its kind (the longest string
copied to the same buffer), not by its own Japanese.

  scan <strings.jsonl> <san3_dump.bin>   write tools/data/san3_copy_sites.tsv; print the blocks it refuses

  verify <san3_dump.bin>                 run each original block and the DLL's stub (fed the Japanese) in an
                                         emulator (unicorn): the memory and live registers must match

load() gives the rows to tools/san3_exe.py (caps) and tools/san3_build.py (the DLL's table).

Each row: string rva; the region the DLL overwrites (start, end); where the stub jumps back (resume: the
end of the region, or past the shared stores a `jmp` in the block leads to); the destination (`abs
4FD280`, or a register plus offset as the block found it: `eax+0` after a strlen loop is strcat); the
buffer, which makes the kind of the string (`abs 4FD280`, or `local F` for the local buffers of the
function at F); the cap, the bytes of the longest Japanese copied to that buffer; the bytes of the block's other instructions, run by the stub after the copy; the region's original bytes
(the DLL patches only while they still read the same)."""
import collections, json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import jptable
try:  # scan needs capstone (the repo's .venv); load does not
    import capstone
    from capstone import x86
except ImportError:
    capstone = None

DATA = os.path.join(os.path.dirname(__file__), 'data')
SITES = os.path.join(DATA, 'san3_copy_sites.tsv')
TSV = os.path.join(DATA, 'san3_exe_tc.tsv')
BASE = 0x400000
TEXT = (0x1000, 0xB348E)
FAMILY = {r: r for r in ['eax', 'ecx', 'edx', 'ebx', 'esp', 'ebp', 'esi', 'edi']}
FAMILY.update({'ax': 'eax', 'al': 'eax', 'ah': 'eax', 'cx': 'ecx', 'cl': 'ecx', 'ch': 'ecx', 'dx': 'edx',
               'dl': 'edx', 'dh': 'edx', 'bx': 'ebx', 'bl': 'ebx', 'bh': 'ebx', 'si': 'esi', 'di': 'edi',
               'bp': 'ebp', 'sp': 'esp'})
MOVS = {'movsd': 4, 'movsw': 2, 'movsb': 1}
# Bytes of the global buffers copies write to, up to the next variable the code uses.
CAPACITY = {'abs 0FD280': 52, 'abs 105840': 1920, 'abs 106AA8': 43}

if capstone:
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    md.detail = True


def one(image, rva):
    ins = list(md.disasm(image[rva:rva + 16], BASE + rva, 1))
    return ins[0] if ins else None


def rva_of(i):
    return i.address - BASE


def end_of(i):
    return i.address - BASE + i.size


def before(image, rva, n):
    """The n instructions that end at rva: each start backwards gets a vote from every decoding that lands
    on rva, and the chain the most decodings agree on wins."""
    chains, votes = [], collections.Counter()
    for back in range(1, 48):
        ins = list(md.disasm(image[rva - back:rva], BASE + rva - back))
        if ins and end_of(ins[-1]) == rva and sum(i.size for i in ins) == back:
            chains.append(ins)
            votes.update(rva_of(i) for i in ins[-n:])
    if not chains:
        return []
    best = max(chains, key=lambda c: (sum(votes[rva_of(i)] for i in c[-n:]), len(c)))
    return best[-n:]


def fam(reg_id):
    return FAMILY.get(md.reg_name(reg_id))


def regs(i):
    ops = i.operands
    if i.mnemonic == 'lea' and ops[1].mem.base == ops[0].reg and not ops[1].mem.disp and not ops[1].mem.index:
        return set(), set()  # lea r, [r]: padding
    if i.mnemonic in ('xor', 'sub') and len(ops) == 2 and ops[0].type == ops[1].type == x86.X86_OP_REG and \
            ops[0].reg == ops[1].reg:
        return set(), {fam(ops[0].reg)}  # xor r, r: zero
    r, w = i.regs_access()
    return {fam(x) for x in r} - {None}, {fam(x) for x in w} - {None}


def absolute(op):
    return op.type == x86.X86_OP_MEM and op.mem.base == 0 and op.mem.index == 0


def loads(i, lo, size):
    return any(absolute(o) and lo <= o.mem.disp < lo + size for o in i.operands)


def branches(image):
    """{target rva: [source rva]} for every direct jump and call in .text (a linear sweep)."""
    out, pc = collections.defaultdict(list), TEXT[0]
    quick = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    while pc < TEXT[1]:
        moved = False
        for i in quick.disasm(image[pc:TEXT[1]], BASE + pc):
            pc, moved = end_of(i), True
            if (i.mnemonic.startswith('j') or i.mnemonic == 'call') and i.op_str.startswith('0x'):
                out[int(i.op_str, 16) - BASE].append(rva_of(i))
        if not moved:
            pc += 1
    return out


def live_after(image, pc, regs_out):
    """Registers of regs_out that the code at pc reads before writing (the fall-through and unconditional
    jumps, up to 24 instructions, a call or a ret)."""
    pending, bad = set(regs_out), set()
    for _ in range(24):
        i = one(image, pc)
        if not pending or i is None:
            break
        r, w = regs(i)
        bad |= pending & r
        pending -= w | r
        if i.mnemonic in ('ret', 'call') or i.mnemonic == 'jmp' and not i.op_str.startswith('0x'):
            break
        pc = int(i.op_str, 16) - BASE if i.mnemonic == 'jmp' else end_of(i)
    return bad


class Block:
    """One copy, walked instruction by instruction from its first instruction."""

    def __init__(self, lo, size):
        self.lo, self.size = lo, size
        self.loaded = {}          # register -> (string offset, bytes) not yet stored
        self.stored = set()       # string offsets written
        self.dst = None           # (base register or 'abs', displacement of offset 0)
        self.keep = b''           # the block's other instructions
        self.last = {}            # register -> 'copy' or 'other': what wrote it last
        self.count = None         # rep movs: dwords
        self.moved = 0            # rep movs: bytes copied
        self.esi = False
        self.counted = False      # rep movsd ran
        self.esp = 0              # pushes (-4) and pops (+4) so far

    def done(self):
        if self.count is not None:
            return self.moved >= self.size
        return not self.loaded and bool(self.stored) and max(self.stored) + 1 >= self.size

    def step(self, i):
        """Take one instruction; a reason when the block cannot be replaced."""
        ops, m = i.operands, i.mnemonic
        if m == 'mov' and len(ops) == 2 and ops[0].type == x86.X86_OP_REG and absolute(ops[1]) and \
                self.lo <= ops[1].mem.disp < self.lo + self.size:
            r = fam(ops[0].reg)
            self.loaded[r] = (ops[1].mem.disp - self.lo, ops[0].size)
            self.last[r] = 'copy'
            return None
        if m == 'mov' and len(ops) == 2 and ops[0].type == x86.X86_OP_MEM and ops[1].type == x86.X86_OP_REG \
                and fam(ops[1].reg) in self.loaded:
            off, size = self.loaded.pop(fam(ops[1].reg))
            mem = ops[0].mem
            if mem.index:
                return 'an indexed destination'
            base = fam(mem.base) if mem.base else 'abs'
            if base not in ('abs', 'esp') and self.last.get(base):
                return f'{base} changes before the store'
            here = (base, mem.disp - off + (self.esp if base == 'esp' else 0))
            if base == 'esp' and here[1] < 0:
                return 'a store below the stack at the block'
            if self.dst and self.dst != here:
                return f'two destinations {self.dst} {here}'
            self.dst = here
            self.stored |= set(range(off, off + size))
            return None
        if m == 'mov' and ops[0].type == x86.X86_OP_REG and ops[1].type == x86.X86_OP_IMM and \
                fam(ops[0].reg) in ('ecx', 'esi', 'edi') and not self.moved and not self.stored and \
                (fam(ops[0].reg) != 'esi' or ops[1].imm == self.lo) and \
                (fam(ops[0].reg) != 'ecx' or ops[1].imm < 0x40):
            r = fam(ops[0].reg)
            if r == 'ecx':
                self.count = ops[1].imm
            elif r == 'esi':
                self.esi = True
            else:
                self.dst = ('abs', ops[1].imm)
            self.last[r] = 'copy'
            return None
        if self.esi and self.count is not None and (m == 'rep movsd' or m in MOVS):
            if self.dst is None:
                if self.last.get('edi'):
                    return 'edi changes before the copy'
                self.dst = ('edi', 0)
            self.moved += self.count * 4 if m == 'rep movsd' else MOVS[m]
            self.last.update(esi='copy', edi='copy')
            if m == 'rep movsd':
                self.last['ecx'] = 'copy'
                self.counted = True
            return None
        if m == 'lea' and fam(ops[0].reg) == 'edi' and self.esi and not self.moved and ops[1].mem.base \
                and not ops[1].mem.index and not self.last.get(fam(ops[1].mem.base)):
            self.dst = (fam(ops[1].mem.base), ops[1].mem.disp + (self.esp if fam(ops[1].mem.base) == 'esp' else 0))
            self.last['edi'] = 'copy'
            return None
        r, w = regs(i)
        busy = set(self.loaded) | ({'esi', 'edi'} if self.esi and not self.done() else set()) | \
            ({'ecx'} if self.esi and not self.counted else set())
        if m.startswith(('j', 'call', 'ret', 'loop', 'int', 'rep', 'movs', 'stos')):
            return f'{m} {i.op_str} inside the copy'
        if r & busy:
            return f'{m} {i.op_str} reads the copy'
        if self.dst and self.dst[0] in w - {'esp'}:
            return f'{m} {i.op_str} moves the destination'
        if m.startswith(('push', 'pop')) and len(ops) == 1:
            self.esp += -4 if m == 'push' else 4
        elif m in ('add', 'sub') and ops[0].type == x86.X86_OP_REG and fam(ops[0].reg) == 'esp' and \
                ops[1].type == x86.X86_OP_IMM:
            self.esp += ops[1].imm if m == 'add' else -ops[1].imm
        elif 'esp' in w and (self.dst and self.dst[0] == 'esp' or self.loaded):
            return f'{m} {i.op_str} moves the stack'
        if any(o.type == x86.X86_OP_MEM and o.access & capstone.CS_AC_WRITE and o.mem.base == 0 and self.dst
               and self.dst[0] == 'abs' and self.dst[1] <= o.mem.disp < self.dst[1] + 0x100 for o in ops):
            return f'{m} {i.op_str} writes the destination'
        for x in w:
            self.last[x] = 'other'
        self.keep += bytes(i.bytes)
        return None


def walk(image, start, lo, size):
    """(region end, resume, block) or a reason."""
    b, pc, region_end = Block(lo, size), start, None
    for _ in range(40):
        i = one(image, pc)
        if i is None:
            return 'undecodable'
        if i.mnemonic == 'jmp' and i.op_str.startswith('0x') and not b.done() and (b.loaded or b.esi):
            if region_end is None:
                region_end = end_of(i)
            pc = int(i.op_str, 16) - BASE
            continue
        why = b.step(i)
        if why:
            return why
        pc = end_of(i)
        if b.done():
            if b.count is None and b.stored != set(range(size)):
                return 'the copy does not cover the string'
            return region_end or pc, pc, b
    return 'no end to the copy'


def start_of(image, site, lo, size, rep):
    """The block's first instruction: the reference itself, or the copy's set-up or loads before it (other
    instructions between them come along)."""
    start, pre = site, before(image, site, 6)
    for k in range(len(pre) - 1, -1, -1):
        i = pre[k]
        ops = i.operands
        if rep:
            if i.mnemonic == 'mov' and ops[0].type == x86.X86_OP_REG and ops[1].type == x86.X86_OP_IMM and \
                    fam(ops[0].reg) in ('ecx', 'edi'):
                start = rva_of(i)
            else:
                break
        elif loads(i, lo, size):
            start = rva_of(i)
        elif not any(loads(j, lo, size) for j in pre[:k]):
            break
    return start


def function_of(image, rva):
    """The start of the function holding rva: past the int3 padding MSVC puts between functions."""
    at = rva
    while at > TEXT[0] and not (image[at - 1] == 0xCC and image[at - 2] == 0xCC):
        at -= 1
    return at


def buffer_of(image, start, dst):
    """The buffer a copy writes to: `abs X` for a global (a register traced back to mov reg, X), else
    `local F`, any local buffer of the function at F."""
    if dst[0] == 'abs':
        return f'abs {dst[1] - BASE:06X}'
    if dst[0] != 'esp':
        for i in reversed(before(image, start, 12)):
            ops = i.operands
            if i.mnemonic in ('mov', 'lea') and ops[0].type == x86.X86_OP_REG and fam(ops[0].reg) == dst[0]:
                if i.mnemonic == 'mov' and ops[1].type == x86.X86_OP_IMM:
                    return f'abs {ops[1].imm - BASE:06X}'
                break
    return f'local {function_of(image, start):06X}'


def scan(strings, dump):
    image = open(dump, 'rb').read()
    into = branches(image)
    translated = {l.split('\t')[0] for l in open(TSV, encoding='utf-8').read().splitlines()[1:]}
    found, refused = [], []
    for line in open(strings, encoding='utf-8'):
        r = json.loads(line)
        if r['rva'] not in translated:
            continue
        lo = int(r['rva'], 16) + BASE
        size = len(r['text'].encode('cp932', 'replace')) + 1
        for x in r['refs']:
            site = int(x.get('at', x['site']), 16)
            i = one(image, site)
            rep = x['kind'] == 'mov-imm' and i and i.op_str.startswith('esi,') and \
                any('movs' in j.mnemonic for j in md.disasm(image[site:site + 48], BASE + site, 10))
            if x['kind'] != 'refused' and not rep:
                continue
            start = start_of(image, site, lo, size, rep)
            got = walk(image, start, lo, size)
            if isinstance(got, str):
                refused.append((r, site, got))
                continue
            end, resume, b = got
            live = live_after(image, resume, {k for k, v in b.last.items() if v == 'copy'})
            if live:
                refused.append((r, site, f'reads {sorted(live)} after'))
            elif end - start < 5:
                refused.append((r, site, f'{end - start} bytes, too short for a jump'))
            else:
                found.append((r, start, end, resume, b))
    regions = [(s, e) for _, s, e, _, _ in found]
    kinds = collections.defaultdict(int)
    for r, start, _, _, b in found:
        k = buffer_of(image, start, b.dst)
        kinds[k] = max(kinds[k], len(r['text'].encode('cp932', 'replace')))
    rows = ['rva\tstart\tend\tresume\tdst\tbuffer\tcap\tkeep\torig']
    for r, start, end, resume, b in found:
        alien = [src for t, srcs in into.items() if start < t < end for src in srcs
                 if not any(s <= src < e for s, e in regions)]
        if alien:
            refused.append((r, start, f'a branch from {alien[0]:06X} lands inside'))
            continue
        dst = f'abs {b.dst[1] - BASE:06X}' if b.dst[0] == 'abs' else f'{b.dst[0]}{b.dst[1]:+d}'
        rows.append(f"{r['rva']}\t{start:06X}\t{end:06X}\t{resume:06X}\t{dst}\t{(k := buffer_of(image, start, b.dst))}\t{kinds[k]}\t{b.keep.hex()}\t{image[start:end].hex()}")
    with open(SITES, 'w', encoding='utf-8') as f:
        f.write('\n'.join(rows) + '\n')
    for r, site, why in refused:
        print(f"{r['rva']}\t{site:06X}\t{r['text']!r}\t{why}")
    print(f'{len(rows) - 1} copy sites -> {SITES}, {len(refused)} refused', file=sys.stderr)
    return len(refused)


def load(path=SITES):
    """[{rva, start, end, resume, dst, buffer, cap, keep, orig}] with numbers as ints and bytes as bytes."""
    lines = open(path, encoding='utf-8').read().splitlines() if os.path.exists(path) else []
    out = []
    for line in lines[1:]:
        rva, start, end, resume, dst, buffer, cap, keep, orig = line.split('\t')
        out.append({'rva': rva, 'start': int(start, 16), 'end': int(end, 16), 'resume': int(resume, 16),
                    'dst': dst, 'buffer': buffer, 'cap': int(cap), 'keep': bytes.fromhex(keep),
                    'orig': bytes.fromhex(orig)})
    return out


PUSHAD = ['edi', 'esi', 'ebp', 'esp', 'ebx', 'edx', 'ecx', 'eax']


def stub(site, at, copy_fn, arg):
    """The DLL's stub for site placed at `at` (patch_copies in src/dll/san6cht.c, byte for byte)."""
    import struct
    reg, disp = site['dst'].split(' ') if site['dst'].startswith('abs') else (site['dst'][:3], site['dst'][3:])
    q = b'\x60\x9c'
    if reg == 'abs':
        q += b'\xb8' + struct.pack('<I', BASE + int(disp, 16))
    else:
        q += bytes([0x8B, 0x44, 0x24, 4 + 4 * PUSHAD.index(reg)]) + b'\x05' + struct.pack('<i', int(disp))
    q += b'\x68' + struct.pack('<I', arg) + b'\x50' + b'\xb8' + struct.pack('<I', copy_fn) + b'\xff\xd0'
    q += b'\x83\xc4\x08\x9d\x61' + site['keep']
    q += b'\xe9' + struct.pack('<i', BASE + site['resume'] - (at + len(q) + 5))
    return q


def verify(dump):
    """Each site twice from the same state: the original block, then the region replaced by a jump to its
    stub copying the Japanese. Memory must end the same, and so must every register the code after resume
    may read."""
    import random, struct
    from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED
    from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EBX, \
        UC_X86_REG_ESP, UC_X86_REG_EBP, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EFLAGS
    image = open(dump, 'rb').read()
    strings = {}
    for line in jptable.read(TSV).splitlines()[1:]:
        rva, jp, _ = line.split('\t')
        strings[rva] = jp.replace('\\n', '\n').replace('\\t', '\t').encode('cp932')
    R = dict(eax=UC_X86_REG_EAX, ecx=UC_X86_REG_ECX, edx=UC_X86_REG_EDX, ebx=UC_X86_REG_EBX, esp=UC_X86_REG_ESP,
             ebp=UC_X86_REG_EBP, esi=UC_X86_REG_ESI, edi=UC_X86_REG_EDI)
    SCRATCH, STACK, CODE, FN = 0x10000000, 0x20000000, 0x30000000, 0x30001000
    size = (len(image) + 0xFFF) & ~0xFFF
    bad = 0
    for k, site in enumerate(load()):
        rnd = random.Random(k)
        regs0 = {r: SCRATCH + 0x4000 + rnd.randrange(0, 0x2000) * 4 for r in R if r != 'esp'}
        regs0['esp'] = STACK + 0x8000
        fill = bytes(rnd.randrange(256) for _ in range(0x10000))
        outs = []
        for patched in (False, True):
            mu = Uc(UC_ARCH_X86, UC_MODE_32)
            mu.mem_map(BASE, size)
            mu.mem_write(BASE, image)
            for at in (SCRATCH, STACK):
                mu.mem_map(at, 0x10000)
                mu.mem_write(at, fill)
            def unmapped(uc, access, address, size_, value, user):
                page = address & ~0xFFF
                uc.mem_map(page, 0x1000)
                uc.mem_write(page, fill[:0x1000])
                touched.add(page)
                return True
            touched = set()
            mu.hook_add(UC_HOOK_MEM_UNMAPPED, unmapped)
            mu.mem_map(CODE, 0x2000)
            mu.mem_write(FN, b'\xc3')
            for r, v in regs0.items():
                mu.reg_write(R[r], v)
            mu.reg_write(UC_X86_REG_EFLAGS, 0x202)
            if patched:
                p = BASE + site['start']
                n = site['end'] - site['start']
                mu.mem_write(p, b'\xe9' + struct.pack('<i', CODE - (p + 5)) + b'\xcc' * (n - 5))
                mu.mem_write(CODE, stub(site, CODE, FN, 0x1234))
                jp = strings[site['rva']]

                def hook(uc, address, size_, user):
                    if address == FN:
                        esp = uc.reg_read(UC_X86_REG_ESP)
                        dst = struct.unpack('<I', uc.mem_read(esp + 4, 4))[0]
                        uc.mem_write(dst, jp + b'\0')
                mu.hook_add(UC_HOOK_CODE, hook, begin=FN, end=FN)
            try:
                mu.emu_start(BASE + site['start'], BASE + site['resume'], count=400)
            except Exception as e:
                outs.append(('fault', str(e)))
                continue
            esp = mu.reg_read(UC_X86_REG_ESP)  # the stack below the final esp is free
            mem = bytes(mu.mem_read(SCRATCH, 0x10000)) + bytes(mu.mem_read(esp, STACK + 0x10000 - esp)) + \
                bytes(mu.mem_read(BASE + 0xB4000, size - 0xB4000)) + \
                b''.join(bytes(mu.mem_read(p, 0x1000)) for p in sorted(touched))
            outs.append(({r: mu.reg_read(R[r]) for r in R}, mu.reg_read(UC_X86_REG_EFLAGS) & 0x8D5, mem))
        a, b = outs
        if a[0] == 'fault' or b[0] == 'fault':
            print(f"{site['rva']} {site['start']:06X}: {a[1] if a[0] == 'fault' else b[1]}")
            bad += 1
            continue
        dead = live_dead(image, site)
        regs_diff = [r for r in R if a[0][r] != b[0][r] and r not in dead]
        mem_diff = a[2] != b[2]
        if regs_diff or mem_diff or a[1] != b[1]:
            where = next((i for i in range(len(a[2])) if a[2][i] != b[2][i]), None) if mem_diff else None
            print(f"{site['rva']} {site['start']:06X}: registers {regs_diff}, flags {a[1] != b[1]}, memory at {where}")
            bad += 1
    print(f'{len(load()) - bad} of {len(load())} copy sites behave alike', file=sys.stderr)
    return bad


def live_dead(image, site):
    """Registers the original block leaves holding copy state that the code after resume never reads."""
    regs_out = {'eax', 'ecx', 'edx', 'ebx', 'esi', 'edi', 'ebp'}
    return regs_out - live_after(image, site['resume'], regs_out)


def handled(sites):
    """{string rva: [(start, end)]}: references inside these regions are the DLL's stubs' to serve."""
    out = collections.defaultdict(list)
    for s in sites:
        out[s['rva']].append((s['start'], s['end']))
    return out


if __name__ == '__main__':
    cmd, *args = sys.argv[1:]
    sys.exit(1 if {'scan': scan, 'verify': verify}[cmd](*args) else 0)
