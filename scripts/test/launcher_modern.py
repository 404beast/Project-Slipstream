#!/usr/bin/env python3
"""Game-free tests for the Project Slipstream launcher (launcher/modern).

Runs the real setup pipeline against small fake disc folders (the target's
hashes and sizes are swapped for the fakes'), the TOML line editor, the
settings schema against src/gt6_settings.cpp, and the HTTP server's token and
Host checks. No game files are read or needed.

    python scripts/test/launcher_modern.py
    python scripts/test/launcher_modern.py --make-fake-disc DIR   (for UI testing)
"""
from __future__ import annotations

import hashlib
import json
import re
import struct
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "launcher" / "modern"))
import slipstream_launcher as L  # noqa: E402

FAILS = []


def check(cond, what):
    print(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        FAILS.append(what)


def make_sfo(fields: dict) -> bytes:
    """A minimal PARAM.SFO (utf8 strings and int32s), as the PS3 lays it out."""
    keys = sorted(fields)
    key_table = b""
    data_table = b""
    index = b""
    for k in keys:
        v = fields[k]
        if isinstance(v, int):
            raw, fmt = struct.pack("<I", v), 0x0404
        else:
            raw, fmt = v.encode() + b"\0", 0x0204
        maxlen = (len(raw) + 3) & ~3
        index += struct.pack("<HHIII", len(key_table), fmt, len(raw), maxlen, len(data_table))
        key_table += k.encode() + b"\0"
        data_table += raw.ljust(maxlen, b"\0")
    key_table = key_table.ljust((len(key_table) + 3) & ~3, b"\0")
    key_start = 20 + len(index)
    data_start = key_start + len(key_table)
    header = b"\0PSF" + struct.pack("<IIII", 0x0101, key_start, data_start, len(keys))
    return header + index + key_table + data_table


def make_fake_disc(root: Path, title="BCUS98296", app_ver="01.00", with_elf=True, vol_bytes=4096) -> dict:
    """A fake dump: <root>/PS3_GAME/{PARAM.SFO, USRDIR/{EMAIN.SELF, EMAIN.ELF, GT.VOL}}.
    Returns the TARGET values that make it 'genuine'."""
    game = root / "PS3_GAME"
    (game / "USRDIR").mkdir(parents=True, exist_ok=True)
    (game / "PARAM.SFO").write_bytes(make_sfo({"TITLE_ID": title, "APP_VER": app_ver, "VERSION": "01.00",
                                                "TITLE": "Fake racing game", "CATEGORY": "DG", "PARENTAL_LEVEL": 3}))
    selfb = b"SCE\0" + b"fake encrypted executable" * 40
    elfb = b"\x7fELF" + b"fake decrypted executable" * 60
    (game / "USRDIR" / "EMAIN.SELF").write_bytes(selfb)
    if with_elf:
        (game / "USRDIR" / "EMAIN.ELF").write_bytes(elfb)
    (game / "USRDIR" / "GT.VOL").write_bytes(bytes(range(256)) * (vol_bytes // 256))
    return {"self_bytes": len(selfb), "self_sha256": hashlib.sha256(selfb).hexdigest(),
            "elf_bytes": len(elfb), "elf_sha256": hashlib.sha256(elfb).hexdigest(),
            "gtvol_bytes": vol_bytes, "_elf": elfb}


def run_job(paths, source, elf="", rpcs3="", mode="auto", fetch=False) -> dict:
    job = L.SetupJob(paths, str(source), elf, rpcs3, mode, fetch=fetch)
    job.thread.start()
    job.thread.join(30)
    return job.snapshot()


def test_sfo():
    print("PARAM.SFO")
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "PARAM.SFO"
        p.write_bytes(make_sfo({"TITLE_ID": "BCUS98296", "APP_VER": "01.00", "PARENTAL_LEVEL": 3}))
        s = L.read_sfo(p)
        check(s["TITLE_ID"] == "BCUS98296" and s["APP_VER"] == "01.00" and s["PARENTAL_LEVEL"] == 3, "reads strings and ints")
        p.write_bytes(b"garbage")
        try:
            L.read_sfo(p)
            check(False, "rejects a non-SFO file")
        except ValueError:
            check(True, "rejects a non-SFO file")


def test_toml():
    print("TOML line editor")
    src = ('# header\n\n[video]\n# Resolution comment\nresolution = "720p"  # trailing\nmsaa = 4\n\n'
           '[input]\nkeyboard = true\nunknown_key = "kept"\n')
    out = L.toml_set(src, "video.resolution", "1440p")
    check('resolution = "1440p"  # trailing' in out, "replaces a value and keeps its trailing comment")
    check("# Resolution comment" in out and "unknown_key = \"kept\"" in out, "keeps comments and unknown keys")
    out = L.toml_set(out, "video.vsync", False)
    check(re.search(r"msaa = 4\nvsync = false\n\n\[input\]", out) is not None, "adds a missing key at the end of its section")
    out = L.toml_set(out, "audio.output", "5.1")
    check(out.endswith('\n[audio]\noutput = "5.1"\n'), "adds a missing section at the end")
    out = L.toml_set(out, "game.player_name", 'A "quoted" \\ name')
    check(L.toml_read(out)["game.player_name"] == 'A "quoted" \\ name', "escapes and reads back strings")
    vals = L.toml_read(out)
    check(vals["video.resolution"] == "1440p" and vals["video.msaa"] == 4 and vals["input.keyboard"] is True
          and vals["video.vsync"] is False, "reads back every type")
    check(L.toml_read("[performance]\nvblank_hz = 59.94\n")["performance.vblank_hz"] == 59.94, "reads floats")
    check(L.toml_set("[a]\nx = 1", "a.x", 2) == "[a]\nx = 2\n", "handles a file without a final newline")


def test_schema():
    print("Settings schema vs engine")
    schema = L.load_schema()
    cpp = (REPO / "src" / "gt6_settings.cpp").read_text(encoding="utf-8")
    engine_keys = set(re.findall(r'tbl\["(\w+)"\]\["(\w+)"\]', cpp))
    keyboard = set(re.findall(r'\{"keyboard", "(\w+)"\}', cpp))
    idx = L.schema_index(schema)
    missing = [k for k in idx if tuple(k.split(".")) not in engine_keys and not k.startswith("keyboard.")]
    check(not missing, "every non-keyboard key is read by the engine" + (f" (not read: {missing})" if missing else ""))
    kb = [k.split(".")[1] for k in idx if k.startswith("keyboard.")]
    check(len(kb) == 16, "all 16 keyboard buttons are listed")
    for key, spec in idx.items():
        try:
            L.validate_setting(spec, spec["default"], schema)
        except ValueError as e:
            check(False, f"default of {key} validates ({e})")
    check(True, "every default validates")
    off = {k: s for k, s in idx.items() if s.get("unavailable")}
    bad = [k for k, s in off.items() if "unavailable_value" not in s]
    for k, s in off.items():
        try:
            L.validate_setting(s, s["unavailable_value"], schema)
        except (ValueError, KeyError):
            bad.append(k)
    check(off and not bad, "every greyed-out setting says what the game really uses" + (f" (not: {bad})" if bad else ""))
    # The GT5 patches need addresses from the target's config. When GT6 gets
    # them, this fails: remove "unavailable" from the settings that now work.
    t = json.loads((REPO / "config" / "targets.json").read_text(encoding="utf-8"))
    t = t.get("targets", t)["BCUS98296"]
    for field, keys in {"aspect_16_9_float": ["video.aspect"], "movie_screen": ["game.skip_movie"],
                        "scope_labels": ["video.race_preload"],
                        "chase_cam_bss": ["game.looser_chase_camera", "game.chase_cam_damper",
                                          "game.chase_cam_max_angle", "game.throttle_linearity"],
                        "chase_cam_v211": ["game.unlock_fps"]}.items():
        check(all((k in off) == (not t.get(field)) for k in keys), f"greyed out exactly while GT6 has no {field}")
    with tempfile.TemporaryDirectory() as d:
        def greyed():
            return {k for k, s in L.schema_index(L.mark_available(L.load_schema(), Path(d))).items() if s.get("unavailable")}
        need = {k for k, s in idx.items() if s.get("needs")}
        check(need <= greyed(), "settings that need a missing file are greyed out")
        for n in {n for s in idx.values() for n in s.get("needs", [])}:
            (Path(d) / n).write_bytes(b"")
        check(not need & greyed() and greyed() == set(off) - need, "and come back once their files are there")
    res = idx["video.resolution"]
    for bad in ("900p", 720, True):
        try:
            L.validate_setting(res, bad, schema)
            check(False, f"resolution {bad!r} is refused")
        except ValueError:
            pass
    check(L.validate_setting(idx["performance.vblank_hz"], 62.5, schema) == 62.5, "float choices validate")
    for bad in (True, 21, 3.5):
        try:
            L.validate_setting(idx["input.trigger_deadzone"], bad, schema)
            check(False, f"deadzone {bad!r} is refused")
        except ValueError:
            pass
    try:
        L.validate_setting(idx["game.player_name"], "bad\"name", schema)
        check(False, "player names with quotes are refused")
    except ValueError:
        check(True, "player names with quotes are refused")
    check(L.validate_setting(idx["debug.verbose_log"], True, schema) is True, "verbose_log accepts true")


def test_settings_file():
    print("Settings file")
    with tempfile.TemporaryDirectory() as d:
        paths = L.Paths(Path(d), None)
        s = L.Settings(paths)
        r = s.read()
        check(not r["exists"] and r["values"]["video.resolution"] == "720p", "defaults when there is no file")
        s.write({"video.resolution": "1080p", "wheel.ffb_strength": 55})
        text = paths.settings.read_text()
        check(text.startswith("# Gran Turismo 6") and 'resolution = "1080p"' in text and "ffb_strength = 55" in text,
              "a new file gets a header and only the changed keys")
        try:
            s.write({"video.resolution": "8K"})
            check(False, "refuses an invalid value")
        except ValueError:
            check('resolution = "1080p"' in paths.settings.read_text(), "refuses an invalid value and leaves the file alone")
        paths.settings.write_text('[video]\nresolution = "nonsense"\n')
        check(s.read()["values"]["video.resolution"] == "720p", "shows the default for a value the engine would ignore")


def test_setup_pipeline():
    print("Setup pipeline (fake disc)")
    saved = dict(L.TARGET)
    try:
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            disc = d / "disc"
            fake = make_fake_disc(disc)
            L.TARGET.update({k: v for k, v in fake.items() if not k.startswith("_")})

            rep = L.inspect_game_dir(L.find_ps3_game(disc))
            check(rep["ok"] and not rep["needs_executable"], "a good dump passes every check and its ELF is found")
            check(L.find_ps3_game(disc / "PS3_GAME") is not None and L.find_ps3_game(d) is not None,
                  "PS3_GAME is found from itself, the dump root and one folder above")

            root = d / "game"
            root.mkdir()
            paths = L.Paths(root, None)
            st = run_job(paths, disc, mode="link")
            check(st["done"] and not st["error"], "setup completes (link mode)" + (f": {st['error']}" if st["error"] else ""))
            check(L.installed_state(paths, deep=True)["ready"], "the installed files pass the final check")
            check(paths.target_file.read_text().strip() == "BCUS98296", "input/target is written")
            import os
            check(os.path.samefile(paths.gtvol, disc / "PS3_GAME" / "USRDIR" / "GT.VOL"), "GT.VOL is a hard link")
            st = run_job(paths, disc)
            check(st["done"] and any("already" in s["detail"] for s in st["steps"]), "a second run notices the data is in place")

            root2 = d / "game2"
            root2.mkdir()
            paths2 = L.Paths(root2, None)
            st = run_job(paths2, disc, mode="copy")
            check(st["done"] and not os.path.samefile(paths2.gtvol, disc / "PS3_GAME" / "USRDIR" / "GT.VOL")
                  and paths2.gtvol.read_bytes() == (disc / "PS3_GAME" / "USRDIR" / "GT.VOL").read_bytes(),
                  "copy mode makes an identical independent copy")
            check(not (paths2.gtvol.parent / "GT.VOL.part").exists(), "no partial file is left behind")

            # No decrypted ELF beside the dump: the player's own file is used.
            disc2 = d / "disc2"
            make_fake_disc(disc2, with_elf=False)
            rep = L.inspect_game_dir(L.find_ps3_game(disc2))
            check(rep["ok"] and rep["needs_executable"], "a dump without EMAIN.ELF asks for the executable")
            elf = d / "mine.elf"
            elf.write_bytes(fake["_elf"])
            root3 = d / "game3"
            root3.mkdir()
            st = run_job(L.Paths(root3, None), disc2, elf=str(elf))
            check(st["done"], "setup uses the player's decrypted ELF")
            root4 = d / "game4"
            root4.mkdir()
            st = run_job(L.Paths(root4, None), disc2)
            check(not st["done"] and "decrypted EMAIN.ELF is needed" in st["error"], "with no ELF and no RPCS3 it explains what is needed")
            bad = d / "bad.elf"
            bad.write_bytes(b"\x7fELF not the right one")
            st = run_job(L.Paths(root4, None), disc2, elf=str(bad))
            check(not st["done"] and "does not match" in st["error"], "a wrong ELF is refused")
            check(L.check_elf(disc2 / "PS3_GAME" / "USRDIR" / "EMAIN.SELF")["detail"].startswith("That is the encrypted"),
                  "choosing the encrypted SELF gets a specific hint")

            # Setup fetches RPCS3 itself. Offline here: the pins point nowhere,
            # and a small archive stands in for the download.
            arc = d / "rpcs3.zip"
            import zipfile
            with zipfile.ZipFile(arc, "w") as z:
                z.writestr("rpcs3.exe", b"stand-in")
            pin = {"url": "https://invalid.example/x", "sha256": L.sha256_file(arc), "bytes": arc.stat().st_size}
            tools = {"rpcs3": pin, "sevenzip": pin, "archive": str(arc)}
            real_pins, real_run = L.pinned_tools, L.SetupJob._run_tool
            calls, used, answer = [], [], [fake["_elf"]]

            def stand_in(job, args, cwd, name, limit, tick=lambda: None):
                calls.append(name)
                if name != "decrypt":
                    return real_run(job, args, cwd, name, limit, tick)
                used.append(Path(args[-1]).parent)
                assert args[1:3] == ["--allow-any-location", "--decrypt"] and Path(args[0]).is_file()
                Path(args[-1]).with_suffix(".elf").write_bytes(answer[0])
                return 0
            L.pinned_tools, L.SetupJob._run_tool = lambda: tools, stand_in
            try:
                def fetch_job(name):
                    calls.clear()
                    r = d / name
                    r.mkdir()
                    return L.Paths(r, None), run_job(L.Paths(r, None), disc2, fetch=True)
                fp, st = fetch_job("fetch-ok")
                check(st["done"] and fp.elf.read_bytes() == fake["_elf"], "setup fetches RPCS3 and makes EMAIN.ELF"
                      + (f": {st['error']}" if st["error"] else ""))
                check(used and not used[0].exists(), "the fetched RPCS3 is deleted afterwards")
                answer[0] = b"\x7fELF wrong"
                fp, st = fetch_job("fetch-wrong")
                check("does not match" in st["error"] and not fp.elf.exists(), "a wrong decrypt result is refused")
                check(not used[1].exists(), "and RPCS3 is deleted after a failure too")
                tools["archive"] = ""
                fp, st = fetch_job("fetch-offline")
                check("Check your internet connection" in st["error"] and calls == ["download"], "no connection gives a clear message")
                tools["archive"] = str(arc)
                tools["rpcs3"] = dict(pin, sha256="0" * 64)
                fp, st = fetch_job("fetch-changed")
                check("not the RPCS3 build" in st["error"] and not calls, "a changed archive is never unpacked or run")
            finally:
                L.pinned_tools, L.SetupJob._run_tool = real_pins, real_run
            pins = L.pinned_tools()
            check(pins["rpcs3"]["url"].startswith("https://github.com/RPCS3/") and len(pins["rpcs3"]["sha256"]) == 64,
                  "the pinned RPCS3 is an official build with a checksum")

            # Wrong game, wrong version, truncated data.
            for name, kw, expect in (("other", {"title": "BCES01893"}, "Only the US disc"),
                                     ("ver", {"app_ver": "01.22"}, "only 01.00"),
                                     ("short", {"vol_bytes": 2048}, "incomplete or damaged")):
                dd = d / name
                make_fake_disc(dd, **kw)
                rr = d / (name + "-root")
                rr.mkdir()
                st = run_job(L.Paths(rr, None), dd)
                check(not st["done"] and expect in st["error"] and not (rr / "input").exists(),
                      f"refuses {name} before writing anything")

            # Cancelling a copy leaves nothing half-written.
            L.TARGET["gtvol_bytes"] = 64 << 20
            big = d / "big"
            make_fake_disc(big, vol_bytes=64 << 20)
            rr = d / "big-root"
            rr.mkdir()
            job = L.SetupJob(L.Paths(rr, None), str(big), "", "", "copy")
            orig = job._progress

            def slow(*a):
                orig(*a)
                job.cancel_flag.set()
            job._progress = slow
            job.thread.start()
            job.thread.join(30)
            st = job.snapshot()
            check(st["cancelled"] and not (rr / "input" / "pkg" / "USRDIR" / "GT.VOL").exists()
                  and not (rr / "input" / "pkg" / "USRDIR" / "GT.VOL.part").exists(), "cancel removes the partial copy")
    finally:
        L.TARGET.clear()
        L.TARGET.update(saved)


def test_server():
    print("HTTP server")
    with tempfile.TemporaryDirectory() as d:
        app = L.App(L.Paths(Path(d), None), "secret-token", L.Memory(Path(d) / "mem.json"))
        srv = L.Server(("127.0.0.1", 0), L.make_handler(app))
        app.port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{app.port}"

        def req(path, token=None, host=None, body=None):
            r = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None)
            if token:
                r.add_header("X-Slipstream-Token", token)
            if host:
                r.add_header("Host", host)
            try:
                with urllib.request.urlopen(r, timeout=5) as resp:
                    return resp.status, resp.read()
            except urllib.error.HTTPError as e:
                return e.code, e.read()

        check(req("/")[0] == 200, "serves the page")
        check(req("/api/state")[0] == 403, "refuses the API without the token")
        check(req("/api/state", token="wrong")[0] == 403, "refuses a wrong token")
        code, body = req("/api/state", token="secret-token")
        check(code == 200 and json.loads(body)["installed"]["ready"] is False, "answers with the token")
        check(req("/api/state", token="secret-token", host="evil.example:80")[0] == 403, "refuses another Host (DNS rebinding)")
        check(req("/../slipstream_launcher.py")[0] == 404 and req("/%2e%2e/settings_schema.json")[0] == 404,
              "does not serve files outside ui/")
        code, body = req("/api/settings", token="secret-token", body={"changes": {"video.msaa": 8}})
        check(code == 200 and json.loads(body)["values"]["video.msaa"] == 8, "saves a setting")
        code, body = req("/api/settings", token="secret-token", body={"changes": {"video.msaa": 3}})
        check(code == 400 and "Anti-aliasing" in json.loads(body)["error"], "refuses an invalid setting with its name")
        code, body = req("/api/play", token="secret-token", body={})
        check(code == 400, "will not start the game before setup")
        srv.shutdown()


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--make-fake-disc":
        fake = make_fake_disc(Path(sys.argv[2]))
        print(json.dumps({k: v for k, v in fake.items() if not k.startswith("_")}))
        return 0
    t0 = time.time()
    test_sfo()
    test_toml()
    test_schema()
    test_settings_file()
    test_setup_pipeline()
    test_server()
    print(f"\n{'FAILED: ' + str(len(FAILS)) if FAILS else 'All passed'} ({time.time() - t0:.1f} s)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
