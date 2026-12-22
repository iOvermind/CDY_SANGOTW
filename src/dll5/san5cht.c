/* san5cht: proxy winmm.dll for the Steam San5WPK.exe (三國志Ⅴ with パワーアップキット), spike 1.
 *
 * The exe is wrapped in SteamStub and never modified on disk. Windows loads this DLL from the game
 * folder in place of the system winmm.dll; it forwards every winmm function and patches the exe's
 * import table, the same way as src/dll/san6cht.c, so these calls come here first:
 *
 *   CreateFontA   the game's one font (ＭＳ ゴシック, 16 px, SHIFTJIS_CHARSET) becomes 細明體 (MingLiU)
 *   TextOutA      the game draws one character per call into a 40x32 DIB; the bytes are decoded with
 *                 the 字碼表 (codec.c, san5cht\san5cht.tbl) and drawn with TextOutW
 *   file paths    the save folder 三國志Ⅴ with パワーアップキット is Shift-JIS in the exe; paths are
 *                 decoded and go to the W functions (docs/notes/save-path.md). Run-time codes for
 *                 characters outside cp932 use lead bytes F1-F9, outside San5's custom ranges.
 *   CreateFileA   a data file the game opens for reading from its own folder is read from
 *                 <game>\san5cht\ instead when a patched copy is there; the originals stay untouched
 *   MessageBoxA   decoded and shown with MessageBoxW
 *
 * It also rewrites a few .rdata strings in memory (build/exe_tc5.h from tools/san5_spike.py); .rdata
 * is not encrypted by SteamStub, so this works at load time.
 *
 * Everything for the tester goes to <game>\result\san5cht.log. */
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

#define SUBDIR L"san5cht"

static wchar_t g_dir[MAX_PATH]; /* the game folder, no trailing backslash */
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

static void hexstr(const unsigned char *s, int n, char *out, int cap) {
    int k = 0;
    for (int i = 0; i < n && k + 3 < cap; i++) k += sprintf(out + k, "%02x ", s[i]);
    out[k] = 0;
}

/* ---- the inside encoding -------------------------------------------------------------------- */

int cp932_decode(const unsigned char *s, int n, u16 *out, int cap) {
    return MultiByteToWideChar(932, 0, (const char *)s, n, (wchar_t *)out, cap);
}

int cp932_encode(u16 c, unsigned char out[2]) {
    wchar_t w = c;
    BOOL used = FALSE;
    int n = WideCharToMultiByte(932, WC_NO_BEST_FIT_CHARS, &w, 1, (char *)out, 2, NULL, &used);
    return used ? 0 : n;
}

static int decode(const unsigned char *s, int n, wchar_t *out, int cap) {
    return codec_decode(s, n, (u16 *)out, cap, NULL, NULL);
}

static unsigned char g_in_table[65536 / 8];

static void load_table(void) {
    wchar_t path[MAX_PATH];
    _snwprintf(path, MAX_PATH, L"%ls\\" SUBDIR L"\\san5cht.tbl", g_dir);
    FILE *f = _wfopen(path, L"rb");
    if (!f) { slog("no code table at san5cht\\san5cht.tbl: Chinese test characters will show as junk"); return; }
    char line[256];
    int n = 0;
    while (fgets(line, sizeof line, f)) {
        unsigned code;
        char *eq = strchr(line, '=');
        if (!eq || sscanf(line, "%x", &code) != 1 || code > 0xffff) continue;
        wchar_t w[4];
        int len = MultiByteToWideChar(CP_UTF8, 0, eq + 1, -1, w, 4);
        if (len < 2) continue;
        unsigned cp = w[0];
        if (cp >= 0xd800 && cp < 0xdc00) cp = 0x10000 + ((cp - 0xd800) << 10) + (w[1] - 0xdc00);
        codec_add(code, cp);
        g_in_table[code >> 3] |= 1 << (code & 7);
        n++;
    }
    fclose(f);
    slog("code table: %d entries", n);
}

typedef struct { wchar_t *p; int n; wchar_t small[260]; } Wide;

static wchar_t *widen(Wide *w, const char *s) {
    if (!s) return w->p = NULL;
    int n = lstrlenA(s), cap = n + 3;
    w->p = cap <= 260 ? w->small : HeapAlloc(GetProcessHeap(), 0, cap * sizeof(wchar_t));
    w->n = decode((const unsigned char *)s, n, w->p, cap);
    w->p[w->n] = 0;
    return w->p;
}

