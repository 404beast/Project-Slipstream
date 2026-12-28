/* Mouse and keyboard play: the game without a controller.
 *
 * Mouse. The game polls a USB mouse of its own (cellMouseInit at boot, then
 * cellMouseGetInfo / cellMouseGetDataList each frame on its input thread,
 * func_00A4D11C in BCUS98296), and its menu framework has a mouse cursor
 * (the executable's strings name getMousePosition, setMousePosition,
 * setMousePositionOnFocus and DefaultFreeCursorMode). The runtime turned
 * that init away (it allowed 2 mice, the game asks for 7) and nothing fed
 * cellMouse. This subclasses the game window and sends its mouse there:
 *   moves    deltas in the game's 1280x720 picture (GT6_KBM_MOUSE_SCALE,
 *            percent, default 100). A PS3 mouse is relative, so when the
 *            cursor comes into the picture the game's pointer is first sent
 *            far up and left, into its corner, then to the cursor's place
 *            (GT6_KBM_HOME=0: not).
 *   buttons  left, right, middle as mouse buttons 1-3; the wheel as notches.
 *
 * Keys, through cellPad's g_pad_extra_hook (port 0, over a controller too):
 *   throttle / brake / steer (W S A D): in a race the game's accelerate and
 *            brake (Cross and Square, or R2 and L2 under Modern controls)
 *            and the left stick, at once: the game eases the wheels itself.
 *            GT6_KBM_STEER_MS=<ms> eases the stick as well (110 before,
 *            which came on top); in menus the d-pad. A key still held
 *            when a menu opens does nothing there until it is let go
 *   look (I K J L): the right stick
 *   Escape: Start in a race (pause, and again to resume), Circle elsewhere
 *            (back / cancel). Shift+Escape asks to quit, as Escape did
 *            ([input] escape = "quit" keeps Escape for that). BCUS98296 has
 *            no screen roles, so there "in a race" is "no menu has the
 *            input", from the menu cursor's hook; without the hook (GT6_KBM_
 *            CURSOR=0) the keys always drive and Escape counts as "in a race"
 *            when a drive key was held in the last GT6_KBM_RACE_MS (default
 *            15000). GT6_KBM_ESC=
 *            game sends the game's own USB keyboard Escape instead (cellKb;
 *            in a race test it did not visibly pause).
 * The [keyboard] table's sixteen buttons play with a controller connected
 * too (g_pad_keyboard_with_pad).
 *
 * Typing. While the settings page shows the game's text box (cellOskDialog,
 * gt6_settings_ui.cpp), the window's typed characters queue here instead.
 *
 * GT6_KBM=0 ([input] mouse_keyboard = false): none of it. GT6_KBM_MOUSE=0:
 * no mouse. GT6_KBM_TRACE=1 prints what is sent. GT6_KBM_GAME_KB=1 also
 * passes keys to the game's own USB keyboard (cellKb: the game takes Enter
 * and the arrows natively in menus, and Enter on a name field types inline).
 * Menus: GT6_KBM_ITEMS=0 leaves lists and grids to the d-pad; GT6_KBM_LIST=0:
 * no one-click car list; GT6_KBM_WHEEL=0: the wheel does nothing in menus;
 * GT6_KBM_PAN and GT6_KBM_EDGE: scrolling near a screen edge (see pane()).
 * GT6_KBM_TAB=0: a click on the START / MENU tab and Escape on My Home do
 * not open the game's menu.
 * GT6_KBM_PAD_CURSOR=0: a controller does not get back the cursor of a page
 * that shows one (My Home), if it was hidden while the page loaded.
 * GT6_KBM_ARROW_STICK=1: the arrow keys push the left stick in menus as well
 * as the d-pad, as they once did (each press then steps twice).
 * GT6_KBM_HIDE_CURSOR=0 leaves the Windows cursor over the picture (it is
 * hidden while the game's own cursor follows the mouse).
 * GT6_KBM_ARROW=0: over nothing, the game's cursor is its clock again.
 * GT6_KBM_HOLD="[@<milestone>+]<from>-<to>:<key>,..." holds keys for an
 * unattended test, like PAD_HOLD: milliseconds from the milestone (or from
 * start-up), key names as in [keyboard] plus Escape; no focus needed.
 */
#include "gt6_kbm.h"
#include "gt6_keymap.h"
#include "gt6_controls.h"
#include "ppu_context.h"
#include "gt6_build_info.h"

#define NOMINMAX
#include <windows.h>
#include <windowsx.h>

#include <atomic>
#include <chrono>
#include <climits>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

extern "C" {
extern uint8_t* vm_base;
typedef struct { uint64_t addr; void (*func)(ppu_context*); const char* name; } kbm_fn_entry;
extern const kbm_fn_entry function_table[];
extern const uint64_t function_table_count;
void ppu_register_function(uint64_t, void (*)(ppu_context*));
extern PPU_THREAD_LOCAL void (*g_trampoline_fn)(void*);
uint32_t vm_read32(uint64_t);
uint8_t vm_read8(uint64_t);
void vm_write8(uint64_t, uint8_t);
void vm_write32(uint64_t, uint32_t);
void cellMouse_moveEvent(uint32_t port, int8_t dx, int8_t dy);
void cellMouse_buttonEvent(uint32_t port, uint8_t mask, int pressed);
void cellMouse_wheelEvent(uint32_t port, int8_t wheel);
void cellKb_keyEvent(uint32_t port, uint16_t keycode, int pressed);
void rsx_d3d12_output_rect(int* x, int* y, int* w, int* h);
int cellOskDialog_host_box_open(void);
int pad_keyboard_vk(unsigned btn);
int gt6_settings_ui_in_race(void);                 /* gt6_settings_ui.cpp */
long long pad_milestone_age_ms(const char* name);  /* cellPad.c, -1 until seen */
extern volatile int g_pad_input_blocked;           /* cellPad.c */
extern volatile unsigned g_pad_title_buttons;
extern volatile int g_pad_keyboard_with_pad;
extern volatile int g_pad_keyboard_no_stick;
/* cellPad.c's PadExtraInput: keep in step. */
typedef struct { uint16_t buttons; uint8_t lx, ly, rx, ry; uint8_t l2, r2; } PadExtraInput;
extern void (*g_pad_extra_hook)(PadExtraInput* out);
}

