# Project Slipstream log

Newest first. Each entry: symptom, cause, fix, files touched. Failed attempts too.

## 2026-12-03 — Fixed: the player-name screen never got its on-screen keyboard

- **Symptom (user report):** first run plays through to the "Player Name"
  menu, then goes no further. The first-run save (`BCJS37016-GAME6`) is
  written just before it.
- **Cause:** GT6 imports 15 OSK functions (`cellOskDialog*` from
  cellSysutil, plus six unnamed `cellOskExtUtility` NIDs). Each Cross on a
  name field calls `SetLayoutMode(9216)`, `SetInitialKeyLayout(2)`, then
  `cellOskDialogLoadAsync`. The runtime's stub refused `LoadAsync` with
  `NOT_INITIALIZED` unless `cellOskDialogInit` had run. GT6 never calls that
  function (it isn't imported, and as far as I know it isn't in the real
  API). The stub also never posted the sysutil events a title waits on. So
  no keyboard opened and nothing came back (99 tries in 450 s, `osk2`).
- **Fix (runtime, `osk-dialog-events.patch`):**
  - `LoadAsync` works without `Init`.
  - It posts LOADED, then FINISHED once there is text; `UnloadAsync` writes
    the result and posts UNLOADED. Events go to every registered sysutil
    slot (GT6 registers slots 0 and 3). The event numbers (0x0502-0x0504)
    are from memory of the SDK/RPCS3 headers, not verified.
  - The text comes from `PS3_OSK_TEXT`, else from a small Windows input box
    (OK/Cancel, on its own thread so the game keeps drawing), else (with
    `PS3_OSK_PROMPT=0`) from the initial text or "Player". The game's limit
    (12 characters here) is respected.
  - While the box is open the keyboard pad is muted, so typing Z/X/A/S does
    not press game buttons.
  - The sysutil event ring is now locked, since the box posts from its own
    thread.
  - Test aids: milestone `OskFinished`; `PAD_HOLD` plain-time entries accept
    `!<milestone>` (before, only `@` entries did, and the rest were silently
    dropped).
- **Verified (scripted, `PS3_OSK_TEXT=Tester`, first-run path, no saves):**
  - The first name and last name each take "Tester" (`osk6`, `osk8`,
    `osk9`).
  - A frame capture 6 s after the first entry shows "Tester" in First Name.
  - Pressing OK brings up the game's "Proceed with the following
    details?" confirmation, showing "Tester Tester" / "T. Tester".
  - One capture (`osk8`, 40 s after) showed a heavily blurred 3D scene;
    whether that is a transition or a render bug is not checked.
  - The input box itself was not exercised by me (scripted runs skip it).
- **Seen once, not reproduced:** run `osk3` sent 4 million `[null-read]`
  lines from `guest-fn=0x005EF3C4` starting early in boot (just after a
  short-lived thread, tid 40, exited). It never reached the name screen.
  The next six runs with the same build were clean. This looks like a boot
  race, not the OSK change (no OSK call had happened yet).
- **Still open:** booting with an existing save gives "Insufficient free
  space on HDD… 32MB" (the game024.db NOTADB issue logged earlier).
- **Test data:** the saves from these runs were moved to
  `gamedata/.../savedata.osk_runs_20261203/`. The user's own save from
  21:04 is copied in `savedata.user_namescreen_20261203/`.
- **Files touched:** runtime `libs/misc/cellOskDialog.c`,
  `libs/system/cellSysutil.c`, `libs/input/cellPad.c`;
  `patches/ps3recomp-5244db9-local.patch`,
  `patches/incremental/osk-dialog-events.patch`,
  `patches/incremental/README.md`, `docs/LOG.md`.

## 2026-12-03 — Fixed: GPUSyncArray waited on a GPU report that landed after its last check

- **What clears the type-5 flag (found):**
  - The render step (`0x007F89E0`) takes the next sync slot
    (`0x00B76CEC`: `*(0x01681F80) + index * 16`, slots from `0x40101400`)
    and calls `func_00B5C470`.
  - That emits `GET_REPORT` (`0x00041800`, data `0x01000000 |
    io(slot)`) with the report context in main memory (`0xFEED0001`).
  - The GPU writes a 16-byte report over the slot: timestamp, value, and a
    zero word at `+0xC`, which clears the flag. (`func_00B62760` sets every
    slot to 1 at start-up.)
  - Our `cellGcmProcessReportMethod` does this correctly. The stall dump's
    report ring shows `ea=40101400 written=1 pad_now=00000000`: at the
    stall the flag was already 0.
- **Why it still stalled:**
  - When the job manager finds a type-5 wait not ready, it stores 0 to its
    own ready count (`0x3898`), checks again (`0x23F0`), restores the count
    only if work appeared (`0x37F0`), and exits.
  - A GPU report carries no kick: type-2 flags carry "workload, increment"
    and the releaser kicks.
  - The PPU side, `func_00A6EBD8`, only spins on the lowest per-SPU
    progress.
  - So if the report lands after the job manager's last check, GPUSyncArray
    is never dispatched again under the ready gate, and the render thread
    spins for ever. On hardware the report evidently comes first.
- **Tested:** `SPURS_READY_GATE=0` gets past it (133 files vs 107), but the
  frame rate collapses (21 frames per 5 s) and a similar wait on workload 0
  follows.
- **Fix (runtime):** with the gate on, `SPURS_WWS_PENDING_POLL_MS=<ms>`
  re-dispatches a WWS workload without a kick, at most every <ms>, when one
  of its queues has a published head (`+0x40 + 16*q`) ahead of an active
  SPU's progress. A new helper, `wws_queue_pending`, does the check.
  - Off by default in the runtime; `src/main.cpp` sets it to 1 for GT6
    only.
  - `patches/incremental/wws-pending-poll.patch`, folded into the main
    patch; `setup_runtime.py --check` passes.
- **Result** (first-run path, scripted Cross, 180 s):
  - No stall, no `drain-miss`, no dialogs.
  - 139 distinct files; the boot is still copying data into `PDIPFS` at the
    end, and the movie reader starts.
  - Frames keep presenting at 63–74 per 5 s, not 60 fps. The cause is not
    checked (likely the install and the movie).
- **Files touched:** `src/main.cpp`, `patches/ps3recomp-5244db9-local.patch`,
  `patches/incremental/wws-pending-poll.patch`,
  `patches/incremental/README.md`, `docs/LOG.md`.
- **How to test:**
  1. Build as usual and boot.
  2. Confirm "Adjust Display Area" with `Z`.
  3. Expect it to keep running (movie or install/loading) instead of
     freezing about 25 s after confirming.

## 2026-12-03 — GPUSyncArray stall: a type-5 flag at `0x4010140C` that nothing clears

Corrects the entry below about a "reused flag in queue 1".

- **Reading the dump correctly** (`cellSpurs.c:2833`): each queue's row at
  `+0x40` is the published head, then per-SPU progress.
  - GPUSyncArray (`0x01681E00`): queue 0 published 5, progress 3. Queue 1
    published 0, so it is not expected to run and the freed `0x413F5668`
    in it does not matter.
  - The render thread waits for queue 0 to reach 5. Entry 3 is
    `000000054010140C` (type 5, address `0x4010140C`); entry 4 is
    `0000000400000001`.
- **Job-manager command types:** the check at `0x24B4`–`0x24D8` handles
  types 0, 3, 4 and 1. Every other type, including 2 and 5, takes the wait
  path at `0x2508`: wait until the u16 at the address is 0.
- **The flag:**
  - `func_00B6E300` (render thread) gets the object from `0x00B76CEC`
    (here `0x40101400`, offset `0x1400` of the "PDI" SPURS2 instance, past
    the 0x1000 bytes our runtime models), sets `+0xC=1` and `+0xE=0`, and
    calls `func_00B5C3E0`.
  - That pushes, via `0x00B5C2A4`, an optional type-2 wait on
    `*(0x016819DC)`, then a type-5 command on `obj+0xC`.
  - It is set ten times in the run, not every frame.
- **Nothing in our build clears it:**
  - `PPU_WWATCH=4010140C`: only the sets (`1`, and `0` at `+0xE`).
  - `SPU_ATOM_EA=40101400`: no atomics.
  - `SPU_DMA_RANGE=40101400-40101410`: only the job manager's 16-byte
    polls (pc `0x2508`).
  - `RSX_LABELDBG=1`: back-end labels only at `0x480`–`0x4B0` and `0xFF0`.
  - `GCM_RECDBG=1` and `GCM_SEMALOG=1`: NV406E semaphores only at label
    offsets `0x4D0`, `0x4E0`, `0xFE0`, `0xFF0`.
  - `GCM_SUBCH1_M2MF=1`: no change.
- **Next:** find what clears `obj+0xC` on hardware. Candidates: a PPU path
  that never runs here (a GPU-event callback, or a step of the render loop
  this boot does not reach), or a GPU write our RSX does not model.
  Statically: stores of 0 to `+0xC` of objects from `0x00B76CEC`, and
  RPCS3 with a write watch on that address.
- **Files touched:** `docs/LOG.md`.

## 2026-12-03 — All 71 WWS job bodies lifted; the first-run stall is now a reused GPUSyncArray flag

- **Job bodies found statically:**
  - Every body seen so far starts with the same 16 bytes: four `ila $r2,
    imm` words (top byte `0x42`/`0x43`, low bytes `02 82 02 82`).
  - Scanning `EMAIN.ELF` at 128-byte alignment finds 72 such headers,
    including all 12 known bodies and the job-manager policy module
    `0x013FFE00`, which is skipped.
  - Each body's size is the gap to the next header. That gap matches the
    dump size rounded to 0x80 for every known body (for example
    `0x0114E800`: 0x169F0 vs 0x16A00; the module: 0x2F80). The largest gap
    (0x38F00) still fits LS above `0x4000`.
  - `config/targets.json` BCUS98296 now lists 71 bodies: the 11 earlier
    entries keep their dump sizes, the rest use the gap.
  - `lift_spu_jobs.py` (2.8 min) lifted 55,972 SPU functions; the
    incremental build took 0.8 min.
- **Result** (first-run path, scripted Cross, 150 s):
  - No `drain-miss` and no `[pm-end]`; the boot reads `PDIPFS/5S/2X`.
  - The stall remains at ~1653 presents, with every lane idle.
- **The stall now:**
  - The render thread (tid 30, lr `0x00B6E52C`) polls GPUSyncArray
    (workload 5, data `0x01681E00`). Progress at `+0x40` is `0005 0003`;
    the queues at `+0x30` are `0x4006C000` and `0x4007C000`.
  - Queue 1 has not started (head 0). Its first command is a type-2 wait on
    `0x413F5668`, then job `0x0040000141416650`, type-2 `0x41416690` and
    type-5 `0x4010150C`.
  - `PPU_WWATCH=413F5668` plus `SPU_ATOM_EA=413F5600` show normal cycles
    until the end:
    - `func_00B628B0` sets `0001 05 05` (count 1, workload 5, increment 5).
    - The job manager's release (lr `0x05AA0`) clears it with a `putllc`.
  - Then `func_00EC3AD0` (lr `0x00EC394C`) writes `0x10000002 0x413F50B0
    0x47723560 0` over `0x413F5660`–`0x413F566F`. That looks like an
    allocator's free-block header: the sync object was freed and reused,
    and the flag stays `0x4772`.
- **Open question:** either our build runs GPUSyncArray's queue 1 late or
  never (on hardware it would run before the free), or the free is early.
  Next: when queue 1 is first pushed and kicked, and whether the job
  manager ever reads it.
- **Files touched:** `config/targets.json`,
  `src/gen/spu_workloads_bcus98296.c` (generated registry), `docs/LOG.md`.

## 2026-12-03 — First-run stall after the display screen: an unwound lane leaves DMA tag 3 pending

- **Symptom (first-run path, scripted Cross):** `[stall] no present ...
  after ~1590 presents`.
  - The render thread (tid 30) polls every 100 us (`0x00494484`, callers
    `004945A0 004918E4 004869E4 00252F60 001AB594 ... 007FA488`) for
    workload 0 (`Wws_Job/ElemSetRenderHP`, data `0x40016080`) to go idle.
  - Lane 0 of workload 0 spins in the job manager's service loop
    (`0x2DE8`: tag check `0x2308` with mask 8, then `0x1B48`) for hundreds
    of millions of steps, waiting for DMA tag 3. Load state `LS[0x12A0]`
    is 2.
- **Why tag 3 never completes:**
  - The runtime clears a tag when a command starts (`spu_dma.h:1462`) and
    sets it again at the end, or when a parked list finishes.
  - In both runs the one remaining `drain-miss` unwound lane 0
    (`[pm-end] lane 0`) in the middle of a load, so tag 3 stayed clear.
  - The miss itself:
    - The body `0x011ECA00` loads 240 bytes of its own data to LS `0xB350`
      (pc `0x9FA4`, from `0x437C4A80`).
    - That is inside the span registered from its dump (0x8540 bytes,
      `0x4000`–`0xC540`), so the runtime evicted the whole body
      (`SPU_OVL_SPANLOG=100`).
    - The body's next return to `0x40DC` then had no resident code.
  - Its lifted "code end" (`0xB8F4`) also passes `0xB350`, so the lifter
    decodes part of the data area as code; a tighter registered size is not
    reliable.
- **Fix (runtime):** a transfer that lands inside a resident body above its
  start now shortens the span to end there instead of evicting the body. A
  load at the span's start (a new body) still evicts. `SPU_OVL_TRIM=0`
  restores eviction.
  - `patches/incremental/ovl-span-trim.patch`, folded into the main patch.
  - `setup_runtime.py --check` passes.
- **Also lifted:** body `0x011F4F80` (22848 bytes, 189 functions), found
  with `SPU_LS_WATCH=0x4000`.
- **Note on the tools used:**
  - The SMC check's `word` is the local-store word: `0x0B618488` is
    `0x011ECA00`'s code at that offset, not `0x012A3A80`'s.
  - `SPU_LS_WATCH` lines do not name the lane.
- **Result** (120 s, first-run path):
  - The `0x40DC` miss is gone, and the boot gets one step further (reads
    `PDIPFS/5D/ED`).
  - Two misses remain (`0x6A58`, `0x4268`, both with no resident body),
    and the stall remains at ~1648 presents.
  - Next: the same treatment for those two.
