/* 注音選字 (docs/adr/0003): the name pickers of San4 and San5 with 注音 in place of their kana.
 *
 * A reading is typed, symbol by symbol up to its tone, by clicking the picker's index or on the keyboard (the
 * standard 注音 layout, space the first tone); then the characters read so are listed, from <tag>zy.txt
 * (tools/zhuyin.py) in ㄅㄆㄇㄈ order. The pickers keep their 英數 and 符號 pages; the kana and JIS level 2
 * pages are gone. The reading the game asks next (ルビ) is not asked, and no screen shows one: the lists the
 * game sorts by reading go by the names' strokes instead.
 *
 * San4 (0x4A737F): a grid of 10 x 6 cells shows either the index or a listing, under the buttons ← → 退格
 * 下頁 取消 確定 and the pages. San5 (MojiWindow, 0x4DF038): 50 labelled buttons (5 x 10) beside a listing of
 * 130 cells, ← → 退格 確定 取消 above. */

#ifdef SAN4
#define ZY_FILE "san4zy.txt"
#else
#define ZY_FILE "san5zy.txt"
#endif

static const wchar_t g_zy_order[] = L"ㄅㄆㄇㄈㄉㄊㄋㄌㄍㄎㄏㄐㄑㄒㄓㄔㄕㄖㄗㄘㄙㄧㄨㄩㄚㄛㄜㄝㄞㄟㄠㄡㄢㄣㄤㄥㄦ";
#define ZY_SYMBOLS 37

typedef struct { wchar_t reading[7]; unsigned short code; } ZyLine;
static ZyLine *g_zy;
static int g_zy_n;
static unsigned char *g_zy_strokes; /* by UTF-16 unit */
static unsigned short g_zy_symbol[ZY_SYMBOLS];
static wchar_t g_zy_typed[8]; /* the reading typed: symbols, then a tone digit */
static int g_zy_len;

static unsigned short zy_code(wchar_t w) {
    unsigned char b[4];
    int n = codec_encode((const u16 *)&w, 1, b, sizeof b, NULL);
    return n == 2 ? (unsigned short)(b[0] << 8 | b[1]) : 0;
}

static void zy_load(void) {
    wchar_t path[MAX_PATH];
    game_path(path, WTAG(ZY_FILE));
    FILE *f = _wfopen(path, L"rb");
    if (!f) { slog("注音選字: no " ZY_FILE " in the game folder"); return; }
    g_zy = HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, 16384 * sizeof *g_zy);
    g_zy_strokes = HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, 65536);
    char line[128];
    int missing = 0;
    while (g_zy_n < 16384 && fgets(line, sizeof line, f)) {
        wchar_t w[64];
        int n = MultiByteToWideChar(CP_UTF8, 0, line, -1, w, 64);
        wchar_t *tab = n > 0 ? wcschr(w, L'\t') : NULL;
        if (!tab || tab - w > 6 || !tab[1] || tab[2] != L'\t') continue;
        ZyLine *z = &g_zy[g_zy_n];
        memcpy(z->reading, w, (tab - w) * sizeof *w);
        z->code = zy_code(tab[1]);
        g_zy_strokes[tab[1]] = (unsigned char)_wtoi(tab + 3);
        if (z->code) g_zy_n++;
        else missing++;
    }
    fclose(f);
    for (int i = 0; i < ZY_SYMBOLS; i++) g_zy_symbol[i] = zy_code(g_zy_order[i]);
    slog("注音選字: %d lines, %d without a code; ㄅ is %04X", g_zy_n, missing, g_zy_symbol[0]);
}

#define ZY_THIS __attribute__((thiscall))
static __attribute__((unused)) unsigned char *zy_at(DWORD rva) { return (unsigned char *)g_exe + rva; }
static unsigned char *zy_byte(DWORD va) { return (unsigned char *)g_exe + (va - 0x400000); }
#define ZY_TONES 5
static const wchar_t g_zy_tone_marks[] = L"　ˊˇˋ˙"; /* the first tone is a blank cell */
static int zy_toned(void) { return g_zy_len && g_zy_typed[g_zy_len - 1] >= L'1' && g_zy_typed[g_zy_len - 1] <= L'5'; }
/* Two names (the game's encoding, up to 8 bytes) in stroke order: each character's strokes in turn, the
 * shorter first; < 0, 0 or > 0. */
static int zy_strokes(const unsigned char *name, unsigned char *out) {
    int len = lstrlenA((const char *)name);
    wchar_t w[9];
    int n = decode(name, len < 8 ? len : 8, w, 9, NULL, NULL);
    for (int i = 0; i < n; i++) out[i] = g_zy_strokes[w[i]] ? g_zy_strokes[w[i]] : 99;
    return n;
}

static int zy_by_strokes(const unsigned char *a, const unsigned char *b) {
    unsigned char sa[9], sb[9];
    int na = zy_strokes(a, sa), nb = zy_strokes(b, sb);
    for (int i = 0; i < na && i < nb; i++)
        if (sa[i] != sb[i]) return sa[i] - sb[i];
    return na - nb;
}

/* A symbol or a tone digit added to the reading typed: 0 if it does not go there (a tone first, or twice). A
 * symbol after a tone, or past four, starts a new reading. */
