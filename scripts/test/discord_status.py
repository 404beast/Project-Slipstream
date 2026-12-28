"""The Discord status (src/gt6_discord.cpp) against a stand-in for Discord's
pipe: what it says, how often, and what it does when Discord is missing, goes
away, refuses or is turned off. The real Discord is never contacted.

    python scripts/test/discord_status.py        (about 25 s; needs clang)
"""
import _winapi as w, json, os, shutil, struct, subprocess, sys, tempfile, threading, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CLANG = shutil.which("clang++") or r"C:\Program Files\LLVM\bin\clang++.exe"
APP = "123456789012345678"
MAIN = r'''
#include "gt6_discord.h"
#include <stdio.h>
static volatile int state;
static Gt6DiscordState now() { return (Gt6DiscordState)state; }
int main() { char l[32]; gt6_start_discord(now);
  while (fgets(l, sizeof l, stdin)) { if (l[0] == 'e') gt6_discord_enable(l[1] == '1'); else state = l[0] - '0'; } }
'''


class Pipe:
    def __init__(self, name):
        self.name = r"\\.\pipe" + "\\" + name
        self.h = w.CreateNamedPipe(self.name, 3, 0, 1, 65536, 65536, 0, 0)
        self.waiting = False

    def accept(self, wait):
        done = threading.Event()
        def go():
            try: w.ConnectNamedPipe(self.h)
            except OSError as e:
                if e.winerror != 535: return      # 535: it was there already
            done.set()
        threading.Thread(target=go, daemon=True).start()
        self.waiting = not done.wait(wait)
        return not self.waiting

    def recv(self, wait):
        end = time.time() + wait
        while time.time() < end:
            try: n = w.PeekNamedPipe(self.h)[0]
            except OSError: return "gone"
            if n >= 8:
                kind, size = struct.unpack("<II", w.ReadFile(self.h, 8)[0])
                return kind, json.loads(w.ReadFile(self.h, size)[0])
            time.sleep(0.02)
        return None

    def send(self, kind, obj, split=0):
        body = json.dumps(obj).encode(); m = struct.pack("<II", kind, len(body)) + body
        if split:
            w.WriteFile(self.h, m[:split]); time.sleep(1.2); m = m[split:]
        w.WriteFile(self.h, m)

    def close(self):
        """Closing waits for a pending accept, so end that by calling ourselves."""
        if self.waiting:
            try: w.CloseHandle(w.CreateFile(self.name, 0xC0000000, 0, 0, 3, 0, 0))
            except OSError: pass
        w.CloseHandle(self.h)


class Game:
    def __init__(self, exe, pipe, **env):
        e = {k: v for k, v in os.environ.items() if not k.startswith("GT6_DISCORD")}
        e.update(GT6_DISCORD_PIPE=pipe, GT6_DISCORD_APP_ID=APP); e.update(env)
        self.p = subprocess.Popen([exe], env=e, stdin=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def say(self, s): self.p.stdin.write(s + "\n"); self.p.stdin.flush()

    def end(self): self.p.kill(); return self.p.communicate()[1]


def ready(p, split=0):
    assert p.recv(5) == (0, {"v": 1, "client_id": APP})
    p.send(1, {"cmd": "DISPATCH", "evt": "READY", "data": {"user": {"username": "someone"}}}, split)


def text(m, pid=None):
    assert m and m != "gone" and m[0] == 1 and m[1]["cmd"] == "SET_ACTIVITY", m
    a = m[1]["args"]
    assert set(a) == {"pid", "activity"} and set(a["activity"]) == {"details", "timestamps"}, a
    assert abs(a["activity"]["timestamps"]["start"] - time.time()) < 120
    assert pid is None or a["pid"] == pid
    return a["activity"]["details"]


def says(exe, n):
    p = Pipe(n); g = Game(exe, n)
    try:
        assert p.accept(5); ready(p, split=5)          # an answer that arrives in two parts
        assert text(p.recv(4), g.p.pid) == "Starting the game"; t = time.time()
        g.say("1"); time.sleep(0.8); g.say("2"); time.sleep(0.8); g.say("3")   # quick changes: only the last
        assert text(p.recv(9)) == "On the track"
        assert time.time() - t > 4.4, "changes too close together"
        p.send(3, {"x": 1}); assert p.recv(3) == (4, {"x": 1}), "a ping gets its answer"
        assert p.recv(6) is None, "nothing without a change"
        g.say("4"); assert text(p.recv(6)) == "In a race menu"
    finally: g.end(); p.close()


def turned_off(exe, n):
    p = Pipe(n); g = Game(exe, n)
    try:
        assert p.accept(5); ready(p); text(p.recv(4))
        g.say("e0"); assert p.recv(3) == "gone", "off: the connection closes, which takes the status away"
        p.close(); p = Pipe(n); g.say("1"); g.say("e1")
        assert p.accept(4); ready(p); assert text(p.recv(9)) in ("My Home", "Starting the game")
    finally: g.end(); p.close()


def discord_leaves(exe, n):
    g = Game(exe, n)                                   # starts without Discord
    p = None
    try:
        time.sleep(1); p = Pipe(n)
        assert p.accept(18), "found once Discord starts"; ready(p); text(p.recv(4))
        p.close(); time.sleep(1); p = Pipe(n)
        assert p.accept(18), "found again"; ready(p); text(p.recv(7))
    finally: g.end(); p and p.close()


def refused(exe, n):
    p = Pipe(n); g = Game(exe, n)
    try:
        assert p.accept(5); assert p.recv(5)[0] == 0
        p.send(2, {"code": 4000, "message": "Invalid Client ID"}); assert p.recv(3) == "gone"
        p.close(); p = Pipe(n); assert not p.accept(8), "no hammering after a refusal"
    finally: err = g.end(); p.close()
    assert "Invalid Client ID" in err


def stays_off(exe, n):
    for env, line in ({"GT6_DISCORD": "0"}, ""), ({"GT6_DISCORD_APP_ID": '1","x":"1234567'}, "no application number"):
        p = Pipe(n); g = Game(exe, n, **env)
        try: assert not p.accept(3), env
        finally: err = g.end(); p.close()
        assert line in err


def main():
    d = tempfile.mkdtemp(prefix="discord-status-")
    try:
        src = Path(d, "main.cpp"); src.write_text(MAIN); exe = str(Path(d, "t.exe"))
        subprocess.run([CLANG, "-std=c++17", "-Wall", "-D_CRT_SECURE_NO_WARNINGS", "-I", str(REPO / "src"),
                        str(REPO / "src/gt6_discord.cpp"), str(src), "-o", exe], check=True)
        bad = []
        def run(f):
            try: f(exe, f"slipstream-test-{os.getpid()}-{f.__name__}"); print("ok  ", f.__name__, flush=True)
            except Exception as e: bad.append(f); print("FAIL", f.__name__, repr(e), flush=True)
        ts = [threading.Thread(target=run, args=(f,)) for f in (says, turned_off, discord_leaves, refused, stays_off)]
        for t in ts: t.start()
        for t in ts: t.join()
        return 1 if bad else 0
    finally: shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__": sys.exit(main())
