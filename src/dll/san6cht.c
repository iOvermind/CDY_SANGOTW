/* san6cht: proxy winmm.dll for the Steam San6WPK.exe (三國志Ⅵ with PK).
 *
 * The exe is wrapped in SteamStub, so it is never modified. Windows loads this DLL from the game
 * folder in place of the system winmm.dll; it forwards the five winmm functions the game uses and
 * patches the exe's import table so the GDI/USER text functions come here first.
 *
 * Text arrives as Shift-JIS bytes. Double-byte codes listed in san6cht.tbl are custom codes for
 * Chinese characters (字碼表); everything else is decoded as real Shift-JIS. The result is drawn
 * with the W (UTF-16) functions in a Chinese font, so neither Big5 nor the system locale matters.
 *
 * Spike extras: san6cht.log records fonts and text calls, and san6_dump.bin is the exe image after
 * SteamStub has decrypted it (for static analysis). */
#include <windows.h>
#include <mmsystem.h>
#include <stdio.h>
#include <stdarg.h>

/* ---- paths, log ---------------------------------------------------------------------------- */

static char g_dir[MAX_PATH];
static CRITICAL_SECTION g_lock;
static FILE *g_log;
static LONG g_text_calls;
static wchar_t g_face[LF_FACESIZE] = L"MingLiU";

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

static void hexstr(const unsigned char *s, int n, char *out, int cap) {
    int k = 0;
    for (int i = 0; i < n && k + 3 < cap; i++) k += sprintf(out + k, "%02x ", s[i]);
    out[k] = 0;
}

static void utf8(const wchar_t *w, int n, char *out, int cap) {
    int k = WideCharToMultiByte(CP_UTF8, 0, w, n, out, cap - 1, NULL, NULL);
    out[k > 0 ? k : 0] = 0;
}

/* ---- code table ----------------------------------------------------------------------------- */

static unsigned g_table[65536]; /* SJIS code -> Unicode code point, 0 = not a custom code */

static void load_table(void) {
    char path[MAX_PATH];
    snprintf(path, sizeof path, "%s\\san6cht.tbl", g_dir);
    FILE *f = fopen(path, "rb");
    if (!f) { slog("no code table at %s", path); return; }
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
        g_table[code] = cp;
        n++;
    }
    fclose(f);
    slog("code table: %d entries", n);
}

static int is_lead(unsigned char b) { return (b >= 0x81 && b <= 0x9f) || (b >= 0xe0 && b <= 0xfc); }

/* Decode game bytes to UTF-16. If dx_in is given (ExtTextOutA spacing, one entry per byte), the
 * matching per-unit spacing is written to dx_out. Returns the number of UTF-16 units. */
static int decode(const unsigned char *s, int n, wchar_t *out, int cap, const INT *dx_in, INT *dx_out) {
    int k = 0;
    for (int i = 0; i < n && k + 2 < cap;) {
        int step = (is_lead(s[i]) && i + 1 < n) ? 2 : 1;
        unsigned cp = step == 2 ? g_table[(s[i] << 8) | s[i + 1]] : 0;
        int units;
        if (cp >= 0x10000) {
            out[k] = 0xd800 + ((cp - 0x10000) >> 10);
            out[k + 1] = 0xdc00 + ((cp - 0x10000) & 0x3ff);
            units = 2;
        } else if (cp) {
            out[k] = (wchar_t)cp;
            units = 1;
        } else {
            units = MultiByteToWideChar(932, 0, (const char *)s + i, step, out + k, cap - k);
            if (units <= 0) { out[k] = L'?'; units = 1; }
        }
        if (dx_in) {
            int w = dx_in[i] + (step == 2 ? dx_in[i + 1] : 0);
            dx_out[k] = w;
            for (int u = 1; u < units; u++) dx_out[k + u] = 0;
        }
        k += units;
        i += step;
    }
    return k;
}

static void log_text(const char *fn, const char *s, int n) {
    LONG c = InterlockedIncrement(&g_text_calls);
    if (c > 2000 && c % 1000) return;
    if (n < 0) n = (int)strlen(s);
    wchar_t w[512];
    char hex[400], u[1024];
    int k = decode((const unsigned char *)s, n > 256 ? 256 : n, w, 512, NULL, NULL);
    hexstr((const unsigned char *)s, n > 64 ? 64 : n, hex, sizeof hex);
    utf8(w, k, u, sizeof u);
    slog("#%ld %s len=%d [%s] %s", c, fn, n, hex, u);
}