static int zy_push(wchar_t c) {
    int tone = c >= L'1' && c <= L'5';
    if (tone && (!g_zy_len || zy_toned())) return 0;
    if (!tone && (zy_toned() || g_zy_len >= 4)) g_zy_len = 0;
    g_zy_typed[g_zy_len++] = c;
    g_zy_typed[g_zy_len] = 0;
    return 1;
}

/* The reading typed as the game's text: tone marks for the digits, the first tone none. */
static void zy_typed_text(char *out, int cap) {
    wchar_t w[8];
    int n = 0;
    for (int i = 0; i < g_zy_len; i++) {
        wchar_t c = g_zy_typed[i];
        if (c >= L'2' && c <= L'5') w[n++] = g_zy_tone_marks[c - L'1'];
        else if (c != L'1') w[n++] = c;
    }
    int k = codec_encode((const u16 *)w, n, (unsigned char *)out, cap - 1, NULL);
    out[k > 0 ? k : 0] = 0;
}

/* The standard 注音 keyboard: the key of each symbol in 注音 order, then the tones (space the first). */
static const char g_zy_keys[] = "1qaz2wsxedcrfv5tgbyhnujm8ik,9ol.0p;/-";
static const char g_zy_tone_keys[] = " 6347";

/* A typed character as a symbol or tone digit, 0 if neither. */
static wchar_t zy_typed_key(WPARAM wp) {
    char c = (char)tolower((int)wp);
    const char *k = c ? strchr(g_zy_keys, c) : NULL, *t = c ? strchr(g_zy_tone_keys, c) : NULL;
    return k ? g_zy_order[k - g_zy_keys] : t ? (wchar_t)(L'1' + (t - g_zy_tone_keys)) : 0;
}

static void zy_point(unsigned char *site, void *to) {
    unsigned char call[5] = {0xE8};
    *(LONG *)(call + 1) = (LONG)((unsigned char *)to - (site + 5));
    write_code(site, call, 5);
}

static void zy_jump(unsigned char *from, void *to) {
    unsigned char jmp[5] = {0xE9};
    *(LONG *)(jmp + 1) = (LONG)((unsigned char *)to - (from + 5));
    write_code(from, jmp, 5);
}

#ifdef SAN4
static void *g_zy_picker;     /* the picker object while a name is picked */
static int g_zy_naming;
static int zy_call_to(unsigned char *site, DWORD rva) {
    return site[0] == 0xE8 && site + 5 + *(LONG *)(site + 1) == zy_at(rva);
}

#define ZY_RVA_NAME_CALL 0xA21E4   /* call 0x4A737F: the name editor */
#define ZY_RVA_NAME 0xA737F
#define ZY_RVA_INDEX_CALL 0xA676E  /* call 0x4A64B7: one cell of the kana index */
#define ZY_RVA_INDEX 0xA64B7
#define ZY_RVA_LIST_CALL 0xA63F4   /* call 0x4A616B: the cells of a listing */
#define ZY_RVA_LIST 0xA616B
#define ZY_RVA_CELL 0xA6122        /* draws one cell: (x, y, code, colour) */
#define ZY_RVA_SHOW 0xA6BCA        /* shows the index (0, 0) or a listing (1, what) */
#define ZY_RVA_PICK_CALL 0xA70B8   /* call 0x4A6BCA: an index cell picked, its kana listed */
#define ZY_RVA_INPUT_CALL 0xA743D  /* call 0x41373F: the name editor waits for the picker */
#define ZY_RVA_INPUT 0x1373F
#define ZY_RVA_READING 0xA212F     /* asks the reading of an officer record */
#define ZY_RVA_CASES 0xA7128       /* the picker's buttons 0x100-0x10B */
#define ZY_RVA_NO_CASE 0xA7122
#define ZY_RVA_INDEX_LIMIT 0xA7060 /* cmp eax, 0x2C: index cells from 0x2C on are not picked in a name */
#define ZY_READING_FLAG 0x57F3C4   /* 1 while the reading is asked */
#define ZY_PAGE 0x57F3B8           /* byte: pages turned in the listing */
#define ZY_WHAT 0x57F3C0           /* byte: the listing shown */
#define ZY_LISTING 0x57F3DD        /* byte: a listing is shown, not the index */
#define ZY_READING_COPY 0x4ECC09
#define ZY_READING_SHOWN 0x4F9764  /* where 0x403E09 copies a reading to */
#define ZY_RVA_OFFICER 0x3CCF      /* (id) the officer record, its name first */
#define ZY_RVA_GET_READING 0x3E09  /* (id) the officer's reading, for screens */
#define ZY_RVA_GET_CITY_READING 0xC833C /* (city) the city's reading, for screens */
#define ZY_CITY_READING_SHOWN 0x57F970  /* where 0x4C833C copies it to */
#define ZY_RVA_BY_READING 0x73988  /* (a, b) the lists' order by reading */
#define ZY_CELLS 60
#define ZY_INDEX_KANA 0x2C         /* index cells that list; 0x2C on are the other pages */

typedef void(ZY_THIS *ZyCell)(void *, int, int, unsigned, unsigned);
typedef void(ZY_THIS *ZyShow)(void *, unsigned, unsigned);
typedef unsigned(ZY_THIS *ZyIndex)(void *, int, int, unsigned, unsigned, unsigned);
typedef int(ZY_THIS *ZyList)(void *, int, int, unsigned, unsigned *, unsigned *);
static int zy_reading_asked(void) { return *(int *)zy_byte(ZY_READING_FLAG) != 0; }

