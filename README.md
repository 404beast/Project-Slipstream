<p align="center">
  <img src="assets/banner.png" width="1280"
       alt="Project Slipstream. Silver and red wordmark over a dark, rainy forest race track with red-and-white kerbs.">
</p>

# Project Slipstream

**A fan recompilation project for Gran Turismo 6: an unofficial native PC port, built on your PC from your own disc.**

[![No game files](https://github.com/404beast/Project-Slipstream/actions/workflows/no-game-files.yml/badge.svg)](https://github.com/404beast/Project-Slipstream/actions/workflows/no-game-files.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
![Status: pre-alpha](https://img.shields.io/badge/status-pre--alpha-red)
![Windows x64](https://img.shields.io/badge/platform-Windows%20x64-0078D6)
![Direct3D 12](https://img.shields.io/badge/graphics-Direct3D%2012-555)

**[Status](#status)** · **[Roadmap](#roadmap)** · **[Building from source](#building-from-source)** · **[Development log](docs/LOG.md)**

Project Slipstream aims to bring **Gran Turismo 6** (PS3) to Windows x64 as a
static recompilation: the game's own PowerPC and SPU code, translated ahead of
time to native x64 and run with a Direct3D 12 renderer. No emulator runs while
you play.

It is a fork of [Project Tourline 5](https://github.com/mathewdouglas/Project-Tourline-5)
by mathewdouglas, which does the same for Gran Turismo 5, and reuses its
pipeline, runtime patches and renderer. Both are built on
[ps3recomp](https://github.com/sp00nznet/ps3recomp).

## Status

> **Pre-alpha. The game does not run yet.** There are no player builds and
> nothing to download. This repository is for development only.

- **Target locked:** US disc, title ID **BCUS98296**, disc version 01.00, no
  update. Details in [docs/TARGET.md](docs/TARGET.md).
- **Done:** repository map ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)),
  pinned ps3recomp runtime prepared, disc layout inspected.
- **In progress:** installing the toolchain and passing the game-free unit
  tests in `scripts/test/`, before lifting the GT6 executable.
- **Not started:** PPU/SPU lifting for GT6, boot, graphics, audio, input.

Every step, including failed attempts, is recorded in [docs/LOG.md](docs/LOG.md).

The inherited code now uses this project's names (`gt6.exe`, `slipstream.exe`,
`gt6_settings.toml`, `GT6_*` switches). "GT5" remains where it is meant: upstream
credits, measurements and addresses taken from GT5, and GT5-only parts that
have no GT6 version yet (the launcher's disc and update checks, the GT5 targets).
The upstream GT5 docs in `docs/` describe upstream behaviour, not this fork's.

## Roadmap

1. **Prove the toolchain:** build tools, pinned runtime, game-free tests.
2. **Bring up GT6:** decrypt your own executable, lift PPU code, extract and
   lift SPU images, boot to `main()`, then graphics, audio and input.
3. **Stabilise**, then **optimise for PC**: shader and pipeline caching, SPU
   hot paths, threading, frame pacing, byte-swap overhead.
4. **Multiplayer, later:** new peer-to-peer netcode kept behind its own small
   interface. It will not use or emulate the original online services.

## What you will need

- **Your own legally obtained copy** of the game: the US disc, BCUS98296.
  This repository contains no game code, data, assets, keys or firmware.
- **Windows 10 or 11, 64-bit**, a GPU with Direct3D 12.
- For building: see below.

## Building from source

Toolchain (all at their default install paths, as `scripts/build.cmd`
expects them):

- Visual Studio 2022 Community with the **Desktop development with C++**
  workload
- LLVM 18+ (`clang-cl`)
- CMake 3.20+ and Ninja
- Python 3.10+ (3.11+ for `scripts/release/clean_build.py`)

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

The GT6 lift and build steps are not written yet. The inherited GT5 sequence
is in `scripts/release/clean_build.py` and upstream's README; the GT6 version
will be documented here once it works.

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
  audio, gameplay and performance, saved to `gt6_settings.toml`.
- **Play:** starts `build\gt6.exe` (build it first). Logs go to `logs\`.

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
