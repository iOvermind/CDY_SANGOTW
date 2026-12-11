"""Win32 resources of a PE image: walk the resource directory, and split MENU, DIALOG and STRINGTABLE
resources into tokens so their text can be replaced and the resource rebuilt byte-exact otherwise.

A parsed resource is a list of tokens:
  bytes            copied as is
  Text(key, s)     a UTF-16 string slot, NUL-terminated (a STRINGTABLE slot is length-prefixed instead)
  ALIGN            pad with zeros to a DWORD boundary, counted from the start of the resource
Keys are menu-<res>-<n>, dialog-<res>-title, dialog-<res>-<n> (n = control index) and string-<id>.
"""
import struct
from dataclasses import dataclass

RT_MENU, RT_DIALOG, RT_STRING = 4, 5, 6
KINDS = {RT_MENU: 'menu', RT_DIALOG: 'dialog', RT_STRING: 'string'}
ALIGN = 'align'


@dataclass
class Text:
    key: str
    text: str
    counted: bool = False  # STRINGTABLE: WORD length + UTF-16, no terminator


class PE:
    """A PE file on disk (mapped=False) or a memory image such as san6_dump.bin (mapped=True)."""

    def __init__(self, data, mapped):
        self.d, self.mapped = data, mapped
        pe = struct.unpack_from('<I', data, 0x3c)[0]
        nsec, optsize = struct.unpack_from('<H', data, pe + 6)[0], struct.unpack_from('<H', data, pe + 20)[0]
        self.opt = pe + 24
        self.sections = [struct.unpack_from('<IIII', data, self.opt + optsize + 40 * i + 8) for i in range(nsec)]

    def off(self, rva):
        if self.mapped:
            return rva
        for vsize, va, rawsize, raw in self.sections:
            if va <= rva < va + max(vsize, rawsize):
                return raw + rva - va
        raise ValueError(hex(rva))

    def directory(self, i):
        return struct.unpack_from('<II', self.d, self.opt + 96 + 8 * i)

    def cstr(self, rva):
        o = self.off(rva)
        return self.d[o:self.d.index(b'\0', o)].decode('latin-1')

    def imports(self):
        """{dll: [function names]} from the import directory."""
        out, o = {}, self.off(self.directory(1)[0])
        while True:
            ilt, _, _, name, iat = struct.unpack_from('<IIIII', self.d, o)
            if not name:
                return out
            names, t = [], self.off(ilt or iat)
            while (v := struct.unpack_from('<I', self.d, t)[0]):
                names.append('#%d' % (v & 0xffff) if v & 0x80000000 else self.cstr(v + 2))
                t += 4
            out[self.cstr(name)] = names
            o += 20

    def exports(self):
        """[(name or None, ordinal)] for each exported function; None for ordinal-only exports."""
        o = self.off(self.directory(0)[0])
        base, nfunc, nname, funcs, names, ords = struct.unpack_from('<IIIIII', self.d, o + 16)
        named = {struct.unpack_from('<H', self.d, self.off(ords) + 2 * i)[0]:
                 self.cstr(struct.unpack_from('<I', self.d, self.off(names) + 4 * i)[0]) for i in range(nname)}
        return [(named.get(i), base + i) for i in range(nfunc)
                if struct.unpack_from('<I', self.d, self.off(funcs) + 4 * i)[0]]

    def resources(self):
        """[(type, name, lang, bytes)], names and types as int or str."""
        root = self.directory(2)[0]
        if not root:
            return []
        out = []

        def label(v):
            if not v & 0x80000000:
                return v
            o = self.off(root + (v & 0x7fffffff))
            return self.d[o + 2:o + 2 + 2 * struct.unpack_from('<H', self.d, o)[0]].decode('utf-16le')

        def walk(table, path):
            o = self.off(root + table)
            named, ids = struct.unpack_from('<HH', self.d, o + 12)
            for k in range(named + ids):
                name, entry = struct.unpack_from('<II', self.d, o + 16 + 8 * k)
                if entry & 0x80000000:
                    walk(entry & 0x7fffffff, path + [label(name)])
                else:
                    rva, size = struct.unpack_from('<II', self.d, self.off(root + entry))
                    out.append((*path, label(name), self.d[self.off(rva):self.off(rva) + size]))

        walk(0, [])
        return out