static int g_zy_start; /* the first candidate of the page shown */

typedef void(ZY_THIS *ZyColour)(void *, unsigned, unsigned);
typedef void(ZY_THIS *ZyMode)(void *, unsigned);
typedef void(ZY_THIS *ZyFill)(void *, int, int, int, int, unsigned, unsigned, unsigned);
typedef void(__cdecl *ZyPrint)(void *, int, int, const char *, const char *);
typedef void(ZY_THIS *ZyLock)(void *, unsigned);
typedef void(ZY_THIS *ZyUnlock)(void *);

/* What has been typed, right of the name (the name's box ends at 176; the cells at 252). */
static void zy_label(void) {
    void *obj = g_zy_picker;
    if (!obj) return;
    void *box = (char *)obj + 0x62, *screen = zy_byte(0x57FA58);
    unsigned fg = *(unsigned *)zy_byte(0x4E9BC0), bg = *(unsigned *)zy_byte(0x4E9BC4);
    static char text[20]; /* the game's print writes into its format string: not a constant */
    zy_typed_text(text, sizeof text);
    ((ZyLock)zy_at(0x8C107))(screen, 1);
    ((ZyColour)zy_at(0x243E6))(box, 0xF, fg);
    ((ZyMode)zy_at(0x2442B))(box, 0);
    ((ZyFill)zy_at(0x249C7))(box, 184, 8, 68, 16, bg, fg, 0);
    ((ZyMode)zy_at(0x2442B))(box, 4);
    if (text[0]) ((ZyPrint)zy_at(0x24380))(box, 184, 8, text, NULL);
    ((ZyUnlock)zy_at(0x8C0F7))(screen);
}

/* The index laid out as the standard 注音 keyboard, a column a key column: tones as digits, the first tone the
 * cells of the last row (the space bar, 空 in its middle), blanks as spaces. */
static const wchar_t g_zy_grid[] =
    L"ㄅㄉ34ㄓ25ㄚㄞㄢ"
    L"ㄆㄊㄍㄐㄔㄗㄧㄛㄟㄣ"
    L"ㄇㄋㄎㄑㄕㄘㄨㄜㄠㄤ"
    L"ㄈㄌㄏㄒㄖㄙㄩㄝㄡㄥ"
    L"111111111ㄦ";

static wchar_t zy_cell(unsigned i) { return i < sizeof g_zy_grid / sizeof *g_zy_grid - 1 ? g_zy_grid[i] : L' '; }

/* One cell of the index. */
static unsigned ZY_THIS zy_index(void *obj, int x, int y, unsigned i, unsigned colour, unsigned other) {
    if (zy_reading_asked() || !g_zy_n) return ((ZyIndex)zy_at(ZY_RVA_INDEX))(obj, x, y, i, colour, other);
    i &= 0xFF;
    g_zy_picker = obj;
    wchar_t c = zy_cell(i);
    unsigned code = c == L' ' ? 0x2020 : zy_code(i == 44 ? L'空' : c >= L'1' && c <= L'5' ? g_zy_tone_marks[c - L'1'] : c);
    if (!code) code = 0x2020;
    ((ZyCell)zy_at(ZY_RVA_CELL))(obj, x + (int)(i % 10) * 24, y + (int)(i / 10) * 24, code, 0x40F);
    if (i == 0 && zy_toned()) g_zy_len = 0; /* back from the candidates: a new reading */
    if (i == 59) zy_label();
    return code;
}

/* The candidates of the reading typed, each once, from the page reached. */
static int ZY_THIS zy_list(void *obj, int x, int y, unsigned what, unsigned *at, unsigned *out) {
    what &= 0xFF;
    if (zy_reading_asked() || !g_zy_n || what >= ZY_INDEX_KANA) return ((ZyList)zy_at(ZY_RVA_LIST))(obj, x, y, what, at, out);
    g_zy_picker = obj;
    static unsigned char seen[65536 / 8];
    memset(seen, 0, sizeof seen);
    int start = *zy_byte(ZY_PAGE) ? (int)*at : 0, found = 0, shown = 0, more = 0;
    for (int i = 0; zy_toned() && i < g_zy_n; i++) {
        const ZyLine *z = &g_zy[i];
        if (wcsncmp(z->reading, g_zy_typed, g_zy_len) || z->reading[g_zy_len]) continue;
        if (seen[z->code >> 3] & (1 << (z->code & 7))) continue;
        seen[z->code >> 3] |= 1 << (z->code & 7);
        if (found++ < start) continue;
        if (shown == ZY_CELLS) { more = 1; break; }
        ((ZyCell)zy_at(ZY_RVA_CELL))(obj, x + shown % 10 * 24, y + shown / 10 * 24, z->code, 0x40B);
        out[shown] = z->code;
        ((unsigned *)((char *)obj + 0xD2))[shown] = z->code;
        shown++;
    }
    g_zy_start = start;
    unsigned next = more ? (unsigned)(start + shown) : 0;
    *at = next;
    *(unsigned *)((char *)obj + 0x1C2) = next;
    zy_label();
    return shown;
}

/* The listing of what was typed, from a candidate on. */
static void zy_list_from(int start) {
    void *obj = g_zy_picker;
    if (!obj) return;
    *(unsigned *)((char *)obj + 0x1C6) = (unsigned)start;
    *zy_byte(ZY_PAGE) = start ? 1 : 0;
    *zy_byte(ZY_WHAT) = 0;
    ((ZyShow)zy_at(ZY_RVA_SHOW))(obj, 1, 0);
}

