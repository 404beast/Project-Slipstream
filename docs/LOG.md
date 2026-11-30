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

## 2026-11-30 — Disc data in place: GT.VOL read, PDIPFS cache started

- **Done:** extracted `PS3_GAME/PARAM.SFO` (1,192 B) and
  `PS3_GAME/USRDIR/GT.VOL` (15,407,310,848 B) from the user's ISO with 7-Zip
  into `input/pkg/PARAM.SFO` and `input/pkg/USRDIR/GT.VOL`. Both ignored by
  git (`.gitignore` `input/`). The ISO was only read.
- **Boot (30 s headless, `scratch/smoke8.*`) vs before (`smoke7`):** cellFs
  opens 2 -> 27, reads 0 -> 13. The game:
  1. opens `/dev_bdvd/PS3_GAME/USRDIR/GT.VOL`, reads a 160-byte header and a
     514,436-byte block;
  2. builds its PDIPFS cache on `/dev_hdd0/game/BCUS98296/USRDIR/`: stats,
     mkdirs, writes `PDIPFS/K/4D` and `K/E9` through `*.psctmp99999` +
     rename, with `PDIPFS_bdmark/K/*` markers (`gamedata/`, ignored). The
     runtime's volmap records them as links into GT.VOL
     (`[volmap] install ... -> [0x800, +0x7D984)`);
  3. reads `K/E9` back, stats `/dev_hdd1/pditsm`;
  4. starts the second SPURS instance and dispatches its first job:
     `[spurs-job] dispatch MISS fp=0xF523F26F69764538 size=64912`, then
     goes quiet (ticker loop only).
  All 12 "failed" opens/stats are the cache's check-then-create pattern.
- **Next blocker:** SPU code. The build has `GT5P_ENABLE_SPU=OFF`, so no job
  image is registered. Needs: the WWS job-manager policy module address
  (`wws_job_pm_ea`/`_size`; the SPURS log shows `pm=0x013FFE00
  size=12160` for the first instance's workloads, unverified as the same
  thing), `SPU_DUMP_MISS` captures, `lift_spu_jobs.py`, a GT6 SPU registry.
- **Files touched:** `docs/LOG.md`. Data in `input/pkg/`, `gamedata/`.

## 2026-11-30 — Real lwcond waits for GT6 (null reads traced and fixed)

- **Symptom:** 16 null reads (`func_009F4500`, NULL+0x4 / +0x44), 10 null
  writes (`func_00A08F98`, NULL+0x55), 4 `longjmp` unwinds on every boot.
- **Trace (static):** all of them use one field, `+0x1C2C` of a large object.
  `func_00A08ED0` (vtable, OPD `0x014DFEA8`) submits a request by storing it
  there and signalling; worker `func_00A08ADC` waits (`0x00A21D50` ->
  `0x00A21CBC`), then calls `0x009F44D8(*(obj+0x1C2C), ...)`;
  `func_00A08A00` is the stop routine. The game's wait object
  (`0x00A21CBC`) calls `sys_lwcond_wait` (stub `0x00F99A98`) **once**, with
  no predicate loop, under `sys_lwmutex_lock`. The runtime's default lwcond
  wait returns after 1 ms signalled or not, so the worker ran with no
  request. Exactly the GT5 Phase 3 case the runtime comment describes;
  `PS3_LWCOND_REAL=1` was applied only when the title is `BCUS98114`.
  (Side note: the function finder splits `0x009F44D8`, which opens with
  `mfcr r12`, at its `mflr r0`; the fall-through keeps `r3`, so harmless.)
- **Measured (30 s headless):** `PS3_LWCOND_REAL=1` alone: null reads
  16 -> 0, null writes 10 -> 0, longjmp 4 -> 0, log 285 -> 153 lines. All
  five GT5-only defaults together: no further visible change.
- **Fix:** `src/main.cpp` `apply_env_defaults`: `PS3_LWCOND_REAL=1` also for
  `BCUS98296`. Verified with no environment override (`scratch/smoke7.err`):
  0 / 0 / 0. The other GT5-only defaults stay off for GT6 until measured.
- **Next blockers seen in that boot:**
  - `cellFs Open('/dev_bdvd/PS3_GAME/USRDIR/GT.VOL')` fails: not in
    `input/pkg/USRDIR/` yet. Also `Stat('/dev_hdd1/pditsm')`.
  - `[spurs-job] dispatch MISS fp=0xF523F26F69764538 size=64912`: the first
    SPU job, expected with `GT5P_ENABLE_SPU=OFF`. Needs SPU capture/lift.
  - Unresolved: `_cellFiberPpuInitialize`, cellSpurs 0x2DDBCC0A,
    cellSysutilAvconfExt 0xFAA275A4.
