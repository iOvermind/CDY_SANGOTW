/* san98cht: proxy winmm.dll for the Steam San1.exe and San2.exe (三國志, 三國志Ⅱ), the PC-98 emulators.
 *
 * The exes are wrapped in SteamStub and never modified on disk. Windows loads this DLL from the game
 * folder in place of the system winmm.dll; it forwards every winmm function and patches the exe's
 * import table (as src/dll5/san5cht.c does), so these calls come here first:
 *
 *   resources     FindResourceA "FD"/"BIN" and the Sizeof/Load/LockResource calls on it serve
 *                 <game>\sanNcht\FD.bin (tools/pc98_fd.py: the Traditional Chinese game disks) instead
 *   HeapFree      the emulator builds its character ROM once at start: it draws every JIS row with
 *                 ＭＳ ゴシック into a 2048x2048 1-bit BMP, loads the BMP into the ROM and frees it
 *                 (docs/notes/san1-survey.md). When that BMP is freed, every kanji and kana cell is
 *                 redrawn in 細明體 (MingLiU), each own code of the game (tools/data/sanN_codes.tsv) gets
 *                 its Chinese character, and the BMP is loaded again with the exe's own loader, found
 *                 by its call site. The half-width (ANK) cells keep the emulator's drawing.
 *   file paths    the save folder 三國志 / 三國志 II is Shift-JIS in the exe: paths are decoded and go to
 *                 the W functions (docs/notes/save-path.md), the INI functions included. A saved disk
 *                 (セーブ(ディスク#n).DAT) gets _cht before .DAT, so Japanese saves stay as they are.
 *   UI            menus, the settings dialog, DrawTextA, message boxes and the window title are decoded
 *                 and translated (g_ui).
 *
 * Everything for the tester goes to <game>\result\sanNcht.log. */
#define _WIN32_WINNT 0x0501
#define _WIN32_IE 0x0600
#include <windows.h>
#include <shlobj.h>
#include <mmsystem.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <wchar.h>
#include "codec.h"
#include "digest.h"
#include "disks.h"

typedef struct { unsigned short sjis, ch; } OwnCode;
#include "codes98.h"

static int g_game;                 /* 1 or 2; 0 outside San1.exe/San2.exe */
static wchar_t g_dir[MAX_PATH];    /* the game folder, no trailing backslash */
static wchar_t g_sub[MAX_PATH];    /* <game>\san1cht or san2cht */
static CRITICAL_SECTION g_lock;
static FILE *g_log;
static wchar_t g_face[LF_FACESIZE] = L"MingLiU";
static HMODULE g_exe;

static void slog(const char *fmt, ...) {
    if (!g_log) return;
    EnterCriticalSection(&g_lock);
    va_list ap;
    va_start(ap, fmt);
    fprintf(g_log, "[%lu] ", GetTickCount());
    vfprintf(g_log, fmt, ap);
    fputc('\n', g_log);
    fflush(g_log);
    va_end(ap);
    LeaveCriticalSection(&g_lock);
}

static void utf8(const wchar_t *w, int n, char *out, int cap) {
    int k = WideCharToMultiByte(CP_UTF8, 0, w, n, out, cap - 1, NULL, NULL);
    out[k > 0 ? k : 0] = 0;
}

/* ---- the inside encoding: Shift-JIS, plus run-time codes for paths ---------------------------- */

int cp932_decode(const unsigned char *s, int n, u16 *out, int cap) {
    return MultiByteToWideChar(932, 0, (const char *)s, n, (wchar_t *)out, cap);
}

int cp932_encode(u16 c, unsigned char out[2]) {
    wchar_t w = c;
    BOOL used = FALSE;
    int n = WideCharToMultiByte(932, WC_NO_BEST_FIT_CHARS, &w, 1, (char *)out, 2, NULL, &used);
    return used ? 0 : n;
}

typedef struct { wchar_t *p; int n; wchar_t small[260]; } Wide;

static wchar_t *widen(Wide *w, const char *s) {
    if (!s) return w->p = NULL;
    int n = lstrlenA(s), cap = n + 3;
    w->p = cap <= 260 ? w->small : HeapAlloc(GetProcessHeap(), 0, cap * sizeof(wchar_t));
    w->n = codec_decode((const unsigned char *)s, n, (u16 *)w->p, cap, NULL, NULL);
    w->p[w->n] = 0;
    return w->p;
}

static void wfree(Wide *w) {
    DWORD e = GetLastError(); /* keep the W call's error for the game */
    if (w->p && w->p != w->small) HeapFree(GetProcessHeap(), 0, w->p);
    SetLastError(e);
}

/* Bytes for the game of w (n units) into out (cap bytes with the NUL); returns the bytes needed. */
static int narrow(const wchar_t *w, int n, char *out, int cap) {
    EnterCriticalSection(&g_lock);
    codec_reserve((const u16 *)w, n);
    LeaveCriticalSection(&g_lock);
    int need = codec_encode((const u16 *)w, n, NULL, 0, NULL);
    if (out && cap > 0) out[codec_encode((const u16 *)w, n, (unsigned char *)out, cap - 1, NULL)] = 0;
    return need;
}