namespace {

constexpr uint16_t kStart = 1u << 3, kL2 = 1u << 8, kR2 = 1u << 9,
                   kCircle = 1u << 13, kCross = 1u << 14, kSquare = 1u << 15;

HWND s_game;
WNDPROC s_prev;
POINT s_rest = { LONG_MIN, LONG_MIN };   /* where the pointer was last seen, on the screen */
bool s_on, s_mouse_on, s_trace, s_home = true, s_game_kb, s_esc_pauses = true, s_esc_game, s_hide_cursor;
bool s_race_known;   /* the port can tell a race (GT6_SCREEN_ROLES); else the keys always drive */
/* Without that, Escape guesses: a driving key within this long means a race
 * (GT6_KBM_RACE_MS, default 15000). */
int s_race_ms = 15000;
std::atomic<uint64_t> s_drove_at{0};
double s_scale = 1.0;
int s_steer_ms = 0;
int s_drive[GT6_DRIVE_KEYS];

/* Mouse: the last position in 1/16 game pixels, and whether known. */
long s_last_x, s_last_y, s_rem_x, s_rem_y;
bool s_have_last;
int s_wheel_rem;

/* Escape: the button it holds for the game, until when. */
std::atomic<uint64_t> s_esc_until{0};
std::atomic<uint16_t> s_esc_btn{0};

/* Typing: characters for the settings page's text box (one writer, the
 * window thread; one reader, the page's thread). */
std::atomic<bool> s_typing{false};
wchar_t s_ring[256];
std::atomic<unsigned> s_ring_w{0}, s_ring_r{0};

/* Steering, -1..1, eased towards the keys. */
double s_steer;
std::chrono::steady_clock::time_point s_steer_t;

uint64_t now_ms() { return GetTickCount64(); }

/* GT6_KBM_HOLD's entries. */
struct Hold { char ms[48]; long long from, to; int vk; bool fired; };
Hold s_holds[48];
int s_nholds;
uint64_t s_t0;

void parse_holds(const char* s)
{
    while (s && *s && s_nholds < 48) {
        Hold h = {};
        const char* end = strchr(s, ',');
        std::string part(s, end ? (size_t)(end - s) : strlen(s));
        s = end ? end + 1 : nullptr;
        size_t at = 0;
        if (!part.empty() && part[0] == '@') {
            const size_t plus = part.find('+');
            if (plus == std::string::npos) continue;
            snprintf(h.ms, sizeof h.ms, "%s", part.substr(1, plus - 1).c_str());
            at = plus + 1;
        }
        long long a = 0, b = 0; char key[32] = {};
        if (sscanf(part.c_str() + at, "%lld-%lld:%31s", &a, &b, key) != 3) continue;
        h.from = a; h.to = b;
        h.vk = !_stricmp(key, "Escape") ? VK_ESCAPE : gt6_key_from_name(key);
        if (h.vk > 0) s_holds[s_nholds++] = h;
    }
}

/* Whether a held entry covers vk now. */
bool hold_on(int vk)
{
    for (int i = 0; i < s_nholds; i++) {
        Hold& h = s_holds[i];
        if (h.vk != vk) continue;
        const long long t = h.ms[0] ? pad_milestone_age_ms(h.ms) : (long long)(now_ms() - s_t0);
        if (t >= h.from && t < h.to) return true;
    }
    return false;
}

/* GT6_KBM_ASSUME_FOCUS=1 (tests): posted mouse messages count without the
 * window in front. Held keys still need real focus. */
bool s_assume_focus;
std::atomic<bool> s_posted[256];   /* the keys a test holds with posted messages */
bool focused() { return s_game && (s_assume_focus || GetForegroundWindow() == s_game); }

void ring_push(wchar_t c)
{
    const unsigned w = s_ring_w.load(std::memory_order_relaxed);
    if (w - s_ring_r.load(std::memory_order_acquire) >= 256) return;
    s_ring[w & 255] = c;
    s_ring_w.store(w + 1, std::memory_order_release);
}

/* Windows virtual key (with the extended flag) to USB HID usage, 0 for none. */
uint16_t hid_of(WPARAM vk, LPARAM lp)
{
    const bool ext = (lp >> 24) & 1;
    if (vk >= 'A' && vk <= 'Z') return (uint16_t)(0x04 + (vk - 'A'));
    if (vk >= '1' && vk <= '9') return (uint16_t)(0x1E + (vk - '1'));
    if (vk == '0') return 0x27;
    if (vk >= VK_F1 && vk <= VK_F12) return (uint16_t)(0x3A + (vk - VK_F1));
    if (vk >= VK_NUMPAD1 && vk <= VK_NUMPAD9) return (uint16_t)(0x59 + (vk - VK_NUMPAD1));
    switch (vk) {
    case VK_RETURN: return ext ? 0x58 : 0x28;
    case VK_ESCAPE: return 0x29;    case VK_BACK: return 0x2A;
    case VK_TAB: return 0x2B;       case VK_SPACE: return 0x2C;
    case VK_OEM_MINUS: return 0x2D; case VK_OEM_PLUS: return 0x2E;
    case VK_OEM_4: return 0x2F;     case VK_OEM_6: return 0x30;
    case VK_OEM_5: return 0x31;     case VK_OEM_1: return 0x33;
    case VK_OEM_7: return 0x34;     case VK_OEM_3: return 0x35;
    case VK_OEM_COMMA: return 0x36; case VK_OEM_PERIOD: return 0x37;
    case VK_OEM_2: return 0x38;     case VK_CAPITAL: return 0x39;
    case VK_INSERT: return 0x49;    case VK_HOME: return 0x4A;
    case VK_PRIOR: return 0x4B;     case VK_DELETE: return 0x4C;
    case VK_END: return 0x4D;       case VK_NEXT: return 0x4E;
    case VK_RIGHT: return 0x4F;     case VK_LEFT: return 0x50;
    case VK_DOWN: return 0x51;      case VK_UP: return 0x52;
    case VK_NUMPAD0: return 0x62;   case VK_DECIMAL: return 0x63;
    case VK_CONTROL: return ext ? 0xE4 : 0xE0;
    case VK_SHIFT: return (((lp >> 16) & 0xFF) == 0x36) ? 0xE5 : 0xE1;
    case VK_MENU: return ext ? 0xE6 : 0xE2;
    }
    return 0;
}

/* Client pixels to game pixels (1/16 units) through the picture's rectangle;
 * false outside the picture. */
/* The pointer's place in the picture, 0..1 each way, for the game's cursor
 * (cursor_place); s_abs_seq counts moves. */
std::atomic<float> s_abs_u{0.5f}, s_abs_v{0.5f};
std::atomic<unsigned> s_abs_seq{0};
std::atomic<unsigned> s_click{0};   /* mouse buttons held over the picture: 1 left, 2 right */
/* A click: the button counts from 100 ms after it went down (the cursor has
 * a few frames to settle on the item first, see cursor_place) to at least 260 ms
 * after, so a quick click is not lost. */
std::atomic<uint64_t> s_click_at{0};
uint64_t kClickSettle = 100, kClickEnd = 260;
std::atomic<unsigned> s_click_last{0};   /* buttons of the latest click */
bool s_cursor_on, s_click_pad, s_wheel_on = true;
std::atomic<bool> s_on_nothing{false};   /* a menu with the cursor on no widget: a click presses nothing */
/* The car list's one-click opening (list_step): buttons pressed for it, and
 * the click it took over. */
std::atomic<uint16_t> s_auto_btn{0};
std::atomic<uint64_t> s_auto_until{0}, s_click_taken{0};
std::atomic<int> s_wheel_notches{0};   /* wheel turned over the picture, not yet used by a menu */
std::atomic<bool> s_cursor_free{false};  /* the game's cursor follows the pointer now */

bool to_game(int cx, int cy, long* gx, long* gy)
{
    int px = 0, py = 0, pw = 0, ph = 0;
    rsx_d3d12_output_rect(&px, &py, &pw, &ph);
    if (pw <= 0 || ph <= 0 || cx < px || cy < py || cx >= px + pw || cy >= py + ph) return false;
    s_abs_u.store((float)(cx - px) / pw); s_abs_v.store((float)(cy - py) / ph);
    s_abs_seq.fetch_add(1);
    *gx = (long)((cx - px) * 1280.0 * 16 * s_scale / pw);
    *gy = (long)((cy - py) * 720.0 * 16 * s_scale / ph);
    return true;
}

void send_move(long dx16, long dy16)
{
    dx16 += s_rem_x; dy16 += s_rem_y;
    long dx = dx16 / 16, dy = dy16 / 16;
    s_rem_x = dx16 - dx * 16; s_rem_y = dy16 - dy * 16;
    while (dx || dy) {
        const int sx = dx > 127 ? 127 : dx < -127 ? -127 : (int)dx;
        const int sy = dy > 127 ? 127 : dy < -127 ? -127 : (int)dy;
        cellMouse_moveEvent(0, (int8_t)sx, (int8_t)sy);
        dx -= sx; dy -= sy;
    }
}

void mouse_moved(int cx, int cy)
{
    long gx, gy;
    if (!focused() || !to_game(cx, cy, &gx, &gy)) { s_have_last = false; return; }
    if (!s_have_last) {
        s_rem_x = s_rem_y = 0;
        if (s_home) send_move(-1600L * 16, -1000L * 16);   /* into the pointer's corner */
        send_move(gx, gy);
        if (s_trace) fprintf(stderr, "[kbm] mouse in at %ld,%ld%s\n", gx / 16, gy / 16, s_home ? " (pointer homed)" : "");
    } else {
        send_move(gx - s_last_x, gy - s_last_y);
    }
    s_last_x = gx; s_last_y = gy; s_have_last = true;
}

/* Escape for the game: Start in a race, and again in the pause menu that
 * opened (until something is picked there), Circle elsewhere; for 120 ms.
 * A menu is up while the menu cursor's hook says so (menu_up), and for
 * 300 ms after, so a page change is not a race. */
std::atomic<uint64_t> s_menu_at{0}, s_nomenu_since{0};
std::atomic<bool> s_at_home{false};      /* My Home is in front: Back does nothing there */
std::atomic<bool> s_esc_paused{false};
std::atomic<uint64_t> s_esc_at{0};   /* when Escape last paused */
std::atomic<bool> s_menu_hooked{false};

bool in_menu() { return now_ms() - s_menu_at.load() < 300; }
/* Whether the drive keys drive. Without a way to tell, they always do. */
bool driving() { return s_race_known ? gt6_settings_ui_in_race() != 0 : s_menu_hooked ? !in_menu() : true; }

void escape_pressed()
{
    const uint64_t drove = s_drove_at.load(), t = now_ms();
    uint16_t b;
    if (s_race_known) b = gt6_settings_ui_in_race() ? kStart : kCircle;
    else if (s_menu_hooked) {
        if (!in_menu()) { b = kStart; s_esc_paused = true; s_esc_at = t; }
        else if (s_esc_paused) { b = kStart; s_esc_paused = false; }
        else if (s_at_home) b = kStart;   /* its MENU, with the options */
        else b = kCircle;
    } else b = (drove && t - drove < (uint64_t)s_race_ms) ? kStart : kCircle;
    s_esc_btn.store(b);
    s_esc_until.store(now_ms() + 120);
    if (s_trace) fprintf(stderr, "[kbm] Escape -> %s\n", b == kStart ? "Start" : "Circle");
}

LRESULT CALLBACK proc(HWND h, UINT m, WPARAM w, LPARAM l)
{
    switch (m) {
    case WM_MOUSEMOVE:
        if (s_mouse_on) {
            if (s_assume_focus) {   /* a test posts moves: drop the real pointer's */
                POINT p; GetCursorPos(&p); ScreenToClient(h, &p);
                if (p.x == GET_X_LPARAM(l) && p.y == GET_Y_LPARAM(l)) break;
            } else {
                /* Windows also sends this when a window opens or changes under a
                 * pointer nobody touched. That is no use of the mouse: it held
                 * My Home on the page under it against a controller's L1/R1. */
                POINT p;
                if (GetCursorPos(&p)) {
                    if (p.x == s_rest.x && p.y == s_rest.y) break;
                    s_rest = p;
                }
            }
            mouse_moved(GET_X_LPARAM(l), GET_Y_LPARAM(l));
        }
        break;
    case WM_LBUTTONDOWN: case WM_LBUTTONUP:
    case WM_RBUTTONDOWN: case WM_RBUTTONUP:
    case WM_MBUTTONDOWN: case WM_MBUTTONUP:
        if (s_mouse_on && !g_pad_input_blocked) {
            const uint8_t mask = (m == WM_LBUTTONDOWN || m == WM_LBUTTONUP) ? 1
                               : (m == WM_RBUTTONDOWN || m == WM_RBUTTONUP) ? 2 : 4;
            const int down = m == WM_LBUTTONDOWN || m == WM_RBUTTONDOWN || m == WM_MBUTTONDOWN;
            if (down) mouse_moved(GET_X_LPARAM(l), GET_Y_LPARAM(l));
            cellMouse_buttonEvent(0, mask, down);
            if (mask != 4) {
                if (down && s_have_last) { s_click.fetch_or(mask); s_click_last.store(mask); s_click_at.store(GetTickCount64()); }
                else if (!down) s_click.fetch_and(~(unsigned)mask);
            }
            if (s_trace) fprintf(stderr, "[kbm] button %u %s\n", mask, down ? "down" : "up");
        } else if (s_mouse_on && (m == WM_LBUTTONUP || m == WM_RBUTTONUP || m == WM_MBUTTONUP)) {
            cellMouse_buttonEvent(0, 7, 0);   /* nothing stays held under the page */
            s_click.store(0);
        }
        break;
    case WM_MOUSEWHEEL:
        if (s_mouse_on && !g_pad_input_blocked) {
            s_wheel_rem += GET_WHEEL_DELTA_WPARAM(w);
            const int notches = s_wheel_rem / WHEEL_DELTA;
            s_wheel_rem -= notches * WHEEL_DELTA;
            if (notches) { cellMouse_wheelEvent(0, (int8_t)notches); if (s_cursor_free && s_wheel_on) s_wheel_notches += notches; }
        }
        break;
    case WM_SETCURSOR:
        /* The game draws its own cursor; the Windows one only shows over the
         * port's settings page, and while another window is in front. */
        if (s_hide_cursor && LOWORD(l) == HTCLIENT && !g_pad_input_blocked && GetForegroundWindow() == h) { SetCursor(NULL); return TRUE; }
        break;
    case WM_CHAR:
        if (s_typing.load()) {
            /* A held Enter or Escape repeats; only its first press counts,
             * or one hold confirms the box and the next one the game opens. */
            if (!((w == '\r' || w == 0x1B) && (l & (1 << 30)))) ring_push((wchar_t)w);
            return 0;
        }
        break;
    case WM_KEYDOWN: case WM_SYSKEYDOWN:
        if (s_assume_focus && w < 256) s_posted[w] = true;
        if (w == VK_ESCAPE) {
            if (s_typing.load()) { if (!(l & (1 << 30))) ring_push(0x1B); return 0; }
            /* Shift+Escape, Escape over the page or with escape = "quit":
             * the window's own handling (the quit question). */
            if (s_esc_pauses && !(GetKeyState(VK_SHIFT) & 0x8000) && !g_pad_input_blocked) {
                if (!(l & (1 << 30))) {
                    if (s_esc_game) { cellKb_keyEvent(0, 0x29, 1); if (s_trace) fprintf(stderr, "[kbm] Escape -> the game's keyboard\n"); }
                    else escape_pressed();
                }
                return 0;
            }
        }
        if (s_game_kb && !(l & (1 << 30)))
            if (const uint16_t hid = hid_of(w, l)) cellKb_keyEvent(0, hid, 1);
        break;
    case WM_KEYUP: case WM_SYSKEYUP:
        if (s_assume_focus && w < 256) s_posted[w] = false;
        if (w == VK_ESCAPE && s_esc_game && !s_game_kb) cellKb_keyEvent(0, 0x29, 0);
        if (s_game_kb)
            if (const uint16_t hid = hid_of(w, l)) cellKb_keyEvent(0, hid, 0);
        break;
    case WM_KILLFOCUS:
        s_have_last = false;
        if (s_mouse_on) cellMouse_buttonEvent(0, 7, 0);
        break;
    }
    return CallWindowProcA(s_prev, h, m, w, l);
}

bool s_focus_now;
bool held(int vk)
{
    if (vk <= 0) return false;
    if (s_focus_now && GetForegroundWindow() == s_game && (GetAsyncKeyState(vk) & 0x8000)) return true;
    if (s_assume_focus && vk < 256 && s_posted[vk]) return true;
    return s_nholds && hold_on(vk);
}

/* A drive key. One that was driving when a menu opened counts as let go in
 * that menu until it really is. */
std::atomic<bool> s_drive_stale[GT6_DRIVE_KEYS];
bool drive_held(int i)
{
    if (!held(s_drive[i])) { s_drive_stale[i] = false; return false; }
    if (driving()) { s_drive_stale[i] = true; return true; }
    return !s_drive_stale[i];
}

/* cellPad's poll, a few times a frame: the driving keys and Escape. */
bool s_arrow_stick;   /* GT6_KBM_ARROW_STICK=1: arrows push the stick in menus too */
void pad_extra(PadExtraInput* x)
{
    /* cellPad makes the arrows the d-pad and the left stick at once. The
     * menus take a step for each, so there they are the d-pad alone. */
    g_pad_keyboard_no_stick = !s_arrow_stick && !driving();
    const auto t = std::chrono::steady_clock::now();
    const double dt = s_steer_t.time_since_epoch().count() ? std::chrono::duration<double>(t - s_steer_t).count() : 0.0;
    s_steer_t = t;
    if (s_nholds) {   /* a held Escape presses once as it starts */
        static bool was;
        const bool on = hold_on(VK_ESCAPE);
        if (on != was && s_esc_game) cellKb_keyEvent(0, 0x29, on ? 1 : 0);
        else if (on && !was) escape_pressed();
        was = on;
    }
    if (now_ms() < s_esc_until.load()) x->buttons |= s_esc_btn.load();
    /* A click is the game's own select / back where its cursor points. */
    if (s_click_pad && s_trace && s_click_at.load() && now_ms() - s_click_at.load() < 200) {
        static uint64_t said_at;
        if (said_at != s_click_at.load()) { said_at = s_click_at.load(); fprintf(stderr, "[kbm] click seen by the pad poll (input %s)\n", g_pad_input_blocked ? "blocked" : "open"); }
    }
    if (s_assume_focus)   /* cellPad reads only the real keyboard */
        for (int b = 0; b < GT6_KEY_BUTTONS; b++) { const int vk = pad_keyboard_vk(gt6_key_button(b).pad_bit); if (vk > 0 && vk < 256 && s_posted[vk]) x->buttons |= (uint16_t)gt6_key_button(b).pad_bit; }
    if (s_assume_focus && !g_pad_keyboard_no_stick) {   /* and their stick */
        if (x->buttons & 0xA0) x->lx = x->buttons & 0x80 ? 0 : 255;
        if (x->buttons & 0x50) x->ly = x->buttons & 0x10 ? 0 : 255;
    }
    if (now_ms() < s_auto_until.load()) x->buttons |= s_auto_btn.load();
    /* While driving, a click would be the throttle: not for 5 s after a drive key. */
    const bool at_wheel = s_menu_hooked && !in_menu() && s_drove_at.load() && now_ms() - s_drove_at.load() < 5000;
    if (s_click_pad && !g_pad_input_blocked && !at_wheel && s_click_taken.load() != s_click_at.load() && !(s_on_nothing && !(s_click.load() & 2) && s_click_last.load() != 2)) {
        const uint64_t at = s_click_at.load(), now = now_ms();
        unsigned c = s_click.load();
        if (at && now - at < kClickEnd) c |= s_click_last.load();
        if (at && now - at < kClickSettle) c = 0;
        if (c & 1) x->buttons |= kCross;
        if (c & 2) x->buttons |= kCircle;
    }
    s_focus_now = focused();
    if ((!s_focus_now && !s_nholds) || s_typing.load() || cellOskDialog_host_box_open()) { s_steer = 0; return; }

    const bool race = driving();
    const bool thr = drive_held(GT6_DK_THROTTLE), brk = drive_held(GT6_DK_BRAKE);
    const int target = (drive_held(GT6_DK_STEER_RIGHT) ? 1 : 0) - (drive_held(GT6_DK_STEER_LEFT) ? 1 : 0);
    if (race && (thr || brk || target)) s_drove_at.store(now_ms());
    if (race) {
        /* Ease towards the keys; back to the middle twice as fast; a
         * reversal starts from the middle. */
        const double full = s_steer_ms > 0 ? s_steer_ms / 1000.0 : 0.0;
        const double step = full > 0 ? dt / (target == 0 ? full * 0.5 : full) : 2.0;
        if ((s_steer < 0 && target > 0) || (s_steer > 0 && target < 0)) s_steer = 0;
        if (s_steer < target) { s_steer += step; if (s_steer > target) s_steer = target; }
        else if (s_steer > target) { s_steer -= step; if (s_steer < target) s_steer = target; }
        const int v = (int)(128 + s_steer * 127.5);
        x->lx = (uint8_t)(v < 0 ? 0 : v > 255 ? 255 : v);
        const bool modern = gt6_modern_controls_state() == 1;
        if (thr) { if (modern) { x->buttons |= kR2; x->r2 = 255; } else x->buttons |= kCross; }
        if (brk) { if (modern) { x->buttons |= kL2; x->l2 = 255; } else x->buttons |= kSquare; }
    } else {
        /* In menus they are the d-pad. */
        s_steer = 0;
        if (target) x->buttons |= target > 0 ? 1u << 5 : 1u << 7;
        if (thr != brk) x->buttons |= thr ? 1u << 4 : 1u << 6;
    }
    const int lr = (held(s_drive[GT6_DK_LOOK_RIGHT]) ? 1 : 0) - (held(s_drive[GT6_DK_LOOK_LEFT]) ? 1 : 0);
    const int ud = (held(s_drive[GT6_DK_LOOK_DOWN]) ? 1 : 0) - (held(s_drive[GT6_DK_LOOK_UP]) ? 1 : 0);
    if (lr) x->rx = lr > 0 ? 255 : 0;
    if (ud) x->ry = ud > 0 ? 255 : 0;
}

BOOL CALLBACK find_game(HWND h, LPARAM)
{
    DWORD pid = 0; GetWindowThreadProcessId(h, &pid);
    char cls[64];
    if (pid == GetCurrentProcessId() && GetClassNameA(h, cls, sizeof cls) && !strcmp(cls, "ps3recomp_d3d12")) {
        s_game = h; return FALSE;
    }
    return TRUE;
}

DWORD WINAPI start_thread(LPVOID)
{
    for (int i = 0; i < 600 && !s_game; i++) { EnumWindows(find_game, 0); if (!s_game) Sleep(100); }
    if (!s_game) { fprintf(stderr, "[kbm] no game window; mouse and keyboard play not connected\n"); return 0; }
    GetCursorPos(&s_rest);
    s_prev = (WNDPROC)SetWindowLongPtrA(s_game, GWLP_WNDPROC, (LONG_PTR)proc);
    fprintf(stderr, "[kbm] mouse %s, keys %s, Escape %s (window %p)\n",
            s_mouse_on ? "on" : "off", gt6_drivekeys_format(s_drive).c_str(),
            s_esc_pauses ? "pauses / goes back" : "asks to quit", (void*)s_game);
    return 0;
}

bool env_on(const char* name, bool def)
{
    const char* e = getenv(name);
    return e && *e ? e[0] != '0' : def;
}

}  // namespace