- **Files touched:** `src/main.cpp`, `docs/LOG.md`.

## 2026-11-30 — `cellSpursInitializeWithAttribute2`; the stall is elsewhere

**The 16 ms loop is not the stall.** `lr=0x00A37464` is inside
`func_00A37430`, a background ticker thread (reached only through its OPD at
`0x014E0B10`): while a flag at `+0x48` is set it sleeps 16 ms, locks, calls
`cellSysutilCheckCallback` (stub `0x00F98D40`) and an optional callback, and
unlocks. Running ~60/s is its normal behaviour.

**SPURS init.** `func_007EE5EC` calls `_cellSpursAttributeInitialize(attr,
2, 0x330000, ...)` then `cellSpursInitializeWithAttribute2(0x0159D600,
attr)` (stub `0x00F97B88`, NID 0x30AA96C4) without checking the result. The
runtime had no handler, so no SPURS instance was made.
- **Fix (runtime):** `cellSpursInitializeWithAttribute2` forwards to
  `cellSpursInitializeWithAttribute`. On hardware it takes the same
  arguments for a larger `CellSpurs2`; this runtime keys instances by EA and
  does not depend on the guest object's size. `SPURS_INIT2_OFF=1` restores
  the old behaviour. Recorded as
  `patches/incremental/spurs-initialize-with-attribute2.patch` and folded
  into the main patch. Method: `git add -N .` + `git diff --binary` in the
  runtime checkout reproduced the existing main patch byte for byte before
  the edit, so the refreshed patch differs only by this change.
  `setup_runtime.py --check` passes. `src/gen/ppu_hle_nids.cpp` regenerated
  (registers 0x30AA96C4).
- **Result:** the instance is created (`[spurs-kern] "" poll thread live:
  ea=0x0159D600`). **Nothing else changed:** 16 null reads, 10 null writes,
  4 longjmps, same ticker loop, no file opened (`scratch/smoke4.err` vs
  `smoke3.err`).
- **Hypothesis disproved:** the null reads at `0x009F4500` come *before*
  this SPURS call and the unnamed cellSpurs NID 0x2DDBCC0A, so SPURS init
  did not cause them.

**Where the null reads come from.** `func_009F4500` does `lwz r30, 4(r3)`
with `r3 = 0`. Its code has no stack-frame setup: the real function starts
at `0x009F44D8` (`mfcr r12; stdu r1, -0x90(r1); ...`) and the function
finder split it at the `mflr r0` at `0x009F4500`. The fall-through keeps
`r3`, so the split is probably harmless and the caller really passes a null
object. Not yet checked: who calls `0x009F44D8` with `r3 = 0`. Same pattern
to check for the null write at `0x00A08F98`.

**Still unresolved:** `_cellFiberPpuInitialize` (0x55870804, called early),
cellSpurs 0x2DDBCC0A (called from `func_00B6E6A0` with `r5=1, r6=0`; name
unknown), cellSysutilAvconfExt 0xFAA275A4.

**Files touched:** `patches/ps3recomp-5244db9-local.patch`,
`patches/incremental/spurs-initialize-with-attribute2.patch` (new),
`patches/incremental/README.md`, `src/gen/ppu_hle_nids.cpp`, `docs/LOG.md`;
runtime checkout `libs/spurs/cellSpurs.{c,h}`.

## 2026-11-30 — Seed the memset store-ladder entry points

- **Symptom:** first boot logged 60 unresolved indirect branches to 18
  addresses in `0x00A4FE68`-`0x00A4FF24` (see the entry below).
- **Cause:** a memset-style routine computes an address and `bctr`s into the
  middle of one of two unrolled `std r4, N(r6)` ladders. Those entry points
  are reached only by computed branch (no jump table), so neither
  `jumptables.py` nor `find_functions.py` found them, and the lifter emitted
  no entry there. The runtime logged and skipped each call, so those stores
  never ran.
- **Fix:** added every entry point of both ladders to
  `config/extra_seeds_bcus98296.json`: `0x00A4FE68`-`0x00A4FEA4` and
  `0x00A4FEE8`-`0x00A4FF24`, step 4 (16 each, 32 seeds; 4,612 -> 4,644).
  Each becomes a 4-byte lifted function that stores and falls through to
  the next via the trampoline; the last one carries on with the rest of the
  routine. Checked in the generated code before building.
- **Attempt 1 (30 seeds, 15 per ladder):** 60 -> 3 unresolved calls. The 3
  left were the zero-store entries just past each ladder (`0x00A4FEA4`,
  `0x00A4FF24`).
- **Attempt 2 (all 32):** **0 unresolved indirect calls.** Lift: 70,111
  functions below code end, 85,390 lifted, 28 warnings.