/* ---- the game disks ------------------------------------------------------------------------- */

static unsigned char *g_fd;
static DWORD g_fd_size;
static HRSRC g_fd_res;

static void load_fd(void) {
    wchar_t path[MAX_PATH];
    _snwprintf(path, MAX_PATH, L"%ls\\FD.bin", g_sub);
    HANDLE h = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
    if (h == INVALID_HANDLE_VALUE) { slog("no FD.bin in the patch folder: the game runs in Japanese"); return; }
    DWORD size = GetFileSize(h, NULL), got = 0;
    g_fd = HeapAlloc(GetProcessHeap(), 0, size);
    if (g_fd && ReadFile(h, g_fd, size, &got, NULL) && got == size) {
        g_fd_size = size;
        slog("FD.bin: %lu bytes", size);
    } else {
        slog("FD.bin: read failed");
        g_fd = NULL;
    }
    CloseHandle(h);
}

static int is_name(LPCSTR s, const char *want) {
    return !IS_INTRESOURCE(s) && !lstrcmpiA(s, want);
}

static HRSRC WINAPI hk_FindResourceA(HMODULE m, LPCSTR name, LPCSTR type) {
    HRSRC r = FindResourceA(m, name, type);
    if (is_name(name, "FD") && is_name(type, "BIN")) {
        g_fd_res = r;
        slog("FindResourceA BIN/FD: %s", g_fd ? "served from FD.bin" : "the exe's own");
    }
    return r;
}

static DWORD WINAPI hk_SizeofResource(HMODULE m, HRSRC r) {
    return g_fd && r && r == g_fd_res ? g_fd_size : SizeofResource(m, r);
}

static HGLOBAL WINAPI hk_LoadResource(HMODULE m, HRSRC r) {
    return g_fd && r && r == g_fd_res ? (HGLOBAL)g_fd : LoadResource(m, r);
}

static LPVOID WINAPI hk_LockResource(HGLOBAL g) {
    return g_fd && g == (HGLOBAL)g_fd ? g_fd : LockResource(g);
}

/* ---- the character ROM ---------------------------------------------------------------------- */

#define BMP_SIZE 0x8003E
static LONG g_font_done;
void *g_load_fn, *g_load_bmp; /* for the asm call below */

static const unsigned char LOAD_SITE[] = {0x0c, 0xff, 0x8b, 0xce, 0xe8};  /* or al,0xff; mov ecx,esi; call */
static const unsigned char LOAD_HEAD[] = {0x83, 0xec, 0x10, 0x53, 0x8a, 0xd8, 0xf6, 0xc3, 0x3e};

/* The exe's BMP-to-ROM loader: the call after the ROM is built (or al,0xff; mov ecx,esi; call LOAD;
 * push esi; call free), checked against the loader's first bytes. */
static void *find_loader(void) {
    unsigned char *base = (unsigned char *)g_exe;
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
    IMAGE_SECTION_HEADER *s = IMAGE_FIRST_SECTION(nt);
    for (int i = 0; i < nt->FileHeader.NumberOfSections; i++, s++) {
        if (!(s->Characteristics & IMAGE_SCN_MEM_EXECUTE)) continue;
        unsigned char *p = base + s->VirtualAddress, *end = p + s->Misc.VirtualSize - 16;
        for (; p < end; p++) {
            if (memcmp(p, LOAD_SITE, sizeof LOAD_SITE) || p[9] != 0x56 || p[10] != 0xe8) continue;
            unsigned char *fn = p + 9 + *(LONG *)(p + 5);
            if (fn >= base && fn < base + nt->OptionalHeader.SizeOfImage - 16 && !memcmp(fn, LOAD_HEAD, sizeof LOAD_HEAD))
                return fn;
        }
    }
    return NULL;
}

static int own_code(unsigned sjis) {
    const OwnCode *t = g_game == 1 ? g_san1_codes : g_san2_codes;
    int lo = 0, hi = (g_game == 1 ? (int)(sizeof g_san1_codes / sizeof *t) : (int)(sizeof g_san2_codes / sizeof *t)) - 1;
    while (lo <= hi) {
        int m = (lo + hi) / 2;
        if (t[m].sjis == sjis) return t[m].ch;
        if (t[m].sjis < sjis) lo = m + 1; else hi = m - 1;
    }
    return 0;
}

static unsigned jis_sjis(int hi, int lo) {
    int s1 = (hi + 1) / 2 + (hi <= 0x5e ? 0x70 : 0xb0);
    int s2 = lo + (hi % 2 ? 0x1f : 0x7e);
    if (hi % 2 && s2 >= 0x7f) s2++;
    return (unsigned)(s1 << 8 | s2);
}

/* The character for JIS cell (hi, lo): the game's own code, else its cp932 character in the symbol,
 * kana and kanji rows. 0: keep the emulator's drawing (box drawing, NEC and IBM rows, gaiji rows). */