bool gt6_kbm_enabled() { return s_on; }

void gt6_kbm_set_typing(bool on)
{
    if (on) s_ring_r.store(s_ring_w.load());   /* nothing typed before counts */
    s_typing.store(on);
}

int gt6_kbm_take_char()
{
    const unsigned r = s_ring_r.load(std::memory_order_relaxed);
    if (r == s_ring_w.load(std::memory_order_acquire)) return -1;
    const int c = s_ring[r & 255];
    s_ring_r.store(r + 1, std::memory_order_release);
    return c;
}

bool gt6_kbm_typing_wanted() { return s_on && s_game && env_on("GT6_KBM_OSK", true); }

/* The game's menu cursor. GT6's menus have a free cursor that the left
 * stick moves on a few pages; cellMouse moves never reached it. So the
 * pointer drives that cursor directly, around the menu framework's update
 * (func_005E74A8, a virtual method, so it can be hooked; its object's
 * +0x1D4 is the cursor root). BCUS98296 addresses; read from the lifted
 * code. What the root holds:
 *
 *   +0x15C   the focused widget (weak reference)
 *   +0x164   the widget under the cursor, found while the page is drawn
 *            (func_005B2754 starts from the last one, func_005B2608
 *            replaces it with each focusable widget whose box the cursor is
 *            in, so the topmost wins)
 *   +0x118   the pages on screen, +0x11C their end; the topmost with bit
 *            0x00100000 and without 0x00004000 at +0x1DC takes the input
 *   +0x19C / +0x1A8  the drawn cursor, eased to +0x29C / +0x2A0
 *   +0x2A4 / +0x2A5  axis locks: the cursor sits on the focused widget
 *   +0x2A7   the cursor is shown; without it there is no hover and no
 *            press at the cursor (func_005B2FF8, func_005B149C)
 *
 * Each page says whether its cursor is free (bit 0x00200000 at +0x1DC,
 * the locks are its opposite) and whether it shows one (+0x1C8). The car
 * list, the pause menu and most others are built for the d-pad and have
 * neither. While the mouse is in use this gives the page on top both, so
 * the game's own hover and press work there, and takes them back as soon
 * as a direction is pressed on the keyboard or a controller.
 *
 * GT6_KBM_CURSOR=0: none of it. A left click is Cross and a right click
 * Circle (GT6_KBM_CLICK=0: not). */
constexpr uint32_t kAppUpdate = 0x005E74A8, kSetMousePos = 0x005A7024, kShowCursor = 0x005A5CFC,
                   kPageFocus = 0x0059FD44, kRefInc = 0x0097924C, kRefDec = 0x00979148, kUsable = 0x0054AC8C;
constexpr uint32_t kFree = 0x00200000u;
typedef void (*GuestFn)(ppu_context*);
GuestFn s_app_orig, s_setpos, s_show_cursor, s_page_focus, s_ref_inc, s_ref_dec, s_usable;

float rdf(uint32_t a) { const uint32_t v = vm_read32(a); float f; memcpy(&f, &v, 4); return f; }
void wrf(uint32_t a, float f) { uint32_t v; memcpy(&v, &f, 4); vm_write32(a, v); }

/* A game function called from inside the game's own call: keep what the
 * caller left in the registers. */
uint32_t guest(ppu_context* ctx, GuestFn fn, uint32_t r3, uint32_t r4 = 0, float f1 = 0, float f2 = 0)
{
    uint64_t gpr[32]; double fpr[32];
    memcpy(gpr, ctx->gpr, sizeof gpr); memcpy(fpr, ctx->fpr, sizeof fpr);
    const uint32_t cr = ctx->cr, xer = ctx->xer; const uint64_t lr = ctx->lr, ctr = ctx->ctr;
    ctx->gpr[3] = r3; ctx->gpr[4] = r4; ctx->fpr[1] = f1; ctx->fpr[2] = f2;
    fn(ctx);
    while (g_trampoline_fn) { void (*t)(void*) = g_trampoline_fn; g_trampoline_fn = nullptr; t(ctx); }
    const uint32_t r = (uint32_t)ctx->gpr[3];
    memcpy(ctx->gpr, gpr, sizeof gpr); memcpy(ctx->fpr, fpr, sizeof fpr);
    ctx->cr = cr; ctx->xer = xer; ctx->lr = lr; ctx->ctr = ctr;
    return r;
}

/* Widgets are held by counted weak references: the count at +8, and +4 is
 * zero once the widget is gone. */
bool alive(uint32_t w) { return w && vm_read32(w + 4) != 0; }
bool usable(ppu_context* ctx, uint32_t w) { return alive(w) && (guest(ctx, s_usable, w) & 0xFF) != 0; }
void hold(ppu_context* ctx, uint32_t* slot, uint32_t w)
{
    if (*slot == w) return;
    if (w) guest(ctx, s_ref_inc, w);
    const uint32_t old = *slot; *slot = w;
    if (old) guest(ctx, s_ref_dec, old);
}
/* The same for a reference the game holds, the way it does it: the new one
 * counted, swapped in atomically, the old one released. */
void swap_ref(ppu_context* ctx, uint32_t at, uint32_t w)
{
    if (w) guest(ctx, s_ref_inc, w);
    const uint32_t old = _byteswap_ulong((uint32_t)InterlockedExchange((volatile LONG*)(vm_base + at), (LONG)_byteswap_ulong(w)));
    if (old) guest(ctx, s_ref_dec, old);
}

/* The class name of a guest object, from its vtable's type info (vtable-4
 * points at the type_info, whose +4 is the mangled name). "" if none. */
void class_name(uint32_t obj, char* out, int n)
{
    out[0] = 0;
    const uint32_t vt = obj ? vm_read32(obj) : 0;
    const uint32_t ti = vt ? vm_read32(vt - 4) : 0;
    const uint32_t nm = ti ? vm_read32(ti + 4) : 0;
    if (!nm || nm < 0x10000 || nm > 0x30000000) return;
    int i = 0;
    for (; i < n - 1; i++) { const char c = (char)vm_read8(nm + i); if (c < 32 || c > 126) break; out[i] = c; }
    out[i] = 0;
}

/* GT6_KBM_DUMP=1 (diagnostic): a page's widgets when its focus changes. */
bool s_dump;
void dump_tree(uint32_t w, int depth, int* left)
{
    for (int k = 0; k < 200 && w && *left > 0; k++, w = vm_read32(w + 0x50)) {
        char cn[96]; class_name(w, cn, sizeof cn);
        (*left)--;
        fprintf(stderr, "[kbm-dump] %*s0x%08X %s rect %.0f,%.0f %.0fx%.0f E8=%08X%08X F0=%08X%08X 40=%08X 44=%08X\n", depth * 2, "", w, cn,
                rdf(w + 0x110), rdf(w + 0x114), rdf(w + 0x118), rdf(w + 0x11C), vm_read32(w + 0xE8), vm_read32(w + 0xEC), vm_read32(w + 0xF0), vm_read32(w + 0xF4),
                vm_read32(w + 0x40), vm_read32(w + 0x44));
    }
}

/* The topmost page that takes input (func_005AAB20). */
uint32_t top_page(uint32_t root)
{
    const uint32_t b = vm_read32(root + 0x118), e = vm_read32(root + 0x11C);
    if (!b || e <= b || e - b > 0x1000) return 0;
    for (uint32_t p = e; p > b; p -= 4) {
        const uint32_t pg = vm_read32(p - 4);
        if (!pg) continue;
        const uint32_t w = vm_read32(pg + 0x1DC);
        if ((w & 0x00100000u) && !(w & 0x00004000u)) return pg;
    }
    return 0;
}

/* The menus are drawn at the size of the game's own screen-size option,
 * centred: the menu app's +0x274 (0.9 in a save set to 90%, 1.0 full). The
 * cursor's 1920x1080 covers that part. GT6_KBM_SAFE forces it. */
float s_safe = 0.9f;
bool s_safe_forced;
void read_scale(uint32_t app)
{
    if (s_safe_forced || !app) return;
    const float f = rdf(app + 0x274);
    if (f >= 0.5f && f <= 1.0f) s_safe = f;
}
float ui_from_u(float u, float span) { const float m = (1.0f - s_safe) / 2; const float g = span * (u - m) / s_safe; return g < 0 ? 0 : g > span ? span : g; }

/* setMousePosition sets the position only and the drawn cursor eases to it;
 * the stick's own move (func_005A5BD0) also resets the easing records, which
 * puts the drawn cursor there at once. GT6_KBM_SNAP=0 leaves the easing. */
bool s_snap = true;
void place(ppu_context* ctx, uint32_t root, float x, float y)
{
    guest(ctx, s_setpos, root, 0, x, y);
    if (!s_snap) return;
    const uint32_t k = vm_read32(0x0104F030);
    vm_write32(root + 0x194, k); vm_write32(root + 0x198, k); wrf(root + 0x19C, x);
    vm_write32(root + 0x1A0, k); vm_write32(root + 0x1A4, k); wrf(root + 0x1A8, y);
}

/* Pages this code gave a free cursor, and whether each showed one. */
struct Freed { uint32_t page; uint8_t shown; };
Freed s_freed[16];
int s_nfreed;
/* A page's own word on the cursor, +0x1C8, which the game follows once, as the
 * page comes on top (func_005BD8A4): 1 hides it, 2 shows it (My Home), 0
 * leaves it as it was. */
bool s_pad_cursor = true;
bool s_cursor_hid;            /* hidden here, for a race or while loading */
bool page_shows(uint32_t pg, bool was)
{
    const uint32_t k = s_pad_cursor ? vm_read32(pg + 0x1C8) : 0;
    return k == 2 ? true : k == 1 ? false : was;
}
Freed* freed(uint32_t pg) { for (int i = 0; i < s_nfreed; i++) if (s_freed[i].page == pg) return &s_freed[i]; return nullptr; }

/* In a list that has slid off the screen: the pre-race and pause menus go
 * that way and keep their page, which is the race's from then on. */
bool slid_out(uint32_t w)
{
    uint32_t l = w;
    for (int i = 0; l && i < 8; i++, l = vm_read32(l + 0x48)) { char cn[96]; class_name(l, cn, sizeof cn); if (strstr(cn, "mListBox")) break; }
    if (!l) return false;
    /* The list as well: once it is out its items are not placed any more, and
     * keep where they last were (the pause menu after Continue). */
    for (uint32_t o : { w, l }) {
        const float x = rdf(o + 0x110), y = rdf(o + 0x114), c = rdf(o + 0x118), h = rdf(o + 0x11C);
        if (c > 0 && h > 0 && (y >= 1080 || y + h <= 0 || x >= 1920 || x + c <= 0)) return true;
    }
    return false;
}

std::atomic<uint32_t> s_free_pg{0};   /* the page on top with the cursor free */
bool s_mouse_mode;            /* the mouse was used last, not the d-pad */
/* The last widgets focused on each page (held), the newest first: the way
 * back in for the keyboard when the mouse left nothing selected, and what
 * tells a menu with nothing selected from a race. */
struct Seen { uint32_t page, w[3]; };
Seen s_seen[16];
int s_nseen;
uint32_t last_on(ppu_context* ctx, uint32_t pg)
{
    for (int i = 0; i < s_nseen; i++) if (s_seen[i].page == pg)
        for (uint32_t w : s_seen[i].w) if (w && usable(ctx, w) && !slid_out(w)) return w;
    return 0;
}
void remember(ppu_context* ctx, uint32_t pg, uint32_t w)
{
    int i = 0;
    while (i < s_nseen && s_seen[i].page != pg) i++;
    if (i == s_nseen) {
        if (s_nseen == 16) { i = 0; for (uint32_t& o : s_seen[0].w) hold(ctx, &o, 0); memmove(s_seen, s_seen + 1, sizeof s_seen - sizeof s_seen[0]); i = 15; }
        else s_nseen++;
        s_seen[i] = { pg, { 0, 0, 0 } };
    }
    uint32_t* o = s_seen[i].w;
    if (o[0] == w) return;
    if (o[1] == w) { const uint32_t t = o[0]; o[0] = o[1]; o[1] = t; return; }
    hold(ctx, &o[2], 0); o[2] = o[1]; o[1] = o[0]; o[0] = 0; hold(ctx, &o[0], w);
}
uint32_t s_hit;               /* the last widget under the cursor (held) */
uint64_t s_hit_at;            /* when a draw last found it there */
uint64_t s_page_at; uint32_t s_page_was;   /* when the page on top last changed */

void free_page(ppu_context* ctx, uint32_t root, uint32_t pg)
{
    const uint32_t w = vm_read32(pg + 0x1DC);
    if (!(w & kFree)) {
        if (!freed(pg)) {
            if (s_nfreed == 16) { memmove(s_freed, s_freed + 1, sizeof s_freed - sizeof s_freed[0]); s_nfreed--; }
            s_freed[s_nfreed++] = { pg, vm_read8(root + 0x2A7) };
        }
        vm_write32(pg + 0x1DC, w | kFree);
        if (s_trace) fprintf(stderr, "[kbm] page 0x%08X: free cursor on (it showed %u)\n", pg, vm_read8(root + 0x2A7));
    }
    if (!vm_read8(root + 0x2A7)) guest(ctx, s_show_cursor, root, 1);
    if (vm_read8(root + 0x2A4) || vm_read8(root + 0x2A5)) { vm_write8(root + 0x2A4, 0); vm_write8(root + 0x2A5, 0); vm_write8(root + 0x2A6, 0); }
}