/* ---- image dump ----------------------------------------------------------------------------- */

static LONG g_dumped;

static void dump_image(void) {
    if (InterlockedExchange(&g_dumped, 1)) return;
    unsigned char *base = (unsigned char *)GetModuleHandleA(NULL);
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + ((IMAGE_DOS_HEADER *)base)->e_lfanew);
    SIZE_T size = nt->OptionalHeader.SizeOfImage;
    char path[MAX_PATH];
    snprintf(path, sizeof path, "%s\\san6_dump.bin", g_dir);
    FILE *f = fopen(path, "wb");
    if (!f) return;
    static unsigned char zero[4096];
    for (SIZE_T off = 0; off < size; off += 4096) {
        MEMORY_BASIC_INFORMATION mi;
        int ok = VirtualQuery(base + off, &mi, sizeof mi) && mi.State == MEM_COMMIT &&
                 !(mi.Protect & (PAGE_NOACCESS | PAGE_GUARD));
        fwrite(ok ? base + off : zero, 1, 4096, f);
    }
    fclose(f);
    slog("dumped image base=%p size=%lu to %s", base, (unsigned long)size, path);
}

/* ---- hooked text functions ------------------------------------------------------------------ */

static HFONT make_font(const LOGFONTA *a) {
    LOGFONTW w = {0};
    w.lfHeight = a->lfHeight; w.lfWidth = a->lfWidth; w.lfEscapement = a->lfEscapement;
    w.lfOrientation = a->lfOrientation; w.lfWeight = a->lfWeight; w.lfItalic = a->lfItalic;
    w.lfUnderline = a->lfUnderline; w.lfStrikeOut = a->lfStrikeOut;
    w.lfOutPrecision = a->lfOutPrecision; w.lfClipPrecision = a->lfClipPrecision;
    w.lfQuality = a->lfQuality; w.lfPitchAndFamily = a->lfPitchAndFamily;
    /* The game asks for Japanese fonts, and on a Chinese-locale Windows also for a Big5 one whose
       face name arrives in the system code page; every CJK request gets the configured face. */
    BYTE cs = a->lfCharSet;
    int cjk = cs == SHIFTJIS_CHARSET || cs == CHINESEBIG5_CHARSET || cs == GB2312_CHARSET || cs == HANGEUL_CHARSET;
    w.lfCharSet = cjk ? CHINESEBIG5_CHARSET : cs;
    if (cjk) lstrcpynW(w.lfFaceName, g_face, LF_FACESIZE);
    else MultiByteToWideChar(932, 0, a->lfFaceName, -1, w.lfFaceName, LF_FACESIZE);
    char face[LF_FACESIZE * 3];
    wchar_t orig[LF_FACESIZE];
    MultiByteToWideChar(932, 0, a->lfFaceName, -1, orig, LF_FACESIZE);
    utf8(orig, -1, face, sizeof face);
    slog("font h=%ld w=%ld weight=%ld charset=%d pitch=%d face=%s", a->lfHeight, a->lfWidth, a->lfWeight,
         a->lfCharSet, a->lfPitchAndFamily, face);
    dump_image();
    return CreateFontIndirectW(&w);
}

static HFONT WINAPI hk_CreateFontIndirectA(const LOGFONTA *lf) { return make_font(lf); }

static HFONT WINAPI hk_CreateFontA(int h, int w, int esc, int ori, int weight, DWORD it, DWORD un, DWORD so,
                                   DWORD cs, DWORD op, DWORD cp, DWORD q, DWORD pf, LPCSTR face) {
    LOGFONTA lf = {h, w, esc, ori, weight, (BYTE)it, (BYTE)un, (BYTE)so, (BYTE)cs, (BYTE)op, (BYTE)cp, (BYTE)q, (BYTE)pf};
    if (face) lstrcpynA(lf.lfFaceName, face, LF_FACESIZE);
    return make_font(&lf);
}

static BOOL WINAPI hk_TextOutA(HDC dc, int x, int y, LPCSTR s, int n) {
    wchar_t w[1024];
    log_text("TextOutA", s, n);
    return TextOutW(dc, x, y, w, decode((const unsigned char *)s, n, w, 1024, NULL, NULL));
}

