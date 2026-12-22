/* 三國志中文化安裝程式: pick steamapps\common, find the six game folders under it, tick which to patch.
   The files to install are appended to this exe by tools/setup_pack.py:
     entries  { u16 path_len; char path[path_len] (UTF-8, "San6WPK/message.s6"); u32 size; u8 data[size]; }
     trailer  { char magic[8] = "SANGOTW1"; u32 count; u32 first_entry_offset; }
   A file the install would replace is first copied to <game>\sangotw_backup\ unless a copy is already
   there, so the backup keeps the first version found and reinstalling never overwrites it. */
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#define _WIN32_IE 0x0600
#include <windows.h>
#include <commctrl.h>
#include <shlobj.h>
#include <stdio.h>

#ifndef VERSION
#define VERSION "0.0.0"
#endif
#define WIDEN2(s) L##s
#define WIDEN(s) WIDEN2(s)

typedef struct {
    const wchar_t *folder, *exe, *name;
    const wchar_t *stale; /* a file an older test build left that must go, or NULL */
} Game;

static const Game GAMES[] = {
    {L"San1", L"San1.exe", L"三國志", NULL},
    {L"San2", L"San2.exe", L"三國志Ⅱ", NULL},
    {L"San3", L"San3.exe", L"三國志Ⅲ", NULL},
    {L"San4WPK", L"San4WPK.exe", L"三國志Ⅳ 威力加強版", L"winmm.dll"},
    {L"San5WPK", L"San5WPK.exe", L"三國志Ⅴ 威力加強版", NULL},
    {L"San6WPK", L"San6WPK.exe", L"三國志Ⅵ 威力加強版", NULL},
};
enum { NGAMES = sizeof GAMES / sizeof *GAMES };
#define BACKUP L"sangotw_backup"

typedef struct { int game; wchar_t rel[MAX_PATH]; DWORD size; DWORD offset; } Entry;

static Entry *g_entries;
static int g_count;
static int g_files_per_game[NGAMES];
static wchar_t g_self[MAX_PATH];

enum { ID_PATH = 100, ID_BROWSE, ID_INSTALL, ID_LOG, ID_CHECK = 200 };
static HWND g_path, g_install, g_log, g_check[NGAMES];
static HFONT g_font;

static void log_line(const wchar_t *fmt, ...)
{
    wchar_t buf[1024];
    va_list ap;
    va_start(ap, fmt);
    _vsnwprintf(buf, 1020, fmt, ap);
    va_end(ap);
    buf[1020] = 0;
    wcscat(buf, L"\r\n");
    int n = GetWindowTextLengthW(g_log);
    SendMessageW(g_log, EM_SETSEL, n, n);
    SendMessageW(g_log, EM_REPLACESEL, FALSE, (LPARAM)buf);
}

static int read_at(HANDLE f, DWORD off, void *buf, DWORD n)
{
    DWORD got;
    return SetFilePointer(f, off, NULL, FILE_BEGIN) != INVALID_SET_FILE_POINTER
        && ReadFile(f, buf, n, &got, NULL) && got == n;
}