/* The page's own d-pad way back, with its focus where the mouse left it. */
void relock_page(ppu_context* ctx, uint32_t root, uint32_t pg)
{
    Freed* f = freed(pg);
    if (!f) return;
    if (!alive(vm_read32(root + 0x15C))) { const uint32_t w = last_on(ctx, pg); if (w) guest(ctx, s_page_focus, pg, w); }
    vm_write32(pg + 0x1DC, vm_read32(pg + 0x1DC) & ~kFree);
    vm_write8(root + 0x2A4, 1); vm_write8(root + 0x2A5, 1); vm_write8(root + 0x2A6, 1);
    /* +0x2A8 goes on once the cursor follows a hovered widget and makes the
     * root run its hover handling; a d-pad page starts with it clear. */
    vm_write8(root + 0x2A8, 0);
    if (!page_shows(pg, f->shown != 0)) guest(ctx, s_show_cursor, root, 0);
    *f = s_freed[--s_nfreed];
    if (s_trace) fprintf(stderr, "[kbm] page 0x%08X: back to the d-pad\n", pg);
}

/* Inside a list: the list box above w, or 0. */
uint32_t list_of(uint32_t w)
{
    for (int i = 0; w && i < 8; i++, w = vm_read32(w + 0x48)) {
        char cn[96]; class_name(w, cn, sizeof cn);
        if (strstr(cn, "mListBox")) return w;
    }
    return 0;
}

/* Whether a widget is something to pick: not one without a box, not one of
 * a page behind the one on top. */
bool pickable(uint32_t w, uint32_t pg)
{
    if (!alive(w)) return false;
    if (rdf(w + 0x118) <= 0 || rdf(w + 0x11C) <= 0) return false;
    const uint32_t own = vm_read32(w + 0x3C);
    return !own || own == pg;
}

/* Lists (mListBox: the pre-race and pause menus, the car list) and icon
 * grids (mIconBox: the courses) have a selection of their own, an index the
 * d-pad moves; a press acts on that and not on what the cursor is over. So
 * hovering an item sets the index the way their key handlers do
 * (func_0060D6E8, func_00636940): the setter, then the event that tells the
 * menu's script. What they hold:
 *   list  +0x24C index, +0x1C4 0 = side by side, +0x204 / +0x208 item size,
 *         +0x1CC gap, +0x240 where the first item is drawn (it scrolls)
 *   grid  +0x270 index, +0x220 / +0x224 columns and rows of a page, items in
 *         the vector at +0x234 + 16 * [+0x254]
 * GT6_KBM_ITEMS=0: not. */
constexpr uint32_t kListCount = 0x00607C74, kListSet = 0x00607BE4, kListTell = 0x0060D294, kListOk = 0x00607AF4,
                   kGridSet = 0x00630524, kGridTell = 0x006364FC, kGridOk = 0x006308A4;
GuestFn s_list_count, s_list_set, s_list_tell, s_list_ok, s_grid_set, s_grid_tell, s_grid_ok;
bool s_items_on = true;
/* 1 a list, 2 a grid, else 0; *box the one w is in (or is). */
int container_of(uint32_t w, uint32_t* box)
{
    for (int i = 0; w && i < 8; i++, w = vm_read32(w + 0x48)) {
        char cn[96]; class_name(w, cn, sizeof cn);
        const int k = strstr(cn, "mListBox") ? 1 : strstr(cn, "mIconBox") ? 2 : 0;
        if (k) { *box = w; return k; }
    }
    return 0;
}
uint32_t index_at(int kind, uint32_t box) { return box + (kind == 1 ? 0x24C : 0x270); }

/* The item of a container under x, y (w is what the game found there). -1: none. */
int item_at(ppu_context* ctx, int kind, uint32_t box, uint32_t w, float x, float y)
{
    if (kind == 1) {
        uint32_t it = w;
        for (int i = 0; it && vm_read32(it + 0x48) != box && i < 8; i++) it = vm_read32(it + 0x48);
        if (w == box || !it) return -1;
        const float ix = rdf(it + 0x110), iy = rdf(it + 0x114);
        if (x < ix - 4 || y < iy - 4 || x > ix + rdf(it + 0x118) + 4 || y > iy + rdf(it + 0x11C) + 4) return -1;
        const bool down = vm_read32(box + 0x1C4) != 0;
        const float step = rdf(box + (down ? 0x208 : 0x204)) + rdf(box + 0x1CC);
        if (!(step >= 1)) return -1;
        /* +0x1C8: the room the list leaves before its first item (80 in the
         * options, for their heading) */
        const float at = (down ? y - rdf(box + 0x114) : x - rdf(box + 0x110)) - rdf(box + 0x240) - rdf(box + 0x1C8);
        const int n = (int)guest(ctx, s_list_count, box), i = at < 0 ? -1 : (int)(at / step);
        return i >= 0 && i < n && (guest(ctx, s_list_ok, box, (uint32_t)i) & 0xFF) ? i : -1;
    }
    const uint32_t v = box + 0x234 + 16 * (vm_read32(box + 0x254) & 3), b = vm_read32(v + 4), e = vm_read32(v + 8);
    if (w == box || !b || e <= b || e - b > 0x10000) return -1;
    for (uint32_t p = b; p < e; p += 4) {
        const uint32_t it = vm_read32(p);
        bool is = it == w;
        for (uint32_t k = 0; it && !is && k < 0x40; k += 4) is = vm_read32(it + k) == w;
        /* only of the page it shows: the one before slides by under the cursor */
        const int per = (int)(vm_read32(box + 0x1F8) * vm_read32(box + 0x1FC));
        if (is && per > 0 && (int)(p - b) / 4 / per != (int)vm_read32(box + 0x270) / per) return -1;
        if (is) { const int i = (int)(p - b) / 4; return (guest(ctx, s_grid_ok, box, (uint32_t)i) & 0xFF) ? i : -1; }
    }
    return -1;
}

/* A container the cursor left shows no item as selected. A grid lights its
 * tile from its change event (new item, item left), so that is sent with no
 * new item (-1), and again with the item once it counts again. A list keeps
 * the bar behind its item, a composite next to the list and centred on the
 * item; that gets opacity 0 from after each update until before the next.
 * (The index itself stays: without one a list draws no items, and a grid
 * goes back to its first page.) */
uint32_t s_dark; int s_dark_index;        /* the grid; held */
uint32_t s_still; float s_still_was;      /* a list kept still (keep_still), held, and its own value */
float bar_mid(uint32_t list)              /* the middle of the selected item, along the list */
{
    const bool down = vm_read32(list + 0x1C4) != 0;
    const float item = rdf(list + (down ? 0x208 : 0x204)) * rdf(list + (down ? 0x1E8 : 0x1E4));
    return rdf(list + (down ? 0x114 : 0x110)) + rdf(list + 0x240) + (item + rdf(list + 0x1CC)) * (int)vm_read32(list + 0x24C) + item / 2;
}
/* The bar of a list: by its place, or (anywhere) by its length alone. */
uint32_t bar_of(uint32_t list, bool anywhere)
{
    const bool down = vm_read32(list + 0x1C4) != 0;
    const uint32_t pos = down ? 0x114 : 0x110, len = pos + 8;
    const float item = rdf(list + (down ? 0x208 : 0x204)), mid = bar_mid(list);
    for (const uint32_t of : {list, vm_read32(list + 0x48)}) for (const uint32_t dir : {0x4Cu, 0x50u}) {
        uint32_t w = alive(of) ? vm_read32(of + dir) : 0;
        for (int n = 0; alive(w) && n < 16; n++, w = vm_read32(w + dir)) {
            char cn[96]; class_name(w, cn, sizeof cn);
            if (!strstr(cn, "mComposite")) continue;
            const float l = rdf(w + len);
            if (anywhere ? l > item * 0.8f && l < item * 2 : fabsf(rdf(w + pos) + l / 2 - mid) < 8) return w;
        }
    }
    return 0;
}
uint32_t s_bare, s_bar; float s_bar_was;  /* the list and its bar; held */
bool s_bar_hidden;
void bar_show()
{
    if (s_bar_hidden && alive(s_bar)) wrf(s_bar + 0x70, s_bar_was);
    s_bar_hidden = false;
}
void bar_hide(ppu_context* ctx)
{
    if (!s_bare || s_bar_hidden) return;
    if (!alive(s_bare)) { hold(ctx, &s_bar, 0); hold(ctx, &s_bare, 0); return; }
    if (!s_bar) hold(ctx, &s_bar, bar_of(s_bare, s_bare == s_still));
    if (!s_bar) return;
    s_bar_was = rdf(s_bar + 0x70); wrf(s_bar + 0x70, 0); s_bar_hidden = true;
}
void light(ppu_context* ctx, uint32_t root)
{
    if (!s_dark) return;
    if (alive(s_dark) && (int)vm_read32(s_dark + 0x270) == s_dark_index) { vm_write32(s_dark + 0x274, 0xFFFFFFFFu); guest(ctx, s_grid_tell, s_dark, root); }
    hold(ctx, &s_dark, 0);
}
void bring_back(ppu_context* ctx, uint32_t root)
{
    light(ctx, root);
    if (s_bare) { bar_show(); hold(ctx, &s_bar, 0); hold(ctx, &s_bare, 0); }
}
void put_away(ppu_context* ctx, uint32_t root, uint32_t w)
{
    uint32_t b = 0;
    const int kind = s_items_on ? container_of(w, &b) : 0;
    if (!kind || b == s_bare || (b == s_dark && (int)vm_read32(b + 0x270) == s_dark_index)) return;
    hold(ctx, &s_dark, 0);
    bring_back(ctx, root);
    if (kind == 1) { hold(ctx, &s_bare, b); return; }
    const uint32_t i = vm_read32(b + 0x270);
    if ((int)i < 0) return;
    vm_write32(b + 0x274, i); vm_write32(b + 0x270, 0xFFFFFFFFu);
    guest(ctx, s_grid_tell, b, root);
    vm_write32(b + 0x270, i); vm_write32(b + 0x274, i);
    hold(ctx, &s_dark, b); s_dark_index = (int)i;
}

/* A list longer than its box keeps the selected item at the same place in
 * the box (+0x1EC, 0 first .. 1 last) and slides the rest, so with a cursor
 * each item hovered would slide the next one under it. Here that place is
 * set to where the item already is (+0x244 is where the list is going), so
 * the list only moves for an item that is partly out of view; the wheel,
 * and the pointer held at an end, bring in the next. */
/* The bar then: the menu's script puts it, in every draw, where the item
 * would have been. So its parts (+0x178 the first, +0x50 the next) are
 * shifted within it by the difference; their places are parts of its size. */
uint32_t s_moved, s_part[4]; float s_part_was[4]; int s_parts;   /* the bar and its parts, held */
void bar_home(ppu_context* ctx)
{
    for (int i = 0; i < s_parts; i++) {
        if (alive(s_part[i])) wrf(s_part[i] + (s_still && vm_read32(s_still + 0x1C4) ? 0x64 : 0x60), s_part_was[i]);
        hold(ctx, &s_part[i], 0);
    }
    s_parts = 0; hold(ctx, &s_moved, 0);
}
void bar_follow(ppu_context* ctx)
{
    if (!s_still || !alive(s_still)) return;
    const bool down = vm_read32(s_still + 0x1C4) != 0;
    const uint32_t pos = down ? 0x64 : 0x60;
    if (s_moved && !alive(s_moved)) bar_home(ctx);
    if (!s_moved) {
        const uint32_t b = bar_of(s_still, true);
        if (!b) return;
        hold(ctx, &s_moved, b);
        for (uint32_t w = vm_read32(b + 0x178); alive(w) && vm_read32(w + 0x48) == b && s_parts < 4; w = vm_read32(w + 0x50)) {
            if (rdf(w + pos + 8) > 2) break;      /* not a part of its size */
            s_part_was[s_parts] = rdf(w + pos); s_part[s_parts] = 0; hold(ctx, &s_part[s_parts++], w);
        }
    }
    const uint32_t up = vm_read32(s_moved + 0x48);
    const float len = rdf(s_moved + (down ? 0x11C : 0x118));
    if (!alive(up) || !(len > 1)) return;
    const float by = (bar_mid(s_still) - len / 2 - rdf(up + (down ? 0x114 : 0x110)) - rdf(s_moved + pos)) / len;
    for (int i = 0; i < s_parts; i++) if (alive(s_part[i])) wrf(s_part[i] + pos, s_part_was[i] + by);
}
void unstill(ppu_context* ctx)
{
    bar_home(ctx);
    if (s_still && alive(s_still)) wrf(s_still + 0x1EC, s_still_was);
    hold(ctx, &s_still, 0);
}
struct Span { float view, item, step, at; int n; bool down; };
Span span_of(ppu_context* ctx, uint32_t box)
{
    Span v; v.down = vm_read32(box + 0x1C4) != 0;
    v.view = rdf(box + (v.down ? 0x11C : 0x118));
    v.item = rdf(box + (v.down ? 0x208 : 0x204)) * rdf(box + (v.down ? 0x1E8 : 0x1E4));
    v.step = v.item + rdf(box + 0x1CC); v.at = rdf(box + 0x244);
    v.n = (int)guest(ctx, s_list_count, box);
    return v;
}
bool longer(const Span& v) { return v.step >= 1 && v.view > v.item && v.n * v.step > v.view + v.step / 4; }
void keep_still(ppu_context* ctx, uint32_t box, int i)
{
    const Span v = span_of(ctx, box);
    if (!longer(v)) return;
    if (box != s_still) { unstill(ctx); hold(ctx, &s_still, box); s_still_was = rdf(box + 0x1EC); }
    float a = (v.at + i * v.step) / (v.view - v.item);
    wrf(box + 0x1EC, a < 0 ? 0 : a > 1 ? 1 : a);
}

/* How long a container has been up (focused or hovered), ms. */
struct Up { uint32_t box, pg; uint64_t at; };
Up s_up[8]; unsigned s_up_next;
uint64_t up_for(uint32_t box, uint32_t pg)
{
    for (const Up& u : s_up) if (u.box == box && u.pg == pg) return now_ms() - u.at;
    s_up[s_up_next++ % 8] = {box, pg, now_ms()};
    return 0;
}
void select_item(ppu_context* ctx, uint32_t root, int kind, uint32_t box, int i)
{
    if (up_for(box, top_page(root)) < 250) return;    /* its script has yet to select the first item */
    bring_back(ctx, root);
    const GuestFn tell = kind == 1 ? s_list_tell : s_grid_tell;
    const uint32_t at = index_at(kind, box), told = at + 4;
    const int was = (int)vm_read32(at);
    if (was == i) return;
    if (kind == 1) keep_still(ctx, box, i);
    /* The event names the item left, so that it stops being lit: not for
     * the first one, if the list has not told of it. */
    if (was >= 0 && (int)vm_read32(told) != was) guest(ctx, tell, box, root);
    if (s_trace) fprintf(stderr, "[kbm] item %d -> %d of 0x%08X (told %d)\n", was, i, box, (int)vm_read32(told));
    guest(ctx, kind == 1 ? s_list_set : s_grid_set, box, (uint32_t)i);
    guest(ctx, tell, box, root);
}

