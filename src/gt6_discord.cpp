/* Discord status: shows on the player's Discord profile that the game runs,
 * since when, and whether they are in the menus or on the track.
 *
 * The Discord app on this PC listens on a local pipe, \\.\pipe\discord-ipc-0
 * to -9. A message is two little-endian words, kind and length, and then JSON.
 * No library and no network connection of our own: Discord does the rest, and
 * whether others see it is up to the player's own Discord privacy settings.
 *
 * Sent: this process's number, the start time and the fixed texts below.
 * Never names, rooms or addresses.
 *
 * Discord shows the name and picture of the application the number below
 * belongs to (discord.com/developers). That number is public, not a secret.
 * Without one the whole thing stays off.
 *
 *   [game] discord in gt6_settings.toml, F1 > GAME, or GT6_DISCORD=0: off
 *   GT6_DISCORD_APP_ID=<number>  another application
 *   GT6_DISCORD_PIPE=<name>      only this pipe (scripts/test/discord_status.py)
 *   GT6_DISCORD_TRACE=1          print what is sent
 */
#include "gt6_discord.h"

#include <windows.h>

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <string>

namespace {
const char kAppId[] = "1587099201978896568";        /* the project's application on Discord */

enum Kind : uint32_t { kHello = 0, kFrame = 1, kClose = 2, kPing = 3, kPong = 4 };
enum Read { kNothing, kMessage, kGone };

volatile LONG s_enabled = 1;
bool s_trace;
Gt6DiscordState (*s_state)(void);
char s_app[32];

/* Discord takes five changes in 20 s; the rest it drops. */
const ULONGLONG kApart = 5000, kSettle = 2000, kLookAgain = 15000, kAnswerIn = 10000;

const char* text_of(Gt6DiscordState s)
{
    switch (s) {
    case GT6_DISCORD_HOME:      return "My Home";
    case GT6_DISCORD_MENU:      return "In the menus";
    case GT6_DISCORD_TRACK:     return "On the track";
    case GT6_DISCORD_RACE_MENU: return "In a race menu";
    default:                    return "Starting the game";
    }
}

HANDLE open_pipe()
{
    const char* only = getenv("GT6_DISCORD_PIPE");
    for (int i = 0; i < (only ? 1 : 10); i++) {
        char name[128];
        if (only) snprintf(name, sizeof name, "\\\\.\\pipe\\%s", only);
        else snprintf(name, sizeof name, "\\\\.\\pipe\\discord-ipc-%d", i);
        /* identification only: whoever owns the pipe cannot act as this user */
        HANDLE h = CreateFileA(name, GENERIC_READ | GENERIC_WRITE, 0, nullptr, OPEN_EXISTING,
                               SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION, nullptr);
        if (h != INVALID_HANDLE_VALUE) return h;
    }
    return INVALID_HANDLE_VALUE;
}

bool send(HANDLE h, uint32_t kind, const std::string& body)
{
    std::string m(8, '\0');
    const uint32_t n = (uint32_t)body.size();
    memcpy(&m[0], &kind, 4); memcpy(&m[4], &n, 4);
    m += body;
    DWORD done = 0;
    if (s_trace) fprintf(stderr, "[discord] > %u %s\n", kind, body.c_str());
    return WriteFile(h, m.data(), (DWORD)m.size(), &done, nullptr) && done == m.size();
}

/* Only when a whole message is there, so this never waits. */
Read receive(HANDLE h, uint32_t& kind, std::string& body)
{
    uint32_t head[2]; DWORD got = 0, avail = 0;
    if (!PeekNamedPipe(h, head, 8, &got, &avail, nullptr)) return kGone;
    if (got < 8) return kNothing;
    if (head[1] > 64 * 1024) return kGone;
    if (avail < 8 + head[1]) return kNothing;
    std::string m(8 + head[1], '\0');
    if (!ReadFile(h, &m[0], (DWORD)m.size(), &got, nullptr) || got != m.size()) return kGone;
    kind = head[0]; body = m.substr(8);
    if (s_trace) fprintf(stderr, "[discord] < %u %.300s\n", kind, body.c_str());
    return kMessage;
}

bool send_state(HANDLE h, Gt6DiscordState st, long long since)
{
    static unsigned n;
    char b[512];
    snprintf(b, sizeof b,
             "{\"cmd\":\"SET_ACTIVITY\",\"args\":{\"pid\":%lu,\"activity\":{\"details\":\"%s\","
             "\"timestamps\":{\"start\":%lld}}},\"nonce\":\"%u\"}",
             GetCurrentProcessId(), text_of(st), since, ++n);
    return send(h, kFrame, b);
}

DWORD WINAPI discord_thread(void*)
{
    HANDLE h = INVALID_HANDLE_VALUE;
    const long long since = (long long)time(nullptr);
    bool ready = false, told = false, said = false;
    ULONGLONG look_at = 0, opened = 0, sent_at = 0, new_at = 0;
    Gt6DiscordState shown = GT6_DISCORD_START, next = shown;
    auto drop = [&](ULONGLONG wait) {
        if (h != INVALID_HANDLE_VALUE) CloseHandle(h);   /* Discord takes the status away */
        h = INVALID_HANDLE_VALUE; ready = told = false;
        look_at = GetTickCount64() + wait;
    };
    for (;; Sleep(500)) {
        const ULONGLONG now = GetTickCount64();
        if (!s_enabled) { if (h != INVALID_HANDLE_VALUE) drop(0); look_at = 0; continue; }
        if (h == INVALID_HANDLE_VALUE) {
            if (now < look_at) continue;
            h = open_pipe();
            if (h == INVALID_HANDLE_VALUE) { look_at = now + kLookAgain; continue; }
            opened = now;
            if (!send(h, kHello, std::string("{\"v\":1,\"client_id\":\"") + s_app + "\"}")) { drop(kLookAgain); continue; }
        }
        uint32_t kind; std::string body; Read r;
        while ((r = receive(h, kind, body)) == kMessage) {
            if (kind == kPing) { if (!send(h, kPong, body)) { r = kGone; break; } }
            else if (kind == kClose) {
                fprintf(stderr, "[discord] Discord refused: %.200s\n", body.c_str());
                r = kGone; break;
            }
            else if (kind == kFrame && !ready && body.find("\"READY\"") != std::string::npos) {
                ready = true;
                if (!said) { said = true; fprintf(stderr, "[discord] connected\n"); }
            }
        }
        if (r == kGone || (!ready && now - opened > kAnswerIn)) { drop(kLookAgain); continue; }
        if (!ready) continue;
        /* a state counts once it has lasted, so a page change does not show */
        const Gt6DiscordState st = s_state();
        if (st != next) { next = st; new_at = now; }
        if (told && (next == shown || now - new_at < kSettle)) continue;
        if (sent_at && now - sent_at < kApart) continue;
        if (!send_state(h, next, since)) { drop(kLookAgain); continue; }
        shown = next; told = true; sent_at = now;
    }
}
}

extern "C" void gt6_discord_enable(int on) { InterlockedExchange(&s_enabled, on ? 1 : 0); }

extern "C" void gt6_start_discord(Gt6DiscordState (*state)(void))
{
    const char* e = getenv("GT6_DISCORD");
    if (e && e[0] == '0') s_enabled = 0;     /* F1 can still turn it on */
    e = getenv("GT6_DISCORD_TRACE");
    s_trace = e && e[0] == '1';
    e = getenv("GT6_DISCORD_APP_ID");
    if (!e || !*e) e = kAppId;
    const size_t n = strlen(e);
    if (n < 15 || n > 20 || strspn(e, "0123456789") != n) {
        fprintf(stderr, "[discord] no application number; no status\n");
        return;
    }
    memcpy(s_app, e, n + 1);
    s_state = state;
    if (HANDLE t = CreateThread(nullptr, 128 * 1024, discord_thread, nullptr, 0, nullptr)) CloseHandle(t);
}