/* A symbol or tone added to the reading: the candidates once it has its tone, else the reading shown. */
static void zy_add(wchar_t c) {
    if (!zy_push(c)) return;
    if (zy_toned()) zy_list_from(0);
    else zy_label();
}

/* A cell of the index picked (the game would list the kana's kanji). */
static void ZY_THIS zy_index_pick(void *obj, unsigned mode, unsigned cell) {
    cell &= 0xFF;
    if (zy_reading_asked() || !g_zy_n) { ((ZyShow)zy_at(ZY_RVA_SHOW))(obj, mode, cell); return; }
    g_zy_picker = obj;
    wchar_t c = zy_cell(cell);
    if (c != L' ') zy_add(c);
}

static int zy_listing(void) { return *zy_byte(ZY_LISTING) != 0; }

static void zy_turn(int forward) {
    void *obj = g_zy_picker;
    if (!obj || !zy_listing() || !zy_toned()) return;
    if (forward) {
        unsigned next = *(unsigned *)((char *)obj + 0x1C2);
        if (next) zy_list_from((int)next);
    } else if (g_zy_start) {
        zy_list_from(g_zy_start > ZY_CELLS ? g_zy_start - ZY_CELLS : 0);
    }
}

/* A key while a name is picked: 1 if it was the picker's, taken. */
static int zy_key(UINT m, WPARAM wp) {
    if (!g_zy_naming || !g_zy_picker || zy_reading_asked()) return 0;
    if (m == WM_KEYDOWN) {
        if (!zy_listing()) return 0;
        if (wp == VK_LEFT || wp == VK_PRIOR) zy_turn(0);
        else if (wp == VK_RIGHT || wp == VK_NEXT) zy_turn(1);
        else return 0;
        return 1;
    }
    if (m != WM_CHAR) return 0;
    wchar_t z = zy_typed_key(wp);
    if (z) zy_add(z);
    else if ((wp == VK_BACK || wp == VK_ESCAPE) && g_zy_len) {
        g_zy_len = wp == VK_BACK && !zy_toned() ? g_zy_len - 1 : 0;
        if (zy_listing()) ((ZyShow)zy_at(ZY_RVA_SHOW))(g_zy_picker, 0, 0);
        else zy_label();
    } else return 0;
    return 1;
}

/* The picker's answer to the name editor: ← → turn the candidates' pages, 退格 takes back a symbol. */
typedef unsigned(__cdecl *ZyInput)(void);
static unsigned __cdecl zy_input(void) {
    for (;;) {
        unsigned r = ((ZyInput)zy_at(ZY_RVA_INPUT))();
        if (zy_reading_asked() || !g_zy_n) return r;
        if ((r == 2 || r == 3) && zy_listing() && zy_toned()) { zy_turn(r == 3); continue; }
        if (r == 1 && g_zy_len && !zy_toned()) { g_zy_len--; zy_label(); continue; }
        return r;
    }
}

typedef int(__cdecl *ZyName)(char *);
static int __cdecl zy_name(char *buf) {
    g_zy_naming = 1, g_zy_len = 0;
    int r = ((ZyName)zy_at(ZY_RVA_NAME))(buf);
    g_zy_naming = 0, g_zy_picker = NULL;
    return r;
}

/* The reading not asked, never shown, never sorted by: the new officer's is a space, as the game stores an
empty one; 0x403E09, the only way to an officer's reading for a screen, gives an empty string; the lists the
game sorts by reading (forces, cities, officers) go by the names' strokes instead. */
static int __cdecl zy_reading(void *window) {
    (void)window;
    lstrcpyA((char *)zy_byte(ZY_READING_COPY), " ");
    return 1;
}

static const char *__cdecl zy_no_reading(int id) {
    (void)id;
    char *shown = (char *)zy_byte(ZY_READING_SHOWN);
    shown[0] = 0;
    return shown;
}

static const char *__cdecl zy_no_city_reading(int city) {
    (void)city;
    char *shown = (char *)zy_byte(ZY_CITY_READING_SHOWN);
    shown[0] = 0;
    return shown;
}

typedef const unsigned char *(__cdecl *ZyOfficer)(int);

/* 0x473988's contract: 1 when officer a goes after officer b; 0xFFFF (none) goes last. */
static int __cdecl zy_after(int a, int b) {
    if (a == b || b == 0xFFFF) return 0;
    if (a == 0xFFFF) return 1;
    ZyOfficer officer = (ZyOfficer)zy_at(ZY_RVA_OFFICER);
    return zy_by_strokes(officer(a), officer(b)) > 0;
}