bool pointer_inside()
{
    if (s_assume_focus) return true;
    POINT p; RECT rc;
    return GetCursorPos(&p) && ScreenToClient(s_game, &p) && GetClientRect(s_game, &rc) && PtInRect(&rc, p);
}

/* Brings in the next item (dir 1) or the one before (-1) of a list longer
 * than its box. False if the list is not, or is at that end. */
bool list_scroll(ppu_context* ctx, uint32_t root, uint32_t box, int dir)
{
    const Span v = span_of(ctx, box);
    if (!longer(v)) return false;
    int i = dir > 0 ? (int)((v.view - v.at + 2) / v.step) : (int)ceilf(-v.at / v.step - 0.05f) - 1;
    if (dir > 0 && (i + 1) * v.step + v.at <= v.view + 2) i++;
    while (i >= 0 && i < v.n && !(guest(ctx, s_list_ok, box, (uint32_t)i) & 0xFF)) i += dir;
    if (i < 0 || i >= v.n) return false;
    select_item(ctx, root, 1, box, i);
    return true;
}

uint64_t s_turned_at;            /* when the wheel last turned a page: the tile under the cursor waits for the new one */
/* The next (dir 1) or previous page of a grid. Not by L1 / R1: the grid
 * ignores them without the focus. */
void grid_page(ppu_context* ctx, uint32_t root, uint32_t box, int dir)
{
    const uint32_t v = box + 0x234 + 16 * (vm_read32(box + 0x254) & 3);
    const int n = (int)(vm_read32(v + 8) - vm_read32(v + 4)) / 4, per = (int)(vm_read32(box + 0x1F8) * vm_read32(box + 0x1FC)), at = (int)vm_read32(box + 0x270);
    if (s_trace) fprintf(stderr, "[kbm] grid page %d from %d of %d, %d each\n", dir, at, n, per);
    if (per < 1 || n <= per || at < 0) return;
    const int first = (at / per + dir) * per;
    if (first < 0) return;
    for (int i = first; i < first + per && i < n; i++)
        if (guest(ctx, s_grid_ok, box, (uint32_t)i) & 0xFF) { s_turned_at = now_ms(); select_item(ctx, root, 2, box, i); if (s_on_nothing) put_away(ctx, root, box); return; }
}

/* An icon or a label inside a row takes the cursor from the row, and a press
 * on it can do nothing: what counts is the box around it, when that can be
 * picked. A text field is its own, also under the label that shows its
 * example text (the name dialog: the two lie side by side in one box). */
uint32_t field_under(ppu_context* ctx, uint32_t w)
{
    const float mx = rdf(w + 0x110) + rdf(w + 0x118) / 2, my = rdf(w + 0x114) + rdf(w + 0x11C) / 2;
    uint32_t q = vm_read32(w + 0x4C);
    for (int i = 0; i < 32 && alive(q); i++, q = vm_read32(q + 0x4C)) {
        char cn[96]; class_name(q, cn, sizeof cn);
        const float x = rdf(q + 0x110), y = rdf(q + 0x114);
        if (strstr(cn, "InputTextFace") && mx >= x && my >= y && mx <= x + rdf(q + 0x118) && my <= y + rdf(q + 0x11C) && usable(ctx, q)) return q;
    }
    return 0;
}
uint32_t whole(ppu_context* ctx, uint32_t w)
{
    for (int i = 0; i < 3; i++) {
        char cn[96]; class_name(w, cn, sizeof cn);
        if (!strstr(cn, "Face") || strstr(cn, "Input")) break;
        if (strstr(cn, "TextFace")) if (const uint32_t q = field_under(ctx, w)) return q;
        const uint32_t up = vm_read32(w + 0x48);
        if (!up || !usable(ctx, up) || list_of(up) == up) break;
        w = up;
    }
    return w;
}

/* A list that stands half off the screen behind a column of categories (the
 * car list) ignores its rows until Right has been pressed on a category and
 * the list has slid in. One click does it all: focus the category, Right,
 * wait for the slide, then press the row. GT6_KBM_LIST=0: not. */
bool s_list_on = true;
struct Side { uint32_t pg, w; } s_sides[4];   /* the last focused widget outside a list (held), by page: a dialog has its own */
uint32_t side_of(uint32_t pg) { for (const Side& a : s_sides) if (a.pg == pg) return a.w; return 0; }
void side_set(ppu_context* ctx, uint32_t pg, uint32_t w)
{
    static unsigned next;
    Side* a = nullptr;
    for (Side& b : s_sides) if (b.pg == pg) a = &b;
    if (!a) a = &s_sides[next++ % 4];
    a->pg = pg;
    if (a->w != w) hold(ctx, &a->w, w);
}
int s_list_step;
bool s_list_pressed;
uint32_t s_list_box;
uint32_t s_list_row;             /* the row clicked (held) */
uint32_t s_list_pg;
uint64_t s_list_at, s_list_click;
void press(uint16_t b, unsigned ms) { s_auto_btn = b; s_auto_until = now_ms() + ms; }
/* Its rows are all on the screen though the box is not (the options). */
bool rows_fit(uint32_t box) { return vm_read32(box + 0x1C4) != 0 && rdf(box + 0x110) + rdf(box + 0x204) <= 1930; }
bool list_off(uint32_t box) { return rdf(box + 0x110) > 10 && rdf(box + 0x110) + rdf(box + 0x118) > 1930; }

/* The START / MENU tab in the top right corner only shows a controller's
 * button: it is a row (mHBox: a picture, then the word) on a page of its own
 * that takes no input. It slides along when the menu opens. Clicking it is
 * Start, and so is Escape on My Home. GT6_KBM_TAB=0: neither. */
bool s_tab_on = true;
uint64_t s_tab_at;               /* clicked: Start is due */
std::atomic<uint32_t> s_home_pg{0}; std::atomic<uint64_t> s_home_at{0};   /* My Home's page, seen by its pane */
bool tab_in(uint32_t w, int depth, float x, float y, int* left)
{
    if (--*left < 0) return false;
    const float bx = rdf(w + 0x110), by = rdf(w + 0x114), bw = rdf(w + 0x118), bh = rdf(w + 0x11C);
    const uint32_t kid = vm_read32(w + 0x178);
    if (by > -5 && by < 10 && bw > 120 && bw < 500 && bh > 60 && bh < 130 && bx > 1000 && x >= bx && x <= bx + bw && y >= by && y <= by + bh && alive(kid) && rdf(w + 0x70) > 0.5f) {
        char a[96], b[96]; class_name(w, a, sizeof a); class_name(kid, b, sizeof b);
        if (strstr(a, "mHBox") && strstr(b, "mImageFace")) return true;
    }
    if (depth >= 5) return false;
    uint32_t q = kid;
    for (int i = 0; i < 24 && alive(q) && vm_read32(q + 0x48) == w; i++, q = vm_read32(q + 0x50)) {
        char c[96]; class_name(q, c, sizeof c);
        if (!strstr(c, "Face") && tab_in(q, depth + 1, x, y, left)) return true;
    }
    return false;
}
bool on_tab(uint32_t root, float x, float y)
{
    if (y > 130 || x < 1000) return false;
    const uint32_t b = vm_read32(root + 0x118), e = vm_read32(root + 0x11C);
    if (!b || e <= b || e - b > 0x1000) return false;
    int left = 300;
    for (uint32_t p = e; p > b; p -= 4) {
        const uint32_t pg = vm_read32(p - 4);
        if (alive(pg) && !(vm_read32(pg + 0x1DC) & 0x4000u) && tab_in(pg, 0, x, y, &left)) return true;
    }
    return false;
}

/* The rows of the options reach past the screen for good and never slide:
 * such a list is in once it has the focus and has stood still for 150 ms. */
bool list_settled(uint32_t root, uint32_t box)
{
    static uint32_t of; static float was; static uint64_t since;
    const float x = rdf(box + 0x110); const uint64_t t = now_ms();
    if (box != of || x != was || since < s_list_at) { of = box; was = x; since = t; }
    const uint32_t f = vm_read32(root + 0x15C);
    return t - since > 150 && alive(f) && list_of(f) == box;
}

/* A direction is held: an arrow, a key bound to the d-pad, a drive key
 * (they are the d-pad in menus), or the game's own reading of a pad. */
bool nav_held(uint32_t root)
{
    if (s_list_step) return false;   /* that Right is list_step's own */
    static const int arrows[] = { VK_UP, VK_DOWN, VK_LEFT, VK_RIGHT };
    for (int vk : arrows) if (held(vk)) return true;
    for (unsigned b = 4; b <= 7; b++) if (held(pad_keyboard_vk(1u << b))) return true;
    /* L1 / R1 turn My Home's pages, which a free cursor holds still. Enter
     * with nothing selected first brings the selection back. */
    if (held(pad_keyboard_vk(1u << 10)) || held(pad_keyboard_vk(1u << 11))) return true;
    if (g_pad_title_buttons & (3u << 10)) return true;   /* the controller's */
    if (s_on_nothing && (held(pad_keyboard_vk(kCross)) || (g_pad_title_buttons & kCross))) return true;
    for (int i = GT6_DK_THROTTLE; i <= GT6_DK_STEER_RIGHT; i++) if (drive_held(i)) return true;
    const uint32_t in = vm_read32(root + 0x14);   /* func_00567E54: the buttons held, the low four the directions */
    return in && (vm_read32(in + 0x54) & 0xF) != 0;
}

/* The game's own free cursor is on this page, not one this code gave it. */
bool own_cursor(uint32_t root, uint32_t pg)
{
    return pg && (vm_read32(pg + 0x1DC) & kFree) && !freed(pg) && vm_read8(root + 0x2A7);
}

/* A menu has the input: a focused widget, or (the mouse off every widget,
 * so none is) one focused before and still usable on the page on top. A race runs the
 * same framework with a page but no focus. The online lounge opens with
 * nothing focused, but shows its own cursor, which a race does not. */
bool menu_up(ppu_context* ctx, uint32_t root, uint32_t pg)
{
    if (!pg) return false;
    if (own_cursor(root, pg)) return true;
    const uint32_t f = vm_read32(root + 0x15C);
    if (alive(f) && !slid_out(f)) return true;
    return last_on(ctx, pg) != 0;
}

/* A slider that is open (mScaleBar: the event settings, the options). The
 * menu's script gives it the focus as it opens, and with a free cursor the
 * next update would give that to the row under the cursor: then neither keys
 * nor clicks reach the slider, and nothing else can be picked either. So it
 * keeps the focus until it closes. A click or a drag on it sets the value,
 * by the same two functions as Right and Left; the wheel steps it; a click
 * anywhere else is Cross, which takes the value, and a right click gives it
 * up. What it holds: +0x1C4 value, +0x1C8 / +0x1CC lowest and highest, +0x1D8
 * step, +0x1E0 bit 0x10 open, +0x1F8 what it opens, +0x1FC the track in it. */
constexpr uint32_t kSlideUp = 0x00594DBC, kSlideDown = 0x00594D2C, kSlideTell = 0x005947FC;
GuestFn s_slide_up, s_slide_down, s_slide_tell;
std::atomic<uint32_t> s_slider{0};   /* held */
uint64_t s_slider_click;             /* the click that opened it, or the last one that was not on it */
bool s_sliding;
bool slider_open(uint32_t w)
{
    if (!alive(w)) return false;
    char cn[96]; class_name(w, cn, sizeof cn);
    return strstr(cn, "mScaleBar") && (vm_read8(w + 0x1E0) & 0x10) && alive(vm_read32(w + 0x1F8)) && alive(vm_read32(w + 0x1FC));
}
void slider_hold(ppu_context* ctx, uint32_t w)
{
    uint32_t o = s_slider;
    if (o == w) return;
    if (w) { s_slider_click = s_click_at.load(); s_sliding = false; }
    else if (s_click_at.load()) s_click_taken = s_click_at.load();   /* the click that closed it is not one on the row behind */
    if (s_trace) fprintf(stderr, "[kbm] slider 0x%08X %s\n", w ? w : o, w ? "open" : "closed");
    hold(ctx, &o, w); s_slider = o;
}
void slider_mouse(ppu_context* ctx, uint32_t w, float x, float y)
{
    const uint32_t pop = vm_read32(w + 0x1F8), track = vm_read32(w + 0x1FC);
    const uint64_t click = s_click_at.load();
    if (const int n = s_wheel_notches.exchange(0)) {   /* at once: as presses, quick notches would be lost; up is more */
        const float step = rdf(w + 0x1D8), was = rdf(w + 0x1C4);
        guest(ctx, n > 0 ? s_slide_up : s_slide_down, w, 0, step * (n > 0 ? n : -n));
        if (rdf(w + 0x1C4) != was) guest(ctx, s_slide_tell, w, 0, rdf(w + 0x1C4));
    }
    if (click != s_slider_click) {
        s_slider_click = click;
        const float px = rdf(pop + 0x110), py = rdf(pop + 0x114);
        s_sliding = s_click_last.load() == 1 && x >= px - 8 && y >= py - 8 && x <= px + rdf(pop + 0x118) + 8 && y <= py + rdf(pop + 0x11C) + 8;
        if (s_sliding) s_click_taken = click;
    } else if (!s_sliding) return;
    if (!s_sliding) return;
    const float lo = rdf(w + 0x1C8), hi = rdf(w + 0x1CC), step = rdf(w + 0x1D8), at = rdf(w + 0x1C4), len = rdf(track + 0x118);
    if (len > 1 && hi > lo && step > 0) {
        float t = (x - rdf(track + 0x110)) / len;
        t = t < 0 ? 0 : t > 1 ? 1 : t;
        float v = floorf((lo + t * (hi - lo)) / step + 0.5f) * step;
        v = v < lo ? lo : v > hi ? hi : v;
        if (v > at) guest(ctx, s_slide_up, w, 0, v - at);
        else if (v < at) guest(ctx, s_slide_down, w, 0, at - v);
    }
    if (!(s_click.load() & 1)) { s_sliding = false; guest(ctx, s_slide_tell, w, 0, rdf(w + 0x1C4)); }   /* as when a key is let go */
}

