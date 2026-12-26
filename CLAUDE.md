# Project Slipstream

Project Slipstream is a fork of Project Tourline 5 (a static recompilation of
Gran Turismo 5 for PS3 into a native PC executable). The goal of this fork is to
bring **Gran Turismo 6** to native PC the same way, then optimise it for PC, and
possibly add multiplayer later.

This file tells you (Claude Code) what the project is, how to work in it, and
what you must never do. Read it fully at the start of every session.

## Goals, in priority order

1. **Prove the toolchain without GT5.** The user does not own GT5 (decided
   2026-11-30), so there is no GT5 baseline. Instead, install the toolchain,
   prepare the pinned runtime and pass the game-free unit tests in
   `scripts/test/` before lifting GT6. Treat early GT6 failures as possibly
   toolchain/pipeline problems until shown otherwise.
2. **Bring up GT6** on the same pipeline: decrypt, lift PPU, extract/lift SPU
   images, boot to `main()`, RSX output, audio, input.
3. **Stabilise**, then **optimise for PC** (shader caching, SPU hot paths,
   threading, frame pacing, byte-swap overhead).
4. **Multiplayer** is a later, separate effort. Keep networking hooks isolated
   so it can be added without a rewrite. Do not start it before the game is
   stable.

## Hard rules (never break these)

- **Never commit or push game content.** That means no disc dumps, ISOs,
  `EBOOT.elf` / `EBOOT.BIN`, decrypted binaries, extracted game assets, SPU
  images captured from retail data, or lifted output derived from them if the
  repo's docs say to keep it out. Users supply their own legally obtained copy.
- **Keep `.gitignore` strict** for dumps, decrypted ELFs, extracted data,
  lifted/generated C++ and build directories. If unsure whether something is
  game-derived, do not commit it and ask.
- **Do not use Sony or Gran Turismo trademarks or logos** in the repo name,
  README title, icons or release artifacts. Say "a fan recompilation project
  for a PS3 racing game" or refer to titles descriptively in text only.
- **Do not add anything that circumvents online services or DRM beyond what
  upstream already does.** Multiplayer, when it comes, must never contact the
  original servers; compatible replacements run by players or the community are
  allowed.
- **Never run destructive commands** (force-push, `git reset --hard`, deleting
  directories, rewriting history) without asking first.
- **Ask before changing licenses**, removing upstream attribution, or renaming
  the repo.

## Upstream and credits

- This repo is a fork of Project Tourline 5 by GitHub user `mathewdouglas`.
  Keep the `upstream` remote and pull upstream fixes regularly.
- Check the upstream license before reusing or redistributing code, and keep all
  required attribution and license files intact.
- Tourline 5 is built on the ps3recomp toolkit (MIT, by sp00nznet / Ned Heller).
  Keep its credits and licenses.
- Useful references, not dependencies: RPCS3 (for comparing runtime behaviour),
  Nenkai/PDTools (Gran Turismo file formats and compression), and
  Nenkai/Grimoire (a custom GT5/6 server, relevant to future multiplayer).

## Environment

- Target platform: **Windows 10/11 x64**, Direct3D 12 renderer.
- Needed (per README, checked 2026-11-30): Visual Studio 2022 **Community**
  with the C++ workload **and** LLVM 18+ `clang-cl` (both, at their default
  paths: `scripts/build.cmd` hard-codes them), CMake 3.20+, Ninja,
  Python 3.10+ (3.11+ for `scripts/release/clean_build.py`).
- The ps3recomp runtime is a sibling checkout, `../ps3recomp-slipstream`,
  prepared by `scripts/setup_runtime.py`. See `docs/ARCHITECTURE.md`.
- Game files and tools live **outside** the repo folder. Record their expected
  locations in `docs/DEV_SETUP.md`, using placeholders, never personal paths.
- Lifted C++ can be hundreds of MB. Do not open or print whole generated files.

## First thing to do in a new session

1. Run `git status` and `git log -5` to see where things stand.
2. Read `README.md`, any `BUILDING` / `docs/` files, and `docs/LOG.md`.
3. If the repo layout is unfamiliar, map it before editing: the lifter scripts,
   the HLE runtime, the RSX-to-D3D12 renderer, the SPU lifting/dispatch code,
   and any GT-specific patches. Write findings to `docs/ARCHITECTURE.md`.

## How to work

- **Small, reviewable changes.** One fix per commit, with a message saying what
  broke and why the change fixes it.
- **The user is the tester.** You cannot run the game on every setup. After a
  change, say exactly what to run and what output or behaviour to expect, and
  wait for the result before stacking more changes on top.
- **Log everything in `docs/LOG.md`.** For each fix record: symptom, cause,
  fix, files touched. Include failed attempts too. This log is how others
  contribute and how we avoid repeating work.
- **Compare against RPCS3 when behaviour is unclear.** Note which RPCS3 version
  you compared with.
- **Pick one GT6 version and lock it.** Record the title ID, region and patch
  version in `docs/TARGET.md`. Support only that until it works. (A final-patch
  release of one region is the sensible default; confirm with the user.)
- **Diff GT5 vs GT6 early.** Compare import tables, SPU images and function
  counts to estimate how much of the GT5 work carries over. Save the results in
  `docs/GT5_vs_GT6.md`.
- **Do not optimise before it is stable.** Profile first, then change the hot
  spots only. Keep a clean way to turn each optimisation off for debugging.
- **Do not invent facts about the codebase.** If you have not read it, say so.
  If a claim about GT5/GT6 internals comes from memory rather than from the
  code or logs, label it as an assumption.

## Likely bring-up order for GT6

1. Decrypt your own `EBOOT` and run the PPU lifter.
2. Extract SPU images (some may need runtime capture, as other ps3recomp ports
   do with job images).
3. Run through CRT init and module registration until `main()` runs.
4. Fix missing HLE functions one at a time, guided by logs.
5. Get RSX output on screen, then audio and input.
6. Fix crashes and rendering bugs; then frame pacing; then performance.

## Optimisation ideas to revisit later (not now)

- Pipeline and shader caching on disk, with precompiling per track.
- Profile SPU jobs; hand-written SIMD versions of the hot ones (physics,
  skinning, audio) instead of lifted code.
- Remove redundant big-endian byte swaps in hot loops.
- Proper worker threads for SPU jobs and RSX command processing.
- Decouple render rate from the fixed physics step so uncapped frame rates
  do not change simulation behaviour.

## Multiplayer notes (future)

- The original online services are offline. Reuse the game's own menus and
  peer-to-peer race networking, with compatible replacement servers for login
  and rooms (user decision 2026-12-26). Never contact the original servers.
- Prefer syncing car state and inputs between peers over deterministic lockstep,
  which a float-heavy game like this is unlikely to survive.
- Keep all networking behind a small interface so it can be added or removed
  without touching the lifted code.

## Definition of done for any task

- It builds from a clean checkout using the documented steps.
- No game content or personal paths were committed.
- `docs/LOG.md` has an entry for it.
- The user has been told exactly how to test it.