static wchar_t cell_char(int hi, int lo) {
    unsigned code = jis_sjis(hi, lo);
    int own = own_code(code);
    if (own) return (wchar_t)own;
    if (!((hi >= 0x21 && hi <= 0x27) || (hi >= 0x30 && hi <= 0x74))) return 0;
    unsigned char b[2] = {(unsigned char)(code >> 8), (unsigned char)code};
    wchar_t w;
    return MultiByteToWideChar(932, MB_ERR_INVALID_CHARS, (const char *)b, 2, &w, 1) == 1 ? w : 0;
}

/* Every chosen cell of the BMP (bottom-up, 256 bytes a row, ink a 0 bit) redrawn in g_face. */
static int redraw(unsigned char *bmp) {
    unsigned char *bits = bmp + *(DWORD *)(bmp + 10);
    struct { BITMAPINFOHEADER h; RGBQUAD c[2]; } bi = {{sizeof(BITMAPINFOHEADER), 16, -16, 1, 1, BI_RGB, 0, 0, 0, 2, 2},
                                                       {{0, 0, 0, 0}, {255, 255, 255, 0}}};
    HDC dc = CreateCompatibleDC(NULL);
    void *px;
    HBITMAP b = CreateDIBSection(dc, (BITMAPINFO *)&bi, DIB_RGB_COLORS, &px, NULL, 0);
    HFONT f = CreateFontW(-16, 0, 0, 0, FW_NORMAL, 0, 0, 0, CHINESEBIG5_CHARSET, OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS,
                          NONANTIALIASED_QUALITY, FIXED_PITCH | FF_MODERN, g_face);
    if (!dc || !b || !f) { slog("font: GDI objects failed"); return 0; }
    HGDIOBJ ob = SelectObject(dc, b), of = SelectObject(dc, f);
    TEXTMETRICW tm;
    GetTextMetricsW(dc, &tm);
    wchar_t face[LF_FACESIZE];
    char u[LF_FACESIZE * 3];
    GetTextFaceW(dc, LF_FACESIZE, face);
    utf8(face, -1, u, sizeof u);
    slog("font: %s, height %ld ascent %ld", u, tm.tmHeight, tm.tmAscent);
    int top = 14 - (int)tm.tmAscent; /* baseline on row 14, as tools/pc98_font.py */
    SetTextColor(dc, RGB(0, 0, 0));
    SetBkMode(dc, TRANSPARENT);
    /* The emulator's text layer never shows a cell's last row (row 15): in a San1 screenshot ink lies on
     * rows 1-14 only, and 已 and 士 lose their bottom stroke. The face's ink rows are measured on tall
     * characters and the whole face is lifted, as far as its top margin allows, to end on row 14. */
    int first = 16, last = -1;
    for (const wchar_t *p = L"國已士門畫靈曼"; *p; p++) {
        PatBlt(dc, 0, 0, 16, 16, WHITENESS);
        TextOutW(dc, 0, top, p, 1);
        GdiFlush();
        for (int r = 0; r < 16; r++) {
            const unsigned char *s = (const unsigned char *)px + r * 4;
            if ((s[0] & s[1]) != 0xFF) {
                if (r < first) first = r;
                if (r > last) last = r;
            }
        }
    }
    int lift = last > 14 ? last - 14 : 0;
    if (lift > first) lift = first;
    top -= lift;
    slog("font: ink rows %d-%d, lifted %d", first, last, lift);
    int n = 0;
    for (int hi = 0x21; hi <= 0x7e; hi++) {
        for (int lo = 0x21; lo <= 0x7e; lo++) {
            wchar_t ch = cell_char(hi, lo);
            if (!ch) continue;
            PatBlt(dc, 0, 0, 16, 16, WHITENESS);
            SIZE sz;
            GetTextExtentPoint32W(dc, &ch, 1, &sz);
            TextOutW(dc, sz.cx < 16 ? (16 - sz.cx) / 2 : 0, top, &ch, 1);
            GdiFlush();
            for (int r = 0; r < 16; r++) {
                unsigned char *d = bits + (2047 - (lo * 16 + r)) * 256 + (hi - 0x20) * 2;
                const unsigned char *s = (const unsigned char *)px + r * 4;
                d[0] = s[0];
                d[1] = s[1];
            }
            n++;
        }
    }
    SelectObject(dc, of);
    SelectObject(dc, ob);
    DeleteObject(f);
    DeleteObject(b);
    DeleteDC(dc);
    return n;
}

static void call_loader(void) {
    __asm__ volatile("pushal\n\t"
                     "movl _g_load_bmp, %%ecx\n\t"
                     "movb $0xff, %%al\n\t"
                     "call *_g_load_fn\n\t"
                     "popal" ::: "memory", "cc");
}

static void font(unsigned char *bmp) {
    void *fn = find_loader();
    if (!fn) { slog("font: the ROM loader was not found; the ROM keeps the Japanese font"); return; }
    int n = redraw(bmp);
    g_load_fn = fn;
    g_load_bmp = bmp;
    call_loader();
    slog("font: %d cells redrawn, ROM loaded again by %p", n, fn);
}

static BOOL WINAPI hk_HeapFree(HANDLE heap, DWORD flags, LPVOID p) {
    unsigned char *b = p;
    if (b && !g_font_done && HeapSize(heap, 0, p) >= BMP_SIZE && b[0] == 'B' && b[1] == 'M' &&
        *(DWORD *)(b + 2) == BMP_SIZE && *(DWORD *)(b + 10) == 0x3e &&
        InterlockedIncrement(&g_font_done) == 1)
        font(b);
    return HeapFree(heap, flags, p);
}