/* A drop-down list that is open (mOptionMenu: Fixed Host, Race Type) has the
 * same trouble, except that the focus is on its marked row. It is held in the
 * same way (s_slider), with the focus kept on that row: the row under the
 * cursor is marked, a click picks it, the wheel moves the mark, and a click
 * off the list is Circle. What it holds: +0x1DC the box with the rows, +0x1F0
 * the marked one, +0x1F8 how many, +0x210 open. */
constexpr uint32_t kDropMove = 0x005D39F4;
GuestFn s_drop_move;
bool drop_open(uint32_t w)
{
    if (!alive(w)) return false;
    char cn[96]; class_name(w, cn, sizeof cn);
    return strstr(cn, "mOptionMenu") && vm_read8(w + 0x210) && alive(vm_read32(w + 0x1DC));
}
/* The open list a focused row belongs to, or 0. */
uint32_t drop_of(uint32_t f)
{
    for (int i = 0; i < 5 && alive(f); i++, f = vm_read32(f + 0x48)) if (drop_open(f)) return f;
    return 0;
}
bool popup_open(uint32_t w) { return slider_open(w) || drop_open(w); }
uint32_t drop_row(uint32_t w, int n)
{
    uint32_t o = vm_read32(vm_read32(w + 0x1DC) + 0x178);
    while (n-- > 0 && alive(o)) o = vm_read32(o + 0x50);
    return alive(o) ? o : 0;
}
bool drop_to(ppu_context* ctx, uint32_t w, int n)
{
    const int at = (int)vm_read32(w + 0x1F0);
    if (n == at) return true;
    guest(ctx, s_drop_move, w, (uint32_t)(n - at));
    if ((int)vm_read32(w + 0x1F0) == n) return true;
    vm_write32(w + 0x1F0, (uint32_t)at);   /* a row that cannot be picked: the game went on to another */
    return false;
}
void drop_mouse(ppu_context* ctx, uint32_t root, uint32_t pg, uint32_t w, float x, float y)
{
    static float was_x, was_y;
    const int count = (int)vm_read32(w + 0x1F8);
    const uint64_t click = s_click_at.load();
    int on = -1;
    for (int i = 0; i < count && i < 200 && on < 0; i++) {
        const uint32_t o = drop_row(w, i);
        if (!o) break;
        const float ox = rdf(o + 0x110), oy = rdf(o + 0x114);
        if (x >= ox && y >= oy && x < ox + rdf(o + 0x118) && y < oy + rdf(o + 0x11C)) on = i;
    }
    if (const int n = s_wheel_notches.exchange(0)) {
        const int to = (int)vm_read32(w + 0x1F0) - n;
        drop_to(ctx, w, to < 0 ? 0 : to >= count ? count - 1 : to);
    } else if (on >= 0 && (x != was_x || y != was_y)) drop_to(ctx, w, on);   /* only as it moves: the arrow keys work too */
    was_x = x; was_y = y;
    if (click != s_slider_click) {
        s_slider_click = click;
        if (s_click_last.load() == 1 && (on < 0 || !drop_to(ctx, w, on))) {
            s_click_taken = click;
            if (on < 0) press(1u << 13, 80);   /* Circle */
        }
    }
    const uint32_t row = drop_row(w, (int)vm_read32(w + 0x1F0));
    if (row && vm_read32(root + 0x15C) != row) guest(ctx, s_page_focus, pg, row);
}

unsigned s_placed_seq;
uint32_t s_wheel_list; bool s_wheel_flat;   /* it has a list, and that is side by side */
uint32_t s_wheel_grid;
bool s_wheel_pages;              /* the page has a grid: the wheel is L1 / R1 there */
bool s_blind;                    /* this update runs as the d-pad's */
uint32_t s_stale; uint64_t s_stale_until; unsigned s_stale_seq;
uint32_t s_press_focus;          /* the focus it was pressed with, 1 none */
uint64_t s_back_done;            /* the last right click let go */
uint64_t s_press_at;             /* when a button was last pressed, by mouse or key */

/* After each update: the race ran on for 2 s, or something was picked in
 * the pause menu, so it is no longer Escape's to close. */
void menu_seen(bool up)
{
    const uint64_t t = now_ms();
    s_menu_hooked = true;
    if (up) { s_menu_at = t; s_nomenu_since = 0; }
    else {
        if (!s_nomenu_since) s_nomenu_since = t;
        else if (t - (s_nomenu_since > s_esc_at ? s_nomenu_since.load() : s_esc_at.load()) > 2000) s_esc_paused = false;
    }
    if (held(pad_keyboard_vk(kCross)) || (s_click_at && t - s_click_at < 300 && !s_on_nothing)) s_esc_paused = false;
}

void clock_back(ppu_context* ctx, uint32_t root);
void cursor_before(ppu_context* ctx, uint32_t root)
{
    clock_back(ctx, root);
    bar_show();
    const uint32_t pg = top_page(root);
    if (s_slider && (!popup_open(s_slider) || vm_read32(s_slider + 0x3C) != pg)) slider_hold(ctx, 0);
    const bool menu = menu_up(ctx, root, pg);
    if (menu && s_items_on) { uint32_t b = 0; if (container_of(vm_read32(root + 0x15C), &b)) up_for(b, pg); }
    const unsigned seq = s_abs_seq.load();
    if (seq != s_placed_seq && s_focus_now && !g_pad_input_blocked) { s_mouse_mode = true; s_placed_seq = seq; }
    if (nav_held(root) || (!menu && s_drove_at.load() && now_ms() - s_drove_at.load() < 200)) s_mouse_mode = false;
    if (!menu || !s_mouse_mode) s_list_step = 0;
    if (!s_list_step && s_list_row) hold(ctx, &s_list_row, 0);
    if (s_list_step == 1) {   /* Right on the category, then wait for the slide */
        const uint64_t t = now_ms() - s_list_at;
        if (!alive(s_list_box) || s_list_pg != pg || t > 1500) s_list_step = 0;
        else if (t < 450 || (list_off(s_list_box) && !list_settled(root, s_list_box))) {
            if (t > 120 && !s_list_pressed) { s_list_pressed = true; press(1u << 5, 80); }   /* the focus has settled */
             s_cursor_free = false; s_on_nothing = false; return; }
        else {
            /* Right may have gone back to the first row. */
            if (s_items_on && list_off(s_list_box) && alive(s_list_row)) {
                const int i = item_at(ctx, 1, s_list_box, s_list_row, ui_from_u(s_abs_u.load(), 1920), ui_from_u(s_abs_v.load(), 1080));
                if (i >= 0) select_item(ctx, root, 1, s_list_box, i);
            }
            s_list_step = 2; s_list_at = now_ms();
        }
    }
    if (s_list_step == 2 && now_ms() - s_list_at > 250) { if (!s_on_nothing) press(kCross, 100); s_list_step = 0; }
    s_cursor_free = menu && s_mouse_mode;
    /* A page under a closed one comes back without the locks being set for
     * it again; unless it has a free cursor of its own, give it the d-pad's. */
    if (pg && !(vm_read32(pg + 0x1DC) & kFree) && !vm_read8(root + 0x2A4)) { vm_write8(root + 0x2A4, 1); vm_write8(root + 0x2A5, 1); vm_write8(root + 0x2A6, 1); }
    if (!menu || pg != s_page_was) bring_back(ctx, root);
    static uint64_t gone_at;
    if (menu) {
        gone_at = 0;
        /* A page is up some time before its first widget has the focus, and
         * was taken for a load: the game does not show the cursor again. */
        if (s_cursor_hid && !vm_read8(root + 0x2A7) && page_shows(pg, false)) guest(ctx, s_show_cursor, root, 1);
        s_cursor_hid = false;
    } else {
        /* Racing, or loading: no cursor. Not at once, as pages change. */
        s_on_nothing = false; hold(ctx, &s_hit, 0); unstill(ctx);
        if (pg && freed(pg)) relock_page(ctx, root, pg);
        if (!gone_at) gone_at = now_ms();
        else if (now_ms() - gone_at > 600 && vm_read8(root + 0x2A7)) { guest(ctx, s_show_cursor, root, 0); s_cursor_hid = true; }
        return;
    }
    if (!s_mouse_mode) { s_tab_at = 0; bring_back(ctx, root); unstill(ctx); 
        /* The mouse was on nothing: the game moves its cursor only with the
         * next step, so put it on what is selected again. */
        static uint64_t back_at;
        if (freed(pg)) { relock_page(ctx, root, pg); back_at = now_ms(); }
        const uint32_t w = vm_read32(root + 0x15C);
        if (s_pad_cursor && now_ms() - back_at < 250 && vm_read8(root + 0x2A7) && pickable(w, pg)) {
            const float wx = rdf(w + 0x110), wy = rdf(w + 0x114), ww = rdf(w + 0x118), wh = rdf(w + 0x11C), px = rdf(root + 0x29C), py = rdf(root + 0x2A0);
            const float cx = wx + ww / 2, cy = wy + wh / 2;
            const bool out = px < wx || py < wy || px > wx + ww || py > wy + wh;
            if (s_trace && out) fprintf(stderr, "[kbm] cursor %.0f,%.0f put on the selection at %.0f,%.0f\n", px, py, cx, cy);
            if (out && cx > 0 && cx < 1920 && cy > 0 && cy < 1080) {   /* locked, the game ignores it */
                vm_write8(root + 0x2A4, 0); vm_write8(root + 0x2A5, 0);
                place(ctx, root, cx, cy);
                vm_write8(root + 0x2A4, 1); vm_write8(root + 0x2A5, 1);
            }
        }
        hold(ctx, &s_hit, 0); s_on_nothing = false; return;
    }

    free_page(ctx, root, pg);
    s_free_pg = pg;
    if (s_click_at.load() > s_press_at) s_press_at = s_click_at.load();
    /* Back by mouse counts from its release, as a key does: a submenu gives
     * the focus back only once it has slid away. */
    if (s_click_pad && s_click_last.load() == 2 && s_click_at.load() && s_click_at.load() != s_back_done) {
        if (now_ms() - s_click_at.load() < kClickEnd || (s_click.load() & 2)) s_press_at = now_ms();
        else s_back_done = s_click_at.load();
    }
    for (int b = 0; b < GT6_KEY_BUTTONS; b++) if (held(pad_keyboard_vk(gt6_key_button(b).pad_bit))) s_press_at = now_ms();
    if (now_ms() < s_esc_until.load()) s_press_at = now_ms();
    const float x = ui_from_u(s_abs_u.load(), 1920), y = ui_from_u(s_abs_v.load(), 1080);
    if (rdf(root + 0x29C) != x || rdf(root + 0x2A0) != y) place(ctx, root, x, y);
    if (s_slider) {
        bring_back(ctx, root); unstill(ctx);
        hold(ctx, &s_hit, 0); swap_ref(ctx, root + 0x164, 0);
        if (drop_open(s_slider)) drop_mouse(ctx, root, pg, s_slider, x, y);
        else {
            if (vm_read32(root + 0x15C) != s_slider) guest(ctx, s_page_focus, pg, s_slider);
            slider_mouse(ctx, s_slider, x, y);
        }
        vm_write8(root + 0x2A4, 1); vm_write8(root + 0x2A5, 1); s_blind = true;   /* the update runs as the d-pad's */
        s_on_nothing = false; s_wheel_list = s_wheel_grid = 0; s_wheel_pages = false;
        return;
    }

    /* What the last draw found under the cursor. The game starts each draw
     * from the last widget, so leaving one never counts; this empties it
     * after each update (cursor_after). Some pages draw less often than they
     * update, so a miss counts at once only when the cursor is outside the
     * widget's box, else after 400 ms without a hit. */
    const uint64_t t = now_ms();
    if (pg != s_page_was) { unstill(ctx); s_page_was = pg; s_page_at = t; for (Up& u : s_up) if (u.pg != pg) u = {}; }
    auto inside = [&](uint32_t w) { const float wx = rdf(w + 0x110), wy = rdf(w + 0x114); return x >= wx - 6 && y >= wy - 6 && x <= wx + rdf(w + 0x118) + 6 && y <= wy + rdf(w + 0x11C) + 6; };
    uint32_t hit = vm_read32(root + 0x164);
    if (alive(hit)) {
        uint32_t w = whole(ctx, hit), box = 0;
        const int kind = s_items_on && pickable(w, pg) ? container_of(w, &box) : 0;
        if (kind && !(kind == 1 && list_off(box) && !rows_fit(box))) {
            const int i = item_at(ctx, kind, box, w, x, y);
            if (i < 0) w = 0;                       /* between the items */
            else {
                if (t - s_turned_at > 500 && !(t - s_press_at < 450 && t - s_click_at.load() >= kClickSettle - 30)) select_item(ctx, root, kind, box, i);
                if (kind == 2) w = box;             /* the grid has the focus, not its tile */
            }
        } else if (kind && w == box) w = 0;         /* the empty part of a list */
        if (w != hit) { swap_ref(ctx, root + 0x164, w); hit = w; }
        if (!w) { if (s_hit) put_away(ctx, root, s_hit); hold(ctx, &s_hit, 0); }
    }
    /* The button just pressed, on its way off the screen: it only takes the
     * focus back if the mouse moves on it, or it is still there later. */
    const bool gone = s_stale && t < s_stale_until && seq == s_stale_seq;
    if (!gone) s_stale = 0;
    if (gone && (hit == s_stale || s_hit == s_stale)) { hold(ctx, &s_hit, 0); swap_ref(ctx, root + 0x164, 0); }
    else if (pickable(hit, pg) && inside(hit)) { hold(ctx, &s_hit, hit); s_hit_at = t; }
    else if (s_hit && pickable(s_hit, pg) && inside(s_hit) && t - s_hit_at < 400) swap_ref(ctx, root + 0x164, s_hit);
    else {
        if (s_hit) put_away(ctx, root, s_hit);
        else if (t - s_press_at > 450 && t - s_page_at > 300 && alive(vm_read32(root + 0x15C))) put_away(ctx, root, vm_read32(root + 0x15C));
        hold(ctx, &s_hit, 0);
        swap_ref(ctx, root + 0x164, 0);   /* nothing under the cursor, nothing selected */
    }
    /* With a free cursor each update focuses what is under it (func_005B2FF8)
     * before the menu's script has had a say. But a press needs the
     * selection it belongs to (Back with none closes the whole page instead
     * of the submenu), and what a press or a new page selects is the
     * keyboard's way back in. So from a press, until the script has moved
     * the focus or 450 ms, and on a new page for 300 ms, the update runs as
     * the d-pad's (cursor_after undoes it before anything draws). */
    const uint32_t f = vm_read32(root + 0x15C);
    if (t - s_press_at >= 450) s_press_focus = 0;
    else if (!s_press_focus) s_press_focus = alive(f) ? f : 1;
    else if (f != s_press_focus && s_press_focus != 1 && pickable(f, pg)) {
        s_press_at = 0;
        s_stale = s_press_focus; s_stale_until = t + 700; s_stale_seq = seq;
        hold(ctx, &s_hit, 0); swap_ref(ctx, root + 0x164, 0);
    }
    if ((t - s_press_at < 450 && t - s_click_at.load() >= kClickSettle - 30) || t - s_page_at < 300) {
        if (!alive(f)) if (const uint32_t w = last_on(ctx, pg)) { guest(ctx, s_page_focus, pg, w); s_press_focus = w; }
        bring_back(ctx, root);
        vm_write8(root + 0x2A4, 1); vm_write8(root + 0x2A5, 1);
        s_blind = true;
    }
    s_on_nothing = s_hit == 0;

    uint32_t here = 0;
    const int here_kind = s_items_on ? container_of(s_hit ? s_hit : last_on(ctx, pg), &here) : 0;
    s_wheel_pages = here_kind == 2; s_wheel_grid = s_wheel_pages ? here : 0;
    s_wheel_list = here_kind == 1 && !list_off(here) ? here : 0;
    s_wheel_flat = s_wheel_list && !vm_read32(here + 0x1C4);
    if (s_wheel_list) {   /* the pointer held at the end of a list with more to show */
        static uint64_t step_at;
        const Span v = span_of(ctx, here);
        const float c = (v.down ? y : x) - rdf(here + (v.down ? 0x114 : 0x110)), o = (v.down ? x : y) - rdf(here + (v.down ? 0x110 : 0x114));
        const int dir = c > v.view - v.item * 0.2f && c < v.view + 150 ? 1 : c < v.item * 0.2f && c > -150 ? -1 : 0;
        if (dir && o >= 0 && o <= rdf(here + (v.down ? 0x118 : 0x11C)) && pointer_inside() && t - step_at > 450 && t - s_page_at > 800 && t - s_press_at > 450) {
            step_at = t; list_scroll(ctx, root, here, dir);
        }
    }
    /* Not at once: the open menu takes Start only with its focus back. */
    if (s_tab_at && t - s_tab_at > 130) { s_tab_at = 0; s_press_at = t; press(kStart, 120); }
    const uint64_t click = s_click_at.load();
    if (click != s_list_click && click) {
        s_list_click = click;
        if (s_tab_on && s_click_pad && s_click_last.load() == 1 && !s_hit && on_tab(root, x, y)) {
            if (s_trace) fprintf(stderr, "[kbm] MENU tab clicked: Start\n");
            s_click_taken = click; s_press_at = t; s_tab_at = t;
        }
        /* The arrows at the sides of a grid: the pages either side. */
        if (s_wheel_pages && s_click_last.load() == 1 && !s_hit && (x < 100 || x > 1820) && y > rdf(here + 0x114) && y < rdf(here + 0x114) + rdf(here + 0x11C)) grid_page(ctx, root, here, x > 960 ? 1 : -1);
        const uint32_t box = s_list_on && s_click_pad && s_click_last.load() == 1 && s_hit ? list_of(s_hit) : 0;
        const uint32_t side = box && list_off(box) ? side_of(pg) : 0;
        if (side && usable(ctx, side)) {
            s_click_taken = click;
            if (s_trace) fprintf(stderr, "[kbm] list row clicked behind its categories: Right on 0x%08X first\n", side);
            relock_page(ctx, root, pg);
            guest(ctx, s_page_focus, pg, side);
            s_list_pressed = false; s_list_step = 1; s_list_box = box; hold(ctx, &s_list_row, s_hit); s_list_pg = pg; s_list_at = now_ms();
            s_cursor_free = false;
        }
    }
}