- **Boot unchanged otherwise:** same 16 threads, same `timer_usleep(16000)`
  loop from `lr=0x00A37464` (~60/s), no file opened in 30 s. The skipped
  stores were not the cause of the stall. Remaining unresolved NIDs:
  `cellSpursInitializeWithAttribute2`, cellSpurs 0x2DDBCC0A,
  `_cellFiberPpuInitialize`, cellSysutilAvconfExt 0xFAA275A4.
- **Files touched:** `config/extra_seeds_bcus98296.json`, `docs/LOG.md`.
  Logs: `scratch/smoke2.err`, `scratch/smoke3.err`.

## 2026-11-30 — First GT6 lift, first build (SPU off), first headless boot

**Lift.** `jumptables.py --write` (4,245 targets) and `code_labels.py --write`
(367 labels) filled `config/extra_seeds_bcus98296.json` (4,612 seeds).
`find_functions.py` with seeds: 71,957 functions, 70,079 below code end
(65,444 without seeds). `gen_hle_stubs.py`: 747 stubs, 547 named, 200 unknown.
`ppu_lifter.py`: 85,356 functions, 10 chunks, 339 MB, about 1 minute. 29
warnings, all `has no continuation ... emitting halt` (list in
`analysis/lift.out`). `setjmp_patch.py`: 21 call sites wrapped, 14 arming
functions guarded, longjmp rewritten. `spin_patch`, `ui_mask_patch`,
`script_error_patch`, `guest_eh_patch`: nothing for BCUS98296 (expected).

**Build failure 1.** Symptom: with `-DGT5P_ENABLE_SPU=OFF`,
`src/gt5p_spu_native.c` and `src/gt5p_native_cull.c`: `'spu_context.h' file
not found`. Cause: those native files (and `gt5p_native_eiger.c`) are always
compiled, but their include path was set only inside `if(GT5P_ENABLE_SPU)`;
upstream never builds with SPU off. Fix: moved the three
`set_source_files_properties` calls above that `if`. SPU-on builds unchanged.

**Build failure 2.** Symptom: link error, undefined `gt5p_spu_register_all`
from `main.cpp`. Cause: it is defined in the SPU registry, which is not
compiled with SPU off. Fix: `GT5P_ENABLE_SPU=0/1` added to the main.cpp-only
`GT5P_MAIN_DEFS`; `main.cpp` skips the call when 0 and logs
`[GT5P] SPU images not built (GT5P_ENABLE_SPU=OFF)`. SPU-on builds unchanged.

**Result.** `scripts\build.cmd -DGT5P_TARGET=BCUS98296 -DGT5P_ENABLE_SPU=OFF
-DGT5P_PGO_AUTO=OFF` builds `build\gt6.exe` (227,619,840 bytes). Full compile
about 9 minutes with `CMAKE_BUILD_PARALLEL_LEVEL=4`.

**First boot** (`PS3_HEADLESS=1 PS3_VERBOSE=0 GT5P_NO_SETTINGS=1`, 30 s, no
`input/pkg` yet; logs `scratch/smoke.{out,err}`):
- CRT runs (`sys_initialize_tls` ok), guest threads are created (tids 2-5,
  all entering the OPD at `0x014E0898`).
- **60 unresolved indirect branches** to 18 addresses in
  `0x00A4FE68`-`0x00A4FF24`. Disassembly: two unrolled `std r4, N(r6)`
  ladders (a memset-style routine) entered by a computed `mtctr`/`bctr`
  into the middle of the ladder. Not a jump table, so `jumptables.py` misses
  the entry points and the lifter has no entry there; the runtime logs and
  skips the call, so those stores (probably memory clears) never happen.
  GT5's seed files have no such run, so this is new for GT6.
- Unresolved NIDs as predicted by the triage:
  `cellSpursInitializeWithAttribute2` (0x30AA96C4), one unnamed cellSpurs
  (0x2DDBCC0A), `_cellFiberPpuInitialize` (0x55870804), cellSysutilAvconfExt
  0xFAA275A4.
- Then a steady loop: `timer_usleep(16000)` from `lr=0x00A37464`, ~60/s,
  no file opened in 30 s. Hypothesis: waiting on work that the skipped
  memsets, SPURS or fibers should have done. Not yet investigated.
- GT5-only runtime defaults in `src/main.cpp` (`gt5` = title `BCUS98114`)
  are not applied to GT6.

**Files touched:** `CMakeLists.txt`, `src/main.cpp`,
`config/extra_seeds_bcus98296.json`, `docs/LOG.md`. Generated output in
`generated/`, `analysis/`, `build/`, `scratch/` (all ignored).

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
