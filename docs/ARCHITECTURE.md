# Architecture

A map of this repository as inherited from upstream (Project Tourline 5,
`mathewdouglas/Project-Tourline-5`, at commit `b56bb98`, release 0.3.3).
Written 2026-11-30 from reading the tree, `README.md`, `AGENTS.md`,
`CMakeLists.txt`, `docs/setup.md` and the scripts named below. Nothing here
has been built or run on this machine yet.

**Not read yet:** the ps3recomp runtime itself (it is not in this repo and is
not checked out here), the generated code (needs a lift), and most of the
2,000+ line logs in `docs/progress*.md`. Statements about those are marked
*(unverified)*.

## The big picture

```
 your disc / RPCS3 install                       this repo                         ../ps3recomp-slipstream
 ─────────────────────────                       ─────────                         ──────────────────────
 EBOOT.BIN ──(RPCS3 decrypt)──► input/EMAIN.ELF                                    pinned ps3recomp 5244db9
                                     │                                             + patches/ps3recomp-5244db9-local.patch
                                     ▼                                                    │
        scripts/jumptables.py, code_labels.py   ──►  analysis/ (ignored)                  │
        ps3recomp tools/find_functions.py       ──►  analysis/functions*.json             │
        scripts/gen_hle_stubs.py                ──►  analysis/hle_stubs.json              │
        ps3recomp tools/ppu_lifter.py           ──►  generated/ppu_recomp_*.cpp (ignored) │
        post-lift patch scripts (in place)      ──►  generated/                           │
        scripts/lift_spu_jobs.py + SPU patches  ──►  generated/spu_lifted/*/              │
        ps3recomp tools/gen_hle_nids.py         ──►  src/gen/ppu_hle_nids.cpp (tracked)   │
                                     │                                                    │
                                     ▼                                                    ▼
                  CMake + clang-cl + Ninja:  src/*.cpp + generated/ + runtime sources ──► build/gt6.exe
                                                     launcher/launcher.cpp            ──► build/slipstream.exe
```

At run time `gt6.exe` loads `input/EMAIN.ELF` into a guest memory image, runs
the lifted PPU functions natively, services syscalls/HLE imports from the
ps3recomp runtime, runs SPU work as lifted SPU code, and translates RSX command
buffers to Direct3D 12. Game data is read through a VFS:
`/dev_bdvd/PS3_GAME/` → `input/pkg/`, `/dev_hdd0/` → `gamedata/dev_hdd0/`
(README "Developer layout").

## Two repositories

| Part | Where | Notes |
| --- | --- | --- |
| Port (this repo) | here | Title-specific glue, patches, launcher, scripts, config. |
| Runtime + lifters | `../ps3recomp-slipstream` (sibling folder, *not* a submodule) | `sp00nznet/ps3recomp` at commit `5244db92…` plus a 4.4 MB local patch. Pin in `config/ps3recomp.json`; prepared by `scripts/setup_runtime.py`. Override with `PS3RECOMP_DIR`. |

`CMakeLists.txt` does `add_subdirectory(${PS3RECOMP_DIR})` and compiles
`runtime/ppu/ppu_loader.cpp`, `ppu_hle.cpp`, `ppu_sysprx.cpp`, `ppu_fs.cpp`
etc. straight into the exe. So **the PPU runtime, HLE modules (cellGcm,
cellFs, SPURS, …), the RSX→D3D12 renderer and the SPU runtime all live in
ps3recomp**, not here *(unverified beyond the paths CMake references:
`runtime/ppu`, `runtime/spu`, `runtime/memory`, `runtime/syscalls`,
`libs/video`, `tools/`)*. Changes to them are carried as
`patches/ps3recomp-5244db9-local.patch`; `patches/incremental/` holds the
same work split into named pieces (DLSS, DMA fast paths, etc.).

## Top-level layout