static int load_payload(void)
{
    HANDLE f = CreateFileW(g_self, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
    if (f == INVALID_HANDLE_VALUE) return 0;
    DWORD end = GetFileSize(f, NULL);
    struct { char magic[8]; DWORD count, first; } t;
    int ok = end > sizeof t && read_at(f, end - sizeof t, &t, sizeof t) && !memcmp(t.magic, "SANGOTW1", 8);
    if (ok) g_entries = calloc(t.count, sizeof *g_entries);
    DWORD off = ok ? t.first : 0;
    for (DWORD i = 0; ok && i < t.count; i++) {
        unsigned short len;
        char path[MAX_PATH];
        DWORD size;
        ok = read_at(f, off, &len, 2) && len < MAX_PATH && read_at(f, off + 2, path, len)
            && read_at(f, off + 2 + len, &size, 4);
        if (!ok) break;
        path[len] = 0;
        Entry *e = &g_entries[g_count];
        MultiByteToWideChar(CP_UTF8, 0, path, -1, e->rel, MAX_PATH);
        wchar_t *slash = wcschr(e->rel, L'/');
        e->game = -1;
        for (int g = 0; slash && g < NGAMES; g++)
            if ((size_t)(slash - e->rel) == wcslen(GAMES[g].folder) && !_wcsnicmp(e->rel, GAMES[g].folder, slash - e->rel))
                e->game = g;
        for (wchar_t *p = e->rel; *p; p++) if (*p == L'/') *p = L'\\';
        e->size = size;
        e->offset = off + 2 + len + 4;
        off = e->offset + size;
        if (e->game >= 0) g_files_per_game[e->game]++, g_count++;
    }
    CloseHandle(f);
    return ok;
}

/* What went wrong, in the words Windows uses on this machine. */
static const wchar_t *why(void)
{
    static wchar_t buf[256];
    DWORD e = GetLastError();
    if (e == ERROR_SHARING_VIOLATION || e == ERROR_LOCK_VIOLATION) return L"遊戲還開著，請先關閉遊戲";
    if (!FormatMessageW(FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS, NULL, e, 0, buf, 256, NULL))
        _snwprintf(buf, 256, L"錯誤 %lu", e);
    for (wchar_t *p = buf; *p; p++) if (*p == L'\r' || *p == L'\n') *p = 0;
    return buf;
}

static int exists(const wchar_t *p) { return GetFileAttributesW(p) != INVALID_FILE_ATTRIBUTES; }

static void make_parents(wchar_t *path)
{
    for (wchar_t *p = path + 3; *p; p++)
        if (*p == L'\\') { *p = 0; CreateDirectoryW(path, NULL); *p = L'\\'; }
}

static void game_dir(int g, wchar_t *out)
{
    GetWindowTextW(g_path, out, MAX_PATH);
    size_t n = wcslen(out);
    while (n && (out[n - 1] == L'\\' || out[n - 1] == L'/')) out[--n] = 0;
    _snwprintf(out + n, MAX_PATH - n, L"\\%s", GAMES[g].folder);
}

static void scan(void)
{
    int any = 0;
    for (int g = 0; g < NGAMES; g++) {
        wchar_t dir[MAX_PATH], exe[MAX_PATH], text[256];
        game_dir(g, dir);
        _snwprintf(exe, MAX_PATH, L"%s\\%s", dir, GAMES[g].exe);
        int found = exists(exe), ship = g_files_per_game[g] > 0;
        const wchar_t *state = !ship ? L"（這個安裝程式沒有附）" : found ? L"" : L"（找不到）";
        _snwprintf(text, 256, L"%s　%s%s", GAMES[g].name, GAMES[g].folder, state);
        SetWindowTextW(g_check[g], text);
        EnableWindow(g_check[g], found && ship);
        SendMessageW(g_check[g], BM_SETCHECK, found && ship ? BST_CHECKED : BST_UNCHECKED, 0);
        any |= found && ship;
    }
    EnableWindow(g_install, any);
}

/* The user may pick the Steam folder or steamapps instead of steamapps\common: walk down to it. */
static void settle_path(void)
{
    wchar_t p[MAX_PATH], q[MAX_PATH];
    GetWindowTextW(g_path, p, MAX_PATH);
    static const wchar_t *const down[] = {L"\\steamapps\\common", L"\\common"};
    for (int i = 0; i < 2; i++) {
        _snwprintf(q, MAX_PATH, L"%s%s", p, down[i]);
        if (exists(q)) { SetWindowTextW(g_path, q); return; }
    }
}

static int CALLBACK browse_init(HWND w, UINT msg, LPARAM l, LPARAM data)
{
    (void)l;
    if (msg == BFFM_INITIALIZED) SendMessageW(w, BFFM_SETSELECTIONW, TRUE, data);
    return 0;
}

static void browse(HWND owner)
{
    wchar_t cur[MAX_PATH], out[MAX_PATH];
    GetWindowTextW(g_path, cur, MAX_PATH);
    BROWSEINFOW bi = {owner, NULL, out, L"選 Steam 的 steamapps\\common 資料夾", BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE,
                      browse_init, (LPARAM)cur, 0};
    PIDLIST_ABSOLUTE id = SHBrowseForFolderW(&bi);
    if (!id) return;
    if (SHGetPathFromIDListW(id, out)) { SetWindowTextW(g_path, out); settle_path(); }
    CoTaskMemFree(id);
}

static int copy_out(HANDLE self, const Entry *e, const wchar_t *dst)
{
    HANDLE f = CreateFileW(dst, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (f == INVALID_HANDLE_VALUE) return 0;
    static char buf[1 << 16];
    DWORD left = e->size, off = e->offset, put;
    int ok = 1;
    while (ok && left) {
        DWORD n = left < sizeof buf ? left : sizeof buf;
        ok = read_at(self, off, buf, n) && WriteFile(f, buf, n, &put, NULL) && put == n;
        left -= n, off += n;
    }
    CloseHandle(f);
    return ok;
}

/* Keep the first copy of a file this install replaces or removes: <game>\sangotw_backup\<same path>. */
static int back_up(const wchar_t *dir, const wchar_t *sub, int move)
{
    wchar_t src[MAX_PATH], dst[MAX_PATH];
    _snwprintf(src, MAX_PATH, L"%s\\%s", dir, sub);
    if (!exists(src)) return 1;
    _snwprintf(dst, MAX_PATH, L"%s\\" BACKUP L"\\%s", dir, sub);
    if (exists(dst)) return move ? DeleteFileW(src) : 1;
    make_parents(dst);
    return move ? MoveFileW(src, dst) : CopyFileW(src, dst, TRUE);
}

static void install(void)
{
    HANDLE self = CreateFileW(g_self, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
    if (self == INVALID_HANDLE_VALUE) { log_line(L"讀不到安裝程式自己的檔案。"); return; }
    EnableWindow(g_install, FALSE);
    for (int g = 0; g < NGAMES; g++) {
        if (SendMessageW(g_check[g], BM_GETCHECK, 0, 0) != BST_CHECKED) continue;
        wchar_t dir[MAX_PATH];
        game_dir(g, dir);
        int done = 0, failed = 0;
        if (GAMES[g].stale && !back_up(dir, GAMES[g].stale, 1)) {
            log_line(L"%s：舊的 %s 刪不掉（%s）。", GAMES[g].name, GAMES[g].stale, why());
            failed++;
        }
        for (int i = 0; i < g_count && !failed; i++) {
            const Entry *e = &g_entries[i];
            if (e->game != g) continue;
            const wchar_t *sub = e->rel + wcslen(GAMES[g].folder) + 1;
            wchar_t dst[MAX_PATH];
            _snwprintf(dst, MAX_PATH, L"%s\\%s", dir, sub);
            make_parents(dst);
            if (!back_up(dir, sub, 0) || !copy_out(self, e, dst)) {
                log_line(L"%s：%s 寫不進去（%s）。", GAMES[g].name, sub, why());
                failed++;
            } else done++;
        }
        if (!failed) log_line(L"%s：完成，寫入 %d 個檔案。", GAMES[g].name, done);
    }
    CloseHandle(self);
    log_line(L"被覆蓋的原檔放在各遊戲資料夾的 " BACKUP L" 裡。");
    EnableWindow(g_install, TRUE);
}

static void default_path(wchar_t *out)
{
    wchar_t steam[MAX_PATH] = L"C:\\Program Files (x86)\\Steam";
    DWORD n = sizeof steam;
    RegGetValueW(HKEY_CURRENT_USER, L"Software\\Valve\\Steam", L"SteamPath", RRF_RT_REG_SZ, NULL, steam, &n);
    for (wchar_t *p = steam; *p; p++) if (*p == L'/') *p = L'\\';
    _snwprintf(out, MAX_PATH, L"%s\\steamapps\\common", steam);
}

static HWND child(HWND parent, const wchar_t *cls, const wchar_t *text, DWORD style, int x, int y, int w, int h, int id)
{
    UINT dpi = GetDpiForWindow(parent);
    HWND c = CreateWindowExW(0, cls, text, WS_CHILD | WS_VISIBLE | style, MulDiv(x, dpi, 96), MulDiv(y, dpi, 96),
                             MulDiv(w, dpi, 96), MulDiv(h, dpi, 96), parent, (HMENU)(INT_PTR)id, NULL, NULL);
    SendMessageW(c, WM_SETFONT, (WPARAM)g_font, FALSE);
    return c;
}

static LRESULT CALLBACK wndproc(HWND w, UINT msg, WPARAM wp, LPARAM lp)
{
    switch (msg) {
    case WM_CREATE: {
        UINT dpi = GetDpiForWindow(w);
        g_font = CreateFontW(-MulDiv(9, dpi, 72), 0, 0, 0, FW_NORMAL, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0,
                             L"Microsoft JhengHei UI");
        wchar_t path[MAX_PATH];
        default_path(path);
        child(w, L"STATIC", L"Steam 的遊戲資料夾（steamapps\\common）：", 0, 12, 12, 440, 20, 0);
        g_path = child(w, L"EDIT", path, WS_BORDER | ES_AUTOHSCROLL | WS_TABSTOP, 12, 34, 360, 24, ID_PATH);
        child(w, L"BUTTON", L"瀏覽…", BS_PUSHBUTTON | WS_TABSTOP, 380, 33, 72, 26, ID_BROWSE);
        child(w, L"STATIC", L"找到的遊戲（打勾的會安裝中文化）：", 0, 12, 70, 440, 20, 0);
        for (int g = 0; g < NGAMES; g++)
            g_check[g] = child(w, L"BUTTON", GAMES[g].name, BS_AUTOCHECKBOX | WS_TABSTOP, 24, 94 + g * 26, 428, 24, ID_CHECK + g);
        g_install = child(w, L"BUTTON", L"安裝", BS_DEFPUSHBUTTON | WS_TABSTOP, 352, 256, 100, 30, ID_INSTALL);
        g_log = child(w, L"EDIT", L"", WS_BORDER | WS_VSCROLL | ES_MULTILINE | ES_READONLY | ES_AUTOVSCROLL, 12, 296, 440, 110, ID_LOG);
        scan();
        return 0;
    }
    case WM_COMMAND:
        if (LOWORD(wp) == ID_PATH && HIWORD(wp) == EN_CHANGE) scan();
        else if (LOWORD(wp) == ID_BROWSE) browse(w);
        else if (LOWORD(wp) == ID_INSTALL) install();
        return 0;
    case WM_DESTROY:
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcW(w, msg, wp, lp);
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR cmd, int show)
{
    (void)prev, (void)cmd;
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    INITCOMMONCONTROLSEX icc = {sizeof icc, ICC_STANDARD_CLASSES};
    InitCommonControlsEx(&icc);
    CoInitializeEx(NULL, COINIT_APARTMENTTHREADED);
    GetModuleFileNameW(NULL, g_self, MAX_PATH);
    if (!load_payload()) {
        MessageBoxW(NULL, L"安裝程式的資料不完整，請重新下載。", L"三國志中文化", MB_ICONERROR);
        return 1;
    }
    WNDCLASSW wc = {0, wndproc, 0, 0, inst, LoadIconW(inst, MAKEINTRESOURCEW(1)), LoadCursorW(NULL, IDC_ARROW),
                    (HBRUSH)(COLOR_BTNFACE + 1), NULL, L"sangotw_setup"};
    RegisterClassW(&wc);
    DWORD style = WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX;
    HWND w = CreateWindowExW(0, wc.lpszClassName, L"三國志中文化 安裝程式 v" WIDEN(VERSION), style, CW_USEDEFAULT, CW_USEDEFAULT,
                             100, 100, NULL, NULL, inst, NULL);
    UINT dpi = GetDpiForWindow(w);
    RECT r = {0, 0, MulDiv(464, dpi, 96), MulDiv(418, dpi, 96)};
    AdjustWindowRectExForDpi(&r, style, FALSE, 0, dpi);
    SetWindowPos(w, NULL, 0, 0, r.right - r.left, r.bottom - r.top, SWP_NOMOVE | SWP_NOZORDER);
    ShowWindow(w, show);
    MSG m;
    while (GetMessageW(&m, NULL, 0, 0) > 0)
        if (!IsDialogMessageW(w, &m)) { TranslateMessage(&m); DispatchMessageW(&m); }
    return 0;
}