static void wfree(Wide *w) {
    DWORD e = GetLastError(); /* keep the W call's error for the game */
    if (w->p && w->p != w->small) HeapFree(GetProcessHeap(), 0, w->p);
    SetLastError(e);
}

/* ---- exe strings ---------------------------------------------------------------------------- */

/* jn, jh: the original string's length and digest (digest.h) */
typedef struct { DWORD rva; int slot, jn; unsigned long jh; const char *tc; } ExeString;
#include "digest.h"
#include "exe_tc5.h"
#define NEXESTR (sizeof g_exe_strings / sizeof g_exe_strings[0])

/* Overwrite each string whose bytes are still the original. Idempotent. */
static void patch_strings(const char *when) {
    int done = 0, already = 0, bad = 0;
    for (unsigned i = 0; i < NEXESTR; i++) {
        const ExeString *e = &g_exe_strings[i];
        char *p = (char *)g_exe + e->rva;
        size_t tl = strlen(e->tc);
        if (!memcmp(p, e->tc, tl + 1)) { already++; continue; }
        if (p[e->jn] || fnv1a(p, e->jn) != e->jh) {
            slog("exe string %06lx: bytes differ from the Japanese, skipped", (unsigned long)e->rva);
            bad++;
            continue;
        }
        DWORD old;
        VirtualProtect(p, e->slot, PAGE_READWRITE, &old);
        memset(p, 0, e->slot);
        memcpy(p, e->tc, tl);
        VirtualProtect(p, e->slot, old, &old);
        done++;
    }
    slog("exe strings (%s): %d patched, %d already, %d skipped of %u", when, done, already, bad, (unsigned)NEXESTR);
}

/* ---- font ----------------------------------------------------------------------------------- */

static void log_metrics(const char *what, HFONT f) {
    HDC dc = CreateCompatibleDC(NULL);
    HGDIOBJ prev = SelectObject(dc, f);
    TEXTMETRICW tm;
    if (GetTextMetricsW(dc, &tm))
        slog("  %s: height %ld ascent %ld descent %ld internal %ld external %ld avewidth %ld maxwidth %ld", what,
             tm.tmHeight, tm.tmAscent, tm.tmDescent, tm.tmInternalLeading, tm.tmExternalLeading, tm.tmAveCharWidth,
             tm.tmMaxCharWidth);
    wchar_t face[LF_FACESIZE];
    char u[LF_FACESIZE * 3];
    if (GetTextFaceW(dc, LF_FACESIZE, face)) {
        utf8(face, -1, u, sizeof u);
        slog("  %s: face Windows chose: %s", what, u);
    }
    SelectObject(dc, prev);
    DeleteDC(dc);
}

static HFONT WINAPI hk_CreateFontA(int h, int w, int esc, int ori, int weight, DWORD it, DWORD un, DWORD so,
                                   DWORD cs, DWORD op, DWORD cp, DWORD q, DWORD pf, LPCSTR face) {
    patch_strings("font");
    Wide orig;
    widen(&orig, face ? face : "");
    char fu[LF_FACESIZE * 3], tu[LF_FACESIZE * 3];
    utf8(orig.p, -1, fu, sizeof fu);
    utf8(g_face, -1, tu, sizeof tu);
    int sub = cs != SYMBOL_CHARSET;
    slog("CreateFontA h=%d w=%d weight=%d charset=%lu pitch=%lu face=%s -> %s", h, w, weight, cs, pf, fu,
         sub ? tu : fu);
    HFONT f = sub ? CreateFontW(h, w, esc, ori, weight, it, un, so, CHINESEBIG5_CHARSET, op, cp, q, pf, g_face)
                  : CreateFontW(h, w, esc, ori, weight, it, un, so, cs, op, cp, q, pf, orig.p);
    wfree(&orig);
    if (sub && f) {
        HFONT game = CreateFontA(h, w, esc, ori, weight, it, un, so, cs, op, cp, q, pf, face);
        log_metrics("game font", game);
        log_metrics("substitute", f);
        DeleteObject(game);
    }
    return f;
}

/* ---- drawing -------------------------------------------------------------------------------- */

static LONG g_text_calls;
static unsigned char g_seen[65536 / 8];