| Path | What it is |
| --- | --- |
| `CMakeLists.txt` | Single build. Reads `config/targets.json` for `GT6_TARGET`, globs `generated/ppu_recomp_*.cpp` (fails if none), globs `generated/spu_lifted/*/spu_recomp.c`, builds `gt6` (output name from target, e.g. `gt6.exe`), `slipstream_launcher` (`slipstream.exe`) for GT5 targets, optional `slipstream_upscale_dlss.dll`. Copies DXC/SDL2/FFmpeg DLLs from `third_party/` if present. Version string lives here. |
| `cmake/LocalPGO.cmake` | `GT6_PGO_AUTO` (ON): uses a local merged PGO profile for 01.04 if one exists; otherwise a normal build. |
| `config/targets.json` | **Per-build constants**, keyed by target: `NPUA80075`, `BCUS98158` (GT5P), `BCUS98114`, `BCUS98114-v104`, `BCUS98114-v211` (GT5). Code end, seeds file, setjmp/longjmp addresses, spin-wait ranges, SPU job bodies, native hook sites, UI/aspect patch addresses, etc. Every guest address the port depends on should be here. |
| `config/extra_seeds_*.json` | Function-start seeds for `find_functions.py`, per target. |
| `config/patches_*.json` | Per-target game patches applied at run time *(unverified: read by `src/gt6_patches.cpp`)*. |
| `config/ps3recomp.json` | Runtime pin (repo, commit, patch file, folder name). |
| `config/slipstream-player.json` | Launcher pins: RPCS3 download URL/SHA, expected ELF hashes. |
| `config/gt5-disc.json`, `gt5-updates.json` | Disc file manifest source and update metadata. |
| `config/gt5p.toml` | Legacy GT5P module/import config. |
| `src/main.cpp` | Engine entry: sets up guest, env-var defaults per title, boots. |
| `src/gen/ppu_hle_nids.cpp` | Generated, tracked: NID → runtime handler table. |
| `src/gen/spu_workloads_<target>.c` | Tracked SPU registry: fingerprints of captured SPU job images → lifted entry points. |
| `src/gt6_present.cpp` | Present/frame pacing, window glue. |
| `src/gt6_settings*.cpp`, `gt6_controls.cpp`, `gt6_keymap.cpp`, `gt6_glyphs.cpp` | F1 settings UI, `gt6_settings.toml`, input mapping, wheel support, button glyphs. |
| `src/gt6_spu_native.c`, `gt6_native_*.c`, `gt6_audio_native.cpp` | Hand-written native replacements for hot lifted SPU code (audio mixer/EQ, culling, Eiger). Each has an env switch to turn it off. |
| `src/gt6_longjmp.cpp`, `gt6_guest_eh.cpp`, `gt6_script_error.cpp`, `gt6_spin.cpp`, `gt6_uifix.cpp` | Runtime halves of the post-lift patches (setjmp/longjmp, guest C++ exceptions, script error logging, spin-wait yield, UI masks). |
| `src/gt6_patches.cpp` | Game behaviour patches. |
| `src/gt6_allocwatch.cpp`, `gt6_bbcount.cpp`, `gt6_profview.cpp`, `gt6_debug_export.cpp` | Instrumentation, F3 profiler, F8 debug export. |
| `src/slipstream_upscale_dlss.cpp` | Optional DLSS plug-in (needs NVIDIA SDK, not included). |
| `launcher/` | `slipstream.exe`: storage selection, disc check, RPCS3-driven install/decrypt, start status, crash reports, `.cmd` shortcuts for players. |
| `scripts/` | Lift pipeline, post-lift patches, static-analysis helpers (`elf_dis.py`, `xref.py`, …), `build.cmd`, `setup_runtime.py`, `check_no_game_files.py`. |
| `scripts/release/clean_build.py` | **The authoritative end-to-end lift + build sequence** (clone, runtime, lift, every post-lift patch, build, package). |
| `scripts/test/` | Unit tests (`.py`/`.c` pairs) and game-driving `.ps1` scripts (`gt6boot.ps1`, `race.ps1`, `perf.ps1`, …). |
| `scripts/diag/`, `scripts/pgo/`, `scripts/ghidra/` | Log readers/instrumenters, PGO tooling, Ghidra helpers. |
| `patches/` | ps3recomp local patch (see above). |
| `external/tomlplusplus` | Vendored TOML library. |
| `assets/`, `packaging/`, `third_party_notices/` | Branding, player-package files, licences. |
| `docs/` | Upstream's design notes and measurement logs (see below). |
| `AGENTS.md` | Upstream's 160 KB agent guide. Its header still describes the GT5 Prologue fork; the GT5 sections start at "Current GT5 continuation" and "GT5 bring-up (BCUS98114)". |

Ignored, produced locally: `input/`, `analysis/`, `generated/`, `build/`,
`third_party/` (DXC, FFmpeg, SDL2, DLSS), `gamedata/`, `shadercache/`,
`scratch/`, `logs/`, `.venv/`.

## The lift pipeline (from `scripts/release/clean_build.py`)

Order matters; each step's input is the previous step's output.

1. `scripts/check_no_game_files.py --tracked`
2. `scripts/setup_runtime.py` — clone/pin ps3recomp and apply the local patch.
3. Place `input/EMAIN.ELF` (decrypted 01.04 `EBOOT.BIN`) and `input/target`
   (`BCUS98114-v104`). Place captured SPU images in `analysis/spu/dump` and
   `analysis/spu/taskdump` if you have them.
4. Fetch third-party DLLs: `scripts/get_dxc.py`, `get_ffmpeg.ps1`, `get_sdl2.ps1`.
5. `scripts/jumptables.py --write`, `scripts/code_labels.py --write`
   (computed-goto labels; without them boot stops after the warning screen).
