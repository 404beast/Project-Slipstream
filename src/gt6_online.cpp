/* Points the game's own web client at the player's server.
 *
 * The game keeps one web address for everything online (login, news, events,
 * race results): the "GrimURL" of its boot configuration, an https address of
 * the original service. func_007DD3EC reads it once into the pointer below and
 * uses that from then on, so filling the pointer before the game runs sends
 * all of it to http://<the player's web server>/ instead. The address is a
 * printf format to the game; a host name with a '%' is therefore refused.
 *
 * It also turns the Online menus on. The disc's version ships with them off:
 * a startup script sets main::DAYONE to false, and My Home refuses to open
 * anything online while it is ("You must be signed in", GTModeRoot.ad:1475).
 * The game's scripts are compiled; mCode::read (func_009E2B2C) builds each
 * function's instructions in memory, and is only ever reached through the
 * class's virtual table. Registering a function of our own at its address
 * lets us set that one constant as the startup script loads.
 *
 * An invitation from another player is shown in the corner of the picture. The
 * console showed it in its own message list; in this version of the game no
 * screen was found that takes one in. GT6_NOTICE_TEST=1 shows one at start.
 *
 * Offline (no PS3_NET_ONLINE) nothing is touched. */
#include "ppu_context.h"

#include <windows.h>

#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <thread>

extern "C" {
int      net_guard_web_server(char* host, size_t cap, uint16_t* port);   /* libs/network/net_guard.h */
int      np_psnr_connect(const char* comm_id);  /* libs/network/np_psnr.h */
const char* np_psnr_identity(void);
uint32_t ps3_net_guest_string(const char* s);   /* libs/network/sysNet.c */
uint32_t vm_read32(uint64_t addr);
void     vm_write32(uint64_t addr, uint32_t val);
extern uint8_t* vm_base;
void     ppu_register_function(uint64_t addr, void (*fn)(ppu_context*));
extern PPU_THREAD_LOCAL void (*g_trampoline_fn)(void*);
typedef struct { uint64_t addr; void (*func)(ppu_context*); const char* name; } online_fn_entry;
extern const online_fn_entry function_table[];
extern const uint64_t function_table_count;
extern void (*g_np_notice_hook)(const char* from, const char* text, int invitation);   /* libs/network/sceNpBasic.c */
void     gt6_notice(const wchar_t* line1, const wchar_t* line2);                       /* gt6_settings_ui.cpp */
}

/* The host's game sends the others the room's settings. func_002C43D8 packs
 * eight yes/no settings into a byte from the lowest bit up, and func_002C5968
 * takes them out from the highest down, so each arrives as another one: voice
 * chat as "fill vacancies", "the host starts the race" as "a course of one's
 * own". A mistake of this version of the game (read in its code, seen in both
 * games' memory). config/patches_bcus98296.json corrects the reading side;
 * this switches it on. */
extern "C" int g_gt6_fix_room_switches = 0;