static BOOL WINAPI hk_TextOutA(HDC dc, int x, int y, LPCSTR s, int n) {
    const unsigned char *b = (const unsigned char *)s;
    wchar_t w[512];
    if (n > 500) n = 500;
    int k = decode(b, n, w, 512);
    LONG c = InterlockedIncrement(&g_text_calls);
    unsigned code = n == 2 ? (unsigned)b[0] << 8 | b[1] : 0;
    int first = code && (g_in_table[code >> 3] & (1 << (code & 7))) && !(g_seen[code >> 3] & (1 << (code & 7)));
    if (first) g_seen[code >> 3] |= 1 << (code & 7);
    if (c <= 100 || first) {
        char hex[64], u[64];
        hexstr(b, n > 16 ? 16 : n, hex, sizeof hex);
        utf8(w, k, u, sizeof u);
        slog("TextOutA #%ld at %d,%d [%s] %s%s", c, x, y, hex, u, first ? "  (custom code, first time drawn)" : "");
    }
    return TextOutW(dc, x, y, w, k);
}

static int WINAPI hk_MessageBoxA(HWND h, LPCSTR text, LPCSTR cap, UINT type) {
    Wide t, c;
    widen(&t, text ? text : "");
    widen(&c, cap ? cap : "");
    char u[512];
    utf8(t.p, -1, u, sizeof u);
    slog("MessageBoxA %s", u);
    int r = MessageBoxW(h, t.p, cap ? c.p : NULL, type);
    wfree(&t);
    wfree(&c);
    return r;
}

/* ---- file paths ----------------------------------------------------------------------------- */

#define WPATH 1024
static LONG g_path_logs;

static void log_path(const char *fn, const wchar_t *w, int n) {
    if (InterlockedIncrement(&g_path_logs) > 300) return;
    char u[WPATH * 3];
    utf8(w, n, u, sizeof u);
    slog("path %s %s", fn, u);
}

static wchar_t *path_in(Wide *w, const char *fn, const char *s) {
    if (widen(w, s)) log_path(fn, w->p, w->n);
    return w->p;
}

/* A path from Windows into a game buffer of cap bytes, written only if it fits with its NUL. Returns
 * its length in bytes without the NUL. */
static int path_out(const char *fn, const wchar_t *w, int n, char *out, int cap) {
    DWORD e = GetLastError();
    EnterCriticalSection(&g_lock);
    int full = codec_reserve((const u16 *)w, n) < 0;
    LeaveCriticalSection(&g_lock);
    if (full) slog("%s: run-time codes used up", fn);
    int need = codec_encode((const u16 *)w, n, NULL, 0, NULL);
    if (out && cap > need) out[codec_encode((const u16 *)w, n, (unsigned char *)out, cap - 1, NULL)] = 0;
    log_path(fn, w, n);
    SetLastError(e);
    return need;
}

static DWORD path_answer(const char *fn, const wchar_t *w, DWORD n, char *buf, DWORD cap) {
    if (!n || n >= WPATH) return 0;
    DWORD need = (DWORD)path_out(fn, w, (int)n, buf, (int)cap);
    return need < cap ? need : need + 1;
}

/* <game>\san5cht\<name> when the game opens <name> for reading from its own folder and a patched copy
 * is there; NULL otherwise. */
static int redirect(const wchar_t *name, DWORD acc, DWORD disp, wchar_t *out) {
    if (!name || (acc & (GENERIC_WRITE | GENERIC_ALL)) || disp != OPEN_EXISTING) return 0;
    const wchar_t *base = name;
    for (const wchar_t *p = name; *p; p++)
        if (*p == '\\' || *p == '/' || *p == ':') base = p + 1;
    if (!*base) return 0;
    if (base != name) { /* a directory part: only the game folder itself */
        int dl = (int)(base - name) - 1;
        if (dl != lstrlenW(g_dir) || _wcsnicmp(name, g_dir, dl)) return 0;
    }
    _snwprintf(out, WPATH, L"%ls\\" SUBDIR L"\\%ls", g_dir, base);
    out[WPATH - 1] = 0;
    DWORD at = GetFileAttributesW(out);
    return at != INVALID_FILE_ATTRIBUTES && !(at & FILE_ATTRIBUTE_DIRECTORY);
}