/* ---- file paths ----------------------------------------------------------------------------- */

#define WPATH 1024
static LONG g_path_logs;

static void log_path(const char *fn, const wchar_t *w) {
    if (InterlockedIncrement(&g_path_logs) > 300) return;
    char u[WPATH * 3];
    utf8(w, -1, u, sizeof u);
    slog("path %s %s", fn, u);
}

/* A path from the game, decoded; a saved disk セーブ(ディスク#n).DAT becomes セーブ(ディスク#n)_cht.DAT. */
static wchar_t *path_in(Wide *w, const char *fn, const char *s, wchar_t *buf) {
    if (!widen(w, s)) return NULL;
    wchar_t *p = w->p;
    const wchar_t *base = wcsrchr(p, L'\\');
    base = base ? base + 1 : p;
    const wchar_t *dot = wcsrchr(base, L'.');
    if (wcslen(base) >= 4 && fnv1a(base, 4 * sizeof *base) == 0x2800cbacUL /* the save prefix, 4 units */ && dot && !_wcsicmp(dot, L".DAT") && w->n + 5 < WPATH) {
        int k = (int)(dot - p);
        wmemcpy(buf, p, k);
        _snwprintf(buf + k, WPATH - k, L"_cht%ls", dot);
        buf[WPATH - 1] = 0;
        p = buf;
    }
    log_path(fn, p);
    return p;
}

#define SAVE_MAGIC 0x00453839
#define SAVE_CRC_AT 0x48

static int running_disk_crc(unsigned disk, uint32_t *crc) {
    static const unsigned char key_xor[] = {0, 0x00, 0x20};
    static uint32_t crcs[MAX_DISKS];
    static int count = -1;
    EnterCriticalSection(&g_lock);
    if (count < 0) {
        count = g_fd ? fd_disk_crcs(g_fd, g_fd_size, key_xor[g_game], crcs) : 0;
        slog("FD.bin: %d disks", count);
    }
    LeaveCriticalSection(&g_lock);
    if (disk < 1 || disk > (unsigned)count) return 0;
    *crc = crcs[disk - 1];
    return 1;
}