namespace {
constexpr uint32_t kUrlPointer = 0x0159CD40u;   /* .bss; 0 until the first read */
constexpr uint32_t kHttpsText  = 0x0106DE58u;   /* "https://", read only at 0x00E6E97C */
constexpr uint32_t kUrlReader  = 0x007DD3ECu;   /* lis r30, 0x15A at +0xC, addi r30, r30, -0x32C0 at +0x14 */

/* mCode: what a script function is once loaded. */
constexpr uint32_t kCodeRead  = 0x009E2B2Cu;    /* mCode::read(code, reader) */
constexpr uint32_t kCodeOpd   = 0x014DE1D8u;    /* its descriptor, in mCode's virtual table */
constexpr uint32_t kCodeFile  = 0x3C;             /* its source file */
constexpr uint32_t kCodeBegin = 0x50, kCodeEnd = 0x54;   /* pointers to its instructions */
/* An instruction: opcode << 24 | source line, then its operand. */
constexpr uint32_t kStatic = 28, kString = 29, kBool = 65;

void (*s_code_read)(ppu_context*);
void (*s_quality)(ppu_context*);
bool s_unlock;

bool guest_is(uint32_t ea, const char* text)
{
    return ea >= 0x10000u && ea < 0xD0000000u && strcmp((const char*)vm_base + ea, text) == 0;
}

uint32_t op(uint32_t ins) { return vm_read32(ins) >> 24; }

void script_loaded(uint32_t code)
{
    const uint32_t b = vm_read32(code + kCodeBegin), e = vm_read32(code + kCodeEnd);
    if (!b || e <= b || e - b > 0x100000u) return;
    const bool home = s_unlock && guest_is(vm_read32(code + kCodeFile), "projects/gt6/gtmode/GTModeRoot.ad");
    uint32_t career = 0, car = 0;
    for (uint32_t p = b; p < e; p += 4) {
        const uint32_t ins = vm_read32(p);
        if (!ins) continue;
        /* static DAYONE = false; */
        if (op(ins) == kStatic && p + 4 < e && guest_is(vm_read32(vm_read32(ins + 4) + 4), "DAYONE")) {
            const uint32_t value = vm_read32(p + 4);
            if (op(value) == kBool && vm_read32(value + 4) == 0) {
                vm_write32(value + 4, 0x01000000u);
                printf("[online] the Online menus are on\n");
            }
        }
        if (home && op(ins) == kString) {
            /* The online tiles; other tiles have the
             * same condition. Community (line 697) and Seasonal Events (789)
             * stay locked: their screens, CommunityRoot and SeasonalEventsRoot,
             * only came with a later version of the game. */
            const uint32_t line = vm_read32(ins) & 0xFFFFFFu;
            if ((line == 718 || line == 743 || line == 765) &&
                guest_is(vm_read32(ins + 4), "complete_career_b")) career = ins;
            else if (guest_is(vm_read32(ins + 4), "get_first_car")) car = ins;
        }
    }
    /* A tile: item.active = isDone("gttop", "complete_career_b"), after a
     * check of "get_first_car". Ask for the first car in both. The strings are
     * counted; the count sits before the text. */
    if (career && car) {
        const uint32_t text = vm_read32(car + 4);
        vm_write32(text - 4, vm_read32(text - 4) + 1);
        vm_write32(career + 4, text);
    }
}

void code_read_hook(ppu_context* ctx)
{
    const uint32_t code = (uint32_t)ctx->gpr[3];
    s_code_read(ctx);
    while (g_trampoline_fn) { void (*t)(void*) = g_trampoline_fn; g_trampoline_fn = nullptr; t(ctx); }
    script_loaded(code);
}

/* Voice chat in rooms. A new room has it when its settings' voice_chat is
 * set, and players who join take that from the room. This version of the game
 * has a "Voice Chat Quality" for the player to choose, but nothing in it ever
 * sets voice_chat, so it stays off. So voice_chat follows the quality, 0 being
 * off: func_000CC570 reads or sets voice_quality (+0x60 of the settings) for
 * the scripts, and they read it just before a room is made. */
constexpr uint32_t kQuality = 0x000CC570u, kQualityOpd = 0x014983E8u, kQualityAt = 0x60, kVoiceAt = 0x84;
void quality_hook(ppu_context* ctx)
{
    const uint32_t value = vm_read32((uint32_t)ctx->gpr[4]);
    s_quality(ctx);
    while (g_trampoline_fn) { void (*t)(void*) = g_trampoline_fn; g_trampoline_fn = nullptr; t(ctx); }
    /* as func_000CA824 finds the settings in a script's value */
    const uint32_t box = value >= 0x10000u && value < 0xD0000000u ? vm_read32(value + 0x14) : 0;
    if (box < 0x10000u || box >= 0xD0000000u) return;
    const uint32_t far_ = vm_read32(box), room = far_ ? far_ : box + 8;
    if (room < 0x10000u || room >= 0xD0000000u || vm_base[room + kVoiceAt] > 1) return;
    const uint8_t on = vm_read32(room + kQualityAt) != 0;
    if (vm_base[room + kVoiceAt] != on) { vm_base[room + kVoiceAt] = on; printf("[online] voice chat %s in the room settings\n", on ? "on" : "off"); }
}

std::wstring wide(const char* s)
{
    wchar_t w[256];
    const int n = MultiByteToWideChar(CP_UTF8, 0, s, -1, w, 256);
    std::wstring out(n > 0 ? w : L"");
    for (wchar_t& c : out) if (c < 32) c = L' ';
    return out;
}

void on_message(const char* from, const char* text, int invitation)
{
    if (invitation) {
        const std::wstring room = wide(text);
        gt6_notice((wide(from) + L" invites you to a room").c_str(),
                   (L"My Home > Lobby" + (room.empty() ? std::wstring() : L": \"" + room + L"\"")).c_str());
    } else gt6_notice((wide(from) + L" writes:").c_str(), wide(text).c_str());
}

void menus_on()
{
    /* Not with ppu_lookup_code: each thread keeps what it looked up, so this
     * one, which loads most scripts, would never see the hook. */
    for (uint64_t i = 0; i < function_table_count && !s_code_read; i++)
        if (function_table[i].addr == kCodeRead) s_code_read = function_table[i].func;
    for (uint64_t i = 0; i < function_table_count && !s_quality; i++)
        if (function_table[i].addr == kQuality) s_quality = function_table[i].func;
    if (s_quality && vm_read32(kQualityOpd) == kQuality) ppu_register_function(kQuality, quality_hook);
    if (!s_code_read || vm_read32(kCodeOpd) != kCodeRead) {
        fprintf(stderr, "[online] this executable loads its scripts elsewhere; the Online menus stay off\n");
        return;
    }
    const char* u = getenv("GT6_ONLINE_UNLOCK");
    s_unlock = u && *u && *u != '0';
    ppu_register_function(kCodeRead, code_read_hook);
}
}

