# Project Slipstream log

Newest first. Each entry: symptom, cause, fix, files touched. Failed attempts too.

## 2026-11-30 — README rewritten for the fork

- **Symptom:** the GitHub page still showed upstream's GT5 README (its
  releases, download steps, BCUS98114 target, PT5 banner and badges).
- **Fix:** new README: project name without trademarks in the title, honest
  pre-alpha status (nothing runs, no player builds), locked target BCUS98296,
  roadmap, toolchain/runtime setup, credits to Tourline 5 and ps3recomp,
  unchanged licence and disclaimer. Dropped the upstream banner (it carries
  the PT5 logo) and badges that pointed at upstream's releases; the
  no-game-files badge now points at this fork's workflow.
- **GitHub "About":** already set by the user to a fork-specific description;
  no topics or website set. `gh` CLI is not installed here.
- **Files touched:** `README.md`, `docs/LOG.md`.

## 2026-11-30 — Minimal `BCUS98296` target in `config/targets.json`

- **Symptom:** scripts that read the target (`find_setjmp.py`,
  `jumptables.py`, `code_labels.py`, the lifter steps) refused GT6:
  `unknown target 'BCUS98296'`.
- **Fix:** added a `BCUS98296` entry with only the keys CMake requires plus
  the measured ones: `code_end` `0x00F9AC50`, `setjmp` `0x00B98168`,
  `longjmp` `0x00B9828C`, `exe_name` `gt6`, `title_id`, an empty seed file
  `config/extra_seeds_bcus98296.json`, and `spu_registry`
  `src/gen/spu_workloads_bcus98296.c` (**file not created yet**; it is
  written by `lift_spu_jobs.py`, or the first build uses
  `-DGT5P_ENABLE_SPU=OFF`). Runtime choices copied from GT5 01.04, not
  measured for GT6: `boot_from` `bdvd`, `hdd_title` false,
  `spurs_synth_job_done` false, `gcm_ctrl_base` `0x03000000`.
- **Left out on purpose:** every GT5 patch address and the WWS job-manager
  keys (`wws_job_pm_*`, `wws_job_bodies`); not known for GT6 yet.
  `lift_spu_jobs.py` needs `wws_job_pm_ea`/`_size` before it can run.
- **Verified:** `scripts/target.py` prints the entry; `find_setjmp.py` runs
  on its own target with the same pair; `jumptables.py` (dry run) finds 361
  jump tables / 4,245 targets; `code_labels.py` (dry run) finds 367 code
  labels; CMake's `string(JSON)` reads every required key (`cmake -P`). A
  full CMake configure was not run: no compiler installed yet.
- **Files touched:** `config/targets.json`,
  `config/extra_seeds_bcus98296.json` (new), `docs/LOG.md`.

## 2026-11-30 — First GT6 executable triage

- **Input:** user decrypted `EMAIN.SELF` with RPCS3; copied to
  `input/EMAIN.ELF` (ignored by git), `input/target` = `BCUS98296`.
- **Measured:** code end `0xF9AC50`; 67,322 functions (65,444 below code
  end, no seeds); 46 import modules / 747 functions, 458 handled by the
  pinned runtime (lower bound); 4 embedded SPU ELFs; setjmp `0x00B98168`,
  longjmp `0x00B9828C`. Details and GT5 comparison in `docs/GT5_vs_GT6.md`.
- **Likely new runtime work:** cellFiber (1/13 handled; GT5 does not import
  it), missing SPURS entry points, `sys_prx_*` module loading, save data.
- **Workaround used:** `scripts/find_setjmp.py` refuses unknown targets, so it
  ran with `GT5P_TARGET=BCUS98114-v104` (only its code end is used, as a scan
  limit). Needs a `BCUS98296` entry in `config/targets.json` next.
- **Files touched:** `docs/GT5_vs_GT6.md` (new), `docs/TARGET.md`,
  `docs/LOG.md`. Outputs in `analysis/` (ignored).

## 2026-11-30 — Disc image inspected; dev environment started