/* Panes wider or taller than their window (My Home's strip, long columns).
 * With a free cursor the game pans them itself: a cursor outside the middle
 * quarter moves the pane by the whole distance and is pulled back to the
 * quarter's edge, which suits a stick. Here the cursor stays at the pointer,
 * so that would pan by the whole distance every frame; and it puts a pane
 * that fits at its window's bottom right. So with the mouse in use this
 * updates the pane's widgets as the game does (func_0066632C) and then sets
 * the pane's place itself: still until the pointer is within GT6_KBM_EDGE of
 * the window's edge (in 1920x1080 units, default 150), then up to GT6_KBM_PAN
 * a second at the edge itself (default 1100). The wheel pans it too.
 * GT6_KBM_PAN=0 leaves the game's own. */
constexpr uint32_t kPaneA = 0x0058D074, kPaneB = 0x0069E2C4, kPaneKids = 0x0066632C,
                   kGetBox = 0x0054D034, kSetPos = 0x0054F6D0;
GuestFn s_pane_a, s_pane_b, s_pane_kids, s_get_box, s_set_pos;
float s_pan = 1100, s_edge = 150, s_frame_dt = 1.0f / 60;
std::atomic<float> s_wheel_px{0};                /* what the wheel has still to pan */
std::atomic<unsigned> s_wheel_idle{0};           /* updates with the wheel turned and no pane to take it */

float edge_push(float p, float a, float len)
{
    const float z = s_edge < len * 0.25f ? s_edge : len * 0.25f;
    if (z <= 0) return 0;
    float t = 0;
    if (p > a + len - z) t = (p - (a + len - z)) / z; else if (p < a + z) t = -(a + z - p) / z;
    if (t > 1) t = 1; if (t < -1) t = -1;
    return t * (t < 0 ? -t : t) * s_pan * s_frame_dt;   /* gentle at first */
}

/* A widget's place in its parent and its size (x, y, w, h), and setting the
 * place, through four words below the caller's stack frame. */
void box(ppu_context* ctx, uint32_t w, float out[4])
{
    const uint64_t sp = ctx->gpr[1], r5 = ctx->gpr[5], r6 = ctx->gpr[6], r7 = ctx->gpr[7];
    const uint32_t at = (uint32_t)sp - 0x100;
    ctx->gpr[1] = sp - 0x200; ctx->gpr[5] = at + 4; ctx->gpr[6] = at + 8; ctx->gpr[7] = at + 12;
    guest(ctx, s_get_box, w, at);
    ctx->gpr[1] = sp; ctx->gpr[5] = r5; ctx->gpr[6] = r6; ctx->gpr[7] = r7;
    for (int i = 0; i < 4; i++) out[i] = rdf(at + i * 4);
}
void set_pos(ppu_context* ctx, uint32_t w, float x, float y)
{
    const uint64_t sp = ctx->gpr[1], r5 = ctx->gpr[5], r6 = ctx->gpr[6], r7 = ctx->gpr[7];
    const uint32_t at = (uint32_t)sp - 0x100;
    wrf(at, x); wrf(at + 4, y);
    ctx->gpr[1] = sp - 0x200; ctx->gpr[5] = at + 4; ctx->gpr[6] = 0; ctx->gpr[7] = 0;
    guest(ctx, s_set_pos, w, at);
    ctx->gpr[1] = sp; ctx->gpr[5] = r5; ctx->gpr[6] = r6; ctx->gpr[7] = r7;
}

/* The game may run this on another thread than its menu update, so it only
 * reads what that one writes. */
void pane(ppu_context* ctx, GuestFn orig, bool b)
{
    const uint32_t self = (uint32_t)ctx->gpr[3], root = (uint32_t)ctx->gpr[4];
    const uint32_t win = b && self ? vm_read32(self + 0x1D0) : self, in = self ? vm_read32(self + 0x1D4) : 0;
    if (win) {   /* My Home's pane: no other page has one of this size there */
        const float d[4] = { rdf(win + 0x110) - 108, rdf(win + 0x114) - 206, rdf(win + 0x118) - 1704, rdf(win + 0x11C) - 752 };
        bool home = true;
        for (float v : d) if (v < -3 || v > 3) home = false;
        if (home) { s_home_pg = vm_read32(self + 0x3C); s_home_at = now_ms(); }
    }
    if (!s_cursor_free || !root || !win || !in || s_pan <= 0 || vm_read32(self + 0x3C) != s_free_pg) {
        orig(ctx);
        while (g_trampoline_fn) { void (*t)(void*) = g_trampoline_fn; g_trampoline_fn = nullptr; t(ctx); }
        return;
    }
    guest(ctx, s_pane_kids, self, root);

    const float px = ui_from_u(s_abs_u.load(), 1920), py = ui_from_u(s_abs_v.load(), 1080);
    const float x = rdf(win + 0x110), y = rdf(win + 0x114);
    float o[4], c[4]; box(ctx, win, o); box(ctx, in, c);
    const float w = o[2], h = o[3], minx = w - c[2], miny = h - c[3];
    const bool wide = minx < -1, tall = miny < -1;
    float dx = 0, dy = 0;
    if ((wide || tall) && !s_slider && px >= x && px <= x + w && py >= y && py <= y + h && pointer_inside()) {
        if (wide) dx = edge_push(px, x, w);
        if (tall) dy = edge_push(py, y, h);
        const float all = s_wheel_px;
        if (all != 0) {
            const float share = s_frame_dt * 14 > 1 ? 1 : s_frame_dt * 14;
            float st = all * share;
            if (st > -2 && st < 2) st = all > 2 ? 2.0f : all < -2 ? -2.0f : all;
            s_wheel_px = all - st; s_wheel_idle = 0;
            if (tall) dy += st; else dx += st;
        }
    }
    float nx = c[0] - dx, ny = c[1] - dy;
    if (nx < minx) nx = minx;
    if (nx > 0) nx = 0;
    if (ny < miny) ny = miny;
    if (ny > 0) ny = 0;
    if (nx != c[0] || ny != c[1]) set_pos(ctx, in, nx, ny);
    if (s_trace) {
        static uint32_t last; static int n;
        if (self != last && n < 80) { last = self; n++; fprintf(stderr, "[kbm] pane (thread %lu) 0x%08X window %.0f,%.0f %.0fx%.0f inside %.0f,%.0f %.0fx%.0f -> %.0f,%.0f\n", GetCurrentThreadId(), self, x, y, w, h, c[0], c[1], c[2], c[3], nx, ny); }
    }
}
void pane_a_hook(ppu_context* ctx) { pane(ctx, s_pane_a, false); }
void pane_b_hook(ppu_context* ctx) { pane(ctx, s_pane_b, true); }

/* The wheel: pans the pane under the pointer, and where no pane takes it
 * (a list keeps its own place) steps the selection up or down, or turns the
 * pages of a grid. */
void wheel_step(ppu_context* ctx, uint32_t root)
{
    static uint64_t step_at; static int steps;
    if (!s_cursor_free) { if (!steps) s_wheel_px = 0; }
    const int n = s_wheel_notches.exchange(0);
    if (n) { if (s_wheel_px == 0) s_wheel_idle = 0; s_wheel_px -= n * 160.0f; }
    if (s_wheel_px != 0 && ++s_wheel_idle > 6) { steps = (int)(s_wheel_px / 160); if (steps > 6) steps = 6; if (steps < -6) steps = -6; s_wheel_px = 0; }
    if (steps && now_ms() - step_at > 120) {
        const int dir = steps > 0 ? 1 : -1;
        step_at = now_ms(); steps -= dir;
        if (s_on_nothing) s_press_at = step_at;   /* a press needs the focus back (cursor_before) */
        if (s_cursor_free && s_wheel_list && alive(s_wheel_list) && longer(span_of(ctx, s_wheel_list))) list_scroll(ctx, root, s_wheel_list, dir);
        else if (s_cursor_free && s_wheel_pages && alive(s_wheel_grid)) grid_page(ctx, root, s_wheel_grid, dir);
        else press(s_wheel_flat ? (dir > 0 ? 1u << 5 : 1u << 7) : (dir > 0 ? 1u << 6 : 1u << 4), 60);
    }
}

/* The game draws one of two pointers, an arrow (+0x264) or a turning clock
 * (+0x268), and with no widget selected (+0x170 empty) always the clock
 * (func_005B1CEC at 0x5B2208). With the d-pad that means a page is still
 * loading; with the mouse only that the pointer is on no button. So then the
 * arrow stands in at +0x268 from after an update until before the next, while
 * the picture is drawn. Real waits keep the clock: a menu that is not ready
 * (func_005A4ADC), a page that takes no input (bit 0x2000 at +0x1DC clear)
 * and a script's own request (the two hooks). */
constexpr uint32_t kCursorPart = 0x005B3974, kCursorImage = 0x005B3A78;
GuestFn s_cursor_part, s_cursor_image;
uint32_t s_cursor_root, s_clock;          /* the clock, held, while the arrow stands in */
bool s_arrow_on, s_clock_asked;
void cursor_asked(ppu_context* ctx, GuestFn orig)
{
    orig(ctx);
    while (g_trampoline_fn) { void (*t)(void*) = g_trampoline_fn; g_trampoline_fn = nullptr; t(ctx); }
    const uint32_t root = s_cursor_root, clock = root ? vm_read32(root + 0x268) : 0;
    s_clock_asked = clock && vm_read32(root + 0x260) == clock;
    if (s_trace) fprintf(stderr, "[kbm] cursor: a script asked for the %s\n", s_clock_asked ? "clock" : "arrow");
}
void cursor_part_hook(ppu_context* ctx) { cursor_asked(ctx, s_cursor_part); }
void cursor_image_hook(ppu_context* ctx) { cursor_asked(ctx, s_cursor_image); }
void clock_back(ppu_context* ctx, uint32_t root)
{
    if (s_clock && root == s_cursor_root && vm_read32(root + 0x268) == vm_read32(root + 0x264)) swap_ref(ctx, root + 0x268, s_clock);
    hold(ctx, &s_clock, 0);
    s_cursor_root = root;
}
void clock_away(ppu_context* ctx, uint32_t root, uint32_t pg)
{
    const uint32_t arrow = vm_read32(root + 0x264), clock = vm_read32(root + 0x268);
    if (!clock || vm_read32(root + 0x260) != clock) s_clock_asked = false;
    if (!s_arrow_on || !s_cursor_free || s_clock_asked || !arrow || !clock || alive(vm_read32(root + 0x170))) return;
    if (!vm_read8(root + 0x93) || !vm_read32(root + 0x8C) || !pg || !(vm_read32(pg + 0x1DC) & 0x2000u)) return;
    hold(ctx, &s_clock, clock);
    swap_ref(ctx, root + 0x268, arrow);
}