static BOOL WINAPI hk_ExtTextOutA(HDC dc, int x, int y, UINT o, const RECT *r, LPCSTR s, UINT n, const INT *dx) {
    wchar_t w[1024];
    INT wdx[1024];
    log_text("ExtTextOutA", s, (int)n);
    if (o & ETO_GLYPH_INDEX) return ExtTextOutA(dc, x, y, o, r, s, n, dx);
    int k = decode((const unsigned char *)s, (int)n, w, 1024, dx, wdx);
    return ExtTextOutW(dc, x, y, o, r, w, k, dx ? wdx : NULL);
}

static LONG WINAPI hk_TabbedTextOutA(HDC dc, int x, int y, LPCSTR s, int n, int nt, const INT *tabs, int org) {
    wchar_t w[1024];
    log_text("TabbedTextOutA", s, n);
    return TabbedTextOutW(dc, x, y, w, decode((const unsigned char *)s, n, w, 1024, NULL, NULL), nt, tabs, org);
}

static int WINAPI hk_DrawTextA(HDC dc, LPCSTR s, int n, LPRECT r, UINT fmt) {
    wchar_t w[2048];
    if (n < 0) n = (int)strlen(s);
    log_text("DrawTextA", s, n);
    return DrawTextW(dc, w, decode((const unsigned char *)s, n, w, 2048, NULL, NULL), r, fmt);
}

static BOOL WINAPI hk_GetTextExtentPoint32A(HDC dc, LPCSTR s, int n, LPSIZE sz) {
    wchar_t w[1024];
    return GetTextExtentPoint32W(dc, w, decode((const unsigned char *)s, n, w, 1024, NULL, NULL), sz);
}

static BOOL WINAPI hk_GetTextExtentPointA(HDC dc, LPCSTR s, int n, LPSIZE sz) {
    wchar_t w[1024];
    return GetTextExtentPointW(dc, w, decode((const unsigned char *)s, n, w, 1024, NULL, NULL), sz);
}

static LONG g_width_logs;
static BOOL WINAPI hk_GetCharWidthA(HDC dc, UINT first, UINT last, LPINT buf) {
    if (InterlockedIncrement(&g_width_logs) <= 50) slog("GetCharWidthA %04x-%04x", first, last);
    return GetCharWidthA(dc, first, last, buf);
}

static BOOL WINAPI hk_SetWindowTextA(HWND h, LPCSTR s) {
    wchar_t w[1024];
    if (!s) return SetWindowTextA(h, s);
    log_text("SetWindowTextA", s, -1);
    int k = decode((const unsigned char *)s, (int)strlen(s), w, 1023, NULL, NULL);
    w[k] = 0;
    return SetWindowTextW(h, w);
}

/* ---- translated resources ------------------------------------------------------------------- */

/* The exe's MENU, DIALOG and STRINGTABLE resources, rebuilt with Chinese text, live in this DLL
 * (tools/build_rsrc.py). A lookup in the exe that this DLL can answer is answered from here; MFC
 * loads dialogs with FindResource + LoadResource, so a handle from here must load from here too. */
static HMODULE g_self, g_exe;
static unsigned char *g_self_end;

static int ours(HMODULE h, LPCSTR name, LPCSTR type) {
    return (!h || h == g_exe) && FindResourceA(g_self, name, type);
}

static int from_self(HRSRC r) {
    return (unsigned char *)r >= (unsigned char *)g_self && (unsigned char *)r < g_self_end;
}

static HRSRC WINAPI hk_FindResourceA(HMODULE h, LPCSTR name, LPCSTR type) {
    return FindResourceA(ours(h, name, type) ? g_self : h, name, type);
}

static HGLOBAL WINAPI hk_LoadResource(HMODULE h, HRSRC r) { return LoadResource(from_self(r) ? g_self : h, r); }

static DWORD WINAPI hk_SizeofResource(HMODULE h, HRSRC r) { return SizeofResource(from_self(r) ? g_self : h, r); }

static HMENU WINAPI hk_LoadMenuA(HINSTANCE h, LPCSTR name) {
    return LoadMenuA(ours(h, name, (LPCSTR)RT_MENU) ? g_self : h, name);
}

/* Strings come out in the system code page: MFC hands them to the status bar, tool tips and message
 * boxes, which are ANSI and convert with that code page anyway. */
static int WINAPI hk_LoadStringA(HINSTANCE h, UINT id, LPSTR buf, int cap) {
    LPCSTR block = MAKEINTRESOURCEA(id / 16 + 1);
    return LoadStringA(ours(h, block, (LPCSTR)RT_STRING) ? g_self : h, id, buf, cap);
}

/* ---- import table patch --------------------------------------------------------------------- */