- **Files touched:** `config/targets.json`,
  `src/gen/spu_workloads_bcus98296.c`,
  `patches/ps3recomp-5244db9-local.patch`,
  `patches/incremental/ovl-span-trim.patch`,
  `patches/incremental/README.md`, `docs/LOG.md`.

## 2026-12-02 — Past "Adjust Display Area": five more job bodies, a save-load dialog, a new stall

- **User report:** after confirming "Adjust Display Area" the game goes to
  a black screen.
- **Reproduced without the window:** `PAD_HOLD` presses Cross (`Z` on the
  keyboard here, `A` on a pad) every 3 s from 20 s to 50 s:
  ``PAD_HOLD=20000-20250:CROSS,23000-23250:CROSS,...``. After Cross the
  game loads the movie decoders (VDEC/ADEC/PAMF/DMUX), unloads them, and
  starts copying data from `GT.VOL` into `PDIPFS`.
- **Unlifted job bodies again** (`drain-miss`, lanes unwound). Found with
  `SPU_LS_WATCH=0x4000` (the body loaded before each miss) and
  `SPU_DUMP_OVL=analysis/spu/ovl,0x4000` (full sizes). Added to
  `wws_job_bodies` and lifted:

  | Body | Size (bytes) | Functions |
  | --- | --- | --- |
  | `0x012B4080` | 28320 | 810 |
  | `0x011ECA00` | 34112 | 633 |
  | `0x012A3A80` | 40224 | 986 |
  | `0x01145300` | 5392 | 743 |
  | `0x0114E800` | 92656 | 2211 |
  | `0x0113CB80` | 19968 | 1051 |

  One `drain-miss pc=0x040DC` is left (the body was `0x0113CB80` in the
  last match); not followed yet.
- **"Insufficient free space on HDD. At least 32MB required. 0x0000001a"**
  (system message dialog, no buttons, shown repeatedly):
  - Only appears when a save (`BCJS37016-GAME6`, written by our own test
    runs) is found and loaded.
  - The code is `SQLITE_NOTADB`: `game024.db` is opened from an in-memory
    image (`0x61150000`, 0x40000 bytes) that reads all zero
    (`[magic] page1` all `00`).
  - With the saves moved aside, the first-run path shows no dialog and
    writes a new `GAME6` save.
  - An empty `dev_hdd1` does not help.
  - Not yet known: whether the saves our runs write are bad, or whether
    loading a save fills the image wrongly.
- **New stall, first-run path:** `[stall] no present for 3000 ms after
  ~1590 presents`, at about the same frame in every run whatever the
  misses were.
  - The render thread (tid 30) is in a timed-sleep poll (syscall 141).
  - One lane of workload 0 is busy.
  - Not investigated yet.
- **Save data moved aside (nothing deleted)**, under
  `gamedata/dev_hdd0/home/00000001/`:
  - `savedata.bak_20261202/` holds the saves from before these tests.
  - `savedata.firstrun_20261202/` holds the saves each test run wrote.
  - `savedata/` now has no `BCJS37016-*` saves, so the next boot takes the
    first-run path.
  - `gamedata/dev_hdd1.cleanrun2_20261202/` is an empty-`dev_hdd1` test
    copy.
- **Files touched:** `config/targets.json`,
  `src/gen/spu_workloads_bcus98296.c`, `docs/LOG.md`. The SQL probes in
  `generated/` were restored; `build\gt6.exe` is a clean rebuild.

## 2026-12-02 — Fixed: FIFO-park stall was a second unlifted WWS job body (`0x01297400`)

- **Symptom:** `[stall] no present for 3000 ms after ~510 presents`. The
  GPU stayed parked at io `0x014976A8` for ever (`GCM_PARK_TIMEOUT_MS=0`).
- **Cause:**
  - Just before the first long park, the job manager DMAs a new job body
    into its code buffer: `SPU_LS_WATCH=0x4000` gave `DMA-GET 0x04000 <-
    ea=0x01297400 sz=5488`.
  - That body was not lifted, so the run hit `[spu-smc] microstep ...
    pc=0x04E60` and then `[spu] drain-miss pc=0x04E50 ... spans:` with no
    spans.
  - The runtime unwound three lanes (`[pm-end] lane 0/1/2 ... pc=0x01788
    lr=0x04E90`, not through exitToKernel), stranding their claimed jobs.
  - The stranded job's display-list block was never produced, so the park
    was never patched and that frame's user commands were never raised.
  - The PPU then waited out its 5 s flip timeout every frame.
  - This is the same failure class as `0x01325900` on 2026-11-30.
- **Note on the tools used:** `SPU_LS_WATCH` parses with base 0 (write
  `0x4000`, not `4000`) and prints `[spu-watch ...]`.
  `SPU_DUMP_OVL=analysis/spu/ovl,0x4000` up to the stall found only these
  two bodies.
- **Fix:**
  - `config/targets.json` BCUS98296 `wws_job_bodies` gains
    `["0x01297400", 5488, "0x4000"]`.
  - `GT5P_TARGET=BCUS98296 python scripts/lift_spu_jobs.py` lifted it: 421
    functions to `generated/spu_lifted/b01297400` (git-ignored) and
    regenerated `src/gen/spu_workloads_bcus98296.c`.
- **Result** (clean build, no overrides, 70 s):
  - No `drain-miss`, no `[pm-end]`, no park resync and no stall.
  - `[present-thread]` reports 301 frames per 5 s to the end of the run.
  - The file trace ends at `K/PQ`, `K/QI`, `5W/HH` (likely a screen
    waiting for input, as RPCS3's "Adjust Display Area"; not seen here).
- **Confirmed by the user (2026-12-02):** the boot reaches the "Adjust
  Display Area" screen, the same screen RPCS3 reaches after the cards.
- **Corrections:** the entries below that blamed the render thread's park
  handling and the type-2 release were following symptoms of the stranded
  job.
- **Files touched:** `config/targets.json`,
  `src/gen/spu_workloads_bcus98296.c`, `docs/LOG.md`.
- **How to test:**
  1. Run `GT5P_TARGET=BCUS98296 python scripts/lift_spu_jobs.py` (needs
     `input/EMAIN.ELF`).
  2. Build as usual and boot.
  3. Expect continuous frames past the point where it used to freeze
     (about 8 s after the garage files), and the screen RPCS3 shows next
     ("Adjust Display Area").

## 2026-12-02 — FIFO-park stall: a true deadlock; the render thread's wait is not the bug

Corrects part of the entry below.

- **Corrections:**
  - `func_00B80970` is not a park patch: it emits eight words of render
    state (methods `0x330`/`0x350`).
  - `func_00B822E0` uploads vertex-program constants (`0x1E9C` then
    `0x0B80`). The zeros it wrote at `0x414976A8` were constant data.
  - A write watch on one ring address is misleading, because the write
    head passes over it on other frames.
- **Park:** `func_00B75FEC` (context `0x016A6200`: begin `+0`, end `+4`,
  current `+8`; full callback `0x00B7F260` -> OPD at `+0xC`) writes a
  self-jump at the write head and advances. Every frame ends parked; that is
  normal.
- **Render thread's wait** (`func_00B793DC`): it locks `0x016A83B8`. If the
  pending word `0x016A8274` is set, it waits once (5 s timeout,
  `0x00B7997C`), then clears the word whether or not it was woken.
  - The pending word holds the frame's ring descriptor (`0x41495FE0` or
    `0x41D75FE0`). `0x00B7890C` sets it.
  - The handshake uses an armed byte at event `+8`: the waiter waits only
    if it is set, and the user-command path `0x00B79AD0` clears it and
    signals, all under the same mutex. A lost wakeup is not possible.
  - Each missing wake costs the full 5 s timeout, hence one frame per
    ~10 s after the stall.
- **What is missing:** the stalled frame's user commands are never raised
  (raised = delivered = 2 x presented frames). The GPU never executes that
  frame.
- **Tested:** `GCM_PARK_TIMEOUT_MS=0` (never resync). The park at io
  `0x014976A8` is held for 60 s and never patched, so this is a real
  deadlock, not a late patch. Nothing else changed.
- **Next:** what patches the park on a normal frame. The DMA range trace
  covers single transfers; the job manager also uses DMA lists (`[mfc-list]
  STALL` from the same jobs), so a list PUT from the job after the type-2
  may patch it unseen. Plan:
  - Trace list elements into the park area.
  - Dump the FIFO around the park on a normal frame and on the stalled
    one, and compare.
- **Files touched:** `docs/LOG.md`.

## 2026-12-02 — FIFO-park stall: the SPU side is fine; the render thread stops patching the park

Corrects the entry below ("an SPU job never refills the park").

- **Workload 6 is `Wws_Job/GPURingArray`** (data `0x01681C00`, maxContention
  1). All workloads share the job-manager policy module at guest
  `0x013FFE00` (12160 bytes, loaded at LS `0xA00`). SPU pc `0x9C0` is
  exitToKernel, so the lane had ended its run normally; it was not waiting.
- **Type-2 command** (job-manager code, extracted and disassembled from
  `EMAIN.ELF`):
  - `0x2508`–`0x254C` GETs 16 bytes and waits until the u16 at the target
    is 0.
  - The target word is `{u16 count, u8 workload, u8 readyInc}`, for example
    `0001 06 01` at `0x41495FD8`/`0x41D75FD8` (double-buffered). The PPU
    sets it each frame (`func_00B6243C`, tid 30).
  - Release routine `0x25A8`–`0x2634`: `getllar`/`putllc` decrement of the
    count. When it reaches 0 it calls `0x3898`, which stores `readyInc`
    into `wklReadyCount1[workload]` of the SPURS instance (`0x40100000`)
    with `getllar`/`putllc`.
  - The idle path at `0x3068`–`0x30AC` checks the queue (`0x23F0`), stores
    0 to its own ready count, then checks again. That is race-safe.
- **Traced** (`SPU_ATOM_EA` with `SPU_ATOM_FULL=2`, `PPU_WWATCH`, and
  `SPU_DMA_RANGE` with a temporary data print):
  - Each frame: the flag is read as 1, then 1, then the release
    (`0001 -> 0000`, `putllc` OK), then it is read as 0 and the type-2
    passes.
  - The last cycle before the stall completed the same way, and the queue
    at the stall is fully consumed (`head 3` after entries 1 and 2).
  - The GPURingArray SPU work is not what stops.
- **What stops:**
  - The GPU parks at io `0x014976A8` (or `0x00BB76A8`), the end of the
    previous frame's list.
  - No SPU transfer ever writes the park words. The PPU render thread
    patches them: `func_00B80970` (from `0x00B732AC`) writes the jump to
    the next block, and `func_00B75FEC` (from `0x00B76048`) resets them to
    self-jumps.
  - Before the last park, `func_00B822E0` (from `0x00B7F3A4`) wrote 0 to
    `0x414976A8` six times, then `func_00B75FEC` reset it to a self-jump,
    and no `func_00B80970` patch followed. The render thread then waits on
    `0x016A83B8` for the posted flip.
  - All user commands raised were delivered (1022 for 511 presents).
- **Ruled out:** `GCM_SUBCH1_M2MF=1`. The labels written are only
  `0x480`–`0x4B0` and `0xFF0`, all in the label window; no semaphore goes
  to main memory.