- **Disc:** `PARAM.SFO` says BCUS98296, version 01.00, system 4.50. The game
  executable is `USRDIR/EMAIN.SELF` (8.8 MB); `EBOOT.BIN` is a 72 KB loader,
  as in GT5 Prologue. Both SELFs have valid `SCE` headers, so the image looks
  decrypted (inference). Hashes and sizes in `docs/TARGET.md`.
- **Extracted** (outside the repo): `PS3_DISC.SFB`, `PARAM.SFO`, `EBOOT.BIN`,
  `EMAIN.SELF`. `GT.VOL` (15 GB) not extracted yet.
- **Done:** `core.hooksPath=.githooks`; `.venv` with `requirements.txt`;
  `scripts/setup_runtime.py` cloned ps3recomp `5244db9` + local patch to
  `../ps3recomp-tourline5` (`--check` passes).
- **Failed attempt:** `scripts/self_metainfo.py` on `EMAIN.SELF` needs
  `data/keys`, which is not in the repo. Decryption stays with RPCS3.
- **Blocker found:** C: has about 5.8 GB free. Visual Studio's C++ workload
  plus LLVM need well over that. D: has about 35 GB free.
- **Mistake, fixed:** writing `docs/SETUP.md` overwrote upstream's `docs/setup.md`
  (Windows paths are case-insensitive). Restored it with `git checkout`; the
  new notes live in `docs/DEV_SETUP.md`.
- **Files touched:** `docs/TARGET.md`, `docs/DEV_SETUP.md` (new), `docs/LOG.md`.

## 2026-11-30 — Decision: target the disc executable

- The port will run the decrypted disc executable of BCUS98296 (`EMAIN.SELF`;
  first written here as `EBOOT.BIN`, corrected after inspecting the disc), no update.
  The final update is deferred. `targets.json` key will be `BCUS98296`.
- **Files touched:** `docs/TARGET.md`, `docs/LOG.md`.

## 2026-11-30 — Target title ID recorded

- User's GT6 disc image is **BCUS98296** (US). Recorded in `docs/TARGET.md`.
  An earlier guess in chat (BCUS98394, from memory) was wrong.
- Still open: disc version, encrypted or not, and whether to target the
  disc executable or the final update.
- **Files touched:** `docs/TARGET.md` (new), `docs/LOG.md`.

## 2026-11-30 — Decision: skip the GT5 baseline, go straight to GT6

- **Why:** the user owns no GT5 copy, only a GT6 disc image (.iso). The GT5
  baseline in the original plan cannot be built.
- **Replacement check:** toolchain + pinned runtime + game-free unit tests in
  `scripts/test/` stand in for "GT5 boots". Early GT6 failures may still be
  toolchain or pipeline problems, not GT6-specific ones.
- **Next:** identify the ISO (title ID, region, disc version, whether it is an
  encrypted disc image) and record the locked target in `docs/TARGET.md`.
- **Files touched:** `CLAUDE.md` (goal 1), `docs/LOG.md`.

## 2026-11-30 — Repository map and build-readiness check

- **What:** Read the inherited Tourline 5 tree (upstream `b56bb98`, release
  0.3.3) and wrote `docs/ARCHITECTURE.md`. No code changed.
- **Findings:**
  - The ps3recomp runtime is a sibling checkout (`../ps3recomp-tourline5`,
    pinned `5244db9` + `patches/ps3recomp-5244db9-local.patch`), not part of
    this repo. Not yet cloned on this machine.
  - The full, ordered lift sequence is in `scripts/release/clean_build.py`;
    the README's build block omits `lift_spu_jobs.py` and the seven post-lift
    patch scripts.
  - `lift_spu_jobs.py` refuses to run without captured SPU images unless
    `--policy-only` is passed; captures come from running the game with
    `SPU_DUMP_MISS`.
  - Toolchain on this machine: Python 3.13 (Microsoft Store build), CMake
    4.1.2 and Ninja 1.13.1 (both from a WinLibs MinGW package). **Missing:**
    Visual Studio 2022 C++ workload (the `2022` folder exists but is empty)
    and LLVM `clang-cl` at `C:\Program Files\LLVM`. `scripts/build.cmd`
    hard-codes both paths.
  - `.githooks/pre-commit` (game-file check) is not enabled in this clone.
- **Files touched:** `docs/ARCHITECTURE.md`, `docs/LOG.md` (new).