typedef struct { const char *dll, *name; void *hook; void *orig; } Hook;
static Hook g_hooks[] = {
    {"gdi32.dll", "CreateFontA", hk_CreateFontA},
    {"gdi32.dll", "CreateFontIndirectA", hk_CreateFontIndirectA},
    {"gdi32.dll", "TextOutA", hk_TextOutA},
    {"gdi32.dll", "ExtTextOutA", hk_ExtTextOutA},
    {"gdi32.dll", "GetTextExtentPoint32A", hk_GetTextExtentPoint32A},
    {"gdi32.dll", "GetTextExtentPointA", hk_GetTextExtentPointA},
    {"gdi32.dll", "GetCharWidthA", hk_GetCharWidthA},
    {"user32.dll", "TabbedTextOutA", hk_TabbedTextOutA},
    {"user32.dll", "DrawTextA", hk_DrawTextA},
    {"user32.dll", "SetWindowTextA", hk_SetWindowTextA},
    {"kernel32.dll", "FindResourceA", hk_FindResourceA},
    {"kernel32.dll", "LoadResource", hk_LoadResource},
    {"kernel32.dll", "SizeofResource", hk_SizeofResource},
    {"user32.dll", "LoadMenuA", hk_LoadMenuA},
    {"user32.dll", "LoadStringA", hk_LoadStringA},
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
                if ((void *)t->u1.Function != g_hooks[i].orig) continue;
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
    for (unsigned i = 0; i < NHOOKS; i++)
        g_hooks[i].orig = (void *)GetProcAddress(GetModuleHandleA(g_hooks[i].dll), g_hooks[i].name);
    int n = patch_iat(GetModuleHandleA(NULL));
    slog("import table: %d entries hooked", n);
}

/* ---- winmm forwarding ----------------------------------------------------------------------- */

static HMODULE g_winmm;
static LONG g_late_patch;
static int g_active; /* set only inside San6WPK.exe */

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
    /* SteamStub may restore the import table while unpacking; re-patch once after start-up. */
    if (g_active && g_late_patch < 2 && InterlockedIncrement(&g_late_patch) == 2) {
        int n = patch_iat(GetModuleHandleA(NULL));
        slog("late import patch: %d entries", n);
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

/* Everything else the system winmm exports: stubs in forwards.S jump through g_fw. */
extern FARPROC g_fw[];
extern const char *const g_fw_names[];

static int resolve_forwards(void) {
    int miss = 0;
    for (int i = 0; g_fw_names[i]; i++)
        if (!(g_fw[i] = real(g_fw_names[i]))) miss++;
    return miss;
}

BOOL WINAPI px_PlaySoundA(LPCSTR s, HMODULE m, DWORD fl) {
    static BOOL(WINAPI * f)(LPCSTR, HMODULE, DWORD);
    if (!f) f = (void *)real("PlaySoundA");
    return f(s, m, fl);
}

/* ---- entry ---------------------------------------------------------------------------------- */

static void read_ini(void) {
    char path[MAX_PATH], face[LF_FACESIZE * 3];
    snprintf(path, sizeof path, "%s\\san6cht.ini", g_dir);
    if (GetPrivateProfileStringA("font", "face_utf8", "", face, sizeof face, path))
        MultiByteToWideChar(CP_UTF8, 0, face, -1, g_face, LF_FACESIZE);
}

BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID reserved) {
    (void)reserved;
    if (reason != DLL_PROCESS_ATTACH) return TRUE;
    g_self = inst;
    g_exe = GetModuleHandleA(NULL);
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)((unsigned char *)inst + ((IMAGE_DOS_HEADER *)inst)->e_lfanew);
    g_self_end = (unsigned char *)inst + nt->OptionalHeader.SizeOfImage;
    InitializeCriticalSection(&g_lock);
    GetModuleFileNameA(NULL, g_dir, MAX_PATH);
    char *slash = strrchr(g_dir, '\\');
    if (slash) *slash = 0;
    int miss = resolve_forwards();
    /* The launcher loads this DLL too; only the game itself gets hooked. */
    if (!slash || lstrcmpiA(slash + 1, "San6WPK.exe") != 0) return TRUE;
    char path[MAX_PATH];
    snprintf(path, sizeof path, "%s\\san6cht.log", g_dir);
    g_log = fopen(path, "w");
    slog("san6cht loaded into %s; winmm forwards missing: %d", g_dir, miss);
    g_active = 1;
    read_ini();
    load_table();
    install();
    return TRUE;
}