void cursor_after(ppu_context* ctx, uint32_t root)
{
    if (s_blind) {
        s_blind = false;
        vm_write8(root + 0x2A4, 0); vm_write8(root + 0x2A5, 0); vm_write8(root + 0x2A6, 0);
        place(ctx, root, ui_from_u(s_abs_u.load(), 1920), ui_from_u(s_abs_v.load(), 1080));
    }
    const uint32_t pg = top_page(root), f = vm_read32(root + 0x15C);
    if (pg && pickable(f, pg)) {
        const uint32_t drop = s_drop_move ? drop_of(f) : 0;
        remember(ctx, pg, drop ? drop : f);   /* the rows go when it closes, and with no other left the mouse would be off */
        if (!list_of(f)) side_set(ctx, pg, f);
    }
    if (pg && s_slide_up) {
        const uint32_t w = slider_open(f) ? f : drop_of(f);
        if (w && w != s_slider && vm_read32(w + 0x3C) == pg) slider_hold(ctx, w);
    }
    if (s_cursor_free) swap_ref(ctx, root + 0x164, 0);
    if (s_cursor_free) bar_follow(ctx);
    if (s_cursor_free && s_on_nothing) bar_hide(ctx);
    menu_seen(menu_up(ctx, root, pg));
    s_at_home = s_tab_on && pg && pg == s_home_pg && now_ms() - s_home_at < 1000;
    if (s_trace) {   /* the drawn cursor: +0x264 the arrow, +0x268 the clock, +0x260 the one a script chose (func_005B1CEC) */
        static uint32_t was[5];
        const uint32_t now[5] = { root, vm_read32(root + 0x260), vm_read32(root + 0x8C), vm_read8(root + 0x93), pg ? vm_read32(pg + 0x1DC) & 0x2000u : 1u };
        if (memcmp(was, now, sizeof was)) {
            memcpy(was, now, sizeof was);
            fprintf(stderr, "[kbm] cursor: root 0x%08X shows 0x%08X (arrow 0x%08X, clock 0x%08X), 8C %u, 93 %u, page 0x%08X bit 0x2000 %s; %llu ms\n", root, now[1],
                    vm_read32(root + 0x264), vm_read32(root + 0x268), now[2], now[3], pg, now[4] ? "set" : "clear", (unsigned long long)now_ms());
        }
    }
    if (s_trace || s_dump) {
        static uint32_t tp, tf, th;
        if (pg != tp || f != tf || s_hit != th) {
            char a[96], b[96]; class_name(f, a, sizeof a); class_name(s_hit, b, sizeof b);
            fprintf(stderr, "[kbm] page 0x%08X (1DC %08X, 1C8 %u) focus 0x%08X %s %.0f,%.0f %.0fx%.0f; under cursor 0x%08X %s; cursor %.0f,%.0f shown %u locks %u%u\n", pg,
                    pg ? vm_read32(pg + 0x1DC) : 0, pg ? vm_read32(pg + 0x1C8) : 0, f, a, f ? rdf(f + 0x110) : 0, f ? rdf(f + 0x114) : 0, f ? rdf(f + 0x118) : 0, f ? rdf(f + 0x11C) : 0,
                    s_hit, b, rdf(root + 0x29C), rdf(root + 0x2A0), vm_read8(root + 0x2A7), vm_read8(root + 0x2A4), vm_read8(root + 0x2A5));
            if (s_dump && f && f != tf) {
                int left = 60;
                for (uint32_t q = f, k = 0; q && k < 4; q = vm_read32(q + 0x48), k++) { uint32_t s = q; for (int i = 0; i < 200 && vm_read32(s + 0x4C); i++) s = vm_read32(s + 0x4C); fprintf(stderr, "[kbm-dump] level %u\n", k); dump_tree(s, (int)k, &left); }
            }
            tp = pg; tf = f; th = s_hit;
        }
    }
    clock_away(ctx, root, pg);
}

void app_update_hook(ppu_context* ctx)
{
    const uint32_t app = (uint32_t)ctx->gpr[3];
    uint32_t root = app ? vm_read32(app + 0x1D4) : 0;
    read_scale(app);
    { static std::chrono::steady_clock::time_point last; const auto t = std::chrono::steady_clock::now();
      const float d = std::chrono::duration<float>(t - last).count(); last = t; s_frame_dt = d < 0.001f ? 0.001f : d > 0.05f ? 0.05f : d; }
    { static bool said; if (s_trace && !said) { said = true; fprintf(stderr, "[kbm] menu update on thread %lu\n", GetCurrentThreadId()); } }
    if (root) { cursor_before(ctx, root); wheel_step(ctx, root); }
    s_app_orig(ctx);
    while (g_trampoline_fn) { void (*t)(void*) = g_trampoline_fn; g_trampoline_fn = nullptr; t(ctx); }
    root = app ? vm_read32(app + 0x1D4) : 0;
    if (root) cursor_after(ctx, root);
}

/* function_table is several sorted runs one after another, so a plain scan;
 * only at start-up. */
GuestFn find_fn(uint64_t a)
{
    for (uint64_t i = 0; i < function_table_count; i++) if (function_table[i].addr == a) return function_table[i].func;
    return nullptr;
}

void cursor_install()
{
    s_app_orig = find_fn(kAppUpdate); s_setpos = find_fn(kSetMousePos); s_show_cursor = find_fn(kShowCursor);
    s_page_focus = find_fn(kPageFocus); s_ref_inc = find_fn(kRefInc); s_ref_dec = find_fn(kRefDec); s_usable = find_fn(kUsable);
    s_snap = env_on("GT6_KBM_SNAP", true);
    if (const char* sf = getenv("GT6_KBM_SAFE")) { const float f = (float)atof(sf); if (f > 0.5f && f <= 1.0f) { s_safe = f; s_safe_forced = true; } }
    if (!s_app_orig || !s_setpos || !s_show_cursor || !s_page_focus || !s_ref_inc || !s_ref_dec || !s_usable) {
        fprintf(stderr, "[kbm] menu cursor: the game's functions are not in this build\n"); s_cursor_on = false; return;
    }
    ppu_register_function(kAppUpdate, app_update_hook);
    s_cursor_part = find_fn(kCursorPart); s_cursor_image = find_fn(kCursorImage);
    s_arrow_on = env_on("GT6_KBM_ARROW", true) && s_cursor_part && s_cursor_image;
    if (s_arrow_on) { ppu_register_function(kCursorPart, cursor_part_hook); ppu_register_function(kCursorImage, cursor_image_hook); }
    s_list_count = find_fn(kListCount); s_list_set = find_fn(kListSet); s_list_tell = find_fn(kListTell); s_list_ok = find_fn(kListOk);
    s_grid_set = find_fn(kGridSet); s_grid_tell = find_fn(kGridTell); s_grid_ok = find_fn(kGridOk);
    s_items_on = env_on("GT6_KBM_ITEMS", true); s_tab_on = env_on("GT6_KBM_TAB", true); s_pad_cursor = env_on("GT6_KBM_PAD_CURSOR", true);
    if (s_items_on && !(s_list_count && s_list_set && s_list_tell && s_list_ok && s_grid_set && s_grid_tell && s_grid_ok)) {
        fprintf(stderr, "[kbm] menu lists: the game's functions are not in this build\n"); s_items_on = false;
    }
    if (env_on("GT6_KBM_SLIDER", true)) {
        s_slide_up = find_fn(kSlideUp); s_slide_down = find_fn(kSlideDown); s_slide_tell = find_fn(kSlideTell);
        s_drop_move = find_fn(kDropMove);
        if (!s_slide_down || !s_slide_tell || !s_drop_move) s_slide_up = nullptr;
    }
    s_list_on = env_on("GT6_KBM_LIST", true); s_wheel_on = env_on("GT6_KBM_WHEEL", true);
    if (const char* e = getenv("GT6_KBM_PAN")) { const int v = atoi(e); if (v >= 0 && v <= 10000) s_pan = (float)v; }
    if (const char* e = getenv("GT6_KBM_EDGE")) { const int v = atoi(e); if (v >= 10 && v <= 800) s_edge = (float)v; }
    s_pane_a = find_fn(kPaneA); s_pane_b = find_fn(kPaneB); s_pane_kids = find_fn(kPaneKids); s_get_box = find_fn(kGetBox); s_set_pos = find_fn(kSetPos);
    const bool can = s_pane_kids && s_get_box && s_set_pos;
    if (!can) fprintf(stderr, "[kbm] menu panes: the game's functions are not in this build\n");
    if (can && s_pane_a) ppu_register_function(kPaneA, pane_a_hook);
    if (can && s_pane_b) ppu_register_function(kPaneB, pane_b_hook);
}

/* GT6_KBM_SNAP_TRACE=1 (diagnostic, BCUS98296): who reads the game's mouse
 * manager (func_00A4CFF4 copies a port's events out), and what. */
void (*s_snap_orig)(ppu_context*);
void snap_trace(ppu_context* ctx)
{
    const uint32_t lr = (uint32_t)ctx->lr, port = (uint32_t)ctx->gpr[4], out = (uint32_t)ctx->gpr[5];
    s_snap_orig(ctx);
    static uint32_t seen[16]; static int nseen; static int nlog;
    bool known = false;
    for (int i = 0; i < nseen; i++) known |= seen[i] == lr;
    if (!known && nseen < 16) { seen[nseen++] = lr; fprintf(stderr, "[kbm] mouse manager read by LR 0x%08X (port %u, ret %u)\n", lr, port, (uint32_t)ctx->gpr[3]); }
    const uint32_t n = out ? vm_read32(out + 8) : 0;
    if (n && nlog < 60) {
        nlog++;
        fprintf(stderr, "[kbm] snap LR 0x%08X port %u conn %u n %u: upd %u btn %u dx %d dy %d\n", lr, port, vm_read32(out + 4), n,
                vm_read8(out + 12), vm_read32(out + 16), (int8_t)vm_read8(out + 20), (int8_t)vm_read8(out + 21));
    }
}
void snap_install()
{
    const uint64_t a = 0x00A4CFF4;
    size_t lo = 0, hi = function_table_count;
    while (lo < hi) { const size_t m = lo + (hi - lo) / 2; if (function_table[m].addr == a) { s_snap_orig = function_table[m].func; break; } if (function_table[m].addr < a) lo = m + 1; else hi = m; }
    if (!s_snap_orig) { fprintf(stderr, "[kbm] GT6_KBM_SNAP_TRACE: 0x00A4CFF4 not found\n"); return; }
    ppu_register_function(a, snap_trace);
    fprintf(stderr, "[kbm] tracing the mouse manager's reads\n");
}

/* For the Discord status: 0 nothing seen yet, 1 My Home, 2 another menu, 3 no menu. */
int gt6_kbm_screen()
{
    if (!s_menu_hooked || !s_menu_at.load()) return 0;
    return !in_menu() ? 3 : s_at_home ? 1 : 2;
}

void gt6_kbm_start()
{
    s_on = env_on("GT6_KBM", true);
    if (!s_on) { fprintf(stderr, "[kbm] mouse and keyboard play off (GT6_KBM=0)\n"); return; }
    s_mouse_on = env_on("GT6_KBM_MOUSE", true);
    s_trace = env_on("GT6_KBM_TRACE", false);
    s_assume_focus = env_on("GT6_KBM_ASSUME_FOCUS", false);
    s_dump = env_on("GT6_KBM_DUMP", false);
    if (env_on("GT6_KBM_SNAP_TRACE", false)) snap_install();
    /* the menu cursor hook uses BCUS98296 addresses */
    s_cursor_on = s_mouse_on && env_on("GT6_KBM_CURSOR", true) && !strcmp(GT6_REPORT_TARGET, "BCUS98296");
    s_click_pad = s_mouse_on && env_on("GT6_KBM_CLICK", true);
    if (s_cursor_on) cursor_install();
    s_home = env_on("GT6_KBM_HOME", true);
    s_game_kb = env_on("GT6_KBM_GAME_KB", false);
    s_arrow_stick = env_on("GT6_KBM_ARROW_STICK", false);
    s_hide_cursor = env_on("GT6_KBM_HIDE_CURSOR", s_cursor_on);
    { const char* e = getenv("GT6_KBM_ESC");
      s_esc_pauses = !(e && !strcmp(e, "quit")); s_esc_game = e && !strcmp(e, "game"); }
    { const char* e = getenv("GT6_SCREEN_ROLES"); s_race_known = e && strstr(e, ":race"); }
    if (const char* e = getenv("GT6_KBM_MOUSE_SCALE")) { const int p = atoi(e); if (p >= 10 && p <= 1000) s_scale = p / 100.0; }
    if (const char* e = getenv("GT6_KBM_STEER_MS")) { const int v = atoi(e); if (v >= 0 && v <= 2000) s_steer_ms = v; }
    if (const char* e = getenv("GT6_KBM_RACE_MS")) { const int v = atoi(e); if (v >= 0 && v <= 600000) s_race_ms = v; }
    for (int i = 0; i < GT6_DRIVE_KEYS; i++) s_drive[i] = gt6_drive_key(i).default_vk;
    if (const char* e = getenv("GT6_KBM_KEYS"))
        if (!gt6_drivekeys_parse(e, s_drive))
            fprintf(stderr, "[kbm] GT6_KBM_KEYS: some of \"%s\" was not understood\n", e);
    /* A key that is also one of the sixteen buttons would press both. */
    for (int i = 0; i < GT6_DRIVE_KEYS; i++)
        for (int b = 0; b < GT6_KEY_BUTTONS && s_drive[i]; b++)
            if (pad_keyboard_vk(gt6_key_button(b).pad_bit) == s_drive[i])
                fprintf(stderr, "[kbm] key %s is both %s and %s: it presses both ([keyboard] in the settings file)\n",
                        gt6_key_name(s_drive[i]), gt6_drive_key(i).key, gt6_key_button(b).key);
    s_t0 = now_ms();
    if (const char* e = getenv("GT6_KBM_HOLD")) { parse_holds(e); fprintf(stderr, "[kbm] GT6_KBM_HOLD: %d entries\n", s_nholds); }
    g_pad_keyboard_with_pad = 1;
    g_pad_extra_hook = pad_extra;
    if (HANDLE h = CreateThread(NULL, 64 * 1024, start_thread, NULL, 0, NULL)) CloseHandle(h);
}