def open_image(path):
    """A memory image such as san6_dump.bin (.bin), or else a PE file on disk (.exe, .dll, .drv)."""
    return PE(open(path, 'rb').read(), mapped=path.lower().endswith('.bin'))


class Reader:
    def __init__(self, b):
        self.b, self.p, self.tokens, self.mark = b, 0, [], 0

    def flush(self):
        if self.p > self.mark:
            self.tokens.append(self.b[self.mark:self.p])
        self.mark = self.p

    def u16(self):
        self.p += 2
        return struct.unpack_from('<H', self.b, self.p - 2)[0]

    def skip(self, n):
        self.p += n

    def align(self):
        self.flush()
        self.p = (self.p + 3) & ~3
        self.tokens.append(ALIGN)
        self.mark = self.p

    def sz(self):
        start = self.p
        while self.u16():
            pass
        return self.b[start:self.p - 2].decode('utf-16le')

    def text(self, key):
        """A NUL-terminated string slot."""
        self.flush()
        s = self.sz()
        self.tokens.append(Text(key, s))
        self.mark = self.p

    def sz_or_ord(self, key=None):
        if struct.unpack_from('<H', self.b, self.p)[0] == 0xffff:
            self.skip(4)
        elif key:
            self.text(key)
        else:
            self.sz()


def parse_menu(res, b):
    r = Reader(b)
    version, header = r.u16(), r.u16()
    assert version == 0, 'MENUEX not supported'
    r.skip(header)
    n = 0

    def level():
        nonlocal n
        while True:
            flags = r.u16()
            if not flags & 0x10:  # MF_POPUP items have no command id
                r.skip(2)
            r.text('menu-%s-%d' % (res, n))
            n += 1
            if flags & 0x10:
                level()
            if flags & 0x80:  # MF_END: last item of this level
                return

    level()
    r.flush()
    assert r.p == len(b), (res, r.p, len(b))
    return r.tokens


def parse_dialog(res, b):
    r = Reader(b)
    ex = struct.unpack_from('<HH', b, 0) == (1, 0xffff)
    if ex:
        r.skip(4 + 4 + 4)
        style = struct.unpack_from('<I', b, r.p)[0]
        r.skip(4)
    else:
        style = struct.unpack_from('<I', b, 0)[0]
        r.skip(4 + 4)
    count = r.u16()
    r.skip(8)
    r.sz_or_ord()  # menu
    r.sz_or_ord()  # class
    r.text('dialog-%s-title' % res)
    if style & 0x40:  # DS_SETFONT
        r.skip(6 if ex else 2)
        r.text('font-%s' % res)
    for i in range(count):
        r.align()
        r.skip(24 if ex else 18)
        r.sz_or_ord()  # class
        r.sz_or_ord('dialog-%s-%d' % (res, i))
        extra = r.u16()
        r.skip(extra)
    r.flush()
    assert r.p == len(b), (res, r.p, len(b))
    return r.tokens


CLASSES = {0x80: 'button', 0x81: 'edit', 0x82: 'static', 0x83: 'listbox', 0x84: 'scrollbar', 0x85: 'combobox'}


@dataclass
class Control:
    index: int
    id: int
    cls: str        # CLASSES name, or the window class string
    style: int
    rect: tuple     # (x, y, cx, cy) in dialog units
    text: str       # '' for an ordinal (icon/bitmap) title
    at: int         # byte offset of x in the template


@dataclass
class Layout:
    style: int
    rect: tuple
    points: int     # font point size; 0 without DS_SETFONT
    face: str
    controls: list
    at: int         # byte offset of the dialog's x