/* The game itself signs in when a player opens an Online page. Until then
 * nobody could invite them, so sign in at the start, and again after the link
 * drops. np_psnr_connect does nothing while there is one. */
static void stay_signed_in()
{
    for (;;) {
        np_psnr_connect("NPWR04712_00");     /* what the game's own sign-in passes */
        std::this_thread::sleep_for(std::chrono::seconds(60));
    }
}

void gt6_online_boot()
{
    char host[256], url[300];
    uint16_t port;
    if (getenv("PS3_NET_ONLINE")) np_psnr_identity();     /* with an https:// server this starts the web side in here */
    if (net_guard_web_server(host, sizeof host, &port) != 0 || strchr(host, '%')) return;
    if (vm_read32(kUrlReader + 0x0C) != 0x3FC0015Au || vm_read32(kUrlReader + 0x14) != 0x3BDECD40u ||
        vm_read32(kUrlPointer) != 0) {
        fprintf(stderr, "[online] this executable keeps its web address elsewhere; online menus will not work\n");
        return;
    }
    snprintf(url, sizeof url, "http://%s:%u", host, port);
    const uint32_t s = ps3_net_guest_string(url);
    if (!s) return;
    vm_write32(kUrlPointer, s);
    /* It takes an address as complete when these 8 characters are in it, and
     * otherwise puts the server's address in front, also of a complete http one
     * (signing in a second time). So look for how this server's starts. */
    if (guest_is(kHttpsText, "https://")) memcpy(vm_base + kHttpsText, url, 8);
    /* A newcomer's first message reaches the host at once, and the host ignores
     * it unless the newcomer is "connected" by then (sceNpMatching2.c). */
    if (!getenv("PS3_NP_SIGNALING_DELAY_MS")) _putenv_s("PS3_NP_SIGNALING_DELAY_MS", "0");
    printf("[online] the game's web address is %s\n", url);
    g_gt6_fix_room_switches = 1;
    menus_on();
    g_np_notice_hook = on_message;
    std::thread(stay_signed_in).detach();
    if (getenv("GT6_NOTICE_TEST")) on_message("PlayerTwo", "Friday evening", 1);
}
