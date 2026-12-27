# Developer setup (GT6 target)

Where things live on a development machine. Paths are placeholders; keep
your real ones in the gitignored `AGENTS.local.md`. For the inherited GT5
player setup, see `docs/setup.md`.

| What | Expected location | Notes |
| --- | --- | --- |
| This repo | `<REPOS>\Project-Slipstream` | |
| ps3recomp runtime | `<REPOS>\ps3recomp-slipstream` | Created by `scripts/setup_runtime.py`; override with `PS3RECOMP_DIR`. |
| Disc image | `<GAME>\<image>.iso` | Your own BCUS98296 disc. Never inside the repo. |
| Extracted disc files | `<GAME>\extracted\` (`PS3_DISC.SFB`, `PS3_GAME\...`) | `7z x <image>.iso -o<GAME>\extracted` |
| Decrypted executable | `<GAME>\extracted\PS3_GAME\USRDIR\EMAIN.elf` | RPCS3 **Utilities → Decrypt PS3 Binaries** on `EMAIN.SELF`. |
| Port input | `input\EMAIN.ELF`, `input\target` (`BCUS98296`) | Copy of the decrypted ELF. `input\` is gitignored. |
| Disc data for the VFS | `input\pkg\PARAM.SFO`, `input\pkg\USRDIR\GT.VOL` | The port maps `/dev_bdvd/PS3_GAME/` here. A hard link to the extracted GT.VOL avoids a second 15 GB copy (same drive only). |
| Guest hard disk | `gamedata\dev_hdd0\` | Written at run time; gitignored. |
| RPCS3 | `<TOOLS>\rpcs3\` | Decryption and behaviour comparison only. |

## One-time steps

```powershell
git config core.hooksPath .githooks
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python scripts/setup_runtime.py
powershell -ExecutionPolicy Bypass -File scripts/get_sdl2.ps1
powershell -ExecutionPolicy Bypass -File scripts/get_ffmpeg.ps1
```

The `get_sdl2` line fetches `SDL2.dll` into `third_party\` and `build\`. Without it only
Xbox (XInput) controllers work; a DualSense, DualShock 4 or Switch pad does nothing.
The `get_ffmpeg` line fetches the video and sound decoder into `third_party\ffmpeg\`; build
afterwards. Without it the opening movie is an empty grey screen until Cross is pressed.

Compilers: Visual Studio 2022 Community (C++ workload) and LLVM 18+
`clang-cl`, both at their default paths (`scripts/build.cmd` expects them).
Players do not need either: `scripts/player/build_game.ps1` can fetch the files
listed in `config/build_tools.json` into `build-tools\` (gitignored; `-PrivateTools`
forces that on a PC with Visual Studio). `scripts/build.cmd` uses such a folder
when `SLIPSTREAM_BUILD_TOOLS` names it.