static HANDLE WINAPI hk_CreateFileA(LPCSTR name, DWORD acc, DWORD share, LPSECURITY_ATTRIBUTES sa, DWORD disp, DWORD fl,
                                   HANDLE tmpl) {
    Wide w;
    wchar_t alt[WPATH];
    path_in(&w, "CreateFileA", name);
    HANDLE h;
    if (redirect(w.p, acc, disp, alt)) {
        h = CreateFileW(alt, acc, share, sa, disp, fl, tmpl);
        char u[WPATH * 3];
        utf8(alt, -1, u, sizeof u);
        slog("CreateFileA redirected to %s: %s", u, h == INVALID_HANDLE_VALUE ? "FAILED" : "ok");
    } else {
        h = CreateFileW(w.p, acc, share, sa, disp, fl, tmpl);
    }
    wfree(&w);
    return h;
}

static BOOL WINAPI hk_CreateDirectoryA(LPCSTR name, LPSECURITY_ATTRIBUTES sa) {
    Wide w;
    BOOL ok = CreateDirectoryW(path_in(&w, "CreateDirectoryA", name), sa);
    wfree(&w);
    return ok;
}

static BOOL WINAPI hk_GetDiskFreeSpaceA(LPCSTR root, LPDWORD spc, LPDWORD bps, LPDWORD nfree, LPDWORD total) {
    Wide w;
    BOOL ok = GetDiskFreeSpaceW(path_in(&w, "GetDiskFreeSpaceA", root), spc, bps, nfree, total);
    wfree(&w);
    return ok;
}

static UINT WINAPI hk_GetDriveTypeA(LPCSTR root) {
    Wide w;
    UINT r = GetDriveTypeW(path_in(&w, "GetDriveTypeA", root));
    wfree(&w);
    return r;
}

static DWORD WINAPI hk_GetCurrentDirectoryA(DWORD cap, LPSTR buf) {
    wchar_t w[WPATH];
    return path_answer("GetCurrentDirectoryA", w, GetCurrentDirectoryW(WPATH, w), buf, cap);
}

static DWORD WINAPI hk_GetModuleFileNameA(HMODULE h, LPSTR buf, DWORD cap) {
    wchar_t w[WPATH];
    DWORD n = GetModuleFileNameW(h, w, WPATH);
    if (!n || n >= WPATH) return 0;
    DWORD need = (DWORD)path_out("GetModuleFileNameA", w, (int)n, buf, (int)cap);
    if (need < cap) return need;
    if (cap) buf[codec_encode((const u16 *)w, (int)n, (unsigned char *)buf, (int)cap - 1, NULL)] = 0;
    SetLastError(ERROR_INSUFFICIENT_BUFFER);
    return cap;
}

/* The 文件 (My Documents) folder; the save folder is built on it (0x48504B). */
static BOOL WINAPI hk_SHGetPathFromIDListA(PCIDLIST_ABSOLUTE id, LPSTR buf) {
    wchar_t w[MAX_PATH];
    if (!SHGetPathFromIDListW(id, w)) return FALSE;
    return path_out("SHGetPathFromIDListA", w, lstrlenW(w), buf, MAX_PATH) < MAX_PATH;
}

/* ---- import table patch --------------------------------------------------------------------- */

typedef struct { const char *dll, *name; void *hook; void *orig; } Hook;
static Hook g_hooks[] = {
    {"gdi32.dll", "CreateFontA", hk_CreateFontA},
    {"gdi32.dll", "TextOutA", hk_TextOutA},
    {"user32.dll", "MessageBoxA", hk_MessageBoxA},
    {"kernel32.dll", "CreateFileA", hk_CreateFileA},
    {"kernel32.dll", "CreateDirectoryA", hk_CreateDirectoryA},
    {"kernel32.dll", "GetDiskFreeSpaceA", hk_GetDiskFreeSpaceA},
    {"kernel32.dll", "GetDriveTypeA", hk_GetDriveTypeA},
    {"kernel32.dll", "GetCurrentDirectoryA", hk_GetCurrentDirectoryA},
    {"kernel32.dll", "GetModuleFileNameA", hk_GetModuleFileNameA},
    {"shell32.dll", "SHGetPathFromIDListA", hk_SHGetPathFromIDListA},
};
#define NHOOKS (sizeof g_hooks / sizeof g_hooks[0])