static void zy_patch(void) {
    static LONG done;
    if (done || !g_zy_n) return;
    unsigned char *name = zy_at(ZY_RVA_NAME_CALL), *index = zy_at(ZY_RVA_INDEX_CALL), *list = zy_at(ZY_RVA_LIST_CALL);
    unsigned char *reading = zy_at(ZY_RVA_READING), *pick = zy_at(ZY_RVA_PICK_CALL), *input = zy_at(ZY_RVA_INPUT_CALL);
    DWORD *cases = (DWORD *)zy_at(ZY_RVA_CASES);
    static const unsigned char reading_jp[3] = {0x55, 0x8B, 0xEC};
    if (!readable(name, 5) || !zy_call_to(name, ZY_RVA_NAME) || !zy_call_to(index, ZY_RVA_INDEX)
        || !zy_call_to(list, ZY_RVA_LIST) || !zy_call_to(pick, ZY_RVA_SHOW) || !zy_call_to(input, ZY_RVA_INPUT) || memcmp(reading, reading_jp, 3) || cases[7] != 0x4A6F90)
        return; /* not decrypted yet, or another exe */
    zy_point(name, zy_name);
    zy_point(index, zy_index);
    zy_point(list, zy_list);
    zy_point(pick, zy_index_pick);
    zy_point(input, zy_input);
    zy_jump(reading, zy_reading);
    static const unsigned char get_jp[5] = {0x55, 0x8B, 0xEC, 0x6A, 0x0B}, by_jp[6] = {0x55, 0x8B, 0xEC, 0x83, 0xEC, 0x0C};
    unsigned char *get = zy_at(ZY_RVA_GET_READING), *by = zy_at(ZY_RVA_BY_READING);
    static const unsigned char city_jp[5] = {0x55, 0x8B, 0xEC, 0x6A, 0x07};
    unsigned char *city = zy_at(ZY_RVA_GET_CITY_READING);
    int hidden = !memcmp(get, get_jp, 5) + !memcmp(city, city_jp, 5), ordered = !memcmp(by, by_jp, 6);
    if (!memcmp(get, get_jp, 5)) zy_jump(get, zy_no_reading);
    if (!memcmp(city, city_jp, 5)) zy_jump(city, zy_no_city_reading);
    if (ordered) zy_jump(by, zy_after);
    DWORD none = (DWORD)(zy_at(ZY_RVA_NO_CASE));
    write_code((unsigned char *)&cases[7], &none, 4);  /* 平假 */
    write_code((unsigned char *)&cases[8], &none, 4);  /* 片假 */
    write_code((unsigned char *)&cases[11], &none, 4); /* 第二 */
    unsigned char *limit = zy_at(ZY_RVA_INDEX_LIMIT), all = ZY_CELLS;
    if (*limit == ZY_INDEX_KANA) write_code(limit, &all, 1); /* the keyboard's last row too */
    done = 1;
    slog("注音選字: picker patched, readings hidden %d of 2, lists by strokes %d", hidden, ordered);
}
#endif /* SAN4 */

#ifdef SAN5
#define Z5_PICKER 0x4DF038          /* the one MojiWindow */
#define Z5_DRAW 0x4DF084            /* its drawing surface, +0x4C */
#define Z5_SEL 0x7C                 /* the index button selected: what the listing shows */
#define Z5_PAGE 0x80                /* the listing's page */
#define Z5_MODE 0x88                /* 0 a name, 1 the reading, 2 an item */
#define Z5_NONE 0xFFFF              /* no button selected: the 注音 listing */
#define Z5_PAGE_CELLS 130
#define Z5_BUTTONS 50
#define Z5_LISTING_RECT 0x4DF1C4    /* x, y of the listing */
#define Z5_SCREEN 0x4DF698          /* ecx of the begin and end of an update */
#define Z5_FG 0x4C45FC
#define Z5_BG 0x4C4600
#define Z5_LABELS 0x4CC540          /* the index buttons' labels, 50 pointers */
#define Z5_COUNT 0x4CC608           /* by button: the codes it lists, the last, the first */
#define Z5_LAST 0x4CC6D0
#define Z5_FIRST 0x4CC798
#define Z5_EISU 0x2E                /* the game's 英數 and 記號 buttons */
#define Z5_KIGO 0x2F
#define Z5_STEP_READING 0x4CC968    /* the registration's steps that ask the reading */
#define Z5_STEP_READING_AGAIN 0x4CC974
#define Z5_READING 0x4DEF54         /* 10 half-width bytes; 0x4DEF44 its copy */
#define Z5_READING_SAVED 0x4DEF44
#define Z5_NAME 0x4DEFE4            /* 4 dwords, a code each; 0x4DEF60 its copy */
#define Z5_NAME_SAVED 0x4DEF60

typedef void(ZY_THIS *Z5Void)(void *);
typedef void(ZY_THIS *Z5Arg)(void *, unsigned);
typedef unsigned(ZY_THIS *Z5Pick)(void *, int, int);
typedef void(ZY_THIS *Z5Colour)(void *, unsigned, unsigned);
typedef void(ZY_THIS *Z5Fill)(void *, int, int, int, int, unsigned, unsigned, unsigned);
typedef void(__cdecl *Z5Text)(void *, int, int, int, const char *, unsigned);
typedef void(__cdecl *Z5Cell)(void *, int, int, unsigned, unsigned);
typedef unsigned(__cdecl *Z5Input)(void);
typedef const unsigned char *(__cdecl *Z5Name)(int);
typedef int(__cdecl *Z5None)(int);

static void *z5_picker(void) { return zy_byte(Z5_PICKER); }
static unsigned *z5_field(int off) { return (unsigned *)zy_byte(Z5_PICKER + off); }
static void z5_begin(void) { ((Z5Void)zy_byte(0x49E2CC))(zy_byte(Z5_SCREEN)); }
static void z5_end(void) { ((Z5Void)zy_byte(0x49E2B5))(zy_byte(Z5_SCREEN)); }
static void z5_button(unsigned i) { if (i < Z5_BUTTONS) ((Z5Arg)zy_byte(0x494490))(z5_picker(), i); }