def dialog_layout(b):
    """The geometry of a DIALOG or DIALOGEX template."""
    r = Reader(b)
    ex = struct.unpack_from('<HH', b, 0) == (1, 0xffff)
    style = struct.unpack_from('<I', b, 12 if ex else 0)[0]
    r.skip(16 if ex else 8)
    count = r.u16()
    dialog_at, rect = r.p, struct.unpack_from('<hhhh', b, r.p)
    r.skip(8)
    r.sz_or_ord()
    r.sz_or_ord()
    r.sz()
    points, face = 0, ''
    if style & 0x40:
        points = r.u16()
        r.skip(4 if ex else 0)
        face = r.sz()
    controls = []
    for i in range(count):
        r.p = (r.p + 3) & ~3
        if ex:
            cstyle = struct.unpack_from('<I', b, r.p + 8)[0]
            at, cid = r.p + 12, struct.unpack_from('<I', b, r.p + 20)[0]
            r.skip(24)
        else:
            cstyle = struct.unpack_from('<I', b, r.p)[0]
            at, cid = r.p + 8, struct.unpack_from('<H', b, r.p + 16)[0]
            r.skip(18)
        if struct.unpack_from('<H', b, r.p)[0] == 0xffff:
            cls = CLASSES.get(b[r.p + 2], hex(b[r.p + 2]))
            r.skip(4)
        else:
            cls = r.sz()
        if struct.unpack_from('<H', b, r.p)[0] == 0xffff:
            text = ''
            r.skip(4)
        else:
            text = r.sz()
        r.skip(r.u16())
        controls.append(Control(i, cid, cls, cstyle, struct.unpack_from('<hhhh', b, at), text, at))
    return Layout(style, rect, points, face, controls, dialog_at)


def place(b, rects):
    """b with rects replaced; rects maps control index -> (x, y, cx, cy), and None -> the dialog's."""
    out, layout = bytearray(b), dialog_layout(b)
    for i, rect in rects.items():
        struct.pack_into('<hhhh', out, layout.at if i is None else layout.controls[i].at, *rect)
    return bytes(out)


def hide(b, indices):
    """b with the controls at indices made invisible and disabled (no mnemonic or tab reaches them)."""
    out, layout = bytearray(b), dialog_layout(b)
    ex = struct.unpack_from('<HH', b, 0) == (1, 0xffff)
    for i in indices:
        at = layout.controls[i].at - (4 if ex else 8)
        style, = struct.unpack_from('<I', out, at)
        struct.pack_into('<I', out, at, (style & ~0x10000000) | 0x08000000)
    return bytes(out)


def parse_strings(block, b):
    r, tokens = Reader(b), []
    for i in range(16):
        n = r.u16()
        tokens.append(Text('string-%d' % ((block - 1) * 16 + i), b[r.p:r.p + 2 * n].decode('utf-16le'), True))
        r.skip(2 * n)
    assert r.p == len(b) or not b[r.p:].strip(b'\0'), block
    return tokens


PARSERS = {RT_MENU: parse_menu, RT_DIALOG: parse_dialog, RT_STRING: parse_strings}


def build(tokens, replace):
    """Serialize tokens; replace maps key -> new text (missing keys keep the original)."""
    out = bytearray()
    for t in tokens:
        if t is ALIGN:
            out += b'\0' * (-len(out) % 4)
        elif isinstance(t, Text):
            s = replace.get(t.key, t.text).encode('utf-16le')
            out += struct.pack('<H', len(s) // 2) + s if t.counted else s + b'\0\0'
        else:
            out += t
    return bytes(out)


def texts(tokens):
    """The translatable strings; a dialog's font face is a slot too, but not text (see fonts)."""
    return [t for t in tokens if isinstance(t, Text) and not t.key.startswith('font-')]


# Dialogs name Japanese faces. On a Chinese system Windows would still find ＭＳ Ｐ明朝 if Japanese fonts
# are installed and draw Chinese with Japanese glyph shapes (黃, 之), so every dialog gets 新細明體/細明體.
FONTS = {'ＭＳ Ｐ明朝': 'PMingLiU', 'ＭＳ 明朝': 'MingLiU', 'ＭＳ Ｐゴシック': 'PMingLiU',
         'ＭＳ ゴシック': 'MingLiU', 'MS UI Gothic': 'PMingLiU', 'MS Shell Dlg': 'MS Shell Dlg',
         'System': 'PMingLiU', 'system': 'PMingLiU'}  # San5's version dialog


def fonts(tokens):
    """{key: replacement face} for the dialog font slots in tokens."""
    out = {}
    for t in tokens:
        if isinstance(t, Text) and t.key.startswith('font-'):
            assert t.text in FONTS, f'{t.key}: no replacement for face {t.text!r}'
            out[t.key] = FONTS[t.text]
    return out


def parsed(pe):
    """[(type, name, lang, tokens)] for every MENU, DIALOG and STRINGTABLE resource."""
    return [(t, n, lang, PARSERS[t](n, b)) for t, n, lang, b in pe.resources() if t in PARSERS]
