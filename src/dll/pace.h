/* 速度: San3-San6 run 1, 2, 4, 8 or 16 times as fast, picked in a 速度 menu next to 畫面 and kept in <tag>.ini [view] speed.
 * The game's own clock reads (timeGetTime, GetTickCount) go on k times as fast from where they are when the
 * speed changes, and its waits (Sleep, SleepEx, WaitForSingleObject) and timers (SetTimer) are k times
 * shorter. Only calls from the game's exe are changed: Windows' own sound and movies keep their pace.
 * Included by san6cht.c. */

static const int g_rates[] = {1, 2, 4, 8, 16};
#define NRATES (int)(sizeof g_rates / sizeof *g_rates)
/* The rate's index: 0x7F40-0x7F80, used by none of San3-San6 (San6's own commands are 0x7D00-0x7E50). System
 * menu commands (San3) keep the low four bits clear. */
#define PACE_ID(i) (0x7F40 + 16 * (i))

static int g_speed = 1;
static HMENU g_pace;
static DWORD g_p_real, g_p_game; /* timeGetTime and the game's clock when the speed was last set */
static FARPROC real(const char *name);

static DWORD real_ms(void) {
    static DWORD(WINAPI * f)(void);
    if (!f) f = (void *)real("timeGetTime");
    return f();
}

/* The game's clock in timeGetTime's terms. */
static DWORD pace_now(void) {
    DWORD now = real_ms();
    return g_p_game + (now - g_p_real) * (DWORD)g_speed;
}

/* ---- timers: kept so that a new speed reaches the ones already running ---- */

typedef struct { HWND h; UINT_PTR id; UINT ms; TIMERPROC fn; } PaceTimer;
static PaceTimer g_ptimers[64];
static CRITICAL_SECTION g_ptimer_lock;

static UINT pace_ms(UINT ms) { return ms / (UINT)g_speed ? ms / (UINT)g_speed : 1; }

static UINT_PTR WINAPI hk_SetTimer(HWND h, UINT_PTR id, UINT ms, TIMERPROC fn) {
    UINT_PTR r = SetTimer(h, id, pace_ms(ms), fn);
    if (!r) return r;
    EnterCriticalSection(&g_ptimer_lock);
    int free = -1, i;
    UINT_PTR key = h ? id : r; /* without a window, Windows names the timer */
    for (i = 0; i < (int)(sizeof g_ptimers / sizeof *g_ptimers); i++) {
        if (g_ptimers[i].ms && g_ptimers[i].h == h && g_ptimers[i].id == key) break;
        if (!g_ptimers[i].ms && free < 0) free = i;
    }
    if (i == (int)(sizeof g_ptimers / sizeof *g_ptimers)) i = free;
    if (i >= 0) g_ptimers[i] = (PaceTimer){h, key, ms ? ms : 1, fn};
    LeaveCriticalSection(&g_ptimer_lock);
    return r;
}

static BOOL WINAPI hk_KillTimer(HWND h, UINT_PTR id) {
    EnterCriticalSection(&g_ptimer_lock);
    for (int i = 0; i < (int)(sizeof g_ptimers / sizeof *g_ptimers); i++)
        if (g_ptimers[i].ms && g_ptimers[i].h == h && g_ptimers[i].id == id) g_ptimers[i].ms = 0;
    LeaveCriticalSection(&g_ptimer_lock);
    return KillTimer(h, id);
}

/* ---- the clock and the waits ---- */

static DWORD WINAPI hk_GetTickCount(void) { return GetTickCount() + (pace_now() - real_ms()); }

/* A wait k times shorter; under a millisecond, none (the thread only yields). San5 naps SleepEx(1) every 50 ms
 * of its clock to spare the processor: at 4 times that is every 12.5 ms, and a nap of 1 ms lasts up to a tick
 * of Windows' clock (15.6 ms), so it slept more than it ran. */
static DWORD pace_wait(DWORD ms) { return ms == INFINITE ? ms : ms / (DWORD)g_speed; }

static void WINAPI hk_Sleep(DWORD ms) { Sleep(pace_wait(ms)); }

static DWORD WINAPI hk_SleepEx(DWORD ms, BOOL alertable) { return SleepEx(pace_wait(ms), alertable); }

static DWORD WINAPI hk_WaitForSingleObject(HANDLE h, DWORD ms) { return WaitForSingleObject(h, pace_wait(ms)); }

/* ---- the 速度 menu ---- */

static void pace_set(int s) {
    if (s == g_speed) return;
    DWORD now = real_ms();
    g_p_game += (now - g_p_real) * (DWORD)g_speed, g_p_real = now; /* the game's clock goes on from where it is */
    g_speed = s;
    EnterCriticalSection(&g_ptimer_lock);
    for (int i = 0; i < (int)(sizeof g_ptimers / sizeof *g_ptimers); i++)
        if (g_ptimers[i].ms && g_ptimers[i].h) SetTimer(g_ptimers[i].h, g_ptimers[i].id, pace_ms(g_ptimers[i].ms), g_ptimers[i].fn);
    LeaveCriticalSection(&g_ptimer_lock);
    char path[MAX_PATH], t[16];
    snprintf(path, sizeof path, "%s\\" TAG ".ini", g_dir);
    snprintf(t, sizeof t, "%d", s);
    WritePrivateProfileStringA("view", "speed", t, path);
    slog("速度: %d 倍", s);
}

static void pace_load(const char *ini) {
    InitializeCriticalSection(&g_ptimer_lock);
    g_p_real = g_p_game = real_ms();
    int s = GetPrivateProfileIntA("view", "speed", 1, ini);
    for (int i = 0; i < NRATES; i++)
        if (g_rates[i] == s) g_speed = s;
}

/* 速度 after 畫面 in menu (the menu bar, or San3's system menu). */
static void pace_menu(HMENU menu) {
    static const wchar_t *const rates[NRATES] = {L"1 倍(&1)", L"2 倍(&2)", L"4 倍(&4)", L"8 倍(&8)", L"16 倍(&6)"};
    if (!g_pace) {
        g_pace = CreatePopupMenu();
        for (int i = 0; i < NRATES; i++) AppendMenuW(g_pace, MF_STRING | MFT_RADIOCHECK, PACE_ID(i), rates[i]);
    }
    AppendMenuW(menu, MF_POPUP, (UINT_PTR)g_pace, L"速度(&P)");
}

static void pace_popup(HMENU m) {
    if (m != g_pace) return;
    for (int i = 0; i < NRATES; i++) { /* enabled: San6's frame greys commands it has no handler for */
        EnableMenuItem(m, PACE_ID(i), MF_BYCOMMAND | MF_ENABLED);
        CheckMenuItem(m, PACE_ID(i), MF_BYCOMMAND | (g_rates[i] == g_speed ? MF_CHECKED : MF_UNCHECKED));
    }
}

/* A WM_COMMAND's or WM_SYSCOMMAND's wParam. */
static int pace_command(WPARAM wp) {
    for (int i = 0; i < NRATES; i++)
        if (LOWORD(wp) == PACE_ID(i) && !HIWORD(wp)) {
            pace_set(g_rates[i]);
            return 1;
        }
    return 0;
}