/* The index, a row a key column of the standard keyboard (tones as digits), and in the last column 英數,
 * 記號, the first tone (the space bar) and ㄦ. */
static const wchar_t g_z5_grid[Z5_BUTTONS + 1] =
    L"ㄅㄆㄇㄈE" L"ㄉㄊㄋㄌK" L"3ㄍㄎㄏ " L"4ㄐㄑㄒ " L"ㄓㄔㄕㄖ1"
    L"2ㄗㄘㄙ " L"5ㄧㄨㄩ " L"ㄚㄛㄜㄝ " L"ㄞㄟㄠㄡ " L"ㄢㄣㄤㄥㄦ";
static char g_z5_labels[Z5_BUTTONS][12];

static int z5_page_button(unsigned i) { return i < Z5_BUTTONS && (g_z5_grid[i] == L'E' || g_z5_grid[i] == L'K'); }
static int z5_reading_mode(void) { return *z5_field(Z5_MODE) == 1; }
static int z5_zhuyin(void) { return !z5_reading_mode() && !z5_page_button(*z5_field(Z5_SEL)); }

static unsigned short g_z5_found[2048];
static int g_z5_count;

/* The candidates of the reading typed, each once. */
static void z5_find(void) {
    static unsigned char seen[65536 / 8];
    memset(seen, 0, sizeof seen);
    g_z5_count = 0;
    for (int i = 0; zy_toned() && i < g_zy_n && g_z5_count < (int)(sizeof g_z5_found / sizeof *g_z5_found); i++) {
        const ZyLine *z = &g_zy[i];
        if (wcsncmp(z->reading, g_zy_typed, g_zy_len) || z->reading[g_zy_len]) continue;
        if (seen[z->code >> 3] & (1 << (z->code & 7))) continue;
        seen[z->code >> 3] |= 1 << (z->code & 7);
        g_z5_found[g_z5_count++] = z->code;
    }
}

static int z5_pages(void) { return g_z5_count / Z5_PAGE_CELLS + 1; }

/* The 注音 listing, drawn as the game draws a listing (0x497220), and the reading typed where the hidden
 * reading was, above the name (z5_label). */
static void z5_draw(void) {
    void *draw = zy_byte(Z5_DRAW);
    unsigned fg = *(unsigned *)zy_byte(Z5_FG), bg = *(unsigned *)zy_byte(Z5_BG);
    unsigned page = *z5_field(Z5_PAGE);
    ((Z5Fill)zy_byte(0x412650))(draw, 0x170, 0x40, 0xF0, 0x138, bg, fg, 0);
    for (int k = 0; k < Z5_PAGE_CELLS; k++) {
        int n = (int)page * Z5_PAGE_CELLS + k;
        if (n >= g_z5_count) break;
        ((Z5Cell)zy_byte(0x493DD0))(draw, 0x174 + k % 10 * 24, 0x44 + k / 10 * 24, g_z5_found[n], 0x40B);
    }
    ((Z5Colour)zy_byte(0x411960))(draw, 0xF, fg);
    const char *page_format = (const char *)zy_byte(0x4AB990); /* "%2u" */
    ((Z5Text)zy_byte(0x47F1C0))(draw, 0x148, 0x30, 0x10, page_format, page + 1);
    ((Z5Text)zy_byte(0x47F1C0))(draw, 0x160, 0x30, 0x10, page_format, (unsigned)z5_pages());
}

static void z5_label(void) {
    void *draw = zy_byte(Z5_DRAW);
    static char text[20], format[] = "%s";
    zy_typed_text(text, sizeof text);
    ((Z5Colour)zy_byte(0x411960))(draw, 0xF, *(unsigned *)zy_byte(Z5_FG));
    ((Z5Text)zy_byte(0x47F1C0))(draw, 0x84, 0x48, 0x50, format, (unsigned)text);
}

/* After the reading changed: its candidates from their first page, or only the reading over 英數 or 記號. */
static void z5_refresh(void) {
    z5_begin();
    if (z5_zhuyin()) {
        z5_find();
        *z5_field(Z5_PAGE) = 0;
        z5_draw();
    }
    z5_label();
    z5_end();
}

/* Back to the 注音 listing from 英數 or 記號. */
static void z5_leave_page(void) {
    unsigned old = *z5_field(Z5_SEL);
    if (old == Z5_NONE) return;
    *z5_field(Z5_SEL) = Z5_NONE;
    z5_begin();
    z5_button(old);
    z5_end();
}

static void z5_add(wchar_t c) {
    z5_leave_page();
    if (zy_push(c)) z5_refresh();
}

/* The listing drawn (call sites in the full draw and after an index button): the 注音 one unless 英數 or 記號. */
static void ZY_THIS z5_list(void *obj) {
    if (!z5_zhuyin()) { ((Z5Void)zy_byte(0x497220))(obj); return; }
    if (*z5_field(Z5_SEL) == Z5_NONE) z5_draw(), z5_label();
}

/* An index button pressed: the game tracks it (and lists 英數 or 記號); a symbol or tone goes to the reading. */
static void ZY_THIS z5_index(void *obj, unsigned arg) {
    if (z5_reading_mode()) { ((Z5Arg)zy_byte(0x497750))(obj, arg); return; }
    unsigned old = *z5_field(Z5_SEL);
    ((Z5Arg)zy_byte(0x497750))(obj, arg);
    unsigned now = *z5_field(Z5_SEL);
    if (now >= Z5_BUTTONS || z5_page_button(now)) return;
    *z5_field(Z5_SEL) = Z5_NONE;
    z5_begin();
    z5_button(now);
    z5_button(old);
    z5_end();
    wchar_t c = g_z5_grid[now];
    if (c != L' ' && zy_push(c)) z5_refresh();
    else if (z5_page_button(old)) z5_refresh();
}