6. `ps3recomp/tools/find_functions.py` with the target's seeds →
   `analysis/functions.json`; filter to `< code_end` → `functions_code.json`.
7. `scripts/gen_hle_stubs.py` → `analysis/hle_stubs.json`.
8. `ps3recomp/tools/ppu_lifter.py … --code-end <code_end>` (plus
   `--insn-patches` if the target has them) → `generated/`.
9. `scripts/setjmp_patch.py`
10. `scripts/lift_spu_jobs.py` — lifts the WWS policy module (cut from the
    ELF), captured job images, job bodies and task ELFs; rewrites
    `src/gen/spu_workloads_<target>.c`. **Exits with an error if
    `analysis/spu/dump` has no captures** unless given `--policy-only`.
11. `spin_patch.py`, `ui_mask_patch.py`, `script_error_patch.py`,
    `guest_eh_patch.py`, `spu_native_patch.py`, `spu_regpromo.py`,
    `spu_region.py`, `spu_vecloop.py`, `spu_pm_chain.py` (in that order).
    For GT6, `spu_native_patch.py` writes the sound fix's rounding scopes: skip
    it after an SPU lift and the sound is wrong.
12. `ps3recomp/tools/gen_hle_nids.py --all --out src/gen/ppu_hle_nids.cpp`
13. `scripts\build.cmd -DGT6_TARGET=BCUS98114-v104`

Note: the README's "Building from source" block lists steps 5–9 and 12–13 but
omits steps 10–11 for the PPU side; `clean_build.py` and `AGENTS.md` both say
they are required after every lift.

### SPU images: a bootstrap problem

SPU job images are not at fixed addresses in the ELF; the runtime sees them
only when a job chain dispatches them. They are captured by running the game
with `SPU_DUMP_MISS=analysis/spu/dump` (and `analysis/spu/taskdump` for SPURS
task ELFs such as the movie decoder), then lifted. Captures are game-derived
and gitignored; releases treat them as a private input. On a fresh machine the
first build therefore has no lifted job images. *(Unverified: whether a
`--policy-only` first build boots far enough to capture everything, and
whether `SPU_DUMP_MISS` needs the interpreter path to keep running after a
miss. Check `docs/progress-gt5.md` around the `SPU_DUMP_MISS` entries before
the first capture run.)*

## Run-time structure *(mostly unverified; from docs and file names)*

- **PPU:** lifted functions are C++ functions over a guest register context;
  guest memory accesses are inlined byte-swapped loads/stores
  (`GT6_VM_INLINE`, runtime switch `VM_INLINE=0`). Guest threads map to host
  threads.
- **HLE:** imports resolve by NID through `src/gen/ppu_hle_nids.cpp` to
  ps3recomp library handlers. Missing ones log at boot.
- **SPU:** SPURS / WWS job dispatch looks up an image by fingerprint in the
  registry; a miss logs `dispatch MISS` and the job does nothing. Hot blocks
  are replaced by native C (`spu_native_hooks`, `spu_regions`).
- **RSX:** a FIFO walker translates GCM command buffers to D3D12; shaders are
  translated to HLSL and compiled with DXC (FXC fallback), cached in
  `shadercache/`.
- **Audio:** game's own SPU mixer output through the runtime; native
  replacements for the hot audio images.
- **Input:** keyboard, XInput, SDL2 (optional DLL), DirectInput wheels
  presented to the game as a Logitech G27.
- **Behaviour switches:** many fixes have env-var off-switches (`GT6_*`,
  `PS3_*`, `SPU_*`, `RSX_*`). Defaults per title are set in `src/main.cpp`
  and `config/targets.json`.

## Where GT6 work will plug in

Based on how GT5 was added next to GT5 Prologue (assumption until tried):

- A new key in `config/targets.json` (code end, seeds, setjmp/longjmp,
  WWS job bodies, spin waits, UI sites — each re-derived for the GT6 ELF).
- New `config/extra_seeds_<gt6>.json`, `config/patches_<gt6>.json`.
- A new tracked `src/gen/spu_workloads_<gt6>.c` after captures.
- Title-specific branches in `src/main.cpp`, the launcher, and possibly
  runtime fixes added to the ps3recomp patch.
- Import-table differences decide how much HLE work carries over; to be
  measured into `docs/GT5_vs_GT6.md`.

## Docs worth reading first

- `README.md` — supported target, build commands.
- `docs/setup.md` — player-side setup and storage layout.
- `docs/progress-gt5.md` — GT5 measurement log, newest first.
- `AGENTS.md` sections "GT5 bring-up (BCUS98114)", "Per-build constants",
  "Tools", "What must never be committed".
- `docs/spu-codegen.md`, `docs/dxc.md`, `docs/pgo.md` — subsystem notes.
