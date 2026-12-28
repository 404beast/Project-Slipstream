<p align="center">
  <img src="assets/banner.png" width="1280"
       alt="Project Slipstream. Silver wordmark with a red underline over a dark, misty forest race track with a castle ruin and red-and-white kerbs.">
</p>

# Project Slipstream

**A fan recompilation project for Gran Turismo 6: an unofficial native PC port, built on your PC from your own disc.**

[![No game files](https://github.com/404beast/Project-Slipstream/actions/workflows/no-game-files.yml/badge.svg)](https://github.com/404beast/Project-Slipstream/actions/workflows/no-game-files.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Release](https://img.shields.io/github/v/release/404beast/Project-Slipstream?include_prereleases&label=release)](https://github.com/404beast/Project-Slipstream/releases)
![Status: pre-alpha](https://img.shields.io/badge/status-pre--alpha-red)
![Windows x64](https://img.shields.io/badge/platform-Windows%20x64-0078D6)
![Direct3D 12](https://img.shields.io/badge/graphics-Direct3D%2012-555)

**[Install](#install)** · **[Status](#status)** · **[Online play](#online-play)** · **[Roadmap](#roadmap)** · **[Building from source](#building-from-source)** · **[Development log](docs/LOG.md)**

Project Slipstream brings **Gran Turismo 6** (PS3) to Windows x64 as a
static recompilation: the game's own PowerPC and SPU code, translated ahead of
time to native x64 and run with a Direct3D 12 renderer. No emulator runs while
you play.

It is a fork of [Project Tourline 5](https://github.com/mathewdouglas/Project-Tourline-5)
by mathewdouglas, which does the same for Gran Turismo 5, and reuses its
pipeline, runtime patches and renderer. Both are built on
[ps3recomp](https://github.com/sp00nznet/ps3recomp).

## Install

1. Download **`Project-Slipstream-Setup-<version>.exe`** from the
   [Releases page](https://github.com/404beast/Project-Slipstream/releases)
   and run it. It installs for your Windows account only.
2. The launcher opens. Choose your own disc copy (US disc **BCUS98296**,
   version 01.00), as an `.iso` or an extracted folder.
3. Choose **Build the game**. Your PC converts the program on your disc and
   compiles it. This is done once, and again after an update.
4. Choose **Play**. In the game, **F1** opens the settings.

**Updating:** run the new setup over the old one, then choose **Build the
game** again. Your saves and settings stay.

**The setup program contains no game**, and neither does this repository. The
finished `gt6.exe` holds code converted from the disc, so it cannot be shared:
every player's PC makes its own.

You need Windows 10 or 11 (64-bit), a Direct3D 12 graphics card, about 6 GB of
free space (15 GB more if the game data is copied instead of linked) and,
for the build, 16 GB of memory or more. You do not need Visual Studio: the
build shows the free tools it uses and asks before downloading them (about
650 MB) into a `build-tools` folder, which you can delete afterwards.

Setup is not code-signed, so Windows may warn about an unknown publisher. Each
release has a `.sha256` file to check the download against. Uninstall from
Windows' Installed apps; it asks before removing saves.

## Status

> **Pre-alpha.** The game starts, its menus work and races can be driven, but
> expect faults and slowdowns.

The supported game is the US disc, title ID **BCUS98296**, version 01.00, with
no update ([docs/TARGET.md](docs/TARGET.md)).

**What works**

- Start-up, saves, menus, buying and tuning cars, races and sound. 27 tracks
  have been loaded and driven in short checks.
- Controllers, and keyboard and mouse, in menus and races.
- Pictures at 1080p, 1440p and 4K, and 21:9 screens. The port adds sharper
  textures, sharper car reflections and contact shadows.

**Speed**

60 frames per second is the game's own limit. Measured on a Ryzen 7 5700X with
an RTX 3070:

| Picture | Frames per second in races |
|---|---|
| 1080p | about 55-60 in most |
| 1440p | about 56-59 (three races) |
| 4K | about 45-55 |

That build was tuned with a recorded profile that cannot be shared, so a build
made by setup may be slower.

**Known faults**

- Short pauses while a race loads, longest on the first visit to a track, when
  its shaders are built. Rarely, a pause of a second or more during a race.
- Opening Quick Match can show a message about free disk space. It does not mean
  your disk is full, and Quick Match goes on.
- Some fixed 16:9 pages have black sides on a 21:9 screen.
- DLSS and frame generation do not work in this game yet. The launcher greys out
  options that do nothing yet.

**Little or not tested**

Steering wheels, finishing races, replays, photo mode, long sessions, online play between two
homes, and graphics cards other than the one above.

Changes in each version are on the
[Releases page](https://github.com/404beast/Project-Slipstream/releases). `main`
can be ahead of the latest release. Every step, including failed attempts, is
in the [development log](docs/LOG.md).

## Online play

**Experimental, and off by default.** Lobbies, Quick Match and chat work
through the game's own menus, and races go directly between the players' PCs. A
server only signs players in and lists the rooms. The original servers are never
contacted.

- **Join:** you need the address of a server that somebody runs. There is no
  official public one. Enter it in the launcher under **Settings > Online**.
- **Host:** run the small server that comes with the port, or put the public
  lobby service on a free Cloudflare account.

So far it has only been tried between two games on one PC, and voice chat has not
been tried with real speech. Read
[docs/ONLINE.md](docs/ONLINE.md) first: it explains what other players and
the host can see, and which connections are encrypted.

## Roadmap

1. **Done:** the toolchain, and bringing the game up: start-up, picture, sound,
   input, saves and races.
2. **Now:** finding and fixing faults, steadier and faster races, shorter
   pauses.
3. **Next:** online play tested between homes and with more players, wheels
   tested, DLSS made to work.

## Building from source

Toolchain (all at their default install paths, as `scripts/build.cmd`
expects them):

- Visual Studio 2022 Community with the **Desktop development with C++**
  workload
- LLVM 18+ (`clang-cl`)
- CMake 3.20+ and Ninja
- Git, and Python 3.10+ (3.11+ for `scripts/release/clean_build.py`)

Players do not need these: the launcher's **Build the game** fetches its own tools.

Then:

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python scripts/setup_runtime.py
.venv\Scripts\python scripts/setup_runtime.py --check
```

`setup_runtime.py` prepares the pinned ps3recomp runtime and its local patch
in a sibling folder, `../ps3recomp-slipstream`. `scripts\build.cmd` uses it
unless `PS3RECOMP_DIR` is set. Game files and tools live outside the
repository; expected locations are in [docs/DEV_SETUP.md](docs/DEV_SETUP.md).

With your `EMAIN.ELF` in `input/`, this converts and compiles the game, as
the launcher's **Build the game** does:

```powershell
python scripts/player/build_game.py
```

The setup program is made by `.github/workflows/release.yml` when a tag
`slipstream-v<version>` is pushed: it collects the files with
`scripts/release/stage_installer.py`, which refuses game files and firmware,
and packs them with `packaging/installer/slipstream.iss` (Inno Setup 6).

Much of the engine comes from the GT5 port. Where "GT5" or "Prologue" still
appears, it means those games: `CHANGELOG.md`, `ROADMAP.md` and many files in `docs/`
were inherited and describe them. For this port, read
[LOG.md](docs/LOG.md), [ARCHITECTURE.md](docs/ARCHITECTURE.md),
[DEV_SETUP.md](docs/DEV_SETUP.md), [TARGET.md](docs/TARGET.md) and
[ONLINE.md](docs/ONLINE.md).

## Launcher

**`slipstream-launcher.exe`**, a single program with nothing to install
(Windows 10/11 already include the WebView2 runtime it draws with). Build it
once with [Rust](https://rustup.rs):

```
cd launcher\rust
cargo build --release
```

The exe is `launcher\rust\target\release\slipstream-launcher.exe`; it finds
the game folder by itself when run from inside the checkout, or takes
`--root DIR`. The older Python version, **`Slipstream Launcher.cmd`** (Python
3.10+, no packages), shows the same page and still works.

It opens a window with:

- **First-time setup:** choose your own disc copy, as an `.iso` or the
  extracted folder. The launcher checks that it is BCUS98296 v01.00, makes the
  decrypted `EMAIN.ELF` and links or copies the game data into `input/`. Your
  disc files are not changed. To decrypt, it downloads the official RPCS3
  (about 36 MB, pinned and checked by SHA-256), runs it once on a temporary
  copy and deletes it. You can choose your own `EMAIN.ELF` or `rpcs3.exe`
  instead, and then nothing is downloaded.
- **Settings:** display, graphics, shaders, controls, keyboard keys, wheel,
  audio, gameplay, performance and online play, saved to `gt6_settings.toml`.
  **Gameplay > Discord status** (also F1 > GAME) shows on your Discord profile
  that you are playing, for how long, and whether you are in the menus or on
  the track; never your name or rooms. It is on by default and needs the Discord app.
- **Build the game:** converts and compiles the game in its own window.
- **Play:** starts `build\gt6.exe`. Logs go to `logs\`.

Options: `--root DIR` keeps the game files in another folder, `--exe PATH`
uses another engine build; the Python version also takes `--browser`. Tests:
`cargo test` in `launcher\rust`, and `python scripts/test/launcher_modern.py`.

## Credits

- [Project Tourline 5](https://github.com/mathewdouglas/Project-Tourline-5)
  by mathewdouglas: the GT5 port this fork is based on.
- [ps3recomp](https://github.com/sp00nznet/ps3recomp) by sp00nznet (Ned
  Heller), MIT: the recompilation toolkit and runtime.
- Further contributors and third-party licences are listed in
  [LICENSE](LICENSE) and [third_party_notices/](third_party_notices/).
- References (not dependencies): [RPCS3](https://rpcs3.net/) for comparing
  runtime behaviour, and Nenkai's PDTools and Grimoire for file formats and
  server research.

## AI, licence, disclaimer

Project Slipstream is developed with AI coding agents. The maintainer reviews
their work before merging it.

The port's own code, tools and documentation are [MIT](LICENSE). The licence
covers nothing of the game itself. **Gran Turismo** is a trademark of Sony
Interactive Entertainment. This is a fan project. It is not affiliated with,
endorsed by, or connected to Sony Interactive Entertainment or Polyphony
Digital.

**You need your own copy of the game.** This repository contains no game code,
data, assets, keys or firmware. `scripts/check_no_game_files.py` refuses those
files on every push.