/* A listing cell clicked: its code (0 for none), put in the name at the cursor (+0x84). */
static unsigned ZY_THIS z5_pick(void *obj, int x, int y) {
    if (!z5_zhuyin()) return ((Z5Pick)zy_byte(0x493F00))(obj, x, y);
    const int *rect = (const int *)zy_byte(Z5_LISTING_RECT);
    int col = (x - rect[0]) / 24, row = (y - rect[1]) / 24;
    if (col < 0 || col > 9 || row < 0 || row > 12) return 0;
    int n = (int)*z5_field(Z5_PAGE) * Z5_PAGE_CELLS + row * 10 + col;
    if (n >= g_z5_count) return 0;
    ((unsigned *)zy_byte(Z5_NAME))[*z5_field(0x84)] = g_z5_found[n]; /* the game's pick stores it too */
    return g_z5_found[n];
}

static void z5_turn(void *obj, int forward) {
    if (!z5_zhuyin()) { ((Z5Void)zy_byte(forward ? 0x4973B0 : 0x497410))(obj); return; }
    unsigned pages = (unsigned)z5_pages(), page = *z5_field(Z5_PAGE);
    unsigned to = (page + (forward ? 1 : pages - 1)) % pages;
    if (to == page) return;
    *z5_field(Z5_PAGE) = to;
    z5_begin();
    z5_draw();
    z5_label();
    z5_end();
}
static void ZY_THIS z5_back(void *obj) { z5_turn(obj, 0); }
static void ZY_THIS z5_forward(void *obj) { z5_turn(obj, 1); }

/* 退格: a symbol of a reading not yet toned, else the name's last character. */
static void ZY_THIS z5_backspace(void *obj) {
    if (!z5_reading_mode() && g_zy_len && !zy_toned()) {
        g_zy_len--;
        z5_refresh();
        return;
    }
    ((Z5Void)zy_byte(0x494110))(obj);
}

static int g_z5_open;

/* The picker waiting for 確定 or 取消, for a name or an item. */
static unsigned __cdecl z5_input(void) {
    g_zy_len = 0, g_z5_count = 0, g_z5_open = 1;
    unsigned r = ((Z5Input)zy_byte(0x40EEF0))();
    g_z5_open = 0, g_zy_len = 0, g_z5_count = 0;
    return r;
}

/* A key while the picker is open: 1 if it was the picker's, taken. */
static int zy_key(UINT m, WPARAM wp) {
    if (!g_z5_open || z5_reading_mode()) return 0;
    if (m == WM_KEYDOWN) {
        if (wp == VK_LEFT || wp == VK_PRIOR) z5_turn(z5_picker(), 0);
        else if (wp == VK_RIGHT || wp == VK_NEXT) z5_turn(z5_picker(), 1);
        else return 0;
        return 1;
    }
    if (m != WM_CHAR) return 0;
    wchar_t z = zy_typed_key(wp);
    if (z) z5_add(z);
    else if (wp == VK_BACK && g_zy_len) {
        g_zy_len = zy_toned() ? 0 : g_zy_len - 1;
        z5_refresh();
    } else if (wp == VK_BACK) {
        z5_begin();
        ((Z5Void)zy_byte(0x494110))(z5_picker());
        z5_end();
    } else if (wp == VK_ESCAPE && g_zy_len) {
        g_zy_len = 0;
        z5_refresh();
    } else return 0;
    return 1;
}

/* The reading not asked: blank, the name and the blank kept as 確定 in the reading would keep them. */
static int __cdecl z5_reading(void) {
    memset(zy_byte(Z5_READING), ' ', 10);
    memcpy(zy_byte(Z5_NAME_SAVED), zy_byte(Z5_NAME), 16);
    memcpy(zy_byte(Z5_READING_SAVED), zy_byte(Z5_READING), 10);
    return 1;
}

static const char *__cdecl z5_no_reading(int id) {
    (void)id;
    char *shown = (char *)zy_byte(0x4CF7A8);
    shown[0] = 0;
    return shown;
}

static const char *__cdecl z5_no_city_reading(int city) {
    (void)city;
    char *shown = (char *)zy_byte(0x4DD51C);
    shown[0] = 0;
    return shown;
}

/* 0x403DF0's contract, the bubble sort's step: ids[i] and ids[j] swapped when out of order (descending with
 * flag 0), 1 if swapped. Officers that are none (0x443FF0) go last. */
static int __cdecl z5_order(int flag, int i, int j, unsigned *ids) {
    Z5None none = (Z5None)zy_byte(0x443FF0);
    Z5Name name = (Z5Name)zy_byte(0x4025C0);
    int a = (int)ids[i], b = (int)ids[j], na = none(a) != 0, nb = none(b) != 0, c;
    if (na || nb) c = na - nb;
    else {
        unsigned char sa[12], sb[12];
        lstrcpynA((char *)sa, (const char *)name(a), sizeof sa); /* its copies rotate: kept before the next */
        lstrcpynA((char *)sb, (const char *)name(b), sizeof sb);
        c = zy_by_strokes(sa, sb);
    }
    int swap = flag ? c > 0 : c < 0;
    if (swap) ids[i] = (unsigned)b, ids[j] = (unsigned)a;
    return swap;
}