static void carry_save_over(const wchar_t *save) {
    const wchar_t *number = wcsrchr(save, L'#');
    unsigned char head[SAVE_CRC_AT + 4];
    uint32_t now;
    DWORD n = 0;
    HANDLE h = CreateFileW(save, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
    if (h == INVALID_HANDLE_VALUE) return;
    BOOL ok = ReadFile(h, head, sizeof head, &n, NULL) && n == sizeof head;
    CloseHandle(h);
    if (!ok || !number || u32_at(head) != SAVE_MAGIC || !running_disk_crc(wcstoul(number + 1, NULL, 10), &now)) return;
    uint32_t then = u32_at(head + SAVE_CRC_AT);
    if (then == now) return;
    wchar_t backup[WPATH];
    int stem = (int)(wcsrchr(save, L'.') - save);
    if (_snwprintf(backup, WPATH, L"%.*ls_%08x.DAT", stem, save, then) < 0) return;
    if (!CopyFileW(save, backup, TRUE) && GetLastError() != ERROR_FILE_EXISTS) {
        slog("save of disk version %08x: no backup, error %lu", then, GetLastError());
    }
    h = CreateFileW(save, GENERIC_WRITE, 0, NULL, OPEN_EXISTING, 0, NULL);
    ok = h != INVALID_HANDLE_VALUE && SetFilePointer(h, SAVE_CRC_AT, NULL, FILE_BEGIN) == SAVE_CRC_AT &&
         WriteFile(h, &now, sizeof now, &n, NULL) && n == sizeof now;
    if (h != INVALID_HANDLE_VALUE) CloseHandle(h);
    slog("save carried over from disk version %08x to %08x: %s", then, now, ok ? "ok" : "FAILED");
}

static HANDLE WINAPI hk_CreateFileA(LPCSTR name, DWORD acc, DWORD share, LPSECURITY_ATTRIBUTES sa, DWORD disp, DWORD fl,
                                   HANDLE tmpl) {
    Wide w;
    wchar_t buf[WPATH];
    wchar_t *path = path_in(&w, "CreateFileA", name, buf);
    if (path == buf) carry_save_over(path);
    HANDLE h = CreateFileW(path, acc, share, sa, disp, fl, tmpl);
    wfree(&w);
    return h;
}

static BOOL WINAPI hk_CreateDirectoryA(LPCSTR name, LPSECURITY_ATTRIBUTES sa) {
    Wide w;
    wchar_t buf[WPATH];
    BOOL ok = CreateDirectoryW(path_in(&w, "CreateDirectoryA", name, buf), sa);
    wfree(&w);
    return ok;
}

static BOOL WINAPI hk_DeleteFileA(LPCSTR name) {
    Wide w;
    wchar_t buf[WPATH];
    BOOL ok = DeleteFileW(path_in(&w, "DeleteFileA", name, buf));
    wfree(&w);
    return ok;
}

static DWORD WINAPI hk_GetModuleFileNameA(HMODULE h, LPSTR buf, DWORD cap) {
    wchar_t w[WPATH];
    DWORD n = GetModuleFileNameW(h, w, WPATH);
    if (!n || n >= WPATH) return 0;
    DWORD need = (DWORD)narrow(w, (int)n, buf, (int)cap);
    log_path("GetModuleFileNameA", w);
    if (need < cap) return need;
    SetLastError(ERROR_INSUFFICIENT_BUFFER);
    return cap;
}

/* The 文件 (My Documents) folder; the save folder is built on it. */
static BOOL WINAPI hk_SHGetPathFromIDListA(PCIDLIST_ABSOLUTE id, LPSTR buf) {
    wchar_t w[MAX_PATH];
    if (!SHGetPathFromIDListW(id, w)) return FALSE;
    log_path("SHGetPathFromIDListA", w);
    return narrow(w, lstrlenW(w), buf, MAX_PATH) < MAX_PATH;
}

/* 設定.DAT: section, key and value are Shift-JIS too. */
static DWORD WINAPI hk_GetPrivateProfileStringA(LPCSTR app, LPCSTR key, LPCSTR def, LPSTR ret, DWORD size, LPCSTR file) {
    Wide a, k, d, f;
    wchar_t buf[WPATH], out[1024];
    DWORD n = GetPrivateProfileStringW(widen(&a, app), widen(&k, key), widen(&d, def ? def : ""), out, 1024,
                                       path_in(&f, "GetPrivateProfileStringA", file, buf));
    wfree(&a), wfree(&k), wfree(&d), wfree(&f);
    if (!ret || !size) return 0;
    narrow(out, (int)n, ret, (int)size);
    return (DWORD)lstrlenA(ret);
}

static UINT WINAPI hk_GetPrivateProfileIntA(LPCSTR app, LPCSTR key, INT def, LPCSTR file) {
    Wide a, k, f;
    wchar_t buf[WPATH];
    UINT r = GetPrivateProfileIntW(widen(&a, app), widen(&k, key), def, path_in(&f, "GetPrivateProfileIntA", file, buf));
    wfree(&a), wfree(&k), wfree(&f);
    return r;
}

static BOOL WINAPI hk_WritePrivateProfileStringA(LPCSTR app, LPCSTR key, LPCSTR str, LPCSTR file) {
    Wide a, k, s, f;
    wchar_t buf[WPATH];
    BOOL ok = WritePrivateProfileStringW(widen(&a, app), widen(&k, key), widen(&s, str),
                                         path_in(&f, "WritePrivateProfileStringA", file, buf));
    wfree(&a), wfree(&k), wfree(&s), wfree(&f);
    return ok;
}

/* ---- the emulator's own UI ------------------------------------------------------------------ */

/* The emulator's Japanese labels, known by their length in UTF-16 units and the digest of those bytes
 * (digest.h; tools/check_digests.py ui checks them against San1.exe and San2.exe, and `digest <text>`
 * makes a row), and their Traditional Chinese, replaced wherever they occur (longest first where one
 * holds another). */
static const struct { unsigned n; unsigned long jh; const wchar_t *tc; } g_ui[] = {
    {16, 0xe34374b0, L"※回到標題畫面後生效"},
    {17, 0xa11f1b42, L"※結束遊戲後生效"},
    {17, 0xf6f2c3a2, L"※先選上方的數字鍵，"},
    {10, 0xe2f2f0db, L"再按下要指定的按鍵"},
    {9, 0x1a3ec2f1, L"數字鍵設定"},
    {9, 0x68abd582, L"啟動失敗"},
    {19, 0xd2feb948, L"無法初始化 DirectDraw"},
    {12, 0xb32fc05f, L"發生內部錯誤"},
    {9, 0x3775e038, L"要結束遊戲嗎？"},
    {9, 0x8b00729a, L"要回到標題畫面嗎？"},
    {7, 0xd7ce78dc, L"回到標題畫面"},
    {5, 0x5500e1b1, L"畫面模式"},
    {4, 0xc77234d4, L"音效"},
    {4, 0x9232a2b7, L"重設"},
    {5, 0x96961d78, L"取消"},
    {4, 0x0a44db5f, L"磁碟機"},
    {3, 0x0f3f1cd0, L"錯誤"},
    {2, 0x41cda7ec, L"結束"},
    {2, 0x56d27bc4, L"確認"},
};

/* w translated into out (cap units). */
static void ui_tc(const wchar_t *w, wchar_t *out, int cap) {
    int k = 0;
    while (*w && k < cap - 1) {
        unsigned i;
        size_t left = wcslen(w);
        for (i = 0; i < sizeof g_ui / sizeof *g_ui; i++) {
            size_t n = g_ui[i].n;
            if (n <= left && fnv1a(w, n * sizeof *w) == g_ui[i].jh) {
                for (const wchar_t *t = g_ui[i].tc; *t && k < cap - 1; t++) out[k++] = *t;
                w += n;
                break;
            }
        }
        if (i == sizeof g_ui / sizeof *g_ui) out[k++] = *w++;
    }
    out[k] = 0;
}

/* A string from the game: decoded and translated. */
static wchar_t *ui_in(const char *s, wchar_t *out, int cap) {
    Wide w;
    if (!s) return NULL;
    ui_tc(widen(&w, s), out, cap);
    wfree(&w);
    return out;
}

static void ui_menu(HMENU m) {
    if (!m) return;
    for (int i = 0, n = GetMenuItemCount(m); i < n; i++) {
        wchar_t t[256], u[256];
        if (GetMenuStringW(m, i, t, 256, MF_BYPOSITION) > 0) {
            ui_tc(t, u, 256);
            if (wcscmp(t, u)) {
                MENUITEMINFOW mi = {sizeof mi, MIIM_STRING, 0, 0, 0, 0, 0, 0, 0, u, 0, 0};
                SetMenuItemInfoW(m, i, TRUE, &mi);
            }
        }
        ui_menu(GetSubMenu(m, i));
    }
}

static BOOL CALLBACK ui_child(HWND h, LPARAM l) {
    (void)l;
    wchar_t t[256], u[256];
    if (GetWindowTextW(h, t, 256) > 0) {
        ui_tc(t, u, 256);
        if (wcscmp(t, u)) SetWindowTextW(h, u);
    }
    return TRUE;
}

#include "view98.h"

static HWND WINAPI hk_CreateWindowExA(DWORD ex, LPCSTR cls, LPCSTR name, DWORD st, int x, int y, int w, int h, HWND parent,
                                      HMENU menu, HINSTANCE inst, LPVOID param) {
    HWND r = CreateWindowExA(ex, cls, name, st, x, y, w, h, parent, menu, inst, param);
    if (r && name && !parent) {
        wchar_t t[256];
        SetWindowTextW(r, ui_in(name, t, 256));
        ui_menu(GetMenu(r));
        DrawMenuBar(r);
        v_window(r);
    }
    return r;
}

static BOOL WINAPI hk_AppendMenuA(HMENU m, UINT fl, UINT_PTR id, LPCSTR s) {
    wchar_t t[256];
    if (fl & (MF_BITMAP | MF_OWNERDRAW) || !s) return AppendMenuA(m, fl, id, s);
    return AppendMenuW(m, fl, id, ui_in(s, t, 256));
}

static BOOL WINAPI hk_InsertMenuA(HMENU m, UINT at, UINT fl, UINT_PTR id, LPCSTR s) {
    wchar_t t[256];
    if (fl & (MF_BITMAP | MF_OWNERDRAW) || !s) return InsertMenuA(m, at, fl, id, s);
    return InsertMenuW(m, at, fl, id, ui_in(s, t, 256));
}

/* A string of a dialog template: an ordinal (0xFFFF, n) or a 0-terminated UTF-16 string. *s moves past it. */
static const WCHAR *tmpl_sz(const WCHAR **s) {
    const WCHAR *w = *s;
    if (*w == 0xFFFF) { *s = w + 2; return NULL; }
    *s = w + wcslen(w) + 1;
    return w;
}

/* h shows the template's text t as an ANSI window got it: t through the system code page and back. On a
 * Chinese or Western system the kana are '?' by then, so the text no longer matches g_ui; t, the
 * resource's own UTF-16, still does. */
static void ui_tmpl_text(HWND h, const WCHAR *t) {
    wchar_t now[256], ansi_t[256], u[256];
    char a[512];
    if (!h || !t || !*t || GetWindowTextW(h, now, 256) <= 0) return;
    int n = WideCharToMultiByte(CP_ACP, 0, t, -1, a, sizeof a, NULL, NULL);
    if (n <= 0 || MultiByteToWideChar(CP_ACP, 0, a, -1, ansi_t, 256) <= 0) return;
    if (wcscmp(now, ansi_t) && wcscmp(now, t)) return; /* set by the dialog itself since: leave it */
    ui_tc(t, u, 256);
    if (wcscmp(now, u)) SetWindowTextW(h, u);
}

/* The dialog's caption and its controls (paired with the template's items in creation order, checked by
 * id) take the translation of the template's own text. */
static void ui_dialog(HWND d, HINSTANCE inst, LPCSTR tmpl) {
    HRSRC r = FindResourceA(inst, tmpl, (LPCSTR)RT_DIALOG);
    const WORD *w = r ? LockResource(LoadResource(inst, r)) : NULL;
    if (!w) return;
    int ex = w[0] == 1 && w[1] == 0xFFFF;
    DWORD style = ex ? *(const DWORD *)(w + 6) : *(const DWORD *)w;
    int items = ex ? w[8] : w[4];
    const WCHAR *s = (const WCHAR *)(w + (ex ? 13 : 9));
    tmpl_sz(&s);                                  /* menu */
    tmpl_sz(&s);                                  /* class */
    ui_tmpl_text(d, tmpl_sz(&s));                 /* caption */
    if (style & DS_SETFONT) {
        s += ex ? 3 : 1;                          /* point size (EX: weight, italic, charset) */
        tmpl_sz(&s);
    }
    HWND c = GetWindow(d, GW_CHILD);
    for (int i = 0; i < items; i++) {
        s = (const WCHAR *)(((ULONG_PTR)s + 3) & ~(ULONG_PTR)3);
        DWORD id = ex ? *(const DWORD *)(s + 10) : *(const WORD *)(s + 8);
        s += ex ? 12 : 9;
        tmpl_sz(&s);                              /* class */
        const WCHAR *text = tmpl_sz(&s);
        s += 1 + *s / sizeof(WCHAR);              /* creation data: a size in bytes, then the data */
        if (c && (WORD)GetDlgCtrlID(c) == (WORD)id) {
            ui_tmpl_text(c, text);
            c = GetWindow(c, GW_HWNDNEXT);
        }
    }
}

static HWND WINAPI hk_CreateDialogParamA(HINSTANCE inst, LPCSTR tmpl, HWND parent, DLGPROC proc, LPARAM l) {
    HWND d = CreateDialogParamA(inst, tmpl, parent, proc, l);
    if (d) {
        ui_dialog(d, inst, tmpl);
        ui_child(d, 0);
        EnumChildWindows(d, ui_child, 0);
    }
    return d;
}

static int WINAPI hk_DrawTextA(HDC dc, LPCSTR s, int n, LPRECT r, UINT fmt) {
    char tmp[512];
    wchar_t t[512];
    if (!s) return DrawTextA(dc, s, n, r, fmt);
    if (n >= 0) {
        if (n > 511) n = 511;
        memcpy(tmp, s, n);
        tmp[n] = 0;
        s = tmp;
    }
    return DrawTextW(dc, ui_in(s, t, 512), -1, r, fmt);
}

static int WINAPI hk_MessageBoxA(HWND h, LPCSTR text, LPCSTR cap, UINT type) {
    wchar_t t[1024], c[256];
    char u[1024];
    ui_in(text ? text : "", t, 1024);
    utf8(t, -1, u, sizeof u);
    slog("MessageBoxA %s", u);
    return MessageBoxW(h, t, cap ? ui_in(cap, c, 256) : NULL, type);
}

/* ---- import table patch --------------------------------------------------------------------- */

typedef struct { const char *dll, *name; void *hook; void *orig; } Hook;
static Hook g_hooks[] = {
    {"kernel32.dll", "FindResourceA", hk_FindResourceA},
    {"kernel32.dll", "SizeofResource", hk_SizeofResource},
    {"kernel32.dll", "LoadResource", hk_LoadResource},
    {"kernel32.dll", "LockResource", hk_LockResource},
    {"kernel32.dll", "HeapFree", hk_HeapFree},
    {"kernel32.dll", "CreateFileA", hk_CreateFileA},
    {"kernel32.dll", "CreateDirectoryA", hk_CreateDirectoryA},
    {"kernel32.dll", "DeleteFileA", hk_DeleteFileA},
    {"kernel32.dll", "GetModuleFileNameA", hk_GetModuleFileNameA},
    {"kernel32.dll", "GetPrivateProfileStringA", hk_GetPrivateProfileStringA},
    {"kernel32.dll", "GetPrivateProfileIntA", hk_GetPrivateProfileIntA},
    {"kernel32.dll", "WritePrivateProfileStringA", hk_WritePrivateProfileStringA},
    {"shell32.dll", "SHGetPathFromIDListA", hk_SHGetPathFromIDListA},
    {"user32.dll", "CreateWindowExA", hk_CreateWindowExA},
    {"user32.dll", "AppendMenuA", hk_AppendMenuA},
    {"user32.dll", "InsertMenuA", hk_InsertMenuA},
    {"user32.dll", "CreateDialogParamA", hk_CreateDialogParamA},
    {"user32.dll", "DrawTextA", hk_DrawTextA},
    {"user32.dll", "MessageBoxA", hk_MessageBoxA},
    {"ddraw.dll", "DirectDrawCreate", hk_DirectDrawCreate},
    {"user32.dll", "GetCursorPos", hk_GetCursorPos},
    {"user32.dll", "SetCursorPos", hk_SetCursorPos},
    {"user32.dll", "ClipCursor", hk_ClipCursor},
    {"user32.dll", "GetClientRect", hk_GetClientRect},
    {"user32.dll", "MoveWindow", hk_MoveWindow},
    {"kernel32.dll", "GetTickCount", hk_GetTickCount},
};
#define NHOOKS (sizeof g_hooks / sizeof g_hooks[0])

/* Idempotent: an entry already pointing at our hook no longer matches orig and is left alone. HeapFree
 * may come from kernel32 or, forwarded, from ntdll; both addresses are matched. */
static void *g_heapfree_nt;

static int patch_iat(HMODULE mod) {
    unsigned char *base = (unsigned char *)mod;
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
    IMAGE_DATA_DIRECTORY dir = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    if (!dir.VirtualAddress) return 0;
    int patched = 0;
    for (IMAGE_IMPORT_DESCRIPTOR *d = (void *)(base + dir.VirtualAddress); d->Name; d++) {
        for (IMAGE_THUNK_DATA *t = (void *)(base + d->FirstThunk); t->u1.Function; t++) {
            for (unsigned i = 0; i < NHOOKS; i++) {
                void *f = (void *)t->u1.Function;
                if (!g_hooks[i].orig || (f != g_hooks[i].orig && !(g_hooks[i].hook == hk_HeapFree && g_heapfree_nt && f == g_heapfree_nt)))
                    continue;
                DWORD old;
                VirtualProtect(&t->u1.Function, sizeof(void *), PAGE_READWRITE, &old);
                t->u1.Function = (ULONG_PTR)g_hooks[i].hook;
                VirtualProtect(&t->u1.Function, sizeof(void *), old, &old);
                patched++;
            }
        }
    }
    return patched;
}

static void install(void) {
    for (unsigned i = 0; i < NHOOKS; i++) {
        HMODULE m = GetModuleHandleA(g_hooks[i].dll);
        if (!m) m = LoadLibraryA(g_hooks[i].dll);
        g_hooks[i].orig = m ? (void *)GetProcAddress(m, g_hooks[i].name) : NULL;
    }
    HMODULE nt = GetModuleHandleA("ntdll.dll");
    g_heapfree_nt = nt ? (void *)GetProcAddress(nt, "RtlFreeHeap") : NULL;
    slog("import table: %d of %u entries hooked", patch_iat(g_exe), (unsigned)NHOOKS);
}

/* ---- winmm forwarding ----------------------------------------------------------------------- */

static HMODULE g_winmm;
static LONG g_late_patch;

static FARPROC real(const char *name) {
    if (!g_winmm) {
        char path[MAX_PATH];
        GetSystemDirectoryA(path, MAX_PATH);
        lstrcatA(path, "\\winmm.dll");
        g_winmm = LoadLibraryA(path);
    }
    return GetProcAddress(g_winmm, name);
}

/* SteamStub may restore the import table while unpacking; patch again when the game first asks winmm. */
static void late_patch(const char *who) {
    if (g_game && InterlockedIncrement(&g_late_patch) == 1) slog("late import patch (%s): %d entries", who, patch_iat(g_exe));
}

UINT WINAPI px_joyGetNumDevs(void) {
    late_patch("joyGetNumDevs");
    static UINT(WINAPI * f)(void);
    if (!f) f = (void *)real("joyGetNumDevs");
    return f();
}

UINT WINAPI px_midiOutGetNumDevs(void) {
    late_patch("midiOutGetNumDevs");
    static UINT(WINAPI * f)(void);
    if (!f) f = (void *)real("midiOutGetNumDevs");
    return f();
}

/* Everything else the system winmm exports: stubs in forwards.S jump through g_fw. */
extern FARPROC g_fw[];
extern const char *const g_fw_names[];

static int resolve_forwards(void) {
    int miss = 0;
    for (int i = 0; g_fw_names[i]; i++)
        if (!(g_fw[i] = real(g_fw_names[i]))) miss++;
    return miss;
}

/* ---- entry ---------------------------------------------------------------------------------- */

static void read_ini(void) {
    wchar_t path[MAX_PATH], face[LF_FACESIZE];
    _snwprintf(path, MAX_PATH, L"%ls\\san98cht.ini", g_sub);
    if (GetPrivateProfileStringW(L"font", L"face", L"", face, LF_FACESIZE, path)) lstrcpynW(g_face, face, LF_FACESIZE);
    char u[LF_FACESIZE * 3];
    utf8(g_face, -1, u, sizeof u);
    slog("font face: %s", u);
}

BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID reserved) {
    (void)inst; (void)reserved;
    if (reason != DLL_PROCESS_ATTACH) return TRUE;
    g_exe = GetModuleHandleA(NULL);
    InitializeCriticalSection(&g_lock);
    GetModuleFileNameW(NULL, g_dir, MAX_PATH);
    wchar_t *slash = wcsrchr(g_dir, L'\\');
    if (slash) *slash = 0;
    int miss = resolve_forwards();
    /* The launcher loads this DLL too; only the emulators get hooked. */
    if (!slash) return TRUE;
    if (!lstrcmpiW(slash + 1, L"San1.exe")) g_game = 1;
    else if (!lstrcmpiW(slash + 1, L"San2.exe")) g_game = 2;
    else return TRUE;
    _snwprintf(g_sub, MAX_PATH, L"%ls\\san%dcht", g_dir, g_game);
    static const unsigned char leads[] = {0xf1, 0xf2, 0xf3, 0xf4, 0xf5, 0xf6, 0xf7, 0xf8, 0xf9};
    codec_runtime_leads(leads, sizeof leads);
    wchar_t path[MAX_PATH];
    _snwprintf(path, MAX_PATH, L"%ls\\result", g_dir);
    CreateDirectoryW(path, NULL);
    _snwprintf(path, MAX_PATH, L"%ls\\result\\san%dcht.log", g_dir, g_game);
    g_log = _wfopen(path, L"w");
    char u[MAX_PATH * 3];
    utf8(g_dir, -1, u, sizeof u);
    slog("san98cht loaded into San%d.exe in %s; winmm forwards missing: %d", g_game, u, miss);
    v_start();
    read_ini();
    load_fd();
    install();
    return TRUE;
}