- **Next:** read `func_00B822E0`, `func_00B75FEC` and `func_00B80970` (the
  game's ring writer) to find why the last frame resets the park instead
  of patching it. Possibly ring-space accounting against the progress
  labels `0x480`–`0x4B0`, but that is a guess.
- **Files touched:** `docs/LOG.md`. The `SPU_DMA_RANGE_DATA` print in
  `spu_dma.h` was temporary and is reverted; `build\gt6.exe` is a clean
  rebuild.

## 2026-12-02 — The present stall after the garage step is the FIFO-park stall, not a skip artefact

- **Symptom** (`ec3de70`, clean defaults, `scratch/shm2.*`):
  `[stall] no present for 3000 ms after 511 presents`, then 11000 ms.
  After that, about one frame per ~10 s.
- **Same mechanism as the 2026-12-01 entry "an SPU display list never
  refills a FIFO park"**, so that was not caused by the forced skip:
  - The render thread (tid 30) waits in `0x00B79800` on
    `0x016A83B8` (5 s timeout).
  - The tick fiber (tid 32) waits on lwcond `0x4FFD4AF8`.
  - `park at io 014976A8 / 00BB76A8 unpatched for 500 ms`, then
    `FIFO resync (jump-park-timeout)`.
- **Workload 6 ("PDI", control block `0x01681C00`, command list at
  `0x01681C80` from `+0x30`):**
  - `busy=0 ready=0 lanes=1`, 513–514 dispatches.
  - Its one lane is at SPU pc `0x9C0` (lr `0x36A4`, image 1), holding a
    reservation on `0x01681C00`. That is a lost-reservation wait on the
    control line.
  - Between the 3 s and 11 s dumps the command list changed from
    `0x4148C4B0`/`0x41495FD8` to `0x41D6C4B0`/`0x41D75FD8` (the double
    buffer). The words at `+0x40` stayed `0003 0003`. So the PPU still
    writes commands to the `0x1C80` line each frame, but nothing writes
    the reserved `0x1C00` line and the ready count stays 0.
  - This is not a `cellSpurs` HLE job chain: the only HLE chain is
    "soc-job" at `0x400A6000`.
- **Ruled out:** `SPURS_READY_GATE=0` (the runtime's ready-count gate),
  which gave the same stall after 504 presents.
- **Not yet known:** which image runs at pc `0x9C0`. It is not
  `body_01325900` (loaded at LS `0x4000`). Also unknown: what that idle
  loop waits for, and who should wake it. The `POKE` log is capped at 4
  per workload, so the later kicks are not visible.
- **Next:**
  - Identify image 1 and disassemble around `0x9C0`/`0x36A4`.
  - Log every ready-count poke on workload 6 (remove the cap) around the
    last good frame.
  - Find the PPU code that writes the command list at `0x01681C80`.
- **Files touched:** `docs/LOG.md`.

## 2026-12-02 — Fixed: GT6's pager moves blocks, so flat mmapper blocks gave SQLite zero pages

- **Symptom:** the boot script reran its startup block after `game024.db`
  (save loads, `0xF044`, organizer #2), and #1's teardown deadlocked
  (entries below). RPCS3 goes on to `garage024.dat`.
- **What failed:** probes on SQLite (scratchpad `probe_sql.py`; entry hooks
  only, restored):
  - `sqlite3Prepare` is `0x00B413D8`, and its result is read at
    `0x00B41934`.
  - `SELECT ColorBegin, ColorEnd FROM AVATAR_MET WHERE ID=?` on the spec
    database (`DB0106.dat`) failed with `SQLITE_NOTADB` (26). So did 17
    opens of the online-content database (`t_news`, `t_museum`, `t_tv` ...).
  - The game's SQLite VFS (`sqlite3_io_methods` at `0x0141B6D8`; `xRead`
    `0x00B5B028`, `xFileSize` `0x00B5AC34`) serves these files from
    in-memory images in the paged region. `DB0106.dat`'s image is at
    `0x61A10000` (size 0xF50000); the online database's is at `0x619E0000`.
  - `lockBtree`'s magic check (`memcmp` at `0x00B24F90`) saw an all-zero
    page 1. That explains why no file read followed the `fstat`.
- **Cause:** the title's pager (`MpAnk`) loads a page in three steps
  (`PS3_MEMTRACE`, `PS3_PAGE_FAULT_LOG`):
  1. On the fault (for example a read at `0x61A10000` from `0x00B24060`) it
     allocates a 64 KB block and maps it at `0x6FFE0000`.
  2. It fills the block there and unmaps it.
  3. It maps the same block at the faulting page.

  With GT5's flat mode (`PS3_PAGE_FAULT=2`, `PS3_MMAPPER_SHM` unset) a
  block has no storage of its own: mapping only records an address. So the
  filled data stayed at `0x6FFE0000` and the faulting page kept its zeros.
- **Fix:** GT6 now defaults to real blocks, `PS3_MMAPPER_SHM=1` and
  `PS3_PAGE_FAULT=1`. With real blocks, unmap saves a block's contents and
  map restores them. GT5 keeps `PS3_PAGE_FAULT=2` (its notes say
  `PS3_MMAPPER_SHM=1` corrupts GT5's heap).
- **Result** (clean build, no overrides, 60 s):
  - `AVATAR_MET` loads its schema and the save loads run once.
  - `0xF044` loads once.
  - The fiber writes `garage024.dat` and the stockyard files, then reads
    `K/PQ`, `K/QI` and `5W/HH`, in RPCS3's order.
  - No second organizer in the file trace.
- **New stall:** `[stall] no present for 3000 ms after 511 presents`, then
  11000 ms. Not investigated yet.
- **Switch:** `PS3_PAGE_FAULT=2` and `PS3_MMAPPER_SHM=0` restore the old
  behaviour.
- **Corrections:**
  - The 2026-12-01 note "pager (ruled out as never delivered)" was right
    that faults arrive, but flat blocks lose the pager's page-ins.
  - The SQLite "fstat values / save-data result / free memory" checks in
    the entry below were not the cause.
- **Files touched:** `src/main.cpp` (GT6 defaults and comment),
  `docs/LOG.md`.
- **How to test:** build as usual
  (`scripts\build.cmd -DGT5P_TARGET=BCUS98296 -DGT5P_ENABLE_SPU=ON`) and
  boot. The log should show the two `AutoLoad2` lines once and then
  `Open(path='/dev_hdd1/garage024.dat'`. Before this change it showed four
  `AutoLoad2` lines and no garage file.

## 2026-12-02 — Our boot script repeats its startup block after `game024.db`; RPCS3 goes on to the garage files

Compared with RPCS3 v0.0.44-20683 logs (`scratch/rpcs3_timer1.log`,
`rpcs3_bp1..3.log`) and our `org3`/`fst*`/`sdcb1` runs.

- **Our organizer #1 is RPCS3's only organizer.**
  - Both constructor calls in our build have the same native stack
    (`00088080 000884A4 0009B4E4 ... 009B0770 ...` inside the Adhoc VM).
    So the script runs the same operation twice.
  - In both, the fiber does the same steps up to the first constructor:
    `K/KG`, `K/LH`, `K/IE`, then `cellUserInfoGetList`, `sceNpInit`,
    `K/8Q`, `Q8`, `MK` and `WD`. Then come the two `cellSaveDataAutoLoad2`
    calls (`GAME6`, `BKUP6`, callback -4), `LoadModule(0xF044)` and the
    constructor.
- **Where the runs split:**
  - Both then do trophies, grim2, specdb `DB0106.dat` (recreated, 15.3 MB),
    `userdb0101.dat` and `game024.db` (`O_CREAT|O_RDWR`, truncated to
    0x8000). Then SQLite calls `fstat` twice on `DB0106.dat` (fd 5)
    for its size. That reaches the game's file wrapper `0x00A02ECC` via
    `0x009F4660` and `0x00B5A9C0`; the caller is in SQLite's btree code
    around `0x00B24EF4`.
  - The size is the same in both (0xF4C800), and there is no read on fd 5
    afterwards.
  - **RPCS3:** two more `fstat` pairs from another call site, a 1 MB
    mmapper block mapped to IO at `0x42800000`, then `garage024.dat`,
    the stockyard files, `K/PQ` and `K/QI`.
  - **Ours:** a stat of `/dev_hdd1/grim2/cache/header/2e4cef40...` (not
    there), `K/L4`, `KZ`, `WY`, `7P` and `J4`, then the startup block again
    from `K/KG` through both save loads and `0xF044`. That gives organizer
    #2 and #1's teardown, which then deadlocks.
  - Every RPCS3 log has the save loads and `0xF044` exactly once.
  - The grim2 header stat, the K-file opens and the `game024.db` opens are
    all queued to a file-I/O worker thread (frames end at the worker loop
    `0x009F8090`). So the call stack does not show who requested them.
- **Ruled out (each tested, no change to the repeat):**
  - **Stale `dev_hdd1`:** RPCS3 empties it at every boot, ours keeps it.
    Booted with an empty `dev_hdd1`: the same repeat. The old folder was
    put back; the fresh one is kept as `gamedata/dev_hdd1.cleanrun_20261202`.
  - **AutoLoad2's return code:** ours returns `CELL_OK` for "no data" (the
    flOw compatibility mapping in `cellSaveDataAutoLoad2`); RPCS3 returns
    `CELL_SAVEDATA_ERROR_CBRESULT` (0x8002B401). Returning CBRESULT
    (temporary switch, reverted) changed nothing.
  - **Free user memory:** ours reports 0x828xxxx–0x82Fxxxx of 0xD500000
    (`PS3_MEMTRACE`), the same range as RPCS3's 0x81Bxxxx–0x8C1xxxx.
  - **`fstat` values:** layout (packed `CellFsStat`), size and mode
    (0100666) are the same. Our `st_ctime` is the Windows creation time,
    which file tunnelling keeps from the deleted file. RPCS3's values are
    not logged, so this one is not compared.
- **Earlier notes still standing:** `cellNetCtlGetInfo` (RPCS3 fails with
  NOT_CONNECTED) and `GetState` were tested before and made no difference.
- **Next:** the decision is made between the first `fstat` pair and
  RPCS3's second pair, with no syscall on the fiber in between. Find the
  code after `0x00B24EF4` / `0x00AFCC68` that chooses between the garage
  step and the grim2-header step, and what it reads.
- **Files touched:** `docs/LOG.md`. The runtime diagnostics used here
  (`FS_STAT_LOG` in `cellFs.c`) and the save-data switch were reverted;
  `build\gt6.exe` is a clean rebuild.

## 2026-12-01 — RPCS3 debugger: the second organizer is never created there

The RPCS3 debugger was driven from this session (RPCS3 v0.0.44-20683-26c0f450,
temporary per-game config with PPU decoder `Interpreter (static)`, removed
afterwards). Breakpoints were set within ~4 s of boot, before the title's
main thread ran.

- **Run 1:** breakpoints at `0x003E4FB4` (wait entry), `0x003FC600`
  (renderer unload) and `0x0019F24C` (organizer destructor). None was hit
  from boot through the cards to "Adjust Display Area" (~55 s). On Stop, the
  title's exit path hit `0x003FC600` on `main_thread` with `this` =
  `0x4FE0E000`, the same renderer address as ours. So the breakpoints work.
- **Run 2:** breakpoints at `0x0019E01C` (organizer constructor) and
  `0x000AC634` (script-wrapper destructor). The constructor hit once, on PPU
  `0x1000027` (the fiber's thread, sp `0x425BCCB0`), `this` = `0x42644000`,
  the same address as our organizer #1. Nothing else was hit afterwards; the
  boot went on past `game024.db`.
- **Conclusion:** in RPCS3 the boot script creates only organizer #1.
  It never creates #2, never frees #1's wrapper, and never runs #1's
  teardown during the cards. Ours creates #2 about 1.7 s after #1, and
  #1's teardown then deadlocks in `func_003E4F68`. The question is no longer
  why the wait passes in RPCS3. It is why our boot script takes the branch
  that creates a second organizer.
- **Corrections to earlier entries:**
  - "RPCS3 runs the renderer unload but its wait never sleeps" and "RPCS3
    runs the unload's 2 ms loop (23.26 s) before `game024.db`" were
    inferred from timer activity. They are wrong: RPCS3 never runs that
    unload during boot. The 2 ms sleeps came from some other caller.
- **How `func_003E4F68` works (from the code):**
  - On a call with `+0x898` == 0, it stores target = `func_003E7958(this,
    -1)`. On the exit path this was counter + 10 (`r0` = `0x217F`,
    `r3` = `0x2189` at `0x003E4FDC`).
  - It then blocks only if its second argument is nonzero.
  - With `+0x898` already set, it only compares the counter with the target
    and returns 0 if the counter is not there yet.
  - Its two callers are `0x0019DF84` (exit path) and `0x003FC640` (unload).
    Both pass 1.
- **RPCS3 issue seen:** pressing Stop while a thread is paused at a
  breakpoint triggers a fatal "Verification failed" in
  `breakpoint_handler::RemoveBreakpoint`; RPCS3 then has to be killed.
- **Next:** find what in the boot script leads to the second organizer:
  the script calls made between #1's creation and #2's in our run, and the
  first result that differs from RPCS3.
- **Files touched:** `docs/LOG.md`.

## 2026-11-30 — New README banner

- **What:** the upstream PT5 banner was removed and replaced with the
  project's own banner (AI-generated by the user from an original prompt:
  silver/red "Project Slipstream" wordmark over a dark forest race track).
- **How:** the 1983x793, 1.7 MB source was resized to 1280x512 PNG
  (807 KB) and saved as `assets/banner.png`, the name the game-file check
  already allows up to 1 MB. Added to the top of `README.md`.
- **Files touched:** `assets/banner.png`, `README.md`, `docs/LOG.md`.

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

## 2026-12-01 — Teardown wait: two leads closed, one order difference to RPCS3

- **The other two waits in `func_003E52CC`:** `func_003E31DC` (target at
  `+0x888`, gated by byte `+0x880`) and `func_003E4BE4` (target at
  `+0x890`, gated by `func_003E7F08(this)`) have the same "counter + 10,
  sleep 10 ms" loop (`0x003E32A0`, `0x003E4CD8`). Ours never sleeps in
  them, so their gates skip them. `func_003E4F68` (`+0x898`) has no gate.
- **"Shared" counter block (closed):** the renderer's `+0x18` is a shared
  pointer to a 0x1070-byte block, allocated and assigned only in the
  renderer constructor `func_003FCCCC` (`0x003FCD60`, `0x00D24BCC`; no
  other caller in `0x3D0000`-`0x420000`). Old and new renderers showing the
  same block (`0x425D4000`) in the skipped-wait run was heap reuse after
  the early free, not sharing.
- **Order difference:** RPCS3 runs the unload's 2 ms loop (23.26 s)
  **before** the fiber opens `/dev_hdd1/game024.db` (23.35 s). Ours opens
  and rewrites `game024.db` first, then the old organizer's destructor runs
  and the wait blocks (`stamp1`, `nb1`). So in RPCS3 the first swap's
  teardown comes earlier relative to the fiber's file work.
- **Files touched:** `docs/LOG.md`.

## 2026-12-01 — The stall after the skipped wait: an SPU display list never refills a FIFO park

Only seen with the teardown wait skipped (`GT6_FENCE_NB`, scratch probe),
so it may be a side effect of that skip; no change made.

- **Symptom:** ~8 s after the last organizer swap, `[stall] no present for
  3000 ms`; afterwards one frame per ~10 s.
- **Render thread (tid 30):** in the frame step at `0x007FAC90` ->
  `func_00B793DC`, waiting (5 s timeout, `0x4C4B40` us) on the lv2
  mutex/cond `0x016A83B8` while the posted flip `*(u32*)0x016A8274` is
  set. `func_00B788FC` (via OPD `0x014E4800`) posts the flip and resets the
  flip status. The wake comes from the title's **user-command handler**
  `0x00B7BA80` (OPD `0x014E4858`, registered with
  `cellGcmSetUserHandler` at `0x00B7B98C`): cause 0 signals `0x016A83B8`
  through `0x00B79AD0` (`sys_cond_signal_all` if a waiter flag is set);
  cause 1 runs a callback queued on the posted flip.
- **Tick thread (tid 32):** `func_007FAFB0` will not start tick N+1 until
  the frame count at `this+0x198` reaches it; it waits on lwcond
  `0x4FFD4AE0` (`this+0x38`), so it stalls with the render thread.
- **Why no user command:** `[cellGcmSys] park at io 00BB76A8 / 014976A8
  unpatched for 500 ms: following put`, then `FIFO resync
  (jump-park-timeout)`. The GPU parks at a jump waiting for an SPU display
  list block. The block is never written, the resync skips the list with
  its user command, and the user-command count stays frozen (2936).
- **Tried `GCM_PARK_TIMEOUT_MS=3000`** (GT5 Phase 23's setting): the park
  just holds to 2985 ms, then resyncs the same way. The block is not late;
  it is never produced.
- **SPU side at the stall:** workload 6 (job queue `0x01681C80`) is idle,
  `busy=0 ready=0`, with entries left in its queue (`0000000241495FD8`,
  `005000014148C440`). `0x41495FD8` is in the same area as the park
  (`ea 0x414976A8`). So the display-list job chain is not kicked for the
  next frame. Workload 1 is busy (5 lanes, 2 dispatches, long-running).
- **Audio:** `cellAudio` reports NaN input (`input_nan=768`) from the
  same point; not looked at.
- **Next:** settle the teardown wait first. If the stall still shows
  without the skip, trace who kicks workload 6 (its ready count) after the
  last swap.
- **Files touched:** `docs/LOG.md` (probes in `generated/`, restored).

## 2026-12-01 — Failed: reading the wait's values in RPCS3 through a game patch

- **Idea:** an RPCS3 patch on `func_003E4F68` (`0x003E4FE0`-`0x003E4FF4`:
  `nop` the first check, then each pass sleeps `0x4000 + (counter -
  target)` us), so the `sys_timer` trace would show the values with no
  debugger. Encodings checked with capstone against `EMAIN.ELF`.
- **Result:** RPCS3 v0.0.44 (`--no-gui`) loaded `patches/imported_patch.yml`
  and `config/patch_config.yml` (it reported a format error when the title
  was `All` and the serial was not), but applied nothing. A control patch
  (`0x003FF5E0`, the unload's 2 ms sleep `0x7D0` -> `0x7D1`) did not show
  either. Tried title/serial/version as `All`, then as the game's own title,
  `BCUS98296`, `01.00` (`APP_VER=01.00` in the log). No "applied" line, no
  error. Cause not found; dropped.
- **Unchanged result across the four extra runs:** `9qstY` again shows only
  the 2 ms unload loop (8-14 passes) and the 16 ms loop (34-42 passes),
  never `usleep(10000)`.
- **Cleanup:** the patch file, the patch config and the per-game config were
  removed; `RPCS3.log` holds the last run.
- **Files touched:** `docs/LOG.md`.

## 2026-12-01 — RPCS3 runs the renderer unload but its wait never sleeps

- **How measured:** RPCS3 v0.0.44-20683-26c0f450, LLVM PPU, a temporary
  per-game config (`custom_configs/config_BCUS98296.yml`, `Log:` with
  `sys_timer: Trace`, `sys_mmapper: Trace`; removed afterwards), booted with
  `--no-gui` for 45 s (about 20 s of that is the PPU compile). Log copy:
  `scratch/rpcs3_timer1.log` (not committed).
- **RPCS3, tick thread `9qstY`, game timeline:** 14 x `usleep(2000)` at
  23.257-23.286 s, `game024.db` at 23.36 s, `garage024.dat` at 23.65 s,
  34 x `usleep(16000)` at 23.79-24.33 s, then the boot moves on. **No
  `usleep(10000)` from any thread in the whole run.**
- **Where those sleeps are:** the only `li r3,0x7D0` sleep loops near the
  renderer are `0x003FF5C0` (sleep 2 ms while a renderer job's slot `+0x50`
  reports busy; quits on `0x0164AB90`), called only from `0x003FC704`.
  That is inside the renderer unload `func_003FC600`, straight-line after
  its call to the teardown wait (`0x003FC640` -> `0x003E52CC` ->
  `func_003E4F68`). The 16 ms loop is likely `0x001A60DC` (organizer code,
  waits on `+0x84` against a tick deadline) (assumption: not tied by
  address, RPCS3's trace only shows the syscall wrapper).
- **Ours, same probe on the wrapper `0x00A3088C`, tid 32:** the first and only
  sleep is the wait's `usleep(10000)` (lr `0x003E4FFC`, tick `0x18`, frame
  `0x85`); the 2 ms unload loop is never reached.
- **So:** in RPCS3 the unload runs and the wait returns on its first check
  without sleeping. As read, that check (`*(renderer+0x18)+0 >= stamp + 10`,
  target from the same counter a few instructions earlier) cannot pass, and
  `+0x898` is zeroed in the constructor (`0x003FD1F4`) and after each
  successful wait (`0x003E527C`). The stamp is the frame number
  (`0x007D43F4` reads `0x0159C948`). Some piece of this is still wrong.
  The next check is the values at `0x003E4FD4`-`0x003E4FE0` in RPCS3:
  `r3` (target), `r9` (block), `*(u64*)r9`.
- **Files touched:** `docs/LOG.md`. The RPCS3 config was removed; the
  sleep probe was in `generated/`, restored.

## 2026-12-01 — The teardown wait is the only gate; a non-blocking test boots through ~11 organizer swaps

- **Pager (ruled out as "never delivered"):** our runtime does deliver the
  title's paged-region faults (`PS3_PAGE_FAULT=2`, on for GT6): notification
  for `0x60000000` and `0x30000000`, ~16 faults early in boot on tid 1. The
  difference to RPCS3 is that our flat blocks stay committed after the pager
  pages them out, so later touches never fault again. Not tied to the stall.
- **Who advances the waited counter** (entry probes, scratchpad
  `probe_stamp.py`): `func_003F1444` (called only from slot 20) stamps
  `*(renderer+0x18)+0` with the frame clock, tid 30, once a frame. For the
  first organizer: renderer `0x4FE0E000`, block `0x4FE0C000`; stamps stop at
  `0x85` when the organizer detaches, and the wait (`func_003E4F68`,
  entered at frame `0x8A`) needs a stamp of at least `0x8F`. Nothing else
  writes the block (earlier `GT5P_WRITEWATCH` / `SPU_PUTWATCH` runs).
- **The wait has no polling mode:** all callers (`0x003FC640`, `0x0019DF84`)
  pass `r4 = 1`. The only other exit, byte `0x0164AB90`, is set by the
  title's exit request (`func_00A13804`), not by any transition.
- **Detach timing:** slot 4 detaches once deadline `+0x68` (tick + 1) is at
  or below `*(u64*)0x0164AC60`. That value follows the tick through the
  render step's pipeline (`+0x38 -> +0x70 -> +0x40 -> +0x48 -> +0x60`,
  `0x00A155F0`, `0x00A155D4`, `0x00A15584`, `0x00A15618`, all in
  `func_007FA9A4`), so detach lands 2-3 frames after the deadline tick.
  As read, the destructor's order (close, 2 ticks + 5 frames, unload, wait)
  would deadlock on hardware too. Some piece of that reading is wrong, and
  only an RPCS3 run can show which.
- **`+0xA88`** (the destructor's gate for the close/unload chain) is a
  pointer to a 0x60-byte sub-object built in `func_0019C150`, not a flag.
- **Diagnostic, not a fix (`GT6_FENCE_NB`, a scratch probe setting `r4 = 0`
  on the wait's entry):** the boot gets through ~11 organizer swaps, one
  every ~0x4F frames (CTOR new + DTOR old on the same tick each time). It
  then settles on organizer `0x427C1550`, which keeps drawing. From the
  fourth swap on, old and new renderers share counter block `0x425D4000`.
  About 12 s later, presents stop for 3 s (`[stall] no present for 3000 ms
  after 1422 presents`), and cellAudio reports NaN input (`input_nan=768`).
  That later stall is not looked at yet.
- **RPCS3:** updated to v0.0.44-20683-26c0f450; no game run since, so no
  breakpoint results yet.
- **Files touched:** `docs/LOG.md` (probes were in `generated/`, restored).

## 2026-12-01 — Organizer teardown: ownership checked, script sniffing dropped, pager difference noted

- **Ownership:** the script wrapper (0x58 bytes, built by `0x00088030`)
  holds the organizer handle at `+0x18` with a static deleter at `+0x1C`
  (`0x016AABBC`); its destructor (`0x000AC634`) calls the deleter directly.
  No shared count, so a lost reference in our runtime cannot be what destroys
  organizer #1 early: replacing the script's value does.
- **Script sniffing (dropped):** an entry probe that followed pointers from
  the VM frames to readable strings found only
  `pdiext::MSystemConfiguration::GetOSDUserId`, and its reads committed guest
  pages the title pages itself (`[GT5P] faulted in guest page ...`), changing
  the boot (no second organizer within 20 s). Too intrusive; removed.
- **Pager difference (open):** in RPCS3 the fiber faults in the title's paged
  region during the swap window (`0x6FF4FFF8` and below, store `0x00A458D8`
  in the heap code, the fault-handler thread MpAnk maps and unmaps a 64 KB
  page each time; 138 faults in the run). Ours delivers none to the title's
  pager in this window; heap blocks land at `0x4xxxxxxx` (organizer #2 at
  `0x428E6000`). Not yet tied to the stall.
- **Waiting on:** RPCS3 debugger hits at `0x0019F24C`, `0x007DFEE8`,
  `0x00801F08`, `0x003E4F68` with `0x0164AC38` / `0x0159C948` at each.
- **Files touched:** `docs/LOG.md`.

## 2026-12-01 — The stall is the old organizer's teardown fence, not slow CPU work

- **New diagnostic:** `CELL_FIBER_PROF_SEQ=1` (with `CELL_FIBER_PROF=2`): the
  stuck pass is ~60 ms in the "wait N frames" helper `0x00A159B8`, then the
  10-frame wait `0x003E4F68` for ever. The slow passes are not the cause.
- **What the fiber is doing** (entry probes with 26-frame stacks): the boot
  script (Adhoc VM, on the fiber) creates `GTFramework::Organizer::Impl`
  #1 (`0x42644000`, ctor `0x0019E01C`, `initialize` `0x0008D1E0`, started by
  slot 7 `0x00801E1C`) at frame 0x18. About 1.7 s later the same script
  creates #2 (`0x428E6000`); in the same millisecond the old script wrapper
  (0x58 bytes, dtor `0x000AC634`) is freed and #1's destructor (`0x0019F24C`)
  runs on the fiber: close request (slot 8 sets `+0x65`), "wait two frames"
  (two next-tick waits plus 5 render frames), then unload `0x0019ADC8` ->
  `0x003FC600` -> fence: wait until the renderer stamp at `0x4FE0C000` (written
  only by #1's slot 20, `0x003F1444`) is 10 frames past. #2 is never started
  before this, so nothing else stamps.
- **Why it never ends:** the tick after the close request calls slot 0
  (`0x00801F08`, deadline = tick + 1); tid 30 detaches #1 about two frames
  after tid 32 reaches it (`0x00801F44`), i.e. before the fence starts.
  Checked and ruled out: tid 32 ticks at 60 Hz when idle (16 ms; long gaps are
  fiber passes); tid 30's step takes the normal snapshot path (resolution
  byte `0x016A7EA8` = 2); the RunFibers wrapper `0x00A2FAD0` clears every
  fiber's wait flag once per tick, so each next-frame wait costs a tick; the
  wait's early exit (`0x0164AB90`) is the quit request; RSX label writes do not
  reach the stamp block. As read, the same order would deadlock a console,
  yet RPCS3 gets from `game024.db` (52.06) to the garage files (52.34, only
  reached after the fence) in 0.3 s. One observation here must differ from
  hardware; not found statically.
- **Failed attempts (reverted):** offline `cellNetCtlGetInfo` returning
  `NOT_CONNECTED` (as RPCS3 does), and `cellNetCtlGetState` returning OK +
  Disconnected: the second organizer and the stall are unchanged.
- **RPCS3 notes (v0.0.43-20680):** libfiber runs LLE there; tid 32 takes
  many page faults in the title's paged memory (`0x6FFxFFF8`, store at
  `0x00A458D8`) during this window.
- **Next:** ground truth from RPCS3's debugger: whether `0x0019F24C`,
  `0x00801F08`, `0x003E4F68` are hit during the cards and in which order, and
  `0x0164AC38` (tick) / `0x0159C948` (frame) at those points.
- **Files touched:** runtime `libs/spurs/cellFiberPpuSched.c` (diagnostic, via
  the main patch and `patches/incremental/fiber-prof-seq.patch`),
  `patches/incremental/README.md`, `docs/LOG.md`.

## 2026-12-01 — HDD cache fixed (truncate sharing); fiber passes are game CPU work

Decision (user: "whatever is best long term"): no card-lifetime workaround;
fix why tid 32's tick is slow.

- **RPCS3 cache timing:** 30-650 ms per cache entry there too, but only 15
  entries in its whole run; ours built dozens per boot. Our cache folder
  had 47 entries, every `.fdupi` 0 bytes and dated from the first boot.
- **RPCS3 sequence per entry:** open `.fdupi` (create, read/write),
  allocate/truncate to size, write the data (~105 ms), close, unlink the
  `.fdupm`, `utime`, **rename `.fdupi` to the final name**. Ours: open,
  `AllocateFileAreaWithoutZeroFill` (implemented as `cellFsTruncate`),
  close at once; no unlink, utime or rename.
- **Cause:** `cellFsTruncate` opened the host file with share mode 0
  (exclusive). The game holds the `.fdupi` open through `cellFsOpen`, so
  `CreateFileA` failed with a sharing violation and the call returned
  `CELL_ENOENT`; the game abandoned the entry, every entry, every boot.
- **Fix (runtime, `libs/filesystem/cellFs.c`):** open with
  `FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE`, check
  `SetFilePointerEx`/`SetEndOfFile`, log host failures, return `CELL_EIO`
  for failures other than not-found.
- **Result:** first boot after the fix: 0 truncate errors, **44 entries
  completed and renamed into place**; the data files are the volume map's
  256-byte records pointing into `GT.VOL` (`[volmap] install: ... 4M.fdupi
  -> [0x80800, +0x10DB0)`, the existing GT5 install design). Second boot: 0
  new entries. **The hang is unchanged:** passes still ~130 ms mean (max
  0.84 s) and the fiber still ends in the 10-step wait.
- **Where the time is now:** `CELL_FIBER_PROF=2` (new: walk past the
  syscall wrappers `0x00A2F000`-`0x00A50000` to the first caller) puts most
  samples in the `0x00979xxx` module, calling `0x00A4BBD8` (`memalign` on
  the game heap `0x01675320`) and `0x00A4AE20` (`free` on it), plus
  `0x00A0329C`/`0x00A03350` and the event wait `0x00A21CF8`.
  `PS3_LWMUTEX_TRACE=1` (existing): the fiber blocked on the heap lock only
  ~8 times in 14 s; long holds (100-315 ms) were by tid 4 (`0x01642810`) and
  tid 30 (`0x016A8470`). So the passes are mostly CPU work in game code,
  not lock waiting.
- **Next:** what `0x00979xxx` does per pass (and whether a runtime service
  it uses, such as the heap's `0x00A48730`, is pathologically slow in lifted
  form); compare with the per-frame pace RPCS3 achieves.
- **Files touched:** runtime `libs/filesystem/cellFs.c`,
  `libs/spurs/cellFiberPpuSched.c` (via the main patch and
  `patches/incremental/truncate-shared-fiber-prof-callers.patch`),
  `patches/incremental/README.md`, `docs/LOG.md`.

## 2026-12-01 — Experiment: a longer card life gets past the cards

- **What the user saw in RPCS3:** the publisher cards go away after a while,
  then the game shows its screen-size setup menu.
- **Experiment (not a fix):** an entry probe replaced `func_00A15570` (the
  card deadline: tid 32's tick + 1; only caller is the card's finish at
  `0x00801F28`) with tick + 1 + `GT6_CARD_EXTRA`.
  - `GT6_CARD_EXTRA=30`: the cards cycle (finish called 4 times) and boot
    moves on, but after ~9 s the game calls `abort()` from `0x00BA2470`
    (chain from the tick step through a broadcast into the card's update,
    `0x001ACFA0` -> `0x001AB678` -> `0x001AB594` -> `0x00252F60`) and exits
    with code 1: a card kept alive too long touches what the fiber has
    since torn down. Artefact of the experiment.
  - `GT6_CARD_EXTRA=12`: **11 cards** cycle, the garage files are created
    (`/dev_hdd1/garage024.dat`, `garage_pad_stockyard024.dat`,
    `garage_stockyard024.dat`, as in RPCS3), no abort, and the screen shows
    the game's **health warning** with its loading indicator from ~30 s;
    still on it at 90 s.
- **So:** the stall is the race between the card's deadline (tid 32's tick
  + 1) and the fiber's 10-step wait on the card's counter. With tid 32
  ticking ~3/s (each tick holds the fiber for ~100+ ms) the card goes
  before the fiber's wait completes. A real fix has to make tid 32 tick at
  the intended rate (shorter fiber passes) or otherwise preserve the
  ordering; the probe was removed and the build restored.
- **Next:** decide the approach; then the warning screen, which may be the
  same race.

## 2026-12-01 — RPCS3 comparison: same sequence up to game024.db

- **Reference run:** RPCS3 **v0.0.43-20680-46be76f7 Alpha (master)**, the
  user's own install (`D:\Games\RPCS3`), firmware installed by the user, the
  same disc extracted from the ISO with 7-Zip into
  `D:\Games\RPCS3\games\BCUS98296` (14.36 GiB; `EMAIN.SELF` 8,843,160 B,
  `GT.VOL` 15,407,310,848 B, matching `docs/TARGET.md`). Log copied to the
  git-ignored `scratch\rpcs3_gt6.log` (read with full sharing while RPCS3
  still held it open). RPCS3 runs `cellMusicUtility` through its own HLE
  (`cellMusic TODO: cellMusicInitialize2`).
- **RPCS3 order after the save load (all within 1.6 s):**
  15:50.41 `cellSaveDataAutoLoad2("BCJS37016-GAME6")` fails with
  `CELL_SAVEDATA_ERROR_CBRESULT` (no save; **no `BKUP6` attempt**);
  15:50.61 trophies (`sceNpTrophyInit`, `CreateContext`, `RegisterContext`);
  15:50.78 net socket/bind, `cellNetCtlGetInfo` (not connected);
  15:51.96 `cellMusicInitialize2`, `SetVolume2`, `GetPlaybackStatus2`;
  15:52.06 `/dev_hdd1/game024.db` created and `ftruncate` to 0x8000;
  15:52.34 `/dev_hdd1/garage024.dat`, garage stockyard files, ... The
  `PDIPFS` HDD cache keeps being built in the background until 20:25.
- **Ours (with the music HLE):** the same calls in the same order (trophies,
  net, music initialise and volume, `game024.db` recreated and truncated to
  32 KB), then more cache entries, then the fiber's 10-tick wait; the garage
  files are never created.
- **Ruled out:** `cellSysmoduleIsLoaded(0x38)` repeated thousands of times
  in ours is normal (RPCS3: 16,778 calls from thread `ZBm9Y`).
- **Tried and reverted:** RPCS3 returns `CELL_SAVEDATA_ERROR_CBRESULT` for
  every save callback error, upstream returns `..._NODATA` for
  `CBRESULT_ERR_NODATA`. A switch returning `CBRESULT` (GT6 default) did not
  stop the game trying `BKUP6`, so the difference comes from what the
  callback itself reports, not our return code. Reverted; not kept.
- **Also seen in RPCS3:** tid `9qstY` (the fiber host) page-faults into an
  on-demand stack area that the game's pager thread `MpAnk` maps 64 KB at a
  time (`sys_mmapper_*` + `sys_ppu_thread_recover_page_fault`).
- **Next:** the user's on-screen observation of how long the card stays in
  RPCS3 and what follows; then compare the stretch between `game024.db` and
  `garage024.dat`, where ours goes into the 10-tick wait.

## 2026-12-01 — Fiber passes are file I/O; the card/fiber order is not yet explained

- **Profile before the hang** (`CELL_FIBER_PROF_MS=500`, new: report
  interval): no single hotspot. Top sites: `0x00A42DFC` / `0x00A42D4C`
  (`sys_lwmutex_lock` / unlock returns), `0x00A4309C` (`sys_lwcond_wait`),
  `0x00A3E628` (`cellFsWrite`), `0x00A3E65C` (`cellFsRead`), `0x00A3FF20`
  (`cellFsFsync`), `0x00A42EF8` / `0x00A42F74` (lwmutex create / destroy):
  the fiber's passes are its HDD-cache work.
- **Change (runtime, `libs/filesystem/cellFs.c`):** `cellFsFsync` now only
  `fflush`es; the disk commit (`_commit`) is opt-in with
  `PS3_FS_FSYNC_COMMIT=1`. Fsync drops out of the top sites; passes still
  reach ~0.9 s and the hang is unchanged.
- **Order** (`CELL_FIBER_TRACE=1`, which now prints the fiber's guest stack
  at each park, plus probes on finish, the wait and tid 32's tick):
  `park` (yield 1 of `func_007D44E8`, "wait two frames": two calls to the
  fiber yield `0x007DC184`, from `0x0019F2E4` after the fiber registered the
  card with `0x007DFEE8`), `TICK 0x1B`, **`FINISH`** (dl `0x1C`), `run`,
  `park` (yield 2, lr `0x007D44FC`), `TICK 0x1C`, `run`, **`WAIT`** with
  `+0x38 = dl = 0x1C`: the card is already due to detach.
- **Open question:** worked through the same order for hardware, the model
  (card alive only until tid 32's tick reaches the deadline; counter moved
  only by the card's slot 20) predicts the same hang there, so one of those
  assumptions is wrong (another updater of the counter at
  `*(0x4FE0E000+0x18)`, or a different expiry cadence). Not resolved.
- **Next:** list every caller path to `func_003F1444` and every writer of
  the deadline/clock fields over a full boot; consider comparing this
  sequence under RPCS3 (version to be noted) if available.
- **Files touched:** runtime `libs/filesystem/cellFs.c`,
  `libs/spurs/cellFiberPpuSched.c` (diagnostics), via
  `patches/ps3recomp-5244db9-local.patch` and
  `patches/incremental/fsync-no-commit-fiber-diag.patch`;
  `patches/incremental/README.md`, `docs/LOG.md`.

## 2026-12-01 — cellMusicInitialize2 cost 3 s per fiber pass; HLE added

- **Profiler** (new, runtime): `CELL_FIBER_PROF=1` times each `RunFibers`
  switch-in and samples the running fiber's `lr` every 1 ms (lifted code
  sets `ctx->lr` before each call), printing pass stats and the top 15 call
  sites every 5 s. First 5 s of a boot: **6 passes, 4.95 s in the fiber,
  mean 825 ms, max 3.69 s**; 2,737 of 4,319 samples at lr `0x00889148`.
- **Cause:** `0x00889144` is `sys_timer_usleep(2000)` in a poll loop
  (`func_008890A4(obj, idx, timeout, ...)`) waiting for `obj+0x30+4*idx` to
  leave `-1`. Probe: obj `0x4FFE2068`, idx 1, **timeout 3,000,000 us**,
  called from `0x008898CC`, right after
  `cellMusicInitialize2(0, 0xFA, callback OPD 0x014D54C0, userdata)` at
  `0x008898A4`. The callback (adapter `0x00888A98` -> `func_00888A18`)
  posts event `r3` into slot `r3` and its parameter into `+0x50`; the game
  waits for event 1 (initialize result). `cellMusicInitialize2` (NID
  `0xBE50B11E`) was one of the unresolved imports: no callback, so each
  attempt held tid 32 for the full 3 s. `GT5P_WRITEWATCH=4FFE2098` saw only
  the slot being reset to `-1` (`0x00888AD8`), never posted.
- **Fix (runtime):** `libs/misc/cellMusicUtility2.c`: `Initialize2`,
  `Finalize2`, `SetVolume2`, `SetPlaybackCommand2`, `SetSelectionContext2`
  call the title's callback synchronously with their result event and
  `CELL_OK`; `GetPlaybackStatus2` reports stopped. Event numbers are from
  memory of the SDK (1 init, 2 finalize, 4 playback command, 5 volume,
  6 selection context), consistent with GT6 waiting on slot 1 after
  `Initialize2`. `CELL_MUSIC_HLE=0` turns it off. Two GT6 music NIDs stay
  unnamed and unregistered (`0x8793EF97`, `0xAD04CDDD`).
- **Result:** `[cellMusic2] Initialize2 -> callback ... event 1`, then
  `SetVolume2 ... event 5`. First 5 s: **17 passes, 2.1 s in the fiber,
  mean 126 ms, max 0.91 s** (was 6 passes, max 3.7 s). **Still stuck:** the
  fiber again reaches the 10-tick wait (`0x003E4FFC`) and stays there; the
  opening card is still shown at 90 s. Passes still average ~126 ms (a
  60 Hz tick needs ~16 ms); before the wait the samples spread over lwmutex
  and lwcond calls (`0x00A4309C`, `0x00A42DFC`, `0x00A42D4C`) and others.
- **Next:** profile the passes before the wait only (or with a finer
  breakdown) to find the remaining slow calls; check whether the finish and
  the wait still race.
- **Files touched:** runtime `libs/misc/cellMusicUtility2.c`,
  `runtime/ppu/ppu_sysprx.cpp`, `libs/spurs/cellFiberPpuSched.c` (via
  `patches/ps3recomp-5244db9-local.patch` and
  `patches/incremental/music2-hle-fiber-prof.patch`),
  `patches/incremental/README.md`, `docs/LOG.md`.

## 2026-12-01 — The card is finished by tid 32's tick; that tick runs ~3/s

- **Clock block** at `0x0164AC00` (from the code): `+0x38` is tid 32's tick
  counter (`0x00A15550`, only caller `0x007FB120` in `func_007FB090`). The
  tick step (tid 30) moves it along per step: `0x00A15584` (`+0x48 = +0x40`),
  `0x00A155F0` (`+0x70 = +0x38`), the broadcast with the card's expiry check
  (`0x007FABD8`), `0x00A155D4` (`+0x40 = +0x70`), `0x00A15618`
  (`+0x60 = +0x48`).
- **The card's "finish"** is `0x00801F08`: if its deadline (`+0x68`) is
  unset, deadline = `+0x38 + 1` (`0x00A15570`). The expiry check (slot 4,
  `0x00801F44`) keeps it while deadline > `+0x40`, does nothing while
  `+0x60` < deadline <= `+0x40`, and detaches it once deadline <= `+0x60`:
  i.e. about two steps after tid 32's tick reaches the deadline.
- **Probes** (finish, tid 32's tick increment, the fiber's wait):
  `finish` is called on **tid 32 by its own tick loop**, not by the fiber
  (stack `007DFFA4 007DFFA4 007DF5A8 007FB148 007FB26C`: a broadcast after the
  tick increment), with `+0x38 = 0x28` -> deadline `0x29`. The next tick
  makes `+0x38 = 0x29`; the fiber's 10-step wait (`func_003E4F68`) starts
  94 ms after `finish`, when `+0x40 = +0x60 = 0x29`: the card has already
  been told to go and detaches, so the fiber's counter stops for good.
- **The anomaly:** tid 32's tick counter went `0x18` -> `0x28` in ~5.1 s,
  **about 3 ticks a second**, not once a frame. Each tick spends ~300 ms in
  `RunFibers` running the fiber. With a 60 Hz tick the fiber would very
  likely start its wait well inside the card's remaining life (assumption,
  not shown).
- **Next:** measure where the fiber spends each ~300 ms pass (file reads,
  the HDD cache writes, a sleep or poll loop, a slow HLE call) and why it
  does not yield sooner.

## 2026-11-30 — The counter's owner expires before the fiber starts waiting on it

- **Whose counter:** `func_001AF770` is the tail of `func_001AF714` (real
  entry; OPD `0x0149D0F8`), **slot 20** (`+0x50`) of the vtable at
  `0x0142C198` (typeinfo `0x0142C220`; slot 14 is `func_001AC230`). Probe:
  called on object `0x42644000` by tid 30, ~60/s, for a few seconds, then
  never. fncount: the step's broadcast `func_007FA608` stays at ~60/s while
  this object's slot 14 and slot 20 stop.
- **List dump** (probe on `func_007FA608`, every 2 s): list `0x016B2590`
  holds `0x42644000` (vt `0x0142C198`) and `0x4FFD8E88` (vt `0x01470638`);
  between ~6 and ~8 s `0x42644000` drops out for good.
- **Who removes it:** `GT5P_WRITEWATCH=016B2590,2000` caught tid 30 changing
  the list head from node `0x4264404C` (embedded at `obj+0x4C`) to
  `0x4FFD8ED4`, lr `0x00A18A64` (in `func_00A18A28(list,node)`, the locked
  list remove). Entry probe on it, filtered to this list: stack
  `007DFA80 007DFD80 007DFE8C 00801FE4 007E0050 007E0050 007F9504 007FABDC
  007FAF08`: the tick step calls `func_007F938C` -> a broadcast -> the
  object's **slot 4** (`0x00801F44`) -> `0x007DFE5C` (detach) ->
  `0x007DFA68` -> remove. (The stack walk needs the back chain's low word,
  `sp+4`, since `stdu` stores 64 bits.)
- **Why:** slot 4 is an expiry check: deadline `*(u64*)(this+0x68)` against
  the game's own clocks (`0x00A155B0` -> `*(u64*)0x0164AC40`, `0x00A155A0`
  -> `*(u64*)0x0164AC60`); once past, it detaches the object; before, it
  calls slot 13 (`+0x34`). So the object has a lifetime of about 6 s
  (presumably the opening card's display time) and expires by design.
- **So:** the fiber starts its "counter + 10" wait (`func_003E4F68`, counter
  `0x178` ~ 6.3 s of frames) just as that object expires, and the counter is
  never updated again. On hardware the fiber presumably reaches that wait
  while the object is alive. The deadline uses the game's frame clock, not a
  host timer, so the likely cause is the fiber's own work running late here
  (it runs once per frame from tid 32's update), not a fast clock. Not yet
  established.
- **Next:** time the fiber's progress (when it starts the wait vs. the
  object's deadline at `+0x68` and the clock values), see what the fiber did
  before the wait and whether one step there is slow (file reads, the HDD
  cache, a 10 ms sleep elsewhere).
- Tools: entry probes and stack walks on lifted functions (scratchpad
  `probe_entry.py`), `GT5P_WRITEWATCH` on a list head.

## 2026-11-30 — The fiber sleeps on a frame counter that stops being updated

- **The fiber's new wait** is `func_003E4F68`: target = `*(u64*)*(this+0x18)
  + 10` (`func_003E7958(this,-1)`), then `while (counter < target) { if
  (byte 0x0164AB90) break; sys_timer_usleep(10000) }` (`0x00A3088C` is
  `sc 0x8D`). It sleeps, it does not yield the fiber. Probe: entered once,
  `this=0x4FE0E000`, counter at `0x4FE0C000` = `0x178`, so it waits for
  `0x182`.
- **Call counts** (fncount, 60 s): tick step `func_007FA9A4` (tid 30) ~60/s
  throughout; tick-thread loop `func_007FB090`, the `RunFibers` wrapper
  `0x00A2FAD0` (from `0x00567D7C`) and the wait: **once each**. So tid 32
  (the fiber host) is held inside `RunFibers` by the fiber's sleep loop.
- **Who updates the counter:** new diagnostic `GT5P_WRITEWATCH=<hex ea>[,ms]`
  (`src/main.cpp`, off by default: read-only guard page + vectored handler
  + single-step, logs guest thread, guest lr, host rip and the new value).
  Armed at 3 s: writes `0x92 -> 0x93 -> ...` by **tid 30**, lr `0x003F1658`.
  Armed at 15 s: value `0x16D`, **no writes**. The store is at the end of
  `func_003F1444` (`bl 0x007D43F4; std r3,0(r31)`: the counter is set to a
  frame/tick number on every path), called only from `func_001AF770`
  (a large per-frame update), which is reached from the broadcast loop at
  `0x007DFFF8` (the helper the tick step uses to send slot 14 to list
  `0x016B2590`). fncount: `func_001AF770` and `func_003F1444` are called in
  the first 10 s window and never again.
- `SPU_PUTWATCH=0x4FE0C000,16`: no SPU writes.
- **Reading so far:** the per-frame listener that keeps the counter moving
  stops being reached at about the time the fiber starts its 10-tick wait;
  the fiber then sleeps on tid 32 for ever. Not yet established why the
  listener stops (whether it depends on tid 32's tick loop, which the
  fiber now blocks).
- **Next:** count the step's broadcast (`func_007FA608` / `0x007DFFF8`) and
  the listener's own entry to see which link stops first; compare with
  what tid 32's `func_007FB090` does per tick.
- **Files touched:** `src/main.cpp` (write watch), `docs/LOG.md`.

## 2026-11-30 — Three-minute boot: stays on the opening card

- **Run:** windowed, 180 s, screenshots at 15/30/45/60/90/120/150/180 s,
  snapshot at 170 s. Every screenshot shows the opening publisher card with
  its loading indicator (the dot position changes between shots). The
  window's client area read 1920x1009 for the first three shots and
  1280x720 after; not investigated.
- **Rendering:** steady ~60 fps (10,186 frames at 170 s), 14 draws.
- **Files:** 425 file opens. The game reads `GT.VOL` and builds its HDD cache
  under `/dev_hdd0/game/BCUS98296/USRDIR/PDIPFS/K/<id>` (+ `.fdupm`,
  `.fdupi`, and markers in `PDIPFS_bdmark`): 92 files, 585 KB, none written
  after ~150 s. The last entry (`WD`) creates its index files but, unlike
  earlier entries, has no `GT.VOL` read after them (may be a different kind
  of load; not established).
- **Save data:** `AutoLoad2` of `BCJS37016-GAME6` and then `BCJS37016-BKUP6`;
  the game's status callback returns `-4` for both (read as "no data",
  normal with no save; constant from memory, not checked). No further
  save-data or file activity after that; `cellSysmodule` loads and unloads
  module `0xF044` (unnamed in the runtime).
- **Threads:** main still waits at the same place (`00568CCC` <-
  `006C54CC` ...). The fiber is no longer parked in the counter wait
  (`func_00567FF8`): it is `running`, lr `0x003E4FFC`, callers `003E5320
  003FC644 0019AEFC 0019F2F0 00C11568 ... 009EEA90`, r3 = `0x2710`.
- **Next:** what the fiber is doing now (a 10,000 us wait/poll?) and what
  main's request is waiting for; what the game expects after "no save
  data" (a dialog via sysutil, creating new data); module `0xF044`.

## 2026-11-30 — First real screen: the job body's span was too large

- **Symptom:** with the job body lifted, workload 6's run still ended
  outside the exit, at `pc=0x1788` (a job-manager service the job calls).
  `SPU_LS_WATCH=0x1290` (the DMA-tag slot mask, initial `0x000000FF`) saw no
  reads or writes, so the allocator at `0x28C8` never ran; the earlier
  reading "all slots taken" was wrong.
- **Cause:** a new `drain-miss` diagnostic (below) showed the drain giving up
  at `0x5BF0`, inside the job, with `img=1` and **no resident code span**.
  The body registered as 21,312 bytes from LS `0x4000` (to `0x9340`); the
  job's parameter DMA lands at LS `0x9280` (0x30 bytes from `0x41494FA0`),
  inside that span from another source address, so
  `spu_overlay_note_get` evicted the body. Afterwards a return into job code
  from a nested job-manager call resolved nowhere and the run unwound. The
  body's content ends at offset `0x2590` (LS `0x6590`); the rest of the dump
  is zeros (bss/scratch the job's buffers reuse).
- **Fix:** `config/targets.json` body size 21,312 -> **9,616** (`0x2590`),
  re-lift.
- **Result (windowed, 35 s):** workload 6 runs every frame (1,787
  dispatches) and each run ends at the exit-to-kernel `0x9C0`; job 0 is
  stored (`lastStore=1`) and the queue drains (head 3). **1,785 frames
  presented with 11 draws each** (was 1). Screenshots at 10/20/35 s show the
  game's opening publisher card with an animated loading indicator: the
  first real GT6 screen. The main thread's snapshot stack is unchanged
  (`00568CCC` ...), so its first request may still be pending while the
  per-frame pipeline runs.
- Runtime diagnostic kept: `patches/incremental/drain-miss-images.patch`
  (folded into the main patch; `setup_runtime.py --check` passes).
- **Next:** see whether boot continues past the opening card (longer
  windowed run, screenshots), whether main's wait ever returns, audio.
- **Files touched:** `config/targets.json`, `src/gen/spu_workloads_bcus98296.c`,
  `patches/ps3recomp-5244db9-local.patch`,
  `patches/incremental/drain-miss-images.patch`,
  `patches/incremental/README.md`, `docs/LOG.md`.

## 2026-11-30 — GPURingArray's job body was never lifted (correction to the entry below)

- **Correction:** the drain frame in the entry below was not stale. With
  this host thread's own dispatch history added to the `drain-resume`
  message (no other lanes mixed in) and its interrupt state (`srr0` still
  `0x2D30`, nothing saved, no frame armed), there is no second interrupt:
  after the IRET the job manager runs `0x2C80` -> `0x3208` and `bisl
  $r0,$r5` at `0x32BC` **runs job 0** (`r5 = LS[0x1320] + entry`, the
  `ChangeLoadToRunJob` path). `SPU_LS_WATCH=0x1320,0x4000,0x4010` showed
  the code buffer is LS `0x4000`, filled by DMA from **`0x01325900`** in the
  executable (16 KB, then `0x01329900` -> LS `0x8000`, `0x1340` bytes); the
  `0x4FFBA000` -> `0x9400` transfer is data. That body was not lifted, so the
  job ran through the fallback; `0x5B90`/`0x5B74` are its own return
  addresses (`0x4000 + 0x1B90`), and its call into the job-manager service
  at `0x17B0` and the return to `0x5B90` were legitimate. The runtime's
  interrupt unwinding is not at fault; no runtime fix was made.
- **Fix:** `SPU_DUMP_OVL=analysis/spu/ovl,0x4000` found one body,
  `0x01325900`, 21,312 bytes. `config/targets.json` BCUS98296
  `"wws_job_bodies": [["0x01325900", 21312, "0x4000"]]` (the key GT5's
  targets use for dozens of bodies), then `scripts/lift_spu_jobs.py`:
  850 functions in `generated/spu_lifted/b01325900`; the registry gains the
  body's `spu_overlay_register_region`.
- **Result:** the job now runs as lifted code (`... 05BA0 05BA8 05F1C 05F24
  05BBC 05BC4 02F60 03010 03060 05BF4 ...`), further than before. The run
  now ends at `pc=0x1788` (lr `0x5C28` in the job): the job calls the
  job-manager service `0x1788` -> `0x28C8`, which allocates a slot from the
  bitmask at LS `0x1290`; when the mask is full it enables interrupts and
  goes to `0x33D0` to wait for one to free, keeping `0x28C8` to retry. Queue
  head still 1, counter `0x41495FD8` still 1, screen still black.
- **Next:** what the `0x1290` slots are (DMA tags or output buffers),
  why all are taken on the job's first request, and what is meant to free
  them (an interrupt-driven tag completion?).
- Runtime diagnostic kept: `patches/incremental/drain-resume-history.patch`
  (folded into the main patch; `setup_runtime.py --check` passes).
- **Files touched:** `config/targets.json`, `src/gen/spu_workloads_bcus98296.c`
  (generated registry), `patches/ps3recomp-5244db9-local.patch`,
  `patches/incremental/drain-resume-history.patch`,
  `patches/incremental/README.md`, `docs/LOG.md`.

## 2026-11-30 — The bad frame comes from a stale host drain frame after the interrupt

- **Who wrote `0x5B90`:** `SPU_LS_WATCH=0x3F850` (existing runtime watch;
  the lifted code needs `-DGT5P_SPU_PROBES=ON` for it) caught exactly one
  write: the prologue of `0x17B0` (`stqd $r0,0x10($r1)`), with r0 =
  `0x5B90`. The DMA side of the watch (always on) saw no DMA to it. The
  caller is `bisl $r0,$r5` at `0x32BC` (E bit set: enables interrupts),
  which should give r0 = `0x32C0`; the lifted code does set that.
- **Interleaved trace + watch** (traced job manager, probes on, `SPU_TRACE=1`
  on stderr, `SPU_IRQTRACE=1`): stall-notify interrupt taken at
  `srr0=0x2D30`, list resumed, `IRET at depth 1 unwinds to the driver`;
  the lane then runs the main loop after `ei` (`0x2D38` -> `0x35FC` ->
  `0x2D44` -> `0x2638`), and right after `rdch SPU_RdDec` at `0x264C` the
  runtime prints `drain-resume return_pc=0x032C0 at lifted entry 0x017B0
  depth=2 ... r0=0x5B90 r2=0x5B74 sp=0x3F840`. The drain frame waiting for
  `0x32C0` (the pre-interrupt `bisl` call) was still alive and was resumed
  with the current registers, so `0x17B0` ran a second time with a
  wrong r0, stored it, and the later epilogue at `0x1A48` returned to
  `0x5B90`.
- `0x5B90`/`0x5B74` are not call-return sites in any lifted image (computed
  values). Only one interrupt was taken in the run. Other job-manager lanes
  (wid 5/7) trace image 1 at the same time, so neighbouring trace lines may
  belong to them; the drain-resume and watch lines are this lane's.
- **Conclusion (not yet fixed):** the runtime's interrupt unwind
  (`spu_irq_regs_maybe_restore` -> `spu_restart_dispatch`, `spu_drain.c` /
  `spu_channels.c`) leaves an older host drain frame live; GT6's job
  manager reaches it, GT5's evidently does not. Also noted: the handler's
  tail jumps to the saved r78 (`0x3FEA0`) instead of `iret` when it is
  non-zero, which would leave the host register snapshot armed.
- **Next:** decide the runtime fix: make the IRET unwind discard every host
  frame above the interrupted one (or make drain-resume refuse a frame whose
  call was abandoned), behind an env switch, then re-test wid 6.
- Tools: `SPU_LS_WATCH`, `-DGT5P_SPU_PROBES=ON`, traced job-manager lift
  (scratch wrapper). The normal lift and a probes-off build were restored.

## 2026-11-30 — Job manager run for GPURingArray ends through a bad frame

- `SPURS_PM_PIPE=1`: workload 6's only run ends with `runJob=0`,
  `nextLoad=1` (job 0 promoted to running) and `halt_pc=0x2F60`;
  `[pm-end]` says the run did not end at the runtime's exit-to-kernel
  intercept (`SPURS_PM_EXIT_TO_KERNEL_LS` = `0x9C0`): its last pcs are
  `... 030D8 031FC 01A48 05BA0 05BA8`.
- **Per-instruction trace** (job manager lifted with the lifter's `--trace`
  through a scratch wrapper around `scripts/lift_spu_jobs.py`'s `lift()`,
  `SPU_TRACE_FILE`, `SPU_TRACE_IMG=1`; the normal lift restored after): the
  run reads ahead to the type-2 command, checks the counter at `0x2508`
  (reads `0x00010601`, non-zero), returns 0 (`0x2554`), and takes
  `0x30D8` -> `0x31FC`, which branches to the continuation stored at LS
  `0x15C0` (`0x1A48`). `0x1A48` is a function epilogue: `lqd r0,0x90(r1)`
  gives **`0x5B90`** and the back chain is `0x3F840`, so it "returns" to
  `0x5B90`, outside the job manager image (`0xA00`-`0x3980`), instead of
  reaching the exit-to-kernel call. No traced register ever held `0x5B90`:
  that stack slot was written by something the trace does not cover (the
  interrupt save/restore stub at `0x3FEC0`, the runtime's interrupt
  unwinding, or a DMA landing on the stack). GT5's job manager calls
  exitToKernel at `0x3588`; GT6's is a newer, larger build (12,160 bytes vs
  12,032) and may also need more hidden entry points (the oldest GT5 target
  lists `0x3258`, `0x3260` as well as `0xA2C`).
- Because the run never reaches exitToKernel the runtime never sees a clean
  "waiting on a dependency" exit; job 0 is left promoted but not run.
- **Next:** find who writes LS `0x3F850` (the slot holding `0x5B90`):
  the interrupt path (`0xA2C` handler, `0x3FEC0` stub, runtime IRET unwind)
  is the first suspect, since this run took the stall-notify interrupt at
  `srr0=0x2D30`. Then check how the job manager is meant to reach
  exitToKernel from `0x31FC`.

## 2026-11-30 — GPURingArray job 0 loads but never runs

- After the `0xA2C` fix, workload 6's lane loads job 0: `[spurs-pm] DMA`
  of its command list (`0x41494F10`, 0x60 to LS `0xC00`), its **code**
  (`0x4FFBA000`, 0x2050 bytes to LS `0x9400`, tag 1) and parameters
  (`0x41494FA0`, 0x30 to LS `0x9280`, tag 8). Then nothing: no
  `[spurs-job] ENTER` for it. The four image-14 runs in the log are another
  job (`0x400A6280`, code `0x0139D280`).
- Snapshot: `wid=6 busy=0 working=0 ready=0 dispatches=1`; the lane last
  sat at `0x2F60` (lr `0x5BF0`, int 1, 109 steps), in the manager's buffer
  setup (`GetLogicalBuffer`/`BufferTag` per the runtime's own notes). With
  ready 0 nothing dispatches workload 6 again, so the job's
  decrement of `0x41495FD8` never happens.
- `SPU_DUMP_MISS` (headless rounds, then a windowed boot): no miss, no new
  capture (still 15). The 0x2050-byte code at `0x4FFBA000` matches none of
  the captured sizes; it is never branched to, so the miss path never fires.
- **Next:** follow the lane after the parameter DMA (`SPU_IRQTRACE`, the
  runtime's PM pc trace) to see why it leaves before running the job:
  whether it waits for a second stall-notify (the list had one element
  left at `RESUME`), or for DMA tag 1/8, and why the ready count drops to 0
  while a job is half-loaded.

## 2026-11-30 — Job manager's interrupt handler was not lifted for GT6

- **What the type-2 command is (read from the lifted job manager):** the
  command loop at `0x24A8` switches on the command's type half-word (0 ->
  `0x2554`, 1 job / 3 -> `0x24E0`, 4 -> `0x2560`, else -> `0x2508`). At
  `0x2508` a type-2 command DMAs the 16 bytes at its address and proceeds
  only when the half-word there is 0; otherwise the manager stops (`0x2554`).
  So it is a dependency wait, and `0x41495FD8` holds counter `0x0001`.
- **Who should release it:** job 0's command list (`0x41494F10`, 0x60
  bytes) contains `00000800 41495FD8` (command 8 with that address; read as
  "decrement dependency", an inference from the layout). Job 2's list has no
  such command. `00010601` reads as counter 1, workload 6, ready count 1
  (assumption).
- **Why job 0 never ran:** `SPU_IRQTRACE=1` showed the stall-notify interrupt
  taken over and over at `srr0=0x2D30`, never returning (no IRET), with the
  list stall never acknowledged (`parked=0x1`). The vector at LS 0 is
  `bra 0xA2C`; `0xA2C`-`0xA5C` is the handler prologue (saves r76-r79, sets
  r76=`0x3FEC0`, r78=`0x130`, r79=`0x804` for the loop at `0xA60` that
  builds the save/restore stub). Only `0xA60` was a lifted entry, so the
  loop ran with stale registers. Every GT5 target lists
  `"wws_job_pm_extra_funcs": "0xA2C"` in `config/targets.json`; the GT6
  entry did not.
- **Fix:** `config/targets.json` BCUS98296 `wws_job_pm_extra_funcs: "0xA2C"`,
  then `scripts/lift_spu_jobs.py` (+ `spu_native_patch`, `spu_regpromo`,
  `spu_region`). The registry file came out unchanged.
- **Result:** workload 6 is dispatched once instead of millions of times
  (`dispatches=1 ready=0 busy=0`); the interrupt is taken once, the parked
  list resumes (`[mfc-list] RESUME`), and job image 14 enters and returns to
  the job manager 4 times. **Main still waits:** the counter at
  `0x41495FD8` still reads `0x0001` and the queue progress is still 1, so the
  step still polls at `func_00B628B0(1)`.
- Tried, no change: `SPU_SN_DEFER=4` (GT5's `spu_sn_defer`) before the fix.
- **Next:** see whether the image-14 runs are workload 6's job 0, and if so
  why its command 8 (decrement `0x41495FD8`) does not take effect; compare
  with GT5's other target keys GT6 lacks (`spu_sn_defer` etc.).
- **Files touched:** `config/targets.json`, `docs/LOG.md` (generated SPU
  code is not committed).

## 2026-11-30 — The tick step was starved, then waits on the GPU ring job queue

Correction to the entry below: the tick step `func_007FA9A4` is not left
uncalled. It runs from its own loop, `func_007FAE7C` (thread entry OPD near
`0x014D33B0`, tid 30 `gFKsE`; not the fiber host tid 32), which is
`while ((*this)->vt[+8]()) { step(); arm 1,668 us priority timer; }`. A
probe in the lifted loop showed: check true, step, return; check true, step,
**never returns**. Fncount had seen one entry per 10 s window.

**1. Fixed: priority restore into the IDLE band.** The step raises its
thread's priority (`func_007FA010`: count `+0x30`, save priority, raise)
and restores it (`func_007F9FA4`: count down, `sys_ppu_thread_set_priority`
at zero). Call tracing inside the step (every call, 2nd entry only) stopped
at `0x007FAB44` -> `func_007F9FA4`; `LWM_TRACE_ADDR` on its lwmutex
(`this+0x228`) showed the lock taken and released normally, so the stop was
after the unlock, at the priority restore. The runtime maps guest priorities
above 1001 to `THREAD_PRIORITY_IDLE` unless `PS3_PPU_PRIO_LOW=lowest` (a
GT5-only default); at IDLE the thread got no CPU again. With
`PS3_PPU_PRIO_LOW=lowest` (whole band) the step continues.
- **Fix:** `src/main.cpp` defaults `PS3_PPU_PRIO_LOW=lowest` for GT6 too
  (no `PS3_PPU_PRIO_LOW_MAX`, GT5's cap of 2240 stays GT5-only). Verified
  with the default alone (no environment set): the step passes `0x007FAB44`.
- `0x007F9E60` is not a wait: it arms a one-shot timer (`sc 0x49`) whose
  event thread (`0x007F9F14`, tid 31) adjusts the priority.

**2. Open: the step now waits for the `GPURingArray` job queue.** The next
stop is `0x007FAC78` -> `func_007F908C` -> `func_00B6E484` ->
`func_00B6E428(0x01681E00)` -> `func_00B6E33C` -> `func_00B628B0(1)`, which
polls `func_00A6E938(0x01681B90)` every 100 us (`sys_timer_usleep`, tid 30
in the snapshot) until SPURS workload 6 (`Wws_Job/GPURingArray`, data
`0x01681C00`, maxContention 1) is idle: per-SPU progress at `queue+0x40`
caught up and `cellSpursGetWorkloadInfo` contention (`+0x20`) and ready count
(`+0x23`) both 0 (offsets as the runtime fills them).
- The first step queued, on queue `0x01681BB0`: job `0x0060000141494F10`
  (push `0x00A6F12C`), then a **type-2 command** `0x0000000241495FD8`
  (`0x00A6F1BC`, address from `*(func_00B5BEC8()+0xC)`), then job
  `0x0050000141494EA0`; ready count 1.
- The job manager ran job 0 (head 1, progress 1) and stops at the type-2
  command: the lane re-dispatches millions of times (`dispatches=4206450`,
  `ready=1`) and the PPU never sees idle. The memory at `0x41495FD8` reads
  `00010601 00000000 40BB6080 40BB64C0 40BB6448 41494F80 41494F80 0` and does
  not change during the wait.
- **Assumption (from memory, not code):** type 2 is a WWS barrier/dependency
  wait on a counter at that address, released by another job or a GPU-driven
  step (GT5 has the `GPUSyncArray` workload, wid 5 here, for that).
- Earlier entry said `GPURingArray`'s re-dispatching was "probably an idle
  poll, not the blocker"; it is the current blocker.
- Tried, no change at this point: `SPURS_LANE_RETRY=0` +
  `SPURS_SPU_KICK_WAKE=1` (GT5-only defaults).
- **Next:** find what the job manager expects at a type-2 command (lifted PM
  `generated/spu_lifted/wwsjob`, command dispatch near `0x2C60`) and who
  should change `0x41495FD8`'s first word (`func_00B5BEC8`'s object: a GPU
  sync object?).

Tools (scratchpad, not in the repo): a capstone PPU disassembler with import
names, a call-site/word xref scanner, and two generated-code probes (trace
every call inside listed functions on the step's thread; entry hooks on the
job-queue push/poll). All probes restored after use.
- Runtime: `patches/incremental/fiber-dump-flag-now.patch` (diagnostic from
  the entry below) folded into the main patch; `setup_runtime.py --check`
  passes.
- **Files touched:** `src/main.cpp`, `patches/ps3recomp-5244db9-local.patch`,
  `patches/incremental/fiber-dump-flag-now.patch`,
  `patches/incremental/README.md`, `docs/LOG.md`.

## 2026-11-30 — Slot 14 is broadcast by a tick step that ran only once

- Slot 12 (per-frame update) reaches the object through a broadcast helper:
  `func_007DFF44(manager, methodThunk, dt)` walks a listener list and calls
  the thunk on each. Three entry points (`0x007DF504`/`0x007DF540`/
  `0x007DF57C`) pass thunks for vtable `+0x30` (slot 12), `+0x2C`, `+0x0C`.
- The `+0x38` (slot 14) thunk is `0x007DF92C` (OPD `0x014D2A08`); its only
  user is `func_007FA608`, which (after draining two queues at
  `this+0x20/+0x2C` and `+0x38/+0x44`) broadcasts it to the list at
  `0x016B2590` through helper `0x007DFFF8`. Callers: `func_007FA79C`, and
  `func_007FA9A4` (three sites).
- **Call counts** (windowed, 25 s): `func_007FA9A4` **once** (from
  `0x007FAF08`), `func_007FA608` **once** (from `0x007FACB0`),
  `func_007FA79C` never. The helper `0x007DFFF8` runs ~60/s, but from
  `0x007DF4F4` with list `0x016B2550` and thunk `0x014D29F0` (another
  per-frame broadcast). Slot 14 itself: 0 calls, so the object was not yet
  on list `0x016B2590` at the single broadcast.
- **So:** the tick step `func_007FA9A4` is meant to run repeatedly from the
  tick thread (`0x007FAF08` sits next to its wait, `func_007FAFB0`), and
  ran only once. After that the tick thread's ready check (the object at
  `*this`, its vtable `+8`) never returns true again.
- **Next:** find that ready check: what object `*this` of the tick thread
  is (`this` = `0x4FFD4AA8` in this run), its vtable `+8` function, and what
  it tests; then why that state never becomes true after the first tick.

## 2026-11-30 — The missing piece is one virtual call that never happens

- **GCM handlers are fine** (`GCM_PUMP_DBG=1`, existing runtime switch):
  vblank delivered ~60/s (1,198 in ~20 s), 2 flips. The vblank idea in the
  entry below is ruled out.
- **The fiber is re-run constantly** (`CELL_FIBER_TRACE`: 2,474 runs in
  28 s); its host thread does wake it. It stays in `func_00567FF8`, waiting
  for the 64-bit counter at `obj+0x2A0` to reach its target.
- **The increment:** `func_00568154` adds 1 to `obj+0x2A0` atomically
  (`ldarx`/`stdcx.` via `addi r9, r3, 0x2A0`), only once the counter is
  non-zero, and clears `+0x298`. Its only caller is `func_006D5068`, which is
  slot 14 (offset `+0x38`) of the vtable at `0x01470634` (OPD `0x014CD800`).
- **Call counts** (`scripts/diag/fncount_patch.py`, then `--restore`;
  windowed, 32 s): `0x006D5068` (slot 14) **0 calls**; `0x00568154` 0;
  `0x00567FF8` entered once; `0x006D5044` ~60/s, called from slot 12
  `func_006D51B0` (the per-frame update: reads a child object at
  `this+0x70`, calls the child's vtable `+0x12C`, then `0x00567D74`).
- **So:** the object's per-frame update runs, but nothing dispatches its
  slot 14 (the tick), so the counter never moves, the fiber never finishes
  the request, and main waits forever.
- **Next:** find who should call vtable `+0x38` on this class (very common
  offset; narrow by callers that hold this object type, e.g. the code that
  calls slot 12, and by what slot 14 does first: `0x006D5044` gate,
  `0x00A13644`, `0x00567F14`, a global byte at `0x0159CD84`-ish
  (`lbz -0x327C`)).

## 2026-11-30 — The remaining stall is a chain of waits ending at a tick thread

With the heap fix in, nothing deadlocks; everything is waiting:

1. **Main** waits in `func_00568C94` for its request (`obj+0x48 = 1`, wait on
   `obj+0x18`).
2. The **server** is `func_00568658` (clears `+0x48`, posts the event), and
   it runs on the **fiber** (`0x00568878` is in the fiber's back chain).
3. The **fiber** is parked in `WaitFlag` (flag `task+0x40` still **1**, the
   fiber dump now prints the flag's current value) inside the counter loop
   `func_00567FF8`: it yields until a 64-bit counter at `obj+0x2A0`
   advances. Now that it is recognised as a fiber, the yield goes through
   `WaitFlag` as designed.
4. Its **host thread** tid 32 (`9qstY`) is in `sys_lwcond_wait` in its tick
   loop: `func_007FB1F0` -> `func_007FB090` (per-tick update under a lock)
   -> `func_007FAFB0`, which, when byte `+0x210` is set, waits on the lwcond
   at `obj+0x38` until a virtual check (vtable `+8`) returns true, with a
   timeout; otherwise it sleeps (`0x00A37DFC`). It is the thread that clears
   the fiber's flag and runs `RunFibers` (via wrapper `0x00A2FAD0`).
5. Nobody makes that check true. Candidate source: the game's vblank handler
   (`0x00B7BB28` -> `0x00B799EC`; the runtime does fire it,
   `cellGcmSys.c:735`) or flip handler (`0x00B7BA28` -> `0x00B79AD0`).
   Only 1 frame has been flipped.

Not established yet: what vtable `+8` of the tick object checks, and whether
the vblank handler reaches it. Next: trace calls of the four guest GCM
handlers and of `func_007FAFB0`'s check, then follow whichever is missing.

Diagnostic change (runtime, uncommitted): the fiber dump prints the current
value of a `WaitFlag` fiber's flag.

## 2026-11-30 — Heap lock leak fixed with GT5's memory defaults; main still waits

- **Diagnostics added (runtime, off by default):** `LWM_TRACE_ADDR=<hex>`
  logs every `sys_lwmutex_lock`/`unlock` of that lwmutex with thread id, lr
  and 8 guest caller frames (`runtime/ppu/ppu_sysprx.cpp`). The fiber trace
  now names the host thread of each `run`.
- **Trace of lwmutex `0x016A8D08`:** main (tid 1) locks/unlocks it 72 times
  in pairs, then locks it once from `0x00DED900` <- `0x005CA94C` <-
  `0x005EBE88` and never unlocks. The fiber (on tid 32) then blocks on it.
- **Cause:** the lock is libc lock 1 (`func_00B97434(1)`, table at
  `0x016A8CC8`), taken by `func_00B8EFCC`, an atexit-style registration
  table (count `+0`, end `+4`, capacity `+0x108`). When its static area is
  full it grows the table with the game's realloc (`0x00A4BF2C`, here
  `malloc(0x80)` via `memalign(4, n)` on the heap at `0x01675320`). That
  returned NULL, and the function's error path (`0x00B8F0EC`) returns 1
  **without unlocking**: the game's own behaviour on allocation failure.
- **Fix:** GT5's memory switches for GT6 as well (`src/main.cpp`):
  `PS3_USER_MEM_ACCOUNT=1`, `PS3_PAGE_FAULT=2`, `PS3_MMAPPER_LV2_AREA=1`,
  `PS3_TIMER_ONESHOT=1`. Measured: all four together, 148 locks / 148
  unlocks, no deadlock; alone, `USER_MEM_ACCOUNT` still leaks (74/72),
  `PAGE_FAULT=2` and `MMAPPER_LV2_AREA` change the boot path so the lock is
  barely reached. Verified as defaults with no environment overrides.
- **After the fix:** the fiber completes its task and idles in `WaitFlag`
  (state `wait_flag`, its normal idle). Main still waits in
  `func_00568C94` (sets `obj+0x48 = 1`, waits on `obj+0x18`); still 1 GPU
  frame. No function in `0x0056xxxx` both reads `+0x48` and calls the event
  post `0x00A21E04`, so the server signals elsewhere or through a wrapper.
- **Lead:** the game's GCM handlers (flip `0x00B7BA28`, user `0x00B7BA80`,
  second-V `0x00B7BAFC`, vblank `0x00B7BB28`) call `0x00B79AD0` /
  `0x00B799EC`. Whether main's wait depends on frame completion is not
  established. Next: identify main's request object class and its server.
- **Files touched:** `src/main.cpp`, runtime `ppu_sysprx.cpp` and
  `cellFiberPpuSched.c` (diagnostics only), `docs/LOG.md`.

## 2026-11-30 — Fiber TLS fix; fiber now deadlocks on a mutex main holds

- **Cause of the counter spin (entry below):** GT6 keeps its "current fiber"
  in TLS at `r13 - 0x6FF4` (`0x00A2F368` sets it, `0x00A2F348`/`0x00A2F40C`
  read it; the run wrappers clear it after `RunFibers`). The scheduler gave
  each fiber its *creator's* r13 and thread id, so a fiber hosted by another
  thread used the wrong thread's TLS and the task manager did not see it as a
  fiber.
- **Fix (runtime, `cellFiberPpuSched.c`):** at every switch-in the fiber gets
  the hosting thread's r13 and thread id (on hardware r13 is the thread's,
  not the fiber's). Also: the fiber dump prints the 6 words at r3.
- **Result:** the fiber leaves the counter loop and runs game logic (its back
  chain shares frames with main's: `0x009C6194`, `0x009B0770`, ...). Still
  1 frame. Repeated snapshots: the fiber is **blocked** (same r1/lr for
  25 s) in `sys_lwmutex_lock(0x016A8D08)` from a recursive-lock wrapper
  (`func_00B988D0`, which calls `sys_ppu_thread_get_id` first). The lwmutex
  words: owner **1 (main)**, recursion 1, attr 2. Main holds it while
  waiting for the request the fiber is serving: a deadlock. Host thread of
  the fiber: tid 32 (`9qstY`), inside run wrapper `0x00A2FAD0`.
- **Hypotheses (not checked):** on hardware this fiber runs on the main
  thread (re-locking a recursive mutex the thread holds succeeds), so either
  the wrong thread runs it here, or main is meant to run fibers while it
  waits. Next: find which thread(s) call the run wrappers `0x00A2F8B8` /
  `0x00A2FAD0` and how main's wait path (`func_00568C94` -> `0x00A21D50`)
  relates to the fiber scheduler.

## 2026-11-30 — Clean boot; first GPU frame; libfiber scheduler; fiber spins on a counter

**Clean boot after the 20 seeds** (re-lift 85,414 functions, build 8.1 min):
60 s headless, 0 unresolved indirect calls, 0 null accesses, 0 SPU misses,
no abort, 110 file opens. All 15 SPU jobs run.

**Windowed boot (first time).** New script (scratchpad) starts `gt6.exe`
with a window and saves `PrintWindow` shots to `scratch/pv/`. First result: a
1280x720 **white** window, nothing presented. GCM setup is complete (4 display
buffers 1280x720 pitch 6144, flip mode, flip/vblank/user/queue handlers,
tiles, Z-cull). Headless boots skip the renderer (`rsx backend init skipped
-- headless`), so from here on bring-up boots run windowed.

**Diagnostics added (off by default):**
- `src/gt5p_present.cpp`: `GT5P_SNAPSHOT_AT_MS=<ms>` prints the full debug
  snapshot once after that long, presents or not (the stall dump needs 200
  presents first); `GT5P_SNAPSHOT_EVERY_MS=<ms>` repeats it (max 8).
- `src/main.cpp` `gt5p_debug_main`: main thread's guest back chain
  ("Main callers").
- The snapshot also prints every live fiber (state, registers, back chain).
- Existing and useful here: `GT5P_THREADS=2` + `GT5P_STALL_STACKS=1`.

**Main thread waits** in the game's event wait (`0x00A21D50`, lwcond) from
`func_00568C94` (sets `obj+0x48 = 1`, waits on `obj+0x18`). Ruled out: GT5's
other default switches (all set via environment: no change); SPURS
`GPURingArray` (wid 6) re-dispatches millions of times with nothing queued
(`ready=1`), probably an idle poll, not the blocker.

**Fibers are central.** All 13 GT6 cellFiber imports named by NID (exact
matches): `_cellFiberPpuInitialize`, `_cellFiberPpuSchedulerAttributeInitialize`,
`cellFiberPpuInitializeScheduler`, `cellFiberPpuFinalizeScheduler`,
`_cellFiberPpuAttributeInitialize`, `cellFiberPpuCreateFiber`,
`cellFiberPpuRunFibers`, `cellFiberPpuCheckFlags`, `cellFiberPpuWaitFlag`,
`cellFiberPpuWaitSignal`, `cellFiberPpuSendSignal`, `cellFiberPpuJoinFiber`,
`cellFiberPpuExit`. The game's task abstraction (OPDs `0x014E0848`-`0x014E0898`)
backs tasks with threads or fibers; fiber entry is OPD `0x014E0848` (code
`0x00A2F464`). Only 4 were unresolved, but the runtime's `cellFiber.c` is a
simplified API whose `cellFiberPpuCreateFiber` has a different argument list
and calls the entry as a host pointer; no fiber had ever run.

**Fix (runtime): `libs/spurs/cellFiberPpuSched.c`**, the libfiber scheduler API
on Windows fibers running guest code. Per guest fiber: a host fiber (16 MB
reserve), its own `ppu_context` (r1 on the title's stack, r2 from the OPD,
r3 = arg, creator's thread id and r13). `RunFibers` switches into ready
fibers by priority until none is ready; `WaitFlag`/`WaitSignal`/`JoinFiber`/
`Exit` park the fiber; `CheckFlags`, `SendSignal` and exit make fibers
ready; from a plain thread `WaitFlag`/`JoinFiber` poll. Argument layouts read
from GT6's call sites; remaining semantics marked as assumptions in the file.
Registered as context handlers (dispatched before the generated table, so
they shadow the old CreateFiber). Plus `ppu_lookup_code()` exported from
`runtime/ppu/ppu_loader.cpp` and the register call in `ppu_sysprx.cpp`.
`CELL_FIBER_SCHED=0` off, `CELL_FIBER_TRACE=1` logs switches.

**Result:**
- The scheduler initialises, one fiber is created and runs, parks on its
  flag, and is resumed each time its host thread clears the flag and calls
  `RunFibers`.
- **First GPU frame:** the window turns **black**; the renderer reports
  `frames=1 draws=1` (a `CLEAR_SURFACE` to black plus sync-label writes).
- Then the fiber runs a task that never finishes. Repeated snapshots show it
  looping in `func_00567FF8`: it waits for a 64-bit counter at `obj+0x2A0`
  to reach a target, calling the game's "yield" (`func_007DC184`) each pass.
  On the fiber the task manager (vtable `+0x10`) says "not a fiber context",
  so yield takes the timed-sleep path, which returns at once because a timer
  object's running byte (`+0x5C` of the object at `0x0164ABA0`) is 0. So the
  fiber spins, and the counter never moves. The known stores to `+0x2A0`
  are resets to 0; the increment is not found yet.
- New unresolved import seen: `cellMusicInitialize2` (cellMusicUtility).

**Next:** find what advances `obj+0x2A0` (a frame or time counter is the
working hypothesis), and why the task manager does not treat the fiber as a
fiber (vtable `+0x10` of the object at `*(0x0159CC24)`).

## 2026-11-30 — SPU capture rounds 7-16; "vector too long" abort; more computed branches

- **Rounds 7-15:** one new job per round as before. **Round 16: no miss**
  (15 job images, 6,756 SPU functions lifted). File opens 4 -> 116: the game
  creates `PDIPFS/K/PD.fdupm` and `PD.fdupi` (257,576 B), maps IO
  (`MapEaIoAddress(ea=0x5FE00000, io=0x0FE00000, size=0x100000)`), and starts
  more threads (`sgx-audio-thr`, `TM_FFB_WorkerThread`, ...).
- **Then:** the game printed `exception: vector<T> too long`, `abort() is
  called from 0x0000000000b89138`, its own guest backtrace, and
  `sys_process_exit(1)`. The process exited before 60 s.
- **Cause (likely):** 3,478 unresolved indirect branches in that boot, into
  two computed-branch sites the lift had no entries for:
  1. `0x00A4FDDC`: a small memset (`count < 16`) that `bctr`s into a ladder
     of 15 `stb` ending in `blr` at `0x00A4FE1C` (entries
     `0x00A4FDE0`-`0x00A4FE1C`, 16). Every call to it skipped its stores.
  2. `0x00987910`: a state machine inside `func_0098759C` loads its state
     from `+0x24`, indexes a 6-entry table at `0x01419550` (`lwzx`, no bounds
     check, so `jumptables.py` misses it) and `bctr`s. Targets
     `0x009878B8`, `0x00987914`, `0x0098792C`, `0x00987A08`.
- **Whole-binary scan** for both shapes (lis/addi base -> lwzx table ->
  mtctr/bctr, and lis/addi base - scaled count -> mtctr/bctr into a ladder
  ending just after the bctr): exactly these two sites have unseeded targets.
  Output in `analysis/bctr_scan.json`.
- **Fix:** 20 seeds added to `config/extra_seeds_bcus98296.json` (4,644 ->
  4,664); full PPU re-lift, rebuild, capture boot (result in the next entry).

## 2026-11-30 — SPU bring-up: job manager lifted, capture rounds 1-6

- **Job manager:** all 8 workloads the game adds (`Wws_Job/ElemSetRenderHP`,
  `ElemSetRender`, `ElemSetUpdate`, `ElemSetGeneral`, `ElemSetImmed`,
  `MdlSetJobArray`, `GPURingArray`, `GPUSyncArray`) use one policy module,
  `pm=0x013FFE00`, 12,160 bytes (GT5: 12,032). Added `wws_job_pm_ea` /
  `wws_job_pm_size` to the `BCUS98296` target. `wws_job_pm_extra_funcs`
  (GT5's interrupt-handler entry `0xA2C`) left out: unknown for GT6, and no
  miss inside the module has been seen yet. No `wws_job_bodies` yet.
- **Policy-only lift:** 194 SPU functions; `src/gen/spu_workloads_bcus98296.c`
  generated. `spu_native_patch`/`spu_regpromo`/`spu_region`: nothing for GT6.
  Build with `GT5P_ENABLE_SPU=ON` works (only SPU files recompile).
- **Capture loop** (`SPU_DUMP_MISS=analysis/spu/dump`, 60 s headless boot per
  round, then `lift_spu_jobs.py`, the SPU patches and a rebuild):
  - Round 1: first job captured (`F523F26F…`, 64,912 B; loaded from
    `0x0139D280` in the executable).
  - Round 2: that job now **runs** (ENTER, returns to the job manager, runs 4
    times per boot); 4 flip lines appear for the first time. Next job missed.
  - Rounds 3-6: exactly one new job per round (a miss stalls the chain, so a
    boot can only capture one). 6 captures, 2,758 SPU functions lifted, no
    null accesses, no lift or build errors.
  - Captures are game code: kept in `analysis/spu/dump/` (ignored); only their
    fingerprints go into the tracked registry.
- **Not done (considered):** treating a missed job as completed so one boot
  captures many. The miss path returns "not run" to its caller; faking
  completion would let the game continue on wrong data and make later
  captures unreliable. Kept one-per-round.
- **Files touched:** `config/targets.json`, `src/gen/spu_workloads_bcus98296.c`
  (new, generated), `docs/LOG.md`.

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