/* Idempotent: an entry already pointing at our hook no longer matches orig and is left alone. */
static int patch_iat(HMODULE mod) {
    unsigned char *base = (unsigned char *)mod;
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
    IMAGE_DATA_DIRECTORY dir = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    if (!dir.VirtualAddress) return 0;
    int patched = 0;
    for (IMAGE_IMPORT_DESCRIPTOR *d = (void *)(base + dir.VirtualAddress); d->Name; d++) {
        for (IMAGE_THUNK_DATA *t = (void *)(base + d->FirstThunk); t->u1.Function; t++) {
            for (unsigned i = 0; i < NHOOKS; i++) {
                if (!g_hooks[i].orig || (void *)t->u1.Function != g_hooks[i].orig) continue;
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
    slog("import table: %d of %u entries hooked", patch_iat(g_exe), (unsigned)NHOOKS);
    patch_strings("load");
}

/* ---- winmm forwarding ----------------------------------------------------------------------- */

static HMODULE g_winmm;
static LONG g_late_patch;
static int g_active; /* set only inside San5WPK.exe */

static FARPROC real(const char *name) {
    if (!g_winmm) {
        char path[MAX_PATH];
        GetSystemDirectoryA(path, MAX_PATH);
        lstrcatA(path, "\\winmm.dll");
        g_winmm = LoadLibraryA(path);
    }
    return GetProcAddress(g_winmm, name);
}

DWORD WINAPI px_timeGetTime(void) {
    /* SteamStub may restore the import table while unpacking; patch again once the game runs. */
    if (g_active && g_late_patch < 2 && InterlockedIncrement(&g_late_patch) == 2) {
        slog("late import patch: %d entries", patch_iat(g_exe));
        patch_strings("late");
    }
    static DWORD(WINAPI * f)(void);
    if (!f) f = (void *)real("timeGetTime");
    return f();
}

MCIERROR WINAPI px_mciSendCommandA(MCIDEVICEID id, UINT msg, DWORD_PTR a, DWORD_PTR b) {
    static MCIERROR(WINAPI * f)(MCIDEVICEID, UINT, DWORD_PTR, DWORD_PTR);
    if (!f) f = (void *)real("mciSendCommandA");
    return f(id, msg, a, b);
}

MCIERROR WINAPI px_mciSendStringA(LPCSTR cmd, LPSTR ret, UINT n, HWND cb) {
    static MCIERROR(WINAPI * f)(LPCSTR, LPSTR, UINT, HWND);
    if (!f) f = (void *)real("mciSendStringA");
    return f(cmd, ret, n, cb);
}

MMRESULT WINAPI px_waveOutOpen(LPHWAVEOUT h, UINT dev, LPCWAVEFORMATEX fmt, DWORD_PTR cb, DWORD_PTR inst, DWORD fl) {
    static MMRESULT(WINAPI * f)(LPHWAVEOUT, UINT, LPCWAVEFORMATEX, DWORD_PTR, DWORD_PTR, DWORD);
    if (!f) f = (void *)real("waveOutOpen");
    return f(h, dev, fmt, cb, inst, fl);
}

BOOL WINAPI px_PlaySoundA(LPCSTR s, HMODULE m, DWORD fl) {
    static BOOL(WINAPI * f)(LPCSTR, HMODULE, DWORD);
    if (!f) f = (void *)real("PlaySoundA");
    return f(s, m, fl);
}

/* Everything else the system winmm exports: stubs in ../dll/forwards.S jump through g_fw. */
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
    wchar_t path[MAX_PATH];
    _snwprintf(path, MAX_PATH, L"%ls\\" SUBDIR L"\\san5cht.ini", g_dir);
    wchar_t face[LF_FACESIZE];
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
    /* The launcher loads this DLL too; only the game itself gets hooked. */
    if (!slash || lstrcmpiW(slash + 1, L"San5WPK.exe") != 0) return TRUE;
    static const unsigned char leads[] = {0xf1, 0xf2, 0xf3, 0xf4, 0xf5, 0xf6, 0xf7, 0xf8, 0xf9};
    codec_runtime_leads(leads, sizeof leads);
    wchar_t path[MAX_PATH];
    _snwprintf(path, MAX_PATH, L"%ls\\result", g_dir);
    CreateDirectoryW(path, NULL);
    _snwprintf(path, MAX_PATH, L"%ls\\result\\san5cht.log", g_dir);
    g_log = _wfopen(path, L"w");
    char u[MAX_PATH * 3];
    utf8(g_dir, -1, u, sizeof u);
    slog("san5cht spike 1 loaded into %s; winmm forwards missing: %d", u, miss);
    g_active = 1;
    read_ini();
    load_table();
    install();
    return TRUE;
}