static int z5_call(DWORD site, DWORD to) {
    unsigned char *p = zy_byte(site);
    return p[0] == 0xE8 && p + 5 + *(LONG *)(p + 1) == zy_byte(to);
}

static void z5_write(DWORD va, const void *b, unsigned n) { write_code(zy_byte(va), b, n); }

static void zy_patch(void) {
    static LONG done;
    if (done || !g_zy_n) return;
    static const DWORD calls[][2] = {
        {0x497A0C, 0x497750}, {0x4975C6, 0x497220}, {0x49780D, 0x497220}, {0x493FDE, 0x493F00},
        {0x497883, 0x497410}, {0x497890, 0x4973B0}, {0x497876, 0x494110}, {0x496E2D, 0x40EEF0}, {0x496E6D, 0x40EEF0}};
    static const unsigned char getter[] = {0x8B, 0x44, 0x24, 0x04, 0x6A, 0x0B, 0x68, 0xA8, 0xF7, 0x4C, 0x00},
        city_getter[] = {0x8B, 0x44, 0x24, 0x04, 0x6A, 0x07, 0x68, 0x1C, 0xD5, 0x4D, 0x00},
        open_sel[] = {0x89, 0x57, 0x7C}, draw_reading[] = {0x74, 0x41}, set_reading[] = {0x33, 0xDB},
        order[] = {0x68, 0xF0, 0x3D, 0x40, 0x00};
    if (!readable(zy_byte(0x497A0C), 5)) return;
    for (unsigned k = 0; k < sizeof calls / sizeof *calls; k++)
        if (!z5_call(calls[k][0], calls[k][1])) return; /* not decrypted yet, or another exe */
    if (*(DWORD *)zy_byte(Z5_STEP_READING) != 0x496DE0 || *(DWORD *)zy_byte(Z5_STEP_READING_AGAIN) != 0x496DE0
        || memcmp(zy_byte(0x402730), getter, sizeof getter) || memcmp(zy_byte(0x4928C0), city_getter, sizeof city_getter)
        || memcmp(zy_byte(0x4943E8), open_sel, 3) || memcmp(zy_byte(0x4976A9), draw_reading, 2)
        || memcmp(zy_byte(0x494E9F), set_reading, 2) || memcmp(zy_byte(0x403EFC), order, 5)) {
        slog("注音選字: San5's picker is not as expected; left alone");
        done = 1;
        return;
    }
    void *to[] = {z5_index, z5_list, z5_list, z5_pick, z5_back, z5_forward, z5_backspace, z5_input, z5_input};
    for (unsigned k = 0; k < sizeof calls / sizeof *calls; k++) zy_point(zy_byte(calls[k][0]), to[k]);
    /* the index: labels, and the 英數 and 記號 buttons' codes where their labels now are */
    for (int i = 0; i < Z5_BUTTONS; i++) {
        wchar_t c = g_z5_grid[i];
        const wchar_t *label = c == L'E' ? L"英數" : c == L'K' ? L"記號" : c == L'1' ? L"一聲(空)" : c == L'2' ? L"ˊ二聲"
                             : c == L'3' ? L"ˇ三聲" : c == L'4' ? L"ˋ四聲" : c == L'5' ? L"˙輕聲" : c == L' ' ? L"" : NULL;
        wchar_t one[2] = {c, 0};
        if (!label) label = one;
        int k = codec_encode((const u16 *)label, lstrlenW(label), (unsigned char *)g_z5_labels[i], 11, NULL);
        g_z5_labels[i][k > 0 ? k : 0] = 0;
        char *p = g_z5_labels[i];
        z5_write(Z5_LABELS + 4 * i, &p, 4);
        unsigned from = c == L'E' ? Z5_EISU : c == L'K' ? Z5_KIGO : 0;
        if (from) {
            z5_write(Z5_COUNT + 4 * i, zy_byte(Z5_COUNT + 4 * from), 4);
            z5_write(Z5_LAST + 4 * i, zy_byte(Z5_LAST + 4 * from), 4);
            z5_write(Z5_FIRST + 4 * i, zy_byte(Z5_FIRST + 4 * from), 4);
        }
    }
    static const unsigned char none_sel[] = {0x89, 0x47, 0x7C}, skip_reading[] = {0xEB, 0x41}, skip_set[] = {0xEB, 0x36};
    z5_write(0x4943E8, none_sel, 3);      /* opened on the 注音 listing (eax is 0xFFFF), not on 平仮名 */
    z5_write(0x4976A9, skip_reading, 2);  /* the picker draws no reading */
    z5_write(0x494E9F, skip_set, 2);      /* nor the registration's settings */
    DWORD step = (DWORD)z5_reading;
    z5_write(Z5_STEP_READING, &step, 4);
    z5_write(Z5_STEP_READING_AGAIN, &step, 4);
    zy_jump(zy_byte(0x402730), z5_no_reading);
    zy_jump(zy_byte(0x4928C0), z5_no_city_reading);
    DWORD by = (DWORD)z5_order;
    z5_write(0x403EFD, &by, 4);
    done = 1;
    slog("注音選字: San5's picker patched");
}
#endif /* SAN5 */
