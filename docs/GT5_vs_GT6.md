# GT5 vs GT6: first triage

Measured 2026-11-30 on the user's BCUS98296 disc executable (`EMAIN.SELF`,
version 01.00, decrypted with RPCS3). GT5 figures are not re-measured here
(no GT5 copy on this machine); they are copied from `AGENTS.md`
"GT5 bring-up (BCUS98114)" and `config/targets.json`.

All GT6 outputs are in the gitignored `analysis/` folder:
`elf_all.json` (headers, sections, imports), `functions.json`,
`gt6_imports.json` (per-module coverage with missing names).

## Executable

| Measurement | GT5 BCUS98114 01.00 | GT5 01.04 (port target) | **GT6 BCUS98296 01.00** |
| --- | ---: | ---: | ---: |
| Game executable on disc | `EBOOT.BIN` | (update) | `EMAIN.SELF` + 72 KB `EBOOT.BIN` loader |
| Decrypted ELF size | 26,029,448 B | — | **22,371,400 B** |
| Last executable section end (`code_end`) | `0x111C684` | `0x11752A4` | **`0xF9AC50`** |
| Entry point | — | — | `0x148E2E0` (OPD) |
| `find_functions.py` total / below code end | 62,989 / 60,448 | — | **67,322 / 65,444** (no seed file) |
| Import modules / functions | 42 / 716 | — | **46 / 747** |
| Embedded SPU ELF images | — | — | **4** (at file offsets `0x11CE700`, `0x1330800`, `0x1335B80`, `0x134C300`) |
| Guest `setjmp` / `longjmp` | — | (in `targets.json`) | **`0x00B98168` / `0x00B9828C`** (one clean pair) |

Notes:

- The GT6 ELF is 32-bit-sized code in a PPC64 ELF like the others:
  ELF64 big-endian, machine `0x15`, OS ABI `0x66` (CellOS LV-2). Eight
  program headers, 31 sections; text is one `0xF80694`-byte section at
  `0x10230` plus two small ones.
- GT6 has **less code than GT5 but more functions found** (~8% more). The
  function finder is heuristic; the GT5 count was likely made with or
  without seeds (not recorded), so compare loosely.
- `find_setjmp.py` was run with `GT5P_TARGET=BCUS98114-v104` because GT6 has
  no `targets.json` entry yet; it only used that target's `code_end` as the
  scan limit, and both hits are below GT6's own code end.
- The 4 embedded SPU ELFs are probably SPURS/WWS modules (the GT5 pipeline
  cuts the WWS policy module out of the executable). *Assumption.* As in
  GT5, most SPU job code is expected to arrive at run time and must be
  captured with `SPU_DUMP_MISS`.

## Imports and runtime coverage

"Handled" = the NID is registered by the pinned, patched runtime: the
generated table (`src/gen/ppu_hle_nids.cpp`, 1,247 NIDs) plus 58 more
registered by name in runtime/port sources. **This is a lower bound**: the
runtime also has a default path for unresolved imports and `gen_hle_stubs.py`
stubs, and GT5 boots with many of its imports in that state.

**458 of 747 GT6 import functions (61%) are handled.**

Fully handled (12 modules): cellAdec, cellAudio, cellDmux, cellGame,
cellPamf, cellSync, cellUsbd, cellUserInfo, libvdec, sceNpTrophy, sceNpUtil,
sys_io.

Partly or not handled, grouped by likely importance for **boot and offline
play** (judgement, not measured):

| Priority | Module (handled / imported) | Notes |
| --- | --- | --- |
| High | cellFiber (1/13) | Not imported by GT5 (not in the repo's docs). PPU fibers: if the game runs work on fibers, nothing past early init will work without them. **Most likely new runtime work.** |
| High | cellSpurs (41/49) | Missing: `InitializeWithAttribute2`, queue detach/pop, the Trace* set, one unknown. `InitializeWithAttribute2` is probably on the boot path. |
| High | sysPrxForUser (30/38) | Missing: the `sys_prx_*` load/start/stop/unload set and `exitspawn2`. Matters if GT6 loads PRX modules at run time. |
| High | cellGcmSys (38/39) | `_cellGcmFunc15` only. |
| High | sys_fs (22/26) | `cellFsGetDirectoryEntries`, `cellFsUtime`, two unknown. |
| High | cellSaveData (0/4), cellGameStorage (0/5), cellSysutil (36/55) | Saves, storage and system dialogs (`cellMsgDialogOpenErrorCode`, disc-change callbacks, `cellSaveDataFixedDelete`, …). |
| Medium | cellMusicUtility (0/8), cellSysutilAvconfExt (0/1) | Imported by GT5 Prologue but not GT5; may already be handled in the GT5P history. |
| Medium | cellRtc (7/10), cellSysmodule (4/6), cellKey2char (3/4), cellOskExtUtility (0/6), cellSail (11/31) | Clock, module loading, on-screen keyboard, video player. |
| Low (online/social) | sceNp (34/64), sceNp2 (33/48), sceNpCommerce2 (14/32), sceNpTus (7/19), sceNpSns (1/6), sceNpBasicLimited (0/1), cellHttp (10/28), cellHttpUtil, cellSsl, cellNetCtl (9/15), sys_net (17/34), cellSysutilAvc2 (8/27), cellSysutilNpEula (0/3) | Should return "offline" errors, not be implemented. |
| Low (features) | cellRec (0/5), cellSailRec (0/19), cellVideoExportUtility (0/4), cellPhotoUtility (0/3), cellUsbPspcm (0/9), sys_crashdump (0/1) | Replay/video export, photos, PSP link, crash dump. Stubs. |

Module set vs GT5 (from AGENTS.md's GT5-vs-GT5P list): GT6 imports
cellMusicUtility, cellSync and cellSysutilAvconfExt, which GT5 does not, and
does not import cellCamera, cellRudp or cellMusicDecodeUtility, which GT5
does. A full module-by-module diff needs GT5's import table, which is not on
this machine.

## What this suggests (estimate, not measured)

- The pipeline itself should carry over: same ELF format, one clean
  setjmp/longjmp pair, an OPD-verified function list.
- Most of the GT5 runtime work (GCM/RSX, SPURS, audio, file system, pads)
  applies, since 61% of imports are handled directly and much of the rest is
  online-only.
- The likely new work is **cellFiber**, the missing **SPURS** entry points,
  runtime **PRX loading** if GT6 uses it, and save data.
- Every GT5 address in `config/targets.json` (patch sites, native hooks, UI
  masks, spin waits, WWS job bodies) has to be found again for GT6; none
  carry over.

## Next measurements

1. Add a minimal `BCUS98296` entry to `config/targets.json` (code end,
   setjmp/longjmp, seed file) so the scripts run without borrowing GT5's.
2. `jumptables.py`, `code_labels.py`, then a first PPU lift; record function
   and chunk counts and any lifter errors.
3. Identify the 4 embedded SPU ELFs.
4. Check whether GT6 calls `sys_prx_load_module` at boot, and for which
   modules.
