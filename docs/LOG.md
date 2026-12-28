# Project Slipstream log

Newest first. Each entry: symptom, cause, fix, files touched. Failed attempts too.

## 2026-12-28 - Build profile made anew: a little less CPU time, no more frames

- **Why.** `scratch/pgo/gt6.profdata` was from 26 December. Since then the functions that count had changed: in ten hot files
  10 of the renderer's, 3 of `cellGcmSys.c`'s, 163 of the job manager's no longer fitted it and were built without.
- **Done.** Counting build, two races at 1080p without antialiasing (London cockpit, Sunday Cup), merged, built: none
  that no longer fits, 21 unknown. The profile stays out of the repo; a new checkout or an older profile builds as before.
- **Result.** London cockpit, same sources, four races old, new, new, old: 57.2, 57.0, 56.9, 57.2 fps, so no more frames.
  CPU time a frame: drawing thread 9.7, 9.1, 9.2, 9.4 ms, SPU lanes 77.1, 74.1, 74.7, 75.7 ms, 3 to 4% less.
  Sunday Cup race with the final build: 59.6 fps, at the game's limit; picture right, no faults logged.
- **Note.** The first 40 s on that track cost more than what follows (drawing thread 9 to 10 ms, later 7.5), so races are only
  comparable over the same stretch.

## 2026-12-28 - Faster: the race picture's two hottest SPU loops written for the PC

- **Symptom.** In the London cockpit race a frame takes 17.6 ms (median, 1080p, no antialiasing), just over the 16.7 ms
  of 60 FPS. While the drawing waits for the SPU picture jobs (body `0x012F2D00`), two loops take 46% of the SPU
  samples: LS `0x6700` (edge filter) 30%, LS `0x6E88` (brightness and glow) 16%.
- **Cause.** Both were the lifted loops as vector code (2026-12-20): the SPU's own schedule, all of its work for every pixel.
- **Change.** `src/gt6_spu_edge.c` does both rows from the formulas, eight pixels at once.
  - Edge filter, LS `0x6390`: both of its blends come to nothing where the contrast is at most 34 of 1020 and the edge
    sum at most 512 of 1008. A cheap look at eight pixels finds that; only the others get the rest. 64% of
    the groups in London and 79% in the Sunday Cup need no blend. The sums over 16 pixels come from one running sum.
  - Glow, LS `0x6D00` (new hook in `config/targets.json`): the brightness curve depends on one byte, so it is a table of
    256 values, worked out at the first row from the numbers in the job's own code.
  - The lifted code still does it without AVX2 and FMA, in the copy without fused sums, and for rows that overlap or do not fit.
- **Same picture.** 480 states of both loops taken from two races (London, Sunday Cup): every byte of the local store
  is the same, none handed back. On made-up rows 10 bytes of 4,000 rows differ, all in the last pixels of a row, where
  the lifted loop's last pass divides by zero (known, 2026-12-20); the new code holds the value as the SPU does.
- **Offline, per row.** Edge filter 7.8 -> 2.4-2.8 us, glow 3.9 -> 2.3 us.
- **In a race.** London cockpit, one race, switched every 5 s, 22 windows: +6.2% +- 1.4 frames per second, SPU time per
  frame -16.5% +- 0.9.
  Those windows together: 55.5 -> 58.4 fps, frames over 19.5 ms 19.8 -> 11.7%, median 17.39 -> 16.76 ms (the game's own limit is 16.7).
- **Not checked.** 4K, a CPU without AVX2, other games of this port.
- **Tests.** `scripts/test/spu_edge_row.py` (no game files): both against a plain version, one pixel at a time, 12,000 rows.
  `spu_edge.py`, `spu_startup_clear.py` and `spu_regpromo.py` had not linked since `g_spu_exp` came into `gt6_spu_native.c`; repaired.
- **How to test.** After an SPU lift run `scripts/spu_native_patch.py` as always (it adds the new hook; needed once now in an
  existing checkout), then build. `GT6_SPU_EDGE_FAST=0` brings the lifted loops back; `=3` with `SPU_EXP_AB=1 SPURS_LANE_CYC=1` switches in a race.
- **Files.** `src/gt6_spu_edge.c`, `src/gt6_spu_native.c`, `src/gt6_debug_export.cpp`, `config/targets.json`, `CMakeLists.txt`, the tests.

## 2026-12-28 - Fixed: the interior mirror loses its frame and round corners

- **Symptom.** In the cockpit the interior mirror loses its black frame and round corners some time into a race, becomes a
  plain rectangle and stays one. Brands Hatch, Honda Fit, at race times from 1:56 to 2:50.
- **Cause.** GT6 stamps the shapes of its cockpit mirrors into the scene's stencil (1 the inner, 3 the outer) and draws each
  mirror's view only where its number is. It clears the stencil with the depth before each scene (`mask=0xF3`). Text and
  menus draw their masks under the same address, `0x01980000`, and the renderer then took every stencil clear there for
  one of a mask: the scene got the depth part only. The stamps stayed and added up as the head moved, until the inner
  mirror's view filled its scissor (398x198) and covered its own frame. Not the race time but the time spent in the cockpit counts.
- **Fix (`RSX_STENCIL_CLEAR_REUSE`, on; `0` as before).** A clear of depth and stencil together clears both. One of stencil
  alone still goes to the masks only. Tourline's Phase 95 had brought back the depth part of these clears.
- **Checked (1080p, Brands Hatch, same build).** Off, 4x antialiasing: framed on entering the cockpit at 3:16, the frame
  going within the first minute of driving there. On: whole in all pictures, 28 without antialiasing up to race time 4:42 with
  all cameras gone through in between, 18 at 4x up to 4:39.
  In frames saved whole the scene's clears now have both parts. HUD, pause menu and track map as before, no device errors (Direct3D checker not used).
- **Not checked.** A race driven to its finish, other cars and tracks, replays, 1440p and 4K, GT5 and GT5 Prologue.
- **Test.** `scripts/test/depth_clear_reuse.ps1` covers the rule. It no longer compiled: it cut out too much of the renderer.
- **How to test.** A race from the cockpit, looking at the interior mirror for some minutes. `RSX_STENCIL_CLEAR_REUSE=0`
  brings the fault back.
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c` (`patches/incremental/gt6-mirror-stencil.patch`, main patch
  refreshed), `src/gt6_debug_export.cpp`, `scripts/test/depth_clear_reuse.c`, `.ps1`.

## 2026-12-28 - Discord status

- **Wish.** Show on Discord that the game is being played.
- **How.** `src/gt6_discord.cpp` talks to the Discord app on the same PC over its local pipe; no library, no network
  connection of our own. Sent: the process number, the start time and one of "Starting the game", "My Home", "In the
  menus", "On the track", "In a race menu". Never names, rooms or addresses. A race is known from the race scope of the
  same day (`g_spurs_race_scope`), a menu and My Home from the menu cursor's hook (`gt6_kbm_screen`). Without that hook
  (`GT6_KBM_MOUSE=0`, `GT6_KBM_CURSOR=0`) only the race is known.
- **Limits.** A state shows once it has lasted 2 s, at most one change in 5 s (Discord drops more than five in 20 s).
  Without Discord it looks again every 15 s. The loading screen of a race counts as "On the track".
- **Off switch.** `[game] discord`, F1 > GAME > Discord status (live), the launcher, or `GT6_DISCORD=0`.
- **Application number.** `kAppId`, public: Discord shows that application's name and icon. `GT6_DISCORD_APP_ID`: another one.
- **Checked.** `scripts/test/discord_status.py` against a stand-in: an answer in two parts, quick changes, ping, off and
  on, Discord missing, leaving and refusing. In the game with the same stand-in: menus, My Home, race and pause each
  gave their text. The real Discord app accepts the number (greeting only).
- **Not done.** Track and car names: where the game keeps them is not known yet.
- **Files.** `src/gt6_discord.cpp/.h`, `src/gt6_present.cpp`, `src/gt6_kbm.cpp/.h`, `src/gt6_settings.cpp/.h`,
  `src/gt6_settings_ui.cpp`, `src/gt6_debug_export.cpp`, `launcher/modern/settings_schema.json`, `CMakeLists.txt`,
  `README.md`, the test.

## 2026-12-28 - Launcher: "Preload race pipelines" is no longer greyed out

- **Symptom.** The launcher greyed the setting out for GT6; `launcher_modern.py` failed.
- **Cause.** It works since the race scope labels of the same day, and the launcher's list was not changed with it.
- **Fix.** `launcher/modern/settings_schema.json`. How to test: `python scripts/test/launcher_modern.py`.

## 2026-12-28 - README brought up to date

- **Symptom.** The GitHub page listed the bring-up as work still to do, said little about online
  play and named no known faults.
- **Fix.** Status is now what works, speed by resolution, known faults and what is untested, taken from
  this log and the notes for 0.2.1. New: updating, online play (also the Cloudflare service), a roadmap of done, now
  and next, and which docs are about this port and which were inherited from GT5.
- **Files.** `README.md`. How to test: read the page on GitHub.

## 2026-12-28 - Fixed: a race freezes for good after a pause of more than two seconds

- **Symptom.** Four of 24 test runs of this day stood still; three of them in a race, for good but for the 10 s way out
  (`label 4E0 still 00000001 (want 00000000) after 10000 ms`). SPUs asleep, their queues empty, GPU idle, no Direct3D error.
- **Cause.** GT6 notes for each finished picture the refresh it is due at, in one byte (labels 0x480 to 0x4B0), and compares bytes
  (`func_007F95F8`). Late by 128 refreshes, 2.1 s, a picture looks due in the future. It is left lying, later ones overtake it, and
  the display buffer that drawing waits for (labels 0x4C0 to 0x4F0) is not released again. In all three freezes drawing had stood
  still just before, for 2.67, 2.22 and 2.16 s.
- **Shown.** Drawing held up on purpose (developer build only): 2.6 s froze the race at the 4th and, in another run, at the 10th
  hold; 1.5 s did not in 12 or more.
- **Fix (`GCM_VBLANK_HOLD`, 60 for GT6; 0 off).** After 60 refreshes with commands to draw, the walker not waiting for the title and
  no label released, the title's refreshes are not counted until drawing goes on, for 30 s at most. The game's clock then
  stands with the picture. The log says `drawing was held up: the title's clock waited N refreshes`.
- **Checked.** The same 2.6 s holds: 29 in one run, no freeze. `scripts/test/vblank_hold.py`.
  Final build, 9 minutes of throttle, camera changes and pauses: no freeze, but no natural pause came either, so the fix has
  only met pauses made on purpose.
- **Wrong turn.** The first suspects were the SPU changes of the same day, as earlier runs had no freeze. The mechanism
  does not need them. Whether they make the pauses more frequent is not known.
- **Open.** What stops drawing for 1 to 2.7 s, rarely. The pause itself remains; it no longer ends the race.
- **How to test.** Nothing to set. Should a race stand still for good again, keep the log.
- **Files:** runtime `libs/video/cellGcmSys.c`, `libs/video/rsx_commands.c` (stall report keeps these labels too)
  (`gt6-clock-waits.patch`); `src/main.cpp`, `src/gt6_debug_export.cpp`, `scripts/test/vblank_hold.py`, `vblank_hold.c`.

## 2026-12-28 - Fixed: no contact shadows on the cars and in the cockpit

- **Symptom.** Contact shadows showed on the track only: none on a car's bumper, plate recess or wheels, none on
  the dashboard and the pillars.
- **Cause.** GT6 draws a scene in two parts and leaves its target in between. The passes ran at that first exit. By then
  only the track is drawn, and a rough stand-in for each car; the real cars and the cockpit are painted over the shadows.
- **Fix (`RSX_AO_LATE`, 1; 0 as before).** The track is shaded as before. Before the first car (its shadow map, or
  without sun its soft shadow on the ground) the depth is kept. After the last solid part, before the first glass, dust or
  smoke, the passes run again for the pixels whose depth has changed since: cars and cockpit. Where a batch ends in
  between they run once more, at most three times a scene. On these pixels the shadow is weaker, never below 0.56, or
  the inside of a tail lamp, deep but bright, goes dark.
- **Failed attempts.** (1) One pass at the first draw that reads the scene: at Brands Hatch the sky does so after 86
  draws; grass tufts got dark patches and black specks; an opponent's glass can come before the own cockpit. (2) The
  shadows of part one laid late: the stand-in is too rough, blocks on the body (0.02 of 255), and no cockpit.
- **Two faults of the fix, found by the Direct3D checker and by comparing, both mended.** (1) Where GT6 leaves
  the scene straight for a shadow map, the depth was kept at that map's second draw and the map was not bound again: the rest
  of it was lost (`D3D12_DBG=1 D3D12_IQ=1`: errors 613, 615, 538; none now). (2) Without antialiasing the passes refreshed the depth
  copy that the title's dust fades out by, and the dust beside the car changed. They read the depth buffer itself now, which
  is made readable for it.
- **Checked (1080p).** Paused, before against after: High Speed Ring at 4x, bumper, plate recess, tyres, pillars, vents and
  dashboard get shadows, rear window and glass stay clean; Brands Hatch without antialiasing, gravel and dust stay the same. No
  flicker in 8 s behind the car and in the cockpit. No Direct3D errors, also with `RSX_MV=2`. By eye while driving:
  behind the car, bumper, cockpit; the garage.
- **Cost.** GPU 0.24 to 0.42 ms a scene at 4x, 0.18 to 0.41 without antialiasing, most 1.3; before 0.15 to 0.2.
- **Not checked.** Close traffic, replays, night and rain, 1440p and 4K, 21:9, DLSS.
- **Found beside it, open.** At Brands Hatch the interior mirror loses its frame and round corners after some 2 minutes in the
  race. Also with `RSX_AO_LATE=0`, so not from this. Mended since, see the entry on the interior mirror.
- **How to test.** F1, VIDEO, Contact shadows on; look at the bumper and the dashboard. `RSX_AO_LATE=0` for the old way.
- **Files:** runtime `libs/video/rsx_ao.inc`, `libs/video/rsx_d3d12_backend.c` (`gt6-contact-shadows-cars.patch`);
  `scripts/test/contact_shadows.py` (now also the pass for new pixels only), `src/gt6_debug_export.cpp`.

## 2026-12-28 - Tried and dropped: bounced light (screen-space global illumination)

- **Idea.** Lit surfaces light what is near them: grass onto a wall, a red car onto the road. Two more passes beside
  the contact shadows: colour and normals at half size, then 4 rays of 8 steps over the picture within 4 m
  (after Mayaux, Horizon-Based Indirect Lighting, 2018). Only what is on the screen can give light.
- **Result: nothing to see, so it is not in the code.** One paused picture, off against on (High Speed Ring, 1080p, 4x):
  from behind the car +0.05 of 255 on average, in the cockpit +0.03; 0.0% of the values changed by more than 4 in both.
  Three times as strong: 0.13 and 0.09. Ten times: 0.42 and 0.30, a faint red patch on the road behind the car and
  still nothing by eye in the cockpit; blocky up close. The pause menu darkens the picture, so the real change is somewhat larger.
- **Cost.** 0.7 to 0.9 ms of GPU time a scene together with the contact shadows, which take 0.15 to 0.2 alone.
- **Not tried:** a tunnel, night, other cars and tracks, and how it looks in motion.
- **Wrong turn, and a fault in the contact shadows.** At first the light missed cars and cockpit altogether. GT6 draws a
  scene in two parts and leaves its target in between (161 draws, then the glow's target, HUD and the cars' shadow maps,
  then about 400 more: cars, cockpit, road markings, glass). Our passes run at that first exit. The entry of 2026-12-26
  says "with everything solid drawn": that is wrong. The cars are in the depth by then, so the ground under them is
  shaded, but car bodies and the cockpit are painted over the shadows and get none.
- **Mended since:** next entry up.
- **Also learnt.** `frame_count` counts batches, not pictures. A picture pair is only comparable in a paused race: GT6
  adapts its exposure and puts a car back that stands off the track.
- **Files.** None changed. How to test: nothing to test.

## 2026-12-28 - Four changes from Project Tourline 5: whole saves, a race freeze, two savings in the SPU runtime

- **Looked at:** upstream `8d6613b5` (0.8.8), 732 commits past our base `b56bb98`. A merge would conflict in most
  files, so single changes are brought over by hand. Credit for the ideas and most of the code: Project Tourline 5.
- **Saves (`PS3_SAVEDATA_ATOMIC`, 1; 0 as before).** Cause: `cellSaveData.c` wrote straight over the old save, so a
  crash in between left a mixed one. Now everything goes to the hidden folder `savedata/.<save folder>.new`, is
  flushed, and a commit file is written; only then does each file replace the old one. The next access to the saves
  finishes or drops what a stopped save left. Ours keeps the paged reads and writes (`vm_paged_*`), which GT6 needs.
  `savedata_split.py` stops it at every step (15 and 13), and again while it recovers: always the whole old or the
  whole new save. In the game: GT6 wrote its backup save (`BKUP6`) this way, nothing was left over. **Not checked in
  the game:** the autosave after a race, and loading a save written this way (the files themselves are the same).
- **Freeze (`SPU_PUT_HEAD_LAST`, 1; `GCM_STUCK_BAD_BRANCH`, 0; `GCM_BAD_BRANCH_RETRY_MS`, now 500, was 50).** An SPU job
  releases a block of drawing commands with one copy whose first word is the one the walker waits at. Copied in
  order, the walker could run into last frame's words; the list was then dropped after about 8 ms and the race stood
  still. The first 16 bytes are written last now, and a jump that makes no sense is waited at. `spu_put_head_last.py`:
  474 of 3.3 million blocks had old words before, 0 of 4.1 million now. GT6 does release blocks this way (three
  kinds seen in a race). **Not proven for GT6:** no freeze of ours is known to have had this cause.
- **Interrupt return (`SPU_IRQ_LJ`, 1; 0 as before; 3 with `SPU_EXP_AB=1`).** `longjmp` unwound every host frame
  through the exception tables: 7,996 cycles, now 88 (`irq_longjmp.py`, same values both ways).
- **Job manager (`GT6_SPU_PM_CHAIN`, 1; 0 as before; 3 with `SPU_EXP_AB=1`).** `scripts/spu_pm_chain.py`, a new last
  step after the SPU lift: a block of the job manager calls the next one directly when the drain loop would do nothing
  else. 251 transfers, 25 computed branches, 78 calls; `--restore` gives back the exact file.
- **Measured** (Brands Hatch, Sunday Cup, 6 cars, 1080p, own car standing, about 56 FPS, switched every 5 s in one
  race, 38 windows each): both together -3.5% +- 1.9 lane CPU a frame, FPS +0.7% +- 1.6, so **no gain in frame rate
  shown**. Alone: -1.6% +- 3.8 and -3.1% +- 4.6, not told apart from nothing. Upstream had more on GT5 with a full
  field. The build used the old PGO profile, which does not know the changed job manager.
- **Not taken:** the native job manager (GT6's is another build, 12,160 bytes against 12,032), `SPURS_TID_WID` (ours is
  read by the profiler only), the big-endian VMX repairs (none of those instructions that were counted are in GT6's
  lifted code). **Left for later:** fused `vmaddfp`/`vnmsubfp` (about 4,600 places, may change the physics), timed
  waits that start over, a muted sound port played at full volume, keys stuck after Alt+Tab, HDR, XeSS, FSR frame
  generation, haptics.
- **Mistake, repaired:** a time limit on a measuring run killed the script before it put the user's save back. It was
  restored from the checked copy, identical. No outer time limit on scripts that swap the save.
- **Files:** runtime `libs/system/cellSaveData.c`, `libs/video/cellGcmSys.c`, `runtime/spu/spu_dma.h`,
  `runtime/spu/spu_drain.c`; `scripts/spu_pm_chain.py`, `src/gt6_spu_native.c`, `src/gt6_debug_export.cpp`,
  `scripts/player/build_game.py`, `scripts/release/clean_build.py`, the tests named above, `docs/ARCHITECTURE.md`.

## 2026-12-28 - Races prepare their shaders on the loading screen; saved ones survive an antialiasing change

- **Symptom.** Many shaders are built while loading and racing, with drops in fps, although the same
  track was driven before.
- **Cause 1.** The runtime prepares a race's shaders behind its loading screen, but GT6 had no
  screen labels, so no race was ever recognised (`race index 0->0`). All setups went
  to the menu list, which ran over: 19,562 cut to 16,384.
- **Cause 2.** A saved setup holds the sample count, and its name depends on it. After a change of the
  antialiasing setting they were refused: 13,188 of 16,384 in one session at 8x.
- **Fix 1.** `screen_files` and `scope_labels` for BCUS98296: `5B/KC` is read at every race load,
  `5V/BC` or `5D/C4` on the way out. `GT6_RACE_SCOPE=0`: as before.
- **Fix 2.** Such a setup gets the current sample count and is prepared under its new name; at the
  start only the newest 4096, a race load converts its whole list. `RSX_PSO_RECIPE_ADAPT=0`: as before.
- **Failed attempt.** `5D/C4` alone as the way out. It is not read when a race is left from the
  starting grid; the race never ended and the next one was not prepared. In all recorded runs `5V/BC`
  lies between two races in 11 of 11 cases, and never after the load in 471 runs with one race.
- **Measured.** Sunday Cup, High Speed Ring, learned at 4x, then driven at 2x, 1080p, RTX 3070, three
  runs each, from 40 s before the driving to its end (30 s):

  | | before | now |
  |---|---|---|
  | setups asked for | 743, 624, 610 | 340, 287, 311 |
  | of them while driving | 64, 58, 58 | 12, 3, 14 |
  | "preparing shaders" shown, whole run | 24.6, 22.2, 21.2 s | 11.6, 7.9, 12.9 s |
  | pictures later than 100 ms | 5, 3, 3 | 3, 3, 4 |

  So the work is about half, but **the long freezes are not fewer**: about 0.4 s and 0.2 s remain while
  the race is set up, both before and now. Opponents are random, and the driver's own cache was warm in
  all runs, so a first drive after a driver update may gain more. Not measured.
- **Open.** One run (now) stood still for 2.6 s while driving. The game sent no picture; nothing was
  pending, being built or written at that time. Pauses of 1.0 to 2.3 s of that kind are in two
  recordings of 15 December too. Cause unknown.
- **Checked.** Two races in one session with a full cache: both recognised, ended and prepared, picture
  right. `race_prewarm.py` (new step 14, fails on the old code), `pso_async.py`, `setup_runtime.py --check`.
- **Not checked.** Leaving a race by its end screen with the new labels, online races, other events.
  `gpu_stamp.py` does not compile; it did not before this either.
- **Known limits.** The race list starts empty: each track, car and weather has to be seen once.
  Setups learned with antialiasing off stay without it, so turning it on later learns the scene again.
- **Files:** `config/targets.json`, `scripts/test/race_prewarm.c`, `pso_async.c`, runtime
  `libs/video/rsx_d3d12_backend.c` (`patches/incremental/gt6-recipe-antialiasing.patch`, main patch refreshed).

## 2026-12-27 - Races and voice between players encrypted and signed; a needless loss of the way fixed

- **Symptom.** With the `https://` service, what went from PC to PC could be read on the way, and
  whoever knew two players' addresses and ports could forge a packet.
- **Fix.** Each PC makes a key pair at sign-in, the service passes on the public halves, and all between
  two players (races, voice, streams, pings, also through a relay) is encrypted and signed with keys only
  they have: `docs/plan-multiplayer.md`, "Encryption". It replaces the token for each pair of the
  entry "Online play made safer", which was 32 bits and sent in the clear. An older game still
  plays with a new one, unencrypted; the log says which it is.
- **Second fault, found by the test.** `np_path_tick` read the clock and then waited for its lock. A
  packet heard in between made "how long ago" negative, which is a huge number unsigned: "nothing
  heard for 20 s" and at once "asking for a relay". Races went without a way for a moment, and a
  stream could be given up after 15 s. It was there before (the test failed in 5 of 160 meetings); the
  lock being held a little longer made it more frequent. The clock is read under the lock now, and
  less than no time counts as none: 240 of 240.
- **Checked.** `test_np_seal.c` (every bit of a packet changed, cut short, sent twice, late, sent back, by
  a third; keys that are none), `test_np_nat.c`, `online_cloud.mjs`, `online_cloud_client.mjs`, which now looks
  at each packet that leaves for something readable (and finds it with an older version) and
  has an older host and an older guest. 0.8 us for a packet of 1000 bytes, there and back.
- **Not checked.** A race in the game, two PCs over the internet, Cloudflare's own runtime.
- **Known limits.** Self-hosted servers: as before, nothing is encrypted. Whoever runs the service
  could hand out false keys. How many packets go, when, how large and between which addresses stays visible.
- **Files:** runtime `libs/network/np_seal.c`, `.h` (new), `np_path.c`, `.h`, `np_cloud.c`, `psnr/psnr.h`, tests
  (`patches/incremental/gt6-online-seal.patch`, main patch refreshed); `server/cloud/src/hub.js`,
  `worker.js`, `server/cloud/local/local.mjs`; `scripts/test/online_*`; docs.

## 2026-12-27 - Fixed: a grey screen after the intro texts until Cross is pressed

- **Symptom.** After the copyright and warning texts: plain dark grey, 60 fps, no sound, until
  Cross was pressed. It is the opening movie. Two faults, one behind the other.
- **Cause 1, no picture (developer build only).** No FFmpeg in `third_party/ffmpeg`, so every
  picture came out black, and video black (16) is shown as grey. The only sign was
  `[cellVdec] Open(codec 1) -> ..., no decoder: black pictures`. `docs/DEV_SETUP.md` did not name
  the step. Players' builds fetch the files.
- **Cause 2, the movie stands still at a random point (every build with the decoder).** With
  pictures it stopped after 106 to 1434 of them, sound going on, and never reached the menu. The
  decoder threads call the game on a small stack of their own. A callback made from inside another
  one (here 0x00B7BA80 inside the demuxer's 0x007FE610) started at the top of that stack again
  and wrote over the outer one's frames. The player had just taken a picture from the demuxer; its
  address became 0, and it offered that empty picture for ever.
- **Fix.** The nested callback continues below the current stack pointer, as on a game thread
  (`ppu_guest_call_sp`). `PPU_CB_NEST=0`: as before. The setup guide names
  `scripts/get_ffmpeg.ps1`, and CMake warns when the files are missing.
- **How found.** Traces of GetAu, ReleaseAu and DecodeAu, then a probe that reported a callback
  stack already in use. First suspicion, a lost wake-up between the threads, was wrong.
- **Checked.** Before: it stood still in all 5 runs left alone past its first 80 s or traced.
  After: twice played to the end with nothing pressed, and My Home came by itself (between 140
  and 180 s after the start); Cross at 25 s still skips it. `scripts/test/callback_nesting.py` passes, and fails on the old code.
- **Not checked.** The sound by ear; other movies in the game; whether a few black dots in the
  darkest parts of the picture are in the movie itself.
- **Files:** `CMakeLists.txt`, `docs/DEV_SETUP.md`, `scripts/test/callback_nesting.py`, runtime
  `runtime/ppu/ppu_loader.cpp` (`patches/incremental/gt6-callback-nesting.patch`).

## 2026-12-27 - Online play made safer against strangers and troublemakers

- **Symptom.** None seen; found by reading the online code of the game and of both servers.
- **Causes and fixes, game side** (runtime `libs/network/`):
  - With a self-hosted server, the race port gave the game packets from anybody on the
    internet, and believed "relayed from player X" and the server's own answers from anybody.
    Now only players, the server and the home network are heard, and only the server relays.
  - The port for streams took connections from anybody. The same rule; with the `https://`
    service, this PC only, because players' streams come another way there.
  - Everybody in a room was told each player's one token, so a member could pass for another.
    Two PCs that both can now get a token of their own (`PSNR_ROUTE_PAIR`). An older game or
    service still works with the old one, without this protection.
  - One player could take all 16 stream places: 4 at most now.
  - A `ROOM_JOINED` cut short was read past its end (address sanitizer shows it on the old code).
  - With a self-hosted server, who had left or was thrown out was still a known player.
- **Both servers:** one player could push all mail out of another's box or fill their gift box
  (now 50 messages and 20 gifts from one sender); mail, gifts, comments and reports count as
  chat; guessing room passwords gets slow; an answer too long for its length field is an error
  instead of nothing (Python) or a broken line (Cloudflare).
- **Cloudflare service:** blocking looked at the room's owner only, so a blocked player could
  still be in a room with the one who blocked them and learn their address; Quick Match sent
  them there, and the old test expected it. Addresses a player gives as their own must be possible on
  the internet. IPv6 counts by /64. The count of new names survives a pause.
- **Python server:** limits on messages, web requests and new names; thrown out players stay out;
  only a room's owner offers it in Quick Match, only who is in it opens and closes it; sizes
  limited as on Cloudflare (one large room emptied everybody's room list); a DOCTYPE is
  refused by the XML parser, not by looking for it, which UTF-16 got past; control characters from
  players no longer reach the console and logs; one web session for each name.
- **Failed attempt.** The pair tokens first made what is kept with a connection up to 17172
  bytes; Cloudflare takes 16384 and the player would have been dropped. Now only in rooms of up
  to 16, and 90 friends and 90 blocked names instead of 100. The test fills everything once.
- **Checked.** `online_server.py`, `online_cloud.mjs`, `online_cloud_client.mjs`,
  `test_np_nat.c`, `test_sys_net.c`, `test_np_matching2.c` (address sanitizer), each with new checks.
- **Not checked.** The game itself with these changes, two PCs over the internet, Cloudflare's own
  runtime (`--cloudflare`). The live service has the fixes only after `npx wrangler deploy`.
- **Known limits.** Race and voice packets are not encrypted, and are known only by the address
  they come from. The Python server is not encrypted at all. Bans are by name. How the game itself
  reads what other players send was not examined.
- **Files:** runtime `libs/network/` (`patches/incremental/gt6-online-guard.patch`, main patch
  refreshed); `server/slipstream_server.py`, `services.py`, `matching.py`; `server/cloud/src/hub.js`,
  `services.js`, `worker.js`, `server/cloud/local/local.mjs`; the tests; `docs/ONLINE.md`,
  `docs/plan-multiplayer.md`, `server/cloud/README.md`.

## 2026-12-27 - Fixed: the game froze after a number of races, no thread could be made any more

- **Symptom.** B licence test: the car hit a wall, the picture stopped for good. About 50
  minutes into the session. The window still closed normally; no Windows error.
- **Cause.** Not the wall. `sys_ppu_thread_create` ignored its flags. A thread made without
  the joinable flag (1) is dropped by lv2 when it ends; ours stayed in the table as
  finished, waiting for a join that never comes. GT6 makes one (`Z-9YS`) each time it
  leaves a track, and a few at boot. The table has 64 slots, the game uses about 50. In
  this session 12 were lost that way (11 `Z-9YS`, 1 `XyGIK`) and all 64 were taken. The game then
  tried to make its next thread every 2 ms for ever (`func_00A302EC`, thread `ZAb`), and
  the render thread and thread 32 waited for locks (`0x0159C830`, `0x0159D598`);
  that `ZAb` holds them is assumed, not shown.
- **Fix.** The flag is followed: such a thread gives its slot back when it ends. The slot is
  freed as the last thing done with it; `sys_ppu_thread_exit` freed a detached thread's slot
  while its host thread was still going to write to it. Detach had the same gap for a
  thread that was just ending. A create that fails is now logged
  (`sys_ppu_thread_create FAILED`), and the create line shows the flags.
- **Checked.** `scripts/test/thread_slots.py`: 3605 threads through 64 slots; the old file fails
  it. `ppu_join_lifetime.py` passes. In the game: into a London time trial and
  out again, six times in one run: every `Z-9YS` made on the way out got slot 54, highest
  slot used 55, no stall. (The key script then lost its place and started a race, which ran.)
  In the session that froze they took 51 to 55 and 61 to 64, one after the other.
- **Not checked.** The licence test itself. A session as long as the one that froze.
- **Known limit.** Guest stacks are never reused: 256 MB in all, 15 MB used by the 479 threads
  of this session. Far off, but it would end in the same freeze, now with a line in the log.
- **Files:** runtime `runtime/syscalls/sys_ppu_thread.c`, `.h`; `scripts/test/thread_slots.py`.

## 2026-12-27 - Fixed: no menu cursor on My Home with a controller

- **Symptom.** On My Home the game's cursor was gone as soon as a controller was used. The
  mouse brought it back, the next controller press hid it again. After a visit to the
  Garage it was there.
- **Cause.** Ours. A page says at `+0x1C8` what it wants: 1 no cursor, 2 a cursor (My Home),
  0 as it was; the game follows that once, as the page comes on top (`func_005BD8A4`).
  `cursor_before` hides the cursor when no menu has had the focus for 600 ms, meant for
  races. My Home is on top for longer than that before its first item has the focus, so
  it was hidden after the game had shown it. Going from mouse to controller then put back
  that hidden state.
- **Fix.** Both places follow the page's own word. Also, when the mouse was over nothing, the
  first press puts the cursor on the item that is selected again. `GT6_KBM_PAD_CURSOR=0`:
  as before.
- **Failed attempts.** For that last part: giving the focus after setting the locks, and
  moving the cursor with the locks on. The game ignores a move while they are on.
- **Checked** with a scripted controller (`PAD_LIVE`; it needs `PAD_HOLD` set too) and posted
  mouse and keys: My Home on arrival, by stick and d-pad, after the mouse, after the arrow
  keys; the MENU panel, Options, Garage, course choice, race start. No cursor while
  driving. With the switch off the fault is back. Eight game-free tests pass.
- **Not checked.** A real controller in hand. The pause menu shows no cursor with a
  controller; its page says 0, and it was left as it is.
- **Files:** `src/gt6_kbm.cpp`.

## 2026-12-27 - Fixed: a DualSense did nothing in a developer build

- **Symptom.** DualSense plugged in by USB, seen by Windows, no input in the game.
- **Cause.** `SDL2.dll` was not beside `build/gt6.exe`, nor in `third_party/`. Windows' XInput
  only knows Xbox pads; all others are read through SDL. The only sign was a line in the
  output, and `docs/DEV_SETUP.md` did not name the step. Player packages carry the file.
- **Fix.** The file is in both places (2.30.9, as `scripts/get_sdl2.ps1` pins). The setup
  guide names the script, and CMake warns when the file is missing.
- **Also fixed.** `controls_ports.ps1` and `hotplug.ps1` no longer linked: stubs for
  `cellOskDialog_host_box_open` and `g_active_ctx`.
- **Checked.** The game opens the pad: `port 0: DualSense Wireless Controller`. Both scripts,
  `pad_release.py`, `modern_controls.py` and `issues_89_91.py` pass.
- **Not checked.** Real button presses in the game; Bluetooth.
- **Files:** `CMakeLists.txt`, `docs/DEV_SETUP.md`, `scripts/test/controls_polish.c`,
  `scripts/test/hotplug.c`.

## 2026-12-27 - Fixed: small copies of the picture over the scene when a car throws up dust or smoke

- **Symptom.** Behind the car, as soon as it slips on sand or grass or hits something hard: a
  small copy of the whole picture in the bottom left corner, again inside itself, and smears of map and
  sky at the top left. Not in the bumper view, where the wheels' dust is not in sight.
- **Cause.** GT6 draws dust and smoke at a third of the size (480x360, at times 600x450) into a
  corner of a buffer it also uses for the mirror, the glow and a half-size copy of the
  scene (0x02200000), then lays that corner over the scene through texture unit 5. The renderer can scale a
  read to a part of a target for units 0-3 only. Units 4-15 got the whole target, 1920x1080, as if it
  were the texture: what last frame had left in the rest of the buffer went over the picture.
- **Fix.** A texture on units 4-15 that is only the top left part of a target reads a texture
  of that size, filled just before the draw when the target was drawn since (`s_rtwin`). Only
  for units the program really samples, and never the target the draw writes.
  `RSX_RT_WIN_HI=0`: as before.
- **Also takes this path.** A reflection face (258x529 of the sheet of six, 258x3174) read on unit 10.
- **Checked** at 1080p with 4x antialiasing. Willow Springs, time trial, behind the car, wheels
  spinning in the sand: before, the copies in nearly every picture; now none in 45 pictures of two
  drives, one with a roll-over. In frames saved whole the dust lies at the wheels, which it did not
  before. London, a crash into the barrier: 27 pictures as before, mirror right, no soft frame; no dust
  was drawn there, so it only shows that nothing else changed. The new test, `rt_used_units.py` and
  eleven other renderer tests pass; the layer and the main patch rebuild the source exactly.
- **Not checked.** Tyre smoke on tarmac. The cost of the copy was not measured.
- **Left as it is.** The same draw compares the dust's depth (unit 4) with the scene's to keep the edges
  of cars free of it. That surface is still not found on unit 4, so dust is laid on evenly and can
  overlap an edge by a pixel or two.
- **Failed attempts.** London, a barrier at 36 mph: not seen. Willow Springs in the bumper view: not seen.
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c` (`patches/incremental/gt6-corner-units.patch`, main
  patch refreshed), `scripts/test/rt_corner_units.py`.

## 2026-12-27 - Fixed: the throttle stayed down after its key was let go; steering keys act at once

- **Symptom.** Racing with the keyboard: keys act late, and the throttle stays fully pressed for
  about a second after W is let go.
- **Cause, throttle.** The game reads two words for a button: down or not, and how hard
  (0-255). With no controller and no `SDL2.dll`, port 0's state was only cleared when the empty
  controller slot was looked at again, once a second. The first word went at once, the
  second stayed at 255. So did the brake. Builds with `SDL2.dll`, which the
  player's build fetches, start from a clean state each time: 0.2.0 built that way
  lets go after 22 ms.
- **Cause, steering.** The port eased A and D in over 110 ms, on top of the game, which turns the
  wheels gradually itself.
- **Fix.** The slot's state is put to rest at every poll (`pad_poll_xinput`). `GT6_KBM_STEER_MS` is 0 now
  (110: as before).
- **Measured** in a London time trial at 1080p, keys posted to the window, values watched in the
  game's memory, median of 10:

  | | before | now |
  |---|---|---|
  | W let go: pressure 0 in the game's pad data | 587 ms | 18 ms |
  | W let go: throttle in the car closed | about 860 ms | about 290 ms |
  | D pressed: stick at its end | 112 ms | 11 ms |
  | D pressed: wheels start to turn / full lock | 45 / 460 ms | 28 / 410 ms |

- **Left as it is.** The game moves its own throttle value over about 0.23 s, both ways, also in 0.2.0.
  Assumed to be the original's smoothing for buttons; not compared with a PS3 or RPCS3.
- **Not checked.** A real keyboard; the tests post the keys. The delay from the game to the screen.
- **Files.** `src/gt6_kbm.cpp`, runtime `libs/input/cellPad.c`
  (`patches/incremental/gt6-key-release.patch`, main patch refreshed), `scripts/test/pad_release.py`.

## 2026-12-27 - Known fault, left as it is: "Insufficient free space" when opening Quick Match

- **Symptom.** "Insufficient free space on Hard Disk Drive (HDD). At least 32MB required.
  0x00000001 [647]" right after the game has read `event_list.xml`. It has nothing to do with
  the space on the disk: the game shows this text when a step in one of its databases fails.
- **When.** Not every time. Seen in six logs: with the Python server and the stand-in for the
  Cloudflare service on 2026-12-26, and with the published service on 2026-12-27. Two other logs
  read the list without it. In the logs looked at the game then fetched the races
  (`event_8.xml`) as usual.
- **Cause.** Not known. 1 is SQLite's general error, not 11, a damaged database, so nothing
  points to a damaged save. 647 is probably a line of a menu script (assumption): the one place
  in the executable that passes 647 is a library's own debug message. The statement
  that fails could be read from a running game's memory; that was not done.
- **Decision.** Left as a known fault on the user's word; no fix.
- **Files.** None.

## 2026-12-27 - Fixed: no shader compiler library on a PC without Python

- **Symptom.** A trial build with the downloaded tools only, for release 0.2.0: "Not available,
  continuing without it" while fetching the libraries.
- **Cause.** `scripts/dis.py` had the name of a standard module. Python 3.14's `argparse` loads
  `dataclasses`, `inspect` and then `dis`, and got ours. So `get_dxc.py` stopped, and such a
  PC built the game without DXC. Older Pythons do not load `dis` there, so it never
  showed with an installed one.
- **Fix.** The file is now `scripts/elf_dis.py`. `scripts/test/build_tools.py` refuses names of
  standard modules. This was "not checked" in the entry of 2026-12-23.
- **Files.** `scripts/elf_dis.py` and the scripts that import it, `scripts/test/build_tools.py`.

## 2026-12-27 - No music on the main menu: a save damaged by a build of early December

- **Symptom.** My Home is silent. Music starts in the Garage.
- **Cause.** Not the sound code. The save holds a small SQLite database (`game024.db`), and the
  menu's playlist is a query on its table `t_music_files`. In the affected save 31 of its 60 pages
  are zeros, that table among them. This is the damage of the "Old saves stay damaged" entry below,
  and also what shows "Insufficient free space ... 0x0000000b". Saves written since that fix are fine.
- **How it was found.** My Home recorded with the affected save: 40 s of zeros. With a save written
  after the fix: music as soon as the menu opens. The database was then read from the game's memory.
- **What was lost.** The game's own list of 149 tracks, tables that are empty in a new save as well,
  a few version numbers, one paint entry and any small counters. The event and racing gear tables
  were readable.
- **Repair.** The database of a healthy save, without that save's counters, was put in place of the
  damaged one while the game loaded the affected save; the game then saved it itself. No code
  changed, and nothing of it is in the repo (game data). The repaired save replaced the affected
  one on 2026-12-27, with a backup kept.
- **What did not work.** The first tests pressed on into the Garage, where music does play, so the
  silence was missed at first.
- **Files.** None.

## 2026-12-27 - Fixed: the game's pointer was a waiting clock while nothing loaded

- **Symptom.** In the menus the pointer often turned into the game's clock, although nothing was
  loading.
- **Cause.** The game has two pointers of its own, an arrow and a clock. With no widget selected
  it always draws the clock (`func_005B1CEC` at 0x5B2208). With the d-pad that only happens while a
  page loads. With our mouse nothing is selected whenever the pointer is between the buttons.
- **Fix.** With the mouse in use and nothing selected, the arrow stands in for the clock while the
  picture is drawn. The clock stays for a menu that is not ready, a page that takes no input, and
  when a script asks for it. `GT6_KBM_ARROW=0` turns this off.
- **What did not work.** Setting the pointer the menu had chosen (+0x260) back to the arrow: the
  drawing code does not look at it when nothing is selected.
- **Checked.** My Home and Garage, pointer on the same spots before and after: clock, then arrow.
  A click from My Home into the Garage: no clock. Not seen in a picture: a real wait with the clock.
- **How to test.** Move the mouse over empty parts of My Home and the Garage: an arrow everywhere.
- **Files.** `src/gt6_kbm.cpp`.

## 2026-12-26 - London's cockpit: what holds it back, and a switch to leave out the SPUs' edge filter

- **Symptom.** London in the cockpit at 1080p takes about 18 ms a frame, not 16.7.
- **Cause.** The draw thread waits about 4.8 ms a frame for blocks from the five picture workers.
  In that wait two loops of the job at 0x012F2D00 take 48% of the SPU samples: LS 0x6700 31%,
  LS 0x6E88 17%. The first is an edge filter. It works on the 1152x648 copy of the scene; with
  `RSX_SCENE_WIDE` (1080p and up) only its change is enlarged and added to a picture that the
  graphics card has antialiased already (4x MSAA by default).
- **Change.** `GT6_SPU_EDGE=0` leaves the filter out: the row is copied. It stays on by default, so
  nothing changes yet. `GT6_SPU_EDGE=ab` switches it every 2 s, to compare in one scene.
- **Measured.** Filter on and off in turns, four races, from 24 s into the recording: mean of
  the races 18.3 ms with it, 17.4 ms without. Off against its neighbours: -1.03, -1.30, -0.94,
  -1.91 ms (2 or 3 pairs each). 60 fps is the cap, so pieces at 16.7 ms hide part of the gain.
- **What did not work.** Whole races with and without it (two each) could not show this: the car
  stops in another place each time. The jobs were shorter (6.5 to 4.3 ms), the frame time was
  17.7 and 17.8 ms with, 17.5 and 18.2 ms without. The gain guessed beforehand (1.7 ms) was too high.
- **Picture.** Enlarged 3x, cockpit, two races at nearly the same spot: hard to tell apart; fine
  lines a little crisper without it, slanted edges still smooth. Not looked at: replays, photo
  mode, menus, 1440p, 4K, MSAA off.
- **Checked.** `scripts/test/spu_edge.py`; no errors, no soft frames, the save unchanged.
- **What is left.** Without the filter LS 0x6E88 is 35% of the SPU samples in the wait. From its
  operations and two recordings: per pixel it squares the colour, adds what it reads from two rows
  of smaller pictures (taken to be the glow) and puts the sum through a quotient of two
  quadratics (a tone curve). It is needed, and already runs as vector code. Not tried: doing it on
  the graphics card.
- **How to test.** Set `GT6_SPU_EDGE=0`, race at 1080p, look at slanted edges and fine lines.
- **Files.** `src/gt6_spu_native.c`, `src/gt6_debug_export.cpp`, `config/targets.json`,
  `scripts/test/spu_edge.py`. Run `scripts/spu_native_patch.py` before building.

## 2026-12-26 - Fixed: a controller's X did nothing in My Home after the mouse was moved

- **Symptom.** Move the mouse to an empty part of My Home, then press X on a controller:
  nothing happens. The keyboard's Enter worked.
- **Cause.** With the pointer on nothing, nothing is selected. Enter brings the selection back
  first (`nav_held`), the controller's X did not.
- **Fix.** The controller's X counts there too: the first press brings the selection back, the
  next one opens it.
- **Checked.** Same mouse moves and presses: before, My Home stayed; after, the entry opened.
- **Not explained.** A London test stopped at My Home's "Congratulations" message, although X
  was pressed 20 times. In these tests the messages closed with the old version too. That run's
  window had been redrawn from outside; race tests now run without the game's mouse.
- **How to test.** Rest the mouse on an empty part of My Home, press X twice on a controller.
- **Files.** `src/gt6_kbm.cpp`.

## 2026-12-26 - Tests that failed in a fresh checkout, or had fallen behind the runtime

- **Symptom.** `self_read_share`, `fg_refresh_guard`, `issues_85_88` and `issues_89_91` stopped
  at once in a fresh checkout. `dma_fastpaths` and `vertex_write_watch` failed everywhere.
- **Cause.** The first four put their work in `scratch/`, which is not in the repository. The
  other two had not followed the runtime: three frame sets instead of two, a 28th probe switch
  (`SPU_POISON_DMA`), and two variables of the SPU write gate the DMA test did not have.
- **Fix.** The folder is made when it is missing; `vertex_write_watch` takes the number of frame
  sets from the source; the DMA test knows the switch and has the two variables.
- **Checked.** All six pass here; the first four also pass outside the working folder
  (`issues_85_88` and `issues_89_91` in an export of the commit).
- **Files.** Those six in `scripts/test/`, and `dma_fastpaths.c`, `vertex_write_watch.c`.

## 2026-12-26 - Fixed: some race frames were soft

- **Symptom.** Now and then a whole race frame at the old, lower size, with `[scene-wide] ... drawn
  over, not added` in the log. Found by comparing pictures (1 of 12). None logged in the races up to
  2026-12-26 00:02; in most races from 00:07 on the message reached its limit of 200 lines.
- **Cause.** Batches take turns in three sets (`FrameSet`). The buffer a present shows
  (`disp_src`) was set for a present and not cleared when the set was used again.
  `split_present()` runs for every batch, so one that shows nothing still took that old buffer as
  shown, and the kept copy of a scene just made in it was dropped. The SPUs' small picture then
  replaced the sharp scene. All 11 drops in one race came 12 batches after a present of the same
  buffer, in the same set.
- **Since when.** The missing clear is probably older. The change from two sets to three
  (`RSX_REPLAY_OVERLAP`) came with the first logged case, and most likely made the match common;
  not proven. Its switch does not go back to two sets.
- **Fix.** `rt_submit()` clears it with the set's other fields. No switch: the old value was never
  meant to be read.
- **Result.** London at 1080p twice, the city and the kart hall at 4K: 0 messages, before up to
  200 (the limit) each. Game flips not lower, no D3D errors, saves unchanged. Not tested: replays.
- **Wrong on the way.** `RSX_READBACK_MODE=2` and `RSX_REPLAY_OVERLAP=0` were suspected and each
  tried alone: still soft (15 and 12 batches before the limit, 15 as normal). A present overtaking
  the SPUs' picture was suspected too; `RSX_FLIPDBG` showed that no such present was there.
- **Lesson.** The message was in the logs of nearly every race for a day and was not looked at.
  The race script now counts it.
- **How to test.** Any race at 1080p or above: no single frames that turn soft, and no
  `drawn over, not added` in the log.
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c` (`patches/incremental/gt6-stale-shown-buffer.patch`);
  `scripts/test/replay_overlap.py`.

## 2026-12-26 - Sharper textures at no measured cost

- **Wanted.** A better picture on a 1080p screen, where the graphics card is only a third busy.
- **Cause.** With antialiasing the renderer already runs each pixel's program once per sample
  (`RSX_SSAA`), four times at 4x. The mip level of a texture was still chosen for one run a pixel.
- **Change.** `RSX_LOD_BIAS` (-1 for GT6, set in `src/main.cpp`; `0` off): one level finer at four
  samples, half a level at two. None without antialiasing, with `RSX_SSAA=0`, or with DLSS or
  DLAA (upscaling keeps its own bias). It sits in the samplers, so no shader changes.
- **Result.** Small but visible: posters, window frames, fences and the crowd are crisper. London
  behind the car, 1080p, the mean difference between neighbouring pixels in fixed areas (four
  pictures without, three with): buildings and signs +4 to +8%, barrier +5%, road under 1%.
- **Cost.** None seen: 34% GPU load and 96 W in both races, same game flips.
- **Checked.** Cockpit and outside views in London, no speckle in still pictures. Not judged:
  shimmer at speed, other courses, menus closely, 4K, two players.
- **Seen on the way: some race frames are soft.** One of the pictures showed the whole scene at the
  old size, with `[scene-wide] ... drawn over, not added` in the log of every London race looked
  at from 2026-12-26 00:07 on. The kept copy of the scene is dropped before the SPUs' picture
  comes. Older than this change; fixed in the entry above.
- **Measuring trap.** With the screen asleep and `vsync = true` the game presents 6 frames a
  second. Measure with the screen on, or with `vsync = false`.
- **How to test.** Any race at 1080p with 4x antialiasing: look at signs, fences and buildings. If
  distant fences or grass sparkle while driving, start with `RSX_LOD_BIAS=-0.5` or `0`.
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c`; `patches/incremental/gt6-texture-lod-bias.patch`;
  `src/main.cpp`, `src/gt6_debug_export.cpp`; `scripts/test/texture_lod_bias.py` (new).

## 2026-12-26 - Faster at 4K: a draw that reads its own target copies only what changed

- **Symptom.** 250 MiB of picture copies a batch in a city race at 4K.
- **Cause.** D3D12 cannot read a target while drawing into it, so such a draw reads a copy taken
  just before. GT6's glow is some twenty small passes over one surface, kept as large as the
  picture; each took a copy of all of it, for passes down to 60x32 pixels.
- **Change.** The copy is kept, and the next one brings over only what was drawn into since
  (`RSX_SELF_DIRTY`, on; `0` off). A draw can reach no further than its scissor. Everything else
  that writes to a target makes the whole copy out of date, and so does the start of a batch.
  Targets with antialiasing are left as they were.
- **Result**, city race at 4K, last 25 s: 19.67 ms a frame off; 19.02 and 19.03 on (3%). Copies
  251 -> 113 MiB a batch. London cockpit at 1080p: no change (17.66 ms).
- **Checked.** With `RSX_SELF_DIRTY=2` copies are compared with their targets on the GPU: city 2,300,
  kart hall 1,900, London 2,000, none wrong. Pictures right, no D3D errors, saves unchanged. Not
  tested: replays, the showroom, GT5 and GT5 Prologue.
- **Before that:** `RSX_SELF_SCISSOR=1`, which copies only where the draw itself writes, showed the
  most there is to gain (18.0 and 18.7 ms). It stays off, as it is wrong for a draw that reads
  elsewhere.
- **How to test.** A race at 4K: same picture, a little faster. If the glow or a blur looks wrong,
  set `RSX_SELF_DIRTY=0`.
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c`
  (`patches/incremental/gt6-snapshot-changes.patch`), `src/gt6_debug_export.cpp`,
  `scripts/test/self_read_dirty.py`, `scripts/test/self_read_share.py`.

## 2026-12-26 - Faster at 4K: no scene resolve for draws that do not read the scene

- **Symptom.** The kart hall at 4K with 4x antialiasing ran at about 22 FPS before the start
  of a race (noted as open in the entry on 4K below).
- **Cause.** GPU time, and most of it between the draws: 9.0 of 10.9 ms a batch, 6.1 ms in gaps
  with a resolve, 22 of them a batch, about 70 a frame. Before a draw every target bound to it
  is made ready for reading, which for the scene means resolving all of its antialiased
  pixels. GT6 leaves the scene bound on units that a draw's program does not sample. Such units
  were left out for the target a draw writes to, but not for other targets.
- **Fix.** Only targets on units the program samples are made ready (`RSX_RT_USED`, on;
  `0` off).
- **Result** at 4K, frames in 5 s:

  | | off | on |
  |---|---|---|
  | kart hall, before the start | 90 to 136 | 142 to 176 (mostly 150, the title's 30 FPS there) |
  | kart hall, race | 220 to 231 | 224 to 238 |
  | city race, two races each | 246, 246 | 253, 256 |

  London cockpit at 1080p: 17.73 ms, as before (17.65).
- **Checked.** City, kart hall and London pictures agree with those without it, no D3D errors,
  saves unchanged. The kart hall's floor is brighter in some races than in others, with the fix
  and without; why is not known. Not tested: replays, the showroom, GT5 and GT5 Prologue.
- **Measuring.** `RSX_GPU_DRAWTIME=3` now says what was done in each gap (resolve, copy, clear,
  another target). First guess, wrong as the main cause: the copies for draws that read their
  own target (27 a frame there, 16 in the race). They cost 1.7 ms a batch (cheaper
  since the entry above).
- **Tests.** New: `scripts/test/rt_used_units.py`. `self_read_share.py` failed since the change
  of `RSX_SELF_EPOCH` for the London replay; it now checks that rule.
- **How to test.** A kart hall race at 4K: the scene before the start is smooth. If
  something that mirrors or blurs the scene looks wrong or old, set `RSX_RT_USED=0`.
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c`
  (`patches/incremental/gt6-used-targets.patch`), `src/gt6_debug_export.cpp`,
  `scripts/test/rt_used_units.py`, `scripts/test/self_read_share.py`.

## 2026-12-26 - Fixed: coloured blocks on a cockpit's dashboard

- **Symptom.** Yellow and green striped blocks where the warning lights and the display of
  the dashboard are (London, cockpit view); there in most frames, gone in others.
- **Cause.** GT6 uses the surface at `0x02200000` for several things in a frame: a shadow depth
  buffer, later the 512x512 picture of the dashboard's lights as colour, then the glow. The
  renderer gives a texture there the depth when no colour was drawn at the address in the same
  batch (`RT_DEPTH_FIRST`, for GT5 Prologue). With a batch boundary between drawing the lights
  and reading them the dashboard got the depth: 1,108 of 1,504 reads in one race.
- **Fix.** The one drawn last wins (`RT_DEPTH_NEWEST`, on; `0` off).
- **Checked.** All 1,956 reads of a race get the lights; eight cockpit pictures clean;
  London, a 4K city race and the kart hall look right, no D3D errors, frame time unchanged.
  The new test runs the rule on random draw orders. The lights are dark in these pictures: a
  lit one was not seen. Not tested: replays, GT5 and GT5 Prologue.
- **Wrong turn.** The stripes looked like the half-float glow read as 8-bit colour; the trace
  (`RT_TEXDBG_RAW=2200000`) showed the depth instead. The blocks were in the earlier cockpit
  pictures of this day too, which were noted as right.
- **How to test.** A race from the cockpit: the dashboard shows no coloured blocks.
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c`
  (`patches/incremental/gt6-newest-surface.patch`), `src/gt6_debug_export.cpp`,
  `scripts/test/rt_depth_newest.py`.

## 2026-12-26 - Steadier: the picture jobs start when written, not with the car jobs

- **Symptom.** In the London cockpit at 1080p about one frame in nine took 19.5 ms or more
  (about 21), the others 17.
- **Cause.** GT6 writes five picture jobs (`0x012F2D00`) into the list of `GPUSyncArray`
  (workload 5) just after its flip, but the kick comes 6 to 7 ms later, with the car jobs. The
  job manager also looks at the place after the last published job, so a lane that was still
  trying took them at once. When every lane had left, they ran with the car jobs and held the
  lanes the main thread waits for.
- **Change.** The list also starts when its next command can run (`SPURS_WWS_EARLY=5`, set for
  GT6 by `src/main.cpp`; `0` off).
- **Result**, London cockpit 1080p, 8 s a race, three races off and four on:

  | | off | on |
  |---|---|---|
  | mean | 17.68 ms | 17.67 ms |
  | median | 17.36 ms | 17.52 ms |
  | 95th percentile | 20.76 ms | 19.90 ms |
  | frames of 19.5 ms or more | 11.4% | 6.9% |
  | standard deviation | 1.53 ms | 1.20 ms |

  So steadier, not faster: the median is 0.16 ms worse. City at 4K, one race off and two on:
  mean 20.42 / 20.45 and 20.39 ms, standard deviation 3.92 / 2.97 and 2.90.
- **Checked.** No stalls, saves unchanged, pictures right, `wws_early` and `wws_dead_flag` pass.
- **Failed attempts.** (1) The first form looked only at published jobs and never fired.
  (2) Pinning the workload's lanes to cores (`SPURS_LANE_CPU_WIDS=5`): jobs 8-10% shorter,
  mean 17.68 -> 17.47, but worse slow frames; with whole cores 17.74, with the last cores
  hard-pinned 19.0. Taken out or left off.
- **How to test.** A race from the cockpit should hitch less. With
  `SPURS_WWS_EARLY=0` it is as before.
- **Files.** Runtime `libs/spurs/cellSpurs.c`, `include/ps3emu/timeline.h`
  (`patches/incremental/gt6-early-jobs.patch`), `src/main.cpp`, `src/gt6_debug_export.cpp`,
  `scripts/test/wws_early.*`.

## 2026-12-26 - Faster: the car models' SPU job uses FMA and keeps its registers

- **Symptom.** London time trial at 1080p: 60 fps from the bumper, about 51 from the cockpit
  and outside (the driving stretch 8-16 s after the change of view).
- **Cause.** Job body `0x012BAF80` (it builds and culls the car meshes) takes 16 ms of lane
  time a frame from the bumper and 38 from the cockpit. The main thread waits for it, so the
  scene, its pixels and the picture jobs start late. Its 1,434 multiply-adds each ran as four
  lanes through `double`: GT5's targets have FMA copies of hot bodies (`spu_fma_images`),
  GT6's had none.
- **Change.** (1) `spu_fma_images` for seven GT6 bodies, on by default (`spu_fma_default`),
  built for AVX2 + FMA and checked at start (CPU, Windows, content of the memory); otherwise
  the old code runs. `GT6_SPU_FMA=0` turns it off. The copies keep the SPU's float range where
  the original has it. (2) Eight loops of the body merged by `spu_region.py`
  (`GT6_SPU_REGION=0` off). (3) A new PGO profile (two races, 1080p) that knows both.
- **Result**, cockpit stretch, one race each, mean frame: 19.7 ms without FMA, 17.9 with it;
  then 17.8 without the merged loops and 17.6 with them; the median 19.4 -> 16.9. The body
  38 -> 30 ms. City at 4K, both off / on: 21.1 -> 20.4 ms. The new profile makes the smaller
  jobs 8-15% shorter from the bumper, the frame no shorter.
  Still about 57 fps in the cockpit, not 60.
- **Checked.** 96 states taken in the race, 12 at each loop: registers and local store
  identical for the FMA copy, the merged loops and both together. Pictures of the city at 4K
  and the cockpit are right except for coloured blocks on the dashboard, which are there without
  this change too (fixed above); no D3D errors, saves unchanged. Not tested: a PC without AVX2
  (only the check itself), other courses, replays.
- **Wrong turns.** `0x011FA900` was in the FMA list too and took 10% longer in its unprofiled
  copy: left out. `spu_loop_bench.py --block` also stopped the switch into a merged loop, so
  that loop never ran and every state "differed": fixed there. The profiler's busiest address,
  0x052F0, is the picture job waiting for the GPU's pixels, not work.
- **Also.** `scripts/test/audio_native.py` no longer compiled (the registry's flat table needs
  `windows.h`).
- **How to test.** A race from the cockpit: smoother, same picture. An existing checkout needs
  `python scripts/spu_region.py`, then a build. If car bodies look wrong: `GT6_SPU_FMA=0`,
  then `GT6_SPU_REGION=0`.
- **Files.** `config/targets.json`, `CMakeLists.txt`, `src/gt6_audio_native.cpp`,
  `scripts/test/spu_fma_default.*`, `scripts/test/spu_loop_bench.py`,
  `scripts/test/audio_registry.c`.

## 2026-12-26 - Fixed: a mouse nobody touches held My Home against the controller

- **Symptom.** With the pointer resting over the game window, L1/R1 on a controller did
  nothing in My Home: the page came straight back. Found when three test races stopped there.
- **Cause.** Windows sends a mouse move when a window opens or changes under a still pointer.
  That switched the menus to the mouse, and only the directions and the keyboard's L1/R1
  switched them back, not the controller's.
- **Fix.** A move that leaves the pointer where it was is ignored, and the controller's L1/R1
  count as using the controller (`g_pad_title_buttons`).
- **Checked.** The same boots with the pointer still over the menu: six reached their race.
  Moving the mouse by hand afterwards was not tested.
- **How to test.** Rest the mouse on the game window, then use L1/R1 in My Home; then move the
  mouse: it must select again.
- **Files.** `src/gt6_kbm.cpp`; runtime `libs/input/cellPad.c`
  (`patches/incremental/gt6-pad-over-mouse.patch`).

## 2026-12-26 - New: public lobbies through a service on Cloudflare, races still direct

- **Why.** A player's own server needs three open ports, so strangers could not simply meet.
  Wanted: a server browser with every public lobby, nothing to set up in a router, races
  straight between the PCs, and as few Cloudflare requests as possible.
- **What.** `server/cloud`: one Worker and one Durable Object with the rooms and web services
  of the Python server, one WebSocket a player. In the runtime: that line and a web server
  inside the game (`np_cloud.c`), direct ways with STUN and hole punching and a TURN relay as
  the fallback (`np_path.c`, `np_stun.c`), streams over the race socket (`np_stream.c`). GT6's
  own Lobby is the server browser. The server address decides: `https://` is the service,
  anything else the Python server as before.
- **New settings.** `online.friends`, `online.blocked`, `online.hide_address` (launcher and
  `gt6_settings.toml`). Chat and message floods are limited by the service.
- **Requests.** Lobby, practice, one race and leaving it, two players: 65 messages and two
  sign-ins, which Cloudflare would count as 5 to 6 requests to the object (and 2 to the
  Worker). No message while driving. How: no heartbeat, 20 ms batches, presence put
  off, 17 of 18 web requests answered inside the game.
- **Tests.** `scripts/test/online_cloud.mjs`, `online_cloud_client.mjs` (direct, relayed, hidden
  address, lost packets), `online_server.py`, the runtime's network tests: passed. Two games
  on one PC against the stand-in (`server/cloud/local`): lobby, race and leaving; practice laps
  through the relay (`PS3_NET_RELAY=2`); Quick Match up to the screens before the race.
  Then in Cloudflare's own runtime (wrangler 4.177.0, workerd 2026-12-17, on this PC, nothing
  published): both service tests with the same message counts, and a real pause of 15 s after
  which the lobby and its players were still there.
  Then put online (free plan, no relay): the game's network code in two test clients (direct
  after 1.4 s, 2 messages each; a wrong key for a taken name refused; a lobby still there after
  40 s of silence), Cloudflare's STUN from one home connection, and two games on one PC:
  lobby, joining, practice, a race with both cars.
  **Not tested:** Cloudflare's TURN, two PCs in different homes, more than two
  players, Hide my internet address in the game (only in the test client).
- **Found with the service online: a save belongs to one online name.** The second game was
  refused the Lobby, "You cannot go any further without signing in", though its line was up
  and the login answered as in the first. Its save had been online as another name. The menu
  asks `LoginUtil::makeSureLogin`, which said no without a request; the old name was in
  the game's memory, and with a save never used online the same name got in. GT6's own
  rule, not changed; said in `docs/ONLINE.md`. Restarting the game did not help.
- **The account's part of the address changed afterwards.** The old address was dead at the
  first look, the new one answered about two and a half minutes later (TLS handshake failure until
  then), without publishing again and with the names kept. Sign-in, a lobby for two and 40 s
  of silence passed there; a name taken under the old address is refused, as its key differs.
- **No Online page in the launcher.** The Rust launcher has `settings_schema.json` built in, and
  its exe was older than the page, which had only been looked at in the Python launcher. Built
  again, no source changed; its 18 tests pass, and the page saves its values.
- **Wrong turns.** Relay limits kept in memory only were lost whenever the object slept: now in
  its database. Holding back every request until this PC's address was known also held back
  the request for a relay key: only creating and joining a room wait now. A helper that read
  the friends and blocked lists in a loop hid the names from the launcher's test.
- **Found by Cloudflare's runtime.** After a pause two players who had joined in the same
  millisecond could change places in the lobby's order, which decides who becomes the next host:
  the order comes from the time of joining, and the runtime gives the connections back in another
  order than the stand-in did. Join times in a room now always differ (`hub.js`, `sit`), and
  the stand-in gives them back reversed.
- **Seen on the way, not new** (the Python server does the same). After both players leave a
  race early the lounge goes on saying the event is under way and the host cannot start
  another within half a minute; and a host already on track sees no name for a player who
  comes later. Not looked into.
- **How to test.** `node --no-warnings server/cloud/local/local.mjs --trace`, server address
  `http://127.0.0.1:8787`, then My Home > Lobby > Create New. Two copies on one PC:
  `docs/ONLINE.md`.
- **Files.** `server/cloud/` (new), `src/gt6_online.cpp`, `src/gt6_settings.*`,
  `launcher/modern/settings_schema.json`, `scripts/test/online_*`, `docs/ONLINE.md`,
  `docs/plan-multiplayer.md`; runtime `libs/network/` (`gt6-online-cloud.patch`).

## 2026-12-26 - New: contact shadows

- **Why.** GT6 has no ambient occlusion: the ground under a car, kerbs and the foot of walls
  are as bright as open ground, so things look as if they float a little.
- **What.** Once a scene, when GT6 leaves its scene target with everything solid drawn and
  before glass, smoke, mirror, glow and HUD: the depth as distance at half size, how much is
  covered within 0.7 m of each point (12 samples), and that, smoothed without crossing edges,
  times the scene's colour. The camera is read from c[20..23], which every draw carries; with
  no plain perspective there, or two players on one screen, nothing is drawn.
- **Switches.** F1 > VIDEO > Contact shadows and `video.contact_shadows` (on; applies live);
  `RSX_AO=0` off. `RSX_AO_RADIUS`, `RSX_AO_STRENGTH`, `RSX_AO_VIEW` (1 shadows alone, 2 left
  half only, 3 both, 4 on and off in turns), `RSX_AO_LOG`, `RSX_AO_TIME`.
- **Tests.** 1080p, London time trial: menu, bumper, cockpit and outside views; 2560x1080,
  High Speed Ring; 3840x2160, London. GPU time a scene (`RSX_AO_TIME`): 0.15 to 0.2 ms, at
  4K 0.6 ms. Frames flipped in 5 s
  from behind the car: 288 to 292 with, 288 to 291 without. `scripts/test/contact_shadows.py`
  runs the shaders on a made-up scene. Not tested: two players, other makes of GPU.
- **Wrong turn.** The first pictures were white: a helper read every setting through one
  `getenv`, and `getenv_cache.h` keeps one name per call site, so all returned `RSX_AO`'s
  value and the test view was on. `(getenv)(name)` goes round the cache; the test checks it.
  The interpreter's `RSX_SHADER_INTERP_PSO_DISK` and `_ASYNC` (both off) had the same slip;
  put right (compiled, not run).
- **Seen on the way.** The outside and cockpit views run at 57 to 58 FPS in London, with and
  without the shadows. Not looked into. `scripts/test/settings_test.ps1` counted the VIDEO rows
  without the DLSS ones: put right; so were those from CONTROLLERS on, counted for
  an older order of the pages. It passes to the end now.
  That test also started the game on the player's own saves, where GT6 rewrites its backup save
  at start, and sent its keys to whichever game had a settings page. It now keeps the saves and
  puts them back, refuses while a game or another test runs, and finds its own window by process
  (run with the game: it had changed four save files, all put back, same checksums as before).
- **How to test.** Any race from behind the car: press F1, VIDEO, switch Contact shadows off
  and on, and look at the ground by the tyres and at the foot of the barriers.
- **Files.** Runtime `libs/video/rsx_ao.inc` (new), `libs/video/rsx_d3d12_backend.c`,
  `libs/video/rsx_fp_interp_backend.inc`;
  `src/main.cpp`, `src/gt6_settings*`, `src/gt6_debug_export.cpp`, `launcher/`,
  `scripts/test/contact_shadows.py`, `scripts/test/recomplauncher_manifest.py`,
  `scripts/test/settings_test.ps1`.

## 2026-12-26 - Faster at 4K: no wait before a present, quicker copies for the title

- **Found.** The city at 4K, 21 ms a frame with the GPU busy for 13 of them. In two
  frames of three the replay thread waited about 4 ms for the GPU before it
  replayed the batch that ends in a present (2.7 ms a frame; at 1080p 0.02).
  Then five SPU lanes waited for the scene's pixels: the drawing itself, and
  1.5 ms more to copy them.
- **A presenting batch no longer waits for the one before**
  (`RSX_PRESENT_OVERLAP`, on; `=0` off). `RSX_REPLAY_OVERLAP` left presents out.
  What only presents use (view slots of the shown image and of the output pass,
  the overlay) is shared from one present to the next, so the wait stays when the
  batch before was a present too, and for picture dumps and Frame Generation.
  4K city, in turns: 21.07 (±0.23) -> 20.36 (±0.08) ms. 1080p: 16.8 -> 16.7, no
  difference worth the name; that race is at 60 FPS anyway.
- **The second copy of the scene's pixels goes past the caches**
  (`RSX_LRB_STREAM`, on; `=0` off). Each pixel is written to two places, 11 MB a
  frame; the jobs read the first. 4K city, in turns: 0.99 -> 0.71 ms for the two
  pieces of the scene (frame 21.22 -> 20.92 ms, within the noise).
- **The glow at 4K takes the quick way too** (`RSX_LRB_SIMD=0`: off). Its target is
  larger than the title's there, and such copies still went pixel by pixel.
  0.40 ms (city) -> 0.25 ms (kart hall, a separate race).
- **The output pass only runs for what is shown.** When the window has another
  size than the picture, every batch scaled the back buffer, shown or not. That is
  GPU time for nothing, and its view slot could be rewritten while the shown
  picture was still being scaled. Found by reading; no wrong picture was ever seen.
- **Failed on the way.**
  - Waiting SPU lanes that help to copy the pixels: 1.37 -> 1.30 ms at 4K, nothing at
    1080p. The time is memory's, more threads do not shorten it. Removed.
  - Touching the pixels' pages while the GPU still draws, because Windows' write
    tracking makes the first write to a page slow. True in a test (1.3 -> 0.3 ms),
    not in the game (1.47 -> 1.47): there the pages had been touched already. Removed.
- **Tests.** New: `scripts/test/readback_rows.py` (every quick copy writes the same
  guest memory as the plain one, 72 shapes). Extended: `replay_overlap.py` (presents,
  a fifth way to break it), `rt_index.py` (`RSX_LRB_STREAM`). `PS3_TIMELINE` has two
  more marks: `Q` with a = 3, and `i`/`I` for one large copy. In the game: city at 4K
  and 1080p, kart hall at 4K; no errors, pictures looked at, save unchanged.
- **Still slow.** The kart hall at 4K: 45 FPS while driving, but 21 (48 ms a frame) in the
  12 s recorded at the start of the race, where the scene's pixels were in 25 ms after
  the replay. Not looked into, and not compared with the build before
  (found and fixed on 2026-12-26, above).
- **To test.** Races at 1080p and 4K: same picture, smoother at 4K. If the picture
  flickers or jumps back, set `RSX_PRESENT_OVERLAP=0`. Not tried: replays, photo
  mode, race end, and a window of another size than the picture.
- **Files.** Runtime: `libs/video/rsx_d3d12_backend.c`, `include/ps3emu/timeline.h`;
  patches `gt6-readback-rows`, `gt6-present-overlap`. Here: `src/gt6_debug_export.cpp`,
  the tests above.

## 2026-12-26 - Fixed: the scene before a race was smeared, menu text sharp

- **Symptom.** Sometimes, in the menus before a race and in the camera flight after Start,
  the whole scene was smeared in long streaks. Seen in London and at High Speed Ring, at
  1080p and 1440p.
- **Cause.** It is GT6's motion blur. For each pixel it works out from the scene's depth and
  a matrix how far that point moved since the frame before. In the captures it asked for
  1 to 4 pixels, but the depth it was given read as "at the lens", where the same matrix
  gives about 18. With `RSX_SCENE_WIDE` the scene is window-sized and uses the shared depth
  buffer, so the blur reads a copy of that. The copy was made only after a draw to the first
  target ever seen with that depth address. GT6 draws its scene into four targets in turn and
  its reflection cubes use the same address, so the copy was old or never made. The fix of
  2026-12-14 for replays only covers a scene that is not window-sized. While the camera
  stands still nothing is blurred, hence "sometimes".
- **Fix.** The copy is made after any window-sized target drawn with that depth surface, and
  scaled by that target's size; none when nothing has read it for 240 batches.
  `RSX_DZ_SCENE=0`: as before.
- **Tests.** London, Time Trial menu, same camera flight at 1080p: smeared in 8 captures
  before and with `RSX_DZ_SCENE=0`, sharp with `RSX_SCENE_WIDE=0` and with the fix (29
  pictures, 28 s), also sharp at 2560x1440 and in the flight after Start. High Speed Ring
  was not run again. `scripts/test/depth_copy_scene.py`. Not compared with a PS3 or RPCS3.
- **Wrong turn.** The first captures were searched for passes of 576x324, their size at
  720p; at 1080p they are 648x486 (`RSX_CAP_BLIT=648` finds them).
- **Left as it is.** The first blurred frame after a long pause can still read an old copy
  when it comes in a later batch than its scene. Not seen.
- **How to test.** Arcade, Time Trial, City Courses, London: leave the menu open while the
  camera moves. The buildings stay sharp but for a slight blur.
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c`; `scripts/test/depth_copy_scene.py`.

## 2026-12-26 - Fixed: the FPS in the window title was far too high

- **Symptom.** The title said 238 FPS where the game runs at 60.
- **Cause.** It counted every batch handed to the GPU; GT6 hands a race frame over in
  several. The draw count was that of the last batch only.
- **Fix.** Counted are the frames the game flips to, plus generated ones; "draws" is the
  mean of a whole frame. Without `RSX_DISPLAY_SPLIT`, as before.
- **Tests.** London at 1080p: the title said 60.00 while driving; the renderer's own line
  said 298 to 300 flips in 5 s, for 2012 to 2124 batches (about 400 a second).
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c`.

## 2026-12-26 - Fixed: the GPU hung on a race's first frame

- **Symptom.** City race, 1080p: the picture stops on the first race frame, black but
  for the displays, clock at 0:00.000. `run.err`: `[renderer-fatal] operation=replay
  fence wait hr=0x887A0006` (device hung); Windows logs `nvlddmkm` 153 at that time.
  Three times today: the first race of a build with the lane change below, the sixth of
  six more city starts and the second of two after that, both without it.
- **Cause.** Since `RSX_REPLAY_OVERLAP` the per-draw texture view slots are kept twice and
  each batch of draws uses the other half. The shader interpreter, which stands in while
  a real shader compiles, still worked out a draw's slot from the start of the first half.
  In every other batch it so bound views left by an earlier one, whose textures may be
  gone. A race's first frames are where most draws wait for their shaders. The halves
  take turns also with `RSX_REPLAY_OVERLAP=0`, so that switch does not avoid it;
  `RSX_SHADER_INTERP=0` should (not run).
- **How it was found.** `RSX_DRED=1` gave only "a draw", as the driver drops marker names.
  The report now counts markers and names the draw: one of the displays, both
  interpreters in use, four pipelines pending.
- **Fix.** The interpreter uses `DRAW_SRV(d)`, like every other place.
- **Tests.** City race at 720p with every draw through the interpreter
  (`RSX_SHADER_INTERP=f RSX_SHADER_INTERP_VP=f`), once each: the old build lost the
  device with the same error before the race began, the fixed one drew 4.2 million
  such draws, no error, picture right. `scripts/test/draw_view_slot.py` fails on the old
  code and passes now. Six normal city starts at 1080p and seven later races on three
  courses: no hang.
- **Wrong turns.** The lane change (the hang came without it). A shader that loops too
  long: in this PC's 18666 compiled shaders no loop can run away. The interpreter's
  program buffers: shared, but every write waits for the GPU. That check led me to call
  the interpreter ruled out too early; its views were not looked at.
- **Also fixed on the way,** not this hang: a surface made anew had its fixed view slot
  written while the GPU might still read it for the batch before. It waits now.
- **Added.** `RSX_DRED_OUT=<folder>`: at a hang the draw's programs, constants and indices
  are saved there (title data: never commit them).
- **Files.** Runtime `libs/video/rsx_fp_interp_backend.inc`,
  `libs/video/rsx_d3d12_backend.c`; `scripts/test/draw_view_slot.py`.

## 2026-12-26 - Faster: waking the SPU lanes when the picture jobs come late

- **Symptom.** With frames near 17 ms the five picture jobs often ran on three lanes, and
  the last one ended about 3 ms later than with five.
- **Cause.** In the kart hall the title kicks about 1 ms before it publishes the jobs; by
  then the lanes sleep (1 to 1.5 ms) or have left, and the first one awake takes two.
- **Fix.** The first job taken wakes the sleeping lanes, sends in those that left, and
  starts the time the others are waited for. `SPURS_SHARE_CALL` (on; `0` off).
- **Result.** Off and on taking turns of a second within a race, 1080p, 16 turns each:

  | Course | off | on |
  |---|---|---|
  | city | 17.1 (+-0.3) ms | 16.8 (+-0.1) ms, 59.6 fps |
  | kart hall | 19.0 (+-0.6) ms | 17.6 (+-0.4) ms, 56.8 fps |

  An earlier form in the kart hall: 17.4 (+-0.3) to 16.8 (+-0.1). Outdoors no difference:
  there two lanes are still busy with other jobs.
- **Left out.** A sleeping lane that also watched the list for new jobs: no better.
- **Test.** `scripts/test/spurs_lane_share.py`: jobs published late get one lane each in
  300 of 300 passes, 0 of 300 without.
- **Files.** Runtime `libs/spurs/cellSpurs.c`, `include/ps3emu/timeline.h`;
  `src/gt6_debug_export.cpp`; `scripts/test/spurs_lane_share.py`.

## 2026-12-26 - Measured: races at 1440p and 4K

- One race of each, frames of 24 s, RTX 3070, no errors:

  | Course | 1440p | 4K |
  |---|---|---|
  | city | 17.0 ms (59 fps) | 21.1 ms (47 fps) |
  | outdoor | 17.5 ms (57 fps) | not run |
  | kart hall | 18.0 ms (56 fps) | not run |

- The city's 1440p race was run before the lane change above, the others with it.
- In all of them the main thread mostly waits for the SPU picture jobs and the pixels
  they read; at 4K 14.5 ms of a frame, at 1440p in the city 7.
- The GPU works 29% of the time at 1080p, 39% at 1440p and 62% at 4K (city; about 5, 7
  and 13 ms a frame). So 4K is not limited by the GPU alone: the frame waits for the
  scene to be drawn, then for the SPU jobs that read it, one after the other. That chain
  is where to look next for 4K.

## 2026-12-26 - Faster: the walk to the scene's copy (hand-over, SPU pixels)

- **Symptom.** From the end of the picture jobs until the title is told that the
  scene is copied: 4 to 7 ms a frame, with the main thread waiting.
- **Cause 1.** Draws are handed to the replay thread early (`RSX_EARLY_FLUSH`), but
  only while the GPU is idle. In half the frames of a city race that was so again
  just before the walk's end; the copy's batch then waited for all of that replay.
  Such frames were told after 6.05 ms, the others after 3.85.
- **Fix 1.** `RSX_EARLY_TAIL` (a number of draws, e.g. 120): no early hand-over when fewer than that
  are left, going by the frame before. No gain on
  three courses (off/on: 16.9/16.9, 17.9/18.1, 16.9/17.0 ms), so it is off by default.
- **Cause 2.** The search for pixels the SPUs stored into a display buffer
  (`rsx_d3d12_spu_pixels`) runs at every label the walker passes and looked at every row of
  every buffer: about 7% of the walker's time.
- **Fix 2** (in `RSX_SPX_FAST`, `=0` off). One bit per 8 KB says whether anything was
  stored there; clean rows are passed over. At a row's ends a whole word is taken at
  once, too. Nothing new: 110 to 3 us a search; 60 new rows: 103 to 11 us. See below.
- **Also.** Pipelines of the copy's batch are looked up after the title is told
  (`RSX_PSO_LATE`, `=0` before): told 0.1 ms sooner, the frame the same within the noise. The hash of a draw's constant attributes, made
  for every draw and merge, 16 bytes at a time (in `RSX_VFAST_SIMD`).
- **Failed on the way.** The first version of that hash let two flipped signs cancel
  out (3,564 equal hashes among 200,961 states, 5 by chance); it would have merged
  draws with different colours. Now 7 of 242,625, as by chance.
- **Looked at, not a cost.** SPU jobs that wait 2.5 to 3 ms for the scene's pixels in 7
  to 51% of the frames: the main thread is not waiting for them.
- **Tests.** `scripts/test/spu_pixels_pages.py` (new: same rectangles in 4,500 searches,
  nothing lost beside four storing threads), `spu_pixels_fast.py`.
  `surface_format_split.py` had stopped building with `RSX_RT_INDEX`; repaired.
- **Result**, races at 1080p, 32 s each, against the last build's (entry below, new
  loops); no errors, pictures right:

  | Course | before | now | frames over 17.2 ms |
  |---|---|---|---|
  | city | 18.6 ms | 16.9 ms | 35% |
  | outdoor | 17.6 ms | 17.0 ms | 38% |
  | kart hall | 19.4 ms | 18.0 ms | 61% |

  City and outdoor are at the game's own 60 fps limit, so the frame time says less
  from here on: in the city the main thread waits 7 ms a frame for the display. Two
  separate races, not taking turns; the cars differ from race to race.
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c`; `src/gt6_debug_export.cpp`, the
  tests above, patches.
- **To test.** Race at 1080p. Parts missing that the SPUs draw: `RSX_SPX_FAST=0`; wrong
  colours: `RSX_VFAST_SIMD=0`; otherwise `RSX_PSO_LATE=0`.

## 2026-12-26 - Faster: the two picture loops again (15% less time a pass)

- **Symptom.** A race frame is a chain: the five picture jobs (4.7 to 4.9 ms),
  recording and copying the scene (about 4 ms), the main thread (about 7 ms). The
  jobs' own code spends 88% of its time in the two loops of 2026-12-23.
- **Cause.** A third of the loops' instructions only moved values to and from the
  stack: a round keeps 76 to 137 values, the processor has 16 registers. 53 of
  them were plain "newest becomes the one before" copies.
- **Fix**, all in the generator `scripts/spu_vecloop.py`:
  - The round is written twice and the two names trade places: no copy left for
    values kept one round.
  - The longer loop is cut in two stages instead of three; fewer values are alive.
  - Counters that only make addresses are plain numbers, not vectors.
  - Two neighbouring lines are read and written at once (32 bytes). Checked on
    entry: no run over the end of local store, no two writes one line apart.
  - A float made a clamped number and a float again is one operation, and so are
    the two steps of one over a number (`v2_clamp`, `v2_rfi`): the same bits.
  - Shuffle patterns from a table of 16 are checked once a row, not at every use.
- **Offline**, 96 recordings of each loop, three runs each, nothing else running:
  28.0 to 23.9 ns a pass, and 13.9 to 11.9.
- **In a race**, 1080p, both versions in one program taking turns every second:

  | Course | picture job | frame |
  |---|---|---|
  | city | 5.43 to 4.67 ms | 19.4 to 18.6 ms |
  | outdoor | 5.55 to 4.71 ms | 17.9 to 17.6 ms |
  | kart hall | 5.15 to 4.37 ms | 20.2 to 19.4 ms |

  No errors, pictures right.
- **Checked.** Registers and local store are identical to the one-pass copy's in all
  1,152 cases. `scripts/test/spu_vecloop.py`: 166 million operations and 4,000 states
  of a made-up loop with all of the above, 0 differ.
- **Failed on the way**, found by that test before any race: one over minus zero lost
  its sign; and numbers of 2^93 and up gave another last digit, because a product in
  the original falls below the smallest number there. Those go the long way now.
- **Looked at, not done.** Telling the compiler to schedule for Zen 3: 0.5%. The
  processor model (`llvm-mca`) promised 28% and 21%; it takes stack traffic for
  dearer than it is, so only timings count. Packing the main thread's functions by
  use: 80% of its time is in 439 functions of 2.9 MB, which would fill as many pages
  as it touches now.
- **To test.** Race at 1080p: same picture. If edges look wrong, `GT6_SPU_VECLOOP=1`.
  An existing checkout needs `python scripts/spu_vecloop.py` and a build.
- **Files.** `scripts/spu_vecloop.py`, `src/gt6_spu_vec.h`, `scripts/test/spu_vecloop.py`.

## 2026-12-26 - Online play: sign-in, lobby and rooms through the game's own menus

**State.** Works between two games on one PC: sign-in, friends, Lobby, creating and
joining rooms, chat, invitations, Quick Match with a finished race, a lounge race
through the relay, the host leaving in the middle of a race. Voice joins in both
games; no speech was sent, the microphones stayed off. **Not tried yet:** two PCs,
the internet, more than two players.

- **Wanted.** The game's own Online menus on servers that players run, races
  directly between their PCs, never a contact with the original servers.
- **What was built.** A guard in the runtime that lets the game reach only the
  player's server, its room members and local networks; an online name with a key
  of its own; the sign-in ticket; a web client; the missing room and lobby calls; a
  relay for players who cannot reach each other; a server (`server/`, Python, no
  packages); an Online page in the launcher; "Host an online server" in the
  installer. How it fits together: `docs/plan-multiplayer.md`. How to use it:
  `docs/ONLINE.md`. No game update is needed.
- **What stood in the way in the game, in the order met.**
  - *"You must be signed in" everywhere.* A start-up script sets `main::DAYONE` to
    false on the disc's version. `src/gt6_online.cpp` changes it as the script loads.
  - *Padlocks on the Online tiles.* The original's career rule. It stays, unless
    "Open Online from the start" is on. The Community tile stays locked either
    way: its screens are missing in 1.00 (`undefined module variable 'CommunityRoot'`).
  - *Error 1:518.* The answer to `/ap/misc/extend/` must not be 0, or the game signs
    in again, and then puts the server's address in front of a complete one,
    because it only knows `https://`.
  - *"Connecting to server..." for ever.* The game takes the server's number from
    the upper half of a request's number. Ours had 0 there.
  - *"Joining lounge..." for ever.* Three record layouts of the room library were
    wrong: members are 80 bytes, attributes carry a date first.
  - *"Failed to join lounge" for the second player.* It sends its first message
    in the callback of the join, and the host ignores it unless it counts as
    connected by then. We said so a second later; now at once for GT6. Not
    enough: it then asks the host for the race settings in a message by name,
    through a library that was missing (`sceNpBasicLimited`, one function, no
    known name). Built, passed on by the server.
  - *Black screen for the second player, "disconnected from the server" after
    35 seconds.* The host tells a newcomer who it is in a message to that one
    member. We had the numbers for "everyone", "one member" and "a list" wrong
    (they are 1, 2, 3), and refused it. The newcomer then took the host's address
    from the player list, where it is 0.0.0.0, found its own socket under that
    address, and sent everything to nobody.
  - *Nothing in the lounge reacts to mouse or keyboard.* Our own fault: the lounge
    is one of the few pages with the game's own free cursor and opens with nothing
    selected, which `gt6_kbm.cpp` took for a race.
  - *Quick Match: a script error instead of the race.* The course belongs in
    `label="..."`, not `code="..."`; a label the game does not know becomes Tsukuba.
  - *Quick Match: "Matching failed." after a few seconds.* Any state but `matching`,
    `create` and `join` means that. `server/matching.py` brings the players together.
  - *The sender does not see their own chat line.* The game shows it only when it
    comes back from the server (assumed from the script). It is sent back now.
  - *Voice chat calls that were missing.* 13 functions had no known name; found by
    hashing likely ones. The old stub for `IsMicAttached` took two arguments, the
    game gives one, so it wrote a zero byte to whatever address was left in the
    second register.
  - *An invitation reached nobody at My Home.* The game signs in only when an Online
    page opens. The engine now signs in at the start.
  - *Joining through the relay failed, and the game then ended itself.* We had taken
    races for UDP only. A newcomer also opens a TCP stream to the host, and the
    server refused to carry those, so nobody behind a home router could have
    joined. The server now carries them, always between two PCs, because hole
    punching does not work for TCP. Then two faults of ours in the stream itself:
    `getpeername` gave the server's address, so the host ignored the newcomer, and
    the second `connect`, with which the game asks "connected yet?", opened a second
    stream.
  - *Only four of eight slots of the network's tick list ran.* Two loops had a fixed 4.
  - *The Seasonal Events tile.* Same as Community: `undefined module variable
    'SeasonalEventsRoot'`, not on this disc. It stays locked.
  - *Sliders took no input with a mouse* (Voice Chat Quality, Max Number of
    Participants, every slider in the menus). Ours again: the menu gives an open
    slider the focus, and the free cursor gave it to the row under the pointer on
    the next update. The slider keeps it now. Click or drag sets the value, the
    wheel and the arrow keys step it, a click elsewhere or Enter takes it, a right
    click gives it up. `GT6_KBM_SLIDER=0` turns that off. The wheel first went
    through button presses and lost quick notches; it sets the value directly now.
    After giving up, the row keeps showing the last value tried until the slider is
    opened again, though the old one is back: the same with arrow keys, so it is the
    game's own.
  - *Nothing could be picked from a drop-down list with a mouse* (Fixed Host, Race
    Type). The same cause, with the focus on the list's marked row. The list is held
    while it is open: the row under the pointer is marked, a click picks it, the wheel
    moves the mark, a click off the list closes it. First attempt: after a pick from a
    Lobby filter the mouse was dead until a key was pressed, because the row, gone with
    the list, was remembered as the last thing selected. The list itself is now.
  - *Join by number.* The globe beside Create New opens Specify Room Number. The
    number is the room's id xor `0xCC5CAEA6A4B30440` (`0x0014994C`), 20 digits. The
    Lobby's script works it out without showing it, and it was not on the lounge
    screen either, so the server's window prints it when a room opens.
  - *No voice chat in any room.* Nothing in 1.00 sets the room's `voice_chat`, though
    the menu shows a quality for it. It follows Voice Chat Quality now, 0 is off.
  - *Then voice for the host only.* The game packs the room's eight yes/no settings
    from the lowest bit up (`func_002C43D8`) and unpacks them from the highest
    down (`func_002C5968`), so each arrives as another one: voice as "fill
    vacancies", collisions as "automated", "the host starts the race" as "a
    course of one's own". Seen in the memory of both games. It is a mistake of the
    game's version 1.00; `config/patches_bcus98296.json` corrects the reading side
    (ten instructions, `g_gt6_fix_room_switches`, only with online play on). A
    build needs a new lift for it; the player's build does that by itself.
- **Also seen, and left alone.** A row in the race ranking stays blank for a player
  who joined after that screen was opened. The game fills the rows once
  (`OnboardMeterRoot.ad:778`); with both there from the start, both names show.
- **The game tells what is wrong.** Faults of its menu scripts come in the header
  `x-gt-log` of a log request. The server prints them as `a game menu failed`.
  This found most of the above.
- **Failed attempts and accidents.**
  - The first run with sockets on asked a public name server (8.8.8.8) for the
    original server's address, once: the game has a name client of its own that
    went round the guard. No original server was contacted. Name requests of
    the game are now answered by the guard.
  - The first three test starts overwrote a backup save of the user. It was put
    back from a copy and compared. Test runs swap the save folder now.
  - A hook that skipped the save's check of the online name worked and was
    removed again: that is the original's own rule, and `CLAUDE.md` forbids it.
  - A scripted driver for the test race never completed a counted lap in 19
    minutes on Autumn Ring Mini. A finish needs another course or a person.
  - Two attempts at the friends test: the test counted on one friend only, and the
    engine sent the presence without its outer length. The second was a real fault.
  - Hooking the script loader with `ppu_register_function` alone missed most
    scripts: every thread keeps what it has looked up. The hook now goes in before
    the first look-up.
  - Text typed by `PS3_OSK_TEXT` arrived in the same frame the keyboard opened, and
    the game missed it. It waits half a second now.
  - The disconnect above looked like a wrong port number in the player list for
    a while. The list is right as it is: the original looks its members up in
    the table that the host's message fills.
  - A new `sceNpBasic.c` replaced one that was already in the runtime, with 13
    more functions. Put back from git and merged; the table of functions shows
    one new line and nothing lost.
  - Answers to a room search that came in the same frame left the Lobby waiting
    for ever. They are now at least 100 ms old.
  - Voice was first switched on by exchanging a name in the menu script. That
    worked for the host only, because the room gets the setting from the
    program, not from the script. Replaced by a hook on `func_000CC570`.
  - The arrow keys seemed dead on a slider for one more run: the test tool takes
    key numbers in hexadecimal and I gave decimal ones.
  - Room callbacks came on the calling thread at first; the game waits for them
    there and hung. They have a thread of their own.
- **Tests.** Pass: `online_server.py`, the network unit tests in the runtime, the
  launcher's own tests, `settings_restart_test.ps1`. `settings_test.ps1` stops at
  "Trigger response not saved"; nothing here touches that page, so the test
  looks out of date (not looked into). `test_trophy_registration` and
  `test_trophy_start` were not run: they did not build here as called.
- **Files.** Here: `src/gt6_online.cpp` (new), `src/gt6_kbm.cpp`, `src/gt6_settings.*`,
  `src/main.cpp`, `src/gen/ppu_hle_nids.cpp`, `server/` (new),
  `launcher/modern/settings_schema.json`, `packaging/installer/slipstream.iss`,
  `config/patches_bcus98296.json` (new), `config/targets.json`,
  `docs/ONLINE.md` (new), `docs/plan-multiplayer.md`,
  `scripts/test/online_server.py` (new). Runtime: `libs/network/` (new there:
  `net_guard.*`, `np_voice.*`, five tests),
  `libs/system/cellSysutilNpEula.*`, `libs/system/cellRtc.*`, `libs/misc/cellOskDialog.c`
  (`patches/incremental/gt6-online.patch`).

## 2026-12-26 - Faster: races at 1080p, less waiting between threads

City, kart hall and outdoor races at 1080p, with the test settings.
"In turns" means two settings that swap every second within one race; separate
races differ by more than most of these gains, so there the stage times count.

- **The title is told earlier that the scene is copied** (`RSX_READBACK_MODE=3`,
  now GT6's default). It was told when the batch was replayed; now when the
  batch's textures are uploaded, the last step that reads memory the title may
  change. SPU jobs that read the pixels too early wait for them, as in mode 2.
  City, in turns: 23.1 -> 19.6 ms (43 -> 51 FPS). `=2`: as before.
- **A batch no longer waits for the GPU to finish the one before**
  (`RSX_REPLAY_OVERLAP`, on; `=0` off). Three upload sets, two halves of view
  slots, two allocators. City, in turns: 18.9 -> 17.8 ms. Kart hall: 22.6 ->
  22.0, within the noise. `=2` (hand over even earlier): no better, stays off.
- **User commands reach the title at once** (`PS3_USLEEP_GCM_WAKE=1`, now GT6's
  default; written for GT5). The RSX's "scene is copied" command waited for a
  guest thread's next system call, in practice a 1 ms poll, while the main
  thread stood still: 0.40 ms a frame on average, 0.98 or more in one frame of ten.
  Now 0.03 on all three courses. `=0`: off.
- **Less work before each batch.** Three costs, each with a switch, `=0` off:
  views of reflection cubes were written twice for every draw
  (`RSX_CUBE_RT_VIEWS`); render targets were looked up by walking 64 large
  records several times a draw (`RSX_RT_INDEX`, `=2` checks it against the old
  way: no difference in a whole race); pixels copied back for the SPUs were
  turned one at a time (`RSX_LRB_SIMD`). Kart hall, separate races: pre-pass
  1.35 -> 0.69 ms a batch, frame 22.3 -> 20.6 ms.
- **Cheaper guest calls.** A thread's priority change is one Windows call, not
  three (`PS3_PRIO_ONLY=0`: three), and the table of recently called functions
  has 4096 entries instead of 1024 (`PPU_LOOKUP_CACHE=1024`). Not measured
  apart: the main thread's work stayed within the noise (7.0 -> 7.1 ms city).
- **Failed on the way.**
  - The first version of the overlap gained nothing: each offscreen batch still
    waited for itself at its end, 1.4 ms every time.
  - A file check in the profile looked like 0.35 ms a frame. It came from the
    test's own picture capture (`RSX_CAP_FILE`); players never had it.
- **Tests.** New, game-free: `scripts/test/replay_overlap.py` (also breaks the
  code in four ways and must notice each) and `scripts/test/rt_index.py`.
  Extended: `readback_groups.py` (mode 3), `copy_snap_replay.py`. In the game:
  races on three courses, pictures looked at, no errors, save unchanged. Not
  tried with these changes: replays, photo mode, GT Auto, the end of a race.
- **To test.** Build, run a race at 1080p, then watch a replay and take a photo.
  Expect the same picture and a higher frame rate. If something flickers or is
  a frame old, set `RSX_REPLAY_OVERLAP=0` first, then `RSX_READBACK_MODE=2`.
- **Files.** Runtime: `libs/video/rsx_d3d12_backend.c`, the two
  `rsx_*_interp_backend.inc`, `runtime/ppu/ppu_loader.cpp`,
  `runtime/syscalls/sys_ppu_thread.c`; patches `gt6-replay-overlap`,
  `gt6-prepass-costs`, `gt6-guest-call-costs`. Here: `src/main.cpp`,
  `src/gt6_debug_export.cpp`, the tests above.

## 2026-12-26 - Faster: less work per draw, quieter SPU reservations

Same three races at 1080p as the entry above, on top of it.

- **Vertex data and SPU pixels, several at a time.** A vertex attribute is
  turned as one value (`RSX_VFAST_SIMD`), pixels for the SPUs 32 at a time
  (`RSX_SPX_FAST`); `=0`: one by one. Two values the renderer read back from
  slow upload memory now come from the title's own constants (no switch).
  Recording the draws, separate races: city 3.6 -> 2.5 ms a frame, kart hall
  5.4 -> 4.1, outdoor 2.7 -> 1.7.
- **View slots hold no reference of their own** (`RSX_SRV_SLOT_REF=1`: as
  before), and a compressed texture is looked up once a batch, not at every draw
  (`RSX_TEX_MEMO`, `=0` off; `=2` looks it up as well and compares: 13,252,269
  the same in a city race, 0 not). Pre-pass per batch, separate races: city
  0.58 -> 0.45 ms, outdoor 1.05 -> 0.86, kart hall 0.85 -> 0.61. Whole frames
  stayed within what separate races differ by.
- **SPU reservations disturb the guest less** (`SPU_COH_FAST=0`: as before).
  Every guest store reads two values that every SPU reservation rewrote, nearly
  always with what they held already; and a store to a line reserved long ago
  went through all SPU contexts. **No faster in a race**, in turns: city 21.8 ->
  21.5 ms, outdoor 17.3 -> 17.2, kart hall 19.6 -> 19.9, all within the noise.
  Kept for the bug it fixes: an SPU context could be registered twice and
  removed once, which left a pointer to a finished job.
  `SPU_COH_STATS=1` lists the lines written most.
- **Tried, not used.**
  - `RSX_EARLY_FLUSH` 75 (GT6's default), 150 and 40, in turns: no difference.
    300 or off costs 2 to 17%. It stays at 75.
  - Stores to lines no SPU holds, without the shared lock. About 1.2 million a
    second take it and 94% find no holder. Dropped before any build: `cellSync.c`
    and `cellSpurs.c` read, then write under that lock, so a store beside it
    could be lost and hang the game, for at most about 1% of a frame.
  - The SPU job `9BD024` is audio. Not a lead (third time it was looked at).
- **Failed on the way.** The first version of the view slots could free a
  texture still in use once more than 256 waited to be released. Found by its
  test, before any race; the list now holds twice what the cache does.
- **Tests.** New, game-free: `scripts/test/vertex_simd.py`,
  `spu_pixels_fast.py`, `srv_slot_ref.py` (also breaks the code on purpose and
  must notice). `test_spu_coherency.c` links again and has new checks, which the
  old code fails. In the game: three courses, pictures looked at, no errors,
  save unchanged. Not tried: replays, photo mode, GT Auto, the end of a race.
- **To test.** As the entry above. If a texture is wrong or flickers, set
  `RSX_TEX_MEMO=0`, then `RSX_SRV_SLOT_REF=1`; if the game hangs in a race,
  `SPU_COH_FAST=0`.
- **Files.** Runtime: `libs/video/rsx_d3d12_backend.c`,
  `runtime/spu/spu_coherency.c` and its test; patches `gt6-draw-data-simd`,
  `gt6-view-slots`, `gt6-quiet-reservations`. Here: `src/gt6_debug_export.cpp`,
  the tests above.

## 2026-12-26 - Traced: how the Online menu logs in and opens a room (no change to the game)

- **Wanted.** Multiplayer through the game's own menus, with peer-to-peer races.
- **Decision (user).** The rule in `README.md` and `CLAUDE.md` is now: never contact
  the original servers; compatible replacements run by players or the community are
  allowed. It asked for new netcode before.
- **Found.** Login needs a PSN ticket, then a server list and a login reply of four
  fields from the game's web server. Rooms are PSN rooms (`sceNpMatching2`). Race
  traffic is peer to peer on one kind of UDP socket, port 3658, which the runtime
  supports. The race setup has an `isLan` flag.
- **Missing in the runtime.** All three ticket calls, TLS, 17 of 28 web calls, 15 of
  48 room calls, lobbies.
- **Warning.** Do not set `PS3_NET_ONLINE` for GT6 yet: nothing stops the runtime's
  web client from calling the original address, and login would probably hang.
- **Method.** Read from the executable only. Not run, no server contacted. The menu
  scripts in `GT.VOL` were not read.
- **Failed attempt.** The call index showed no caller for `CreateJoinRoom`: its
  function (`0x00A7BCE8`) is missing from `functions_code.json`. A scan of all
  branches found it.
- **Files.** `docs/plan-multiplayer.md` (new), `README.md`, `CLAUDE.md`.

## 2026-12-23 - Fixed: the settings could not be opened from the main menu

- **Symptom.** With mouse and keyboard, My Home gave no way to the game's
  menu with the Options: a click on START / MENU and Escape did nothing.
- **Cause.** The tab is only a picture of a controller's button, on a page
  that takes no input. Only Start (P) opened the menu. Escape is Circle in
  menus, which does nothing on My Home.
- **Fix.** A click on the tab is Start, also in the Garage and to close the
  menu again. On My Home, Escape is Start; in the open menu it closes it. My
  Home is known by the place and size of its pane. `GT6_KBM_TAB=0`: neither.
- **Found on the way: rows in Options took no click.** Their list always
  reaches past the screen, so the one-click car list code waited for it to
  slide in, and gave up. Standing still with the focus counts as in now. Its
  rows also start 80 units down (list `+0x1C8`, the heading), which the
  search for the row now counts; hovering lights the row under the cursor.
  The category to go back to is kept per page, as a dialog replaced it.
- **Also found: Escape did not pause after a click on Continue**, and the menu
  cursor stayed on screen. The pause list slides out, but its items are not
  placed any more and keep their old position, so a menu still seemed to be
  up. The list's own place counts now too. Checked with five presses.
- **Failed attempts.** Start sent at once on the click: the open menu ignored
  it, as it had no focus yet (now 130 ms later). Counting rows from the top of
  the list: one too far.
- **Checked, with posted input.** Tab and Escape, open and close; Options with
  the Global and Sound rows, a value list; the car list; the race start and
  pause menus; the five game-free tests.
- **Files:** `src/gt6_kbm.cpp`.

## 2026-12-23 - Fixed: arrow keys moved two places at a time in menus

- **Symptom.** One press of an arrow key moved the selection two items.
- **Cause.** The runtime turned an arrow key into the D-pad and a full push of
  the left stick at once (`pad_poll_keyboard`, `cellPad.c`). The menus take a
  step for each. WASD was right: in menus it is the D-pad only.
- **Why the tests missed it.** Test runs post their keys to the window, and
  those only pressed the D-pad. They now push the stick as real keys do.
- **Fix.** In menus the arrows (and other keys bound to the D-pad) are the
  D-pad alone. In a race they still steer as before.
  `GT6_KBM_ARROW_STICK=1` brings the old behaviour back.
- **Checked, with posted keys.** Same build, Garage: two rows a press with the
  switch, one without. One step a press on My Home, the course grid, the race
  start and pause menus; a held arrow repeats; the arrows steer in a race. Not
  checked with a real keyboard.
- **Files:** `src/gt6_kbm.cpp`, runtime `libs/input/cellPad.c`
  (`patches/incremental/gt6-arrow-keys.patch`, main patch refreshed).

## 2026-12-23 - Players can build the game without installing Visual Studio

- **Symptom.** "Build the game" installed about 10 GB with winget: Visual Studio
  Build Tools, LLVM, Python.
- **Change.** `scripts/player/get_build_tools.py` downloads ten pinned files (about
  650 MB, `config/build_tools.json`: address, length, digest) into `build-tools/`
  (1 GB) and unpacks only what the build uses. Nothing is installed.
  `build_game.ps1` shows the terms and asks first. Microsoft's files come from
  Microsoft, because its terms do not let us pass them on. `scripts/build.cmd` uses
  the folder when `SLIPSTREAM_BUILD_TOOLS` names it. A PC with Visual Studio, LLVM
  and Python uses those as before (`-PrivateTools`: the folder anyway).
- **Runtime DLLs.** Nothing puts Microsoft's C++ runtime on such a PC, so the build
  copies it beside `gt6.exe`.
- **Found on the way.** LLVM's `.tar.zst` has a window above Python's limit ("not a
  zstd file"). The Visual Studio manifest gives wrong lengths for its packages; the
  digests are right. Without `cmcldeps.exe` CMake's resource step fails with RC1107.
- **Out of memory.** The first full build failed: nine files at a time, 2.5 GB each,
  with 15.7 GB free of 32. The number now goes by free memory, and a build that still
  runs out goes on with half as many. This could happen with Visual Studio too.
- **Checked.** Full build from scratch in a copy laid out as setup installs it, with
  an environment that names no installed tool: 14 minutes, 5 files at a time, no
  header from an installed Visual Studio or SDK. One 1080p race on the outdoor
  circuit from that build: 0 errors. Built from 8337efc, without the 21:9 work.
- **Not checked.** A PC that never had Visual Studio, Windows 10, the SDL2, FFmpeg
  and DXC downloads with Python 3.14, and the speed against a Visual Studio build.
- **My mistake.** I stopped a race test halfway, which left the test save in place of
  the user's. Put back with `hangloop.ps1 -Restore` and compared. Let such a run end,
  or run that script after stopping one.
- **Files.** `config/build_tools.json`, `scripts/build.cmd`, `scripts/player/`,
  `scripts/test/build_tools.py`, `scripts/test/build_game_memory.py`,
  `scripts/release/check_installer.py`, `packaging/installer/`, `README.md`,
  `docs/DEV_SETUP.md`, `.gitignore`.

## 2026-12-23 - Soft frames and flickering tree shadows, both from frames cut in two

A frame is handed to the graphics card in about four batches. Where it is cut
depends on timing, and two pieces of code did not cope with that.

- **Symptom 1.** Now and then one race frame was soft, as if drawn at the old size
  (about 1 in 75 flips in two runs).
- **Cause.** `RSX_SCENE_WIDE` hands the SPUs a copy of the scene and adds only what
  they changed. The copy looks the scene up in a table of recently drawn surfaces
  (`drawn_note`). It had 16 places and gave up the first of several equally old
  ones, sometimes the scene itself. Then no copy was made, and the SPUs' small
  picture replaced the sharp one.
- **Fix.** 64 places, and the one unused longest goes first
  (`RSX_DRAWN_SURFACES=16`: that size again).
- **Symptom 2.** Tree shadows flickered, seen best with the race paused.
- **Cause.** When a batch ended in the middle of the sun shadow map, the next batch
  cleared the map before going on, so everything drawn before the cut cast no
  shadow in that frame.
- **Fix.** The map is not cleared if the pass goes on from the batch before; the
  game's own clear still counts (`RSX_ZB_KEEP_CUT=0`: as before).
- **Checked.** Paused 1080p races. Soft frames: 48 and 55 logged in two runs before,
  0 in three runs after. Shadow map: a different one in each of four frames before
  (175,000 to 233,000 texels used), byte for byte the same in four after. In the
  picture only the game's own blinking arrow still changes. The finished build at
  720p: no soft frame, nothing in the scene changes. At 21:9 and
  1080p: over two minutes of racing, no soft frame; shadows not checked paused.
- **New messages.** `[scene-wide] ... drawn over, not added` (a soft frame) and
  `[scene-copy] ... not copied` (why). Neither should appear in a race.
- **Tried, off: a larger shadow map.** `RSX_SHADOW_SCALE=2` draws it at 2048. It
  costs 0.076 to 0.096 ms of graphics card time a batch (standard error 0.009). In
  five paused race views at 1080p the scene showed no difference above noise, and
  in the garage at most 7 of 255 on a few edges. Those race views had few tree
  shadows, so it may still help elsewhere; the default is 1.
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c`;
  `patches/incremental/gt6-frame-cuts.patch`, `gt6-shadow-scale.patch`;
  `src/gt6_debug_export.cpp`; `scripts/test/drawn_surfaces.py` (new),
  `scripts/test/surface_format_split.py`.

## 2026-12-23 - Sharper car reflections: the cube's faces drawn at 512 instead of 256

- **Wanted.** Finer reflections on paint and glass at 1080p and above. GT6 draws
  what a car reflects into six 256x256 faces every frame.
- **Change.** `RSX_CUBE_SCALE` (2, default; 1 = as before). Each face has a target
  of its own at twice the size (address plus `RT_FACE_KEY`). When the game leaves a
  face, `rt_face_flush` shrinks it into the 256 picture that the game's own pass
  makes the blurrier levels from, so those stay as they were. The cube gets the
  512 faces as one more level on top (`RtCube.k`).
- **Which materials.** Where the GPU picks the level (paint, glass) the new level
  is used. Programs that name a level themselves (TXL: bumpy and rough parts) are
  shown the cube without it, or their reflections would come out less blurred
  than meant (`rsx_fp_lod_mask`).
- **Result: small.** Garage, 1440p, same camera: 1.0 to 1.5% more fine detail on
  windscreen, bonnet and doors, brightness within 0.4%, the floor (no
  reflection cube) identical.
- **Cost: none measured.** 1080p race, on and off in turns of two seconds: the 15
  "on" turns took 0.28 ms a frame more than their neighbours, standard error
  0.48. Two separate races (on, then off) cannot be compared: within each the
  count of frames moves more than the two differ.
- **Side effect, fixed.** Each large face has a depth buffer of its own, so a race
  used 10 of 12 slots, which are never freed (5 before). Now 32 (`ZB_MAX`).
- **Failed attempt.** Two of the six directions were black (roof, windscreen). A
  face's surface starts on a 4 KB line that lies whole rows before the face; for
  the last two faces that is not the nearest one, so their 512 level was never
  copied.
- **Not tested.** Replays, photo mode, night races, chase camera close to the car.
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c`,
  `libs/video/rsx_fp_decompiler.c`, `.h`; `patches/incremental/gt6-cube-scale.patch`.

## 2026-12-23 - 21:9 works in GT6

- **Symptom.** `aspect = "21:9"` did nothing in GT6 (greyed out in the launcher).
- **Cause.** The game's 16/9 constants were not known. `EMAIN.ELF` holds 16 copies;
  two, `0x010783D4` and `0x0107D800`, are read where the game chooses between 4:3
  and 16:9 for the video output.
- **Fix.** Both are in `config/targets.json` (`aspect_16_9_float`), and the existing
  boot patch does the rest. The full-size race picture (`RSX_SCENE_WIDE`) is now on
  at 21:9 too. The option is no longer greyed out.
- **Side strips.** Layers that dim the whole screen, and the bar along the bottom,
  ended at the 16:9 edges. The code that widens them only knew surfaces of the
  display's size; GT6's display buffers are 1440x1080, for its menus at 720p too
  (`uw_screen_rt`).
- **Build trap.** A change to `config/targets.json` alone did not reconfigure an
  existing build, so the game kept the old values. `CMakeLists.txt` lists the file
  as a dependency now.
- **Checked.** Driving at 1707x720, 2560x1080 and 3440x1440: wider view, mirror,
  map, dials and names in the right shape and place, no stalls. My Home and its
  dialogs, garage. The launcher has the option built in, so it was rebuilt.
- **Known.** Fixed 16:9 pages, such as Arcade's mode page, have black sides.
- **DLSS does not run in GT6 yet.** The renderer looks for the draw that copies the
  finished 3D scene to the screen (`RSX_SCENE_LOG=1`); GT6 has none, as it draws
  the race straight into its display buffers: every frame "bypass". It needs another
  trigger, such as the moment the SPUs fetch the scene for the glow, and motion
  vectors checked for GT6. NVIDIA's files are not in this tree, so nothing was run.
- **Files.** `config/targets.json`, `CMakeLists.txt`, `src/main.cpp`,
  `launcher/modern/settings_schema.json`, `launcher/rust/src/settings.rs` (test);
  runtime `libs/video/rsx_d3d12_backend.c`; `patches/incremental/gt6-ultrawide.patch`.

## 2026-12-23 - Launcher: options that do nothing in GT6 are greyed out

- **Symptom.** The launcher offered every setting the engine reads, including ones
  that do nothing in GT6.
- **Cause.** Many came from the GT5 port and need addresses, labels or textures the
  GT6 target does not have. Others need DLLs that are not beside `gt6.exe`.
- **Fix.** Nothing is removed. In `settings_schema.json`, `unavailable` marks the
  setting and `unavailable_value` is what the game uses instead. With `needs`, that
  holds only while one of those files is missing beside the engine. The row is dim,
  says "Not available yet", and ignores mouse, keyboard and gamepad. The reasons are
  only here, not in the launcher. Saved values are not changed.
- **Always greyed out (9; 21:9 was the tenth, it works since the entry above):** race preload, button prompts, skip opening movie,
  looser chase camera, its damping and swing, linear throttle, unlock frame rate,
  fifth SPU lane. Also the "In races" choice of Right stick as D-pad.
- **Until their files are there (7):** SDL2 (other pads, rumble, trigger rumble,
  adaptive triggers), DXC (shader compiler), DLSS and frame generation.
- **Evidence.** Code, `config/targets.json`, old logs and two 60-75 s boots in a
  separate root. Button prompts: 21 textures listed, none matched up to the menus
  reached; races were not checked. Game speed 3x works (60 to 144 frames a second,
  the display's limit), so it stays. Player name: GT6 imports the call that returns
  it, but no run shows it being used; left on. DLSS, wheels and SDL2 pads untested.
- **Limit.** The engine still reads a greyed-out value already in
  `gt6_settings.toml`. "Restore defaults" on that page clears it.
- **Checks.** `scripts/test/launcher_modern.py` (fails once GT6 gets the target data
  for a greyed-out patch, as a reminder), `cargo test`, and the page in a browser.
- **Files.** `launcher/modern/` (`settings_schema.json`, `slipstream_launcher.py`,
  `ui/app.js`, `ui/styles.css`), `launcher/rust/src/settings.rs`,
  `scripts/test/launcher_modern.py`.

## 2026-12-23 - Faster: the two hot picture loops do two passes at once (5-7% less time a frame at 1080p)

- **Symptom.** Each race frame waits 7-10 ms for the five jobs of body `0x012F2D00`
  (6-7 ms each). Their time is mostly the loops at 0x06700 and 0x06E88, which
  already ran as vector code, one pass at a time (2026-12-20).
- **Change.** `scripts/spu_vecloop.py` writes a second copy of each loop that does
  two passes at once in 256-bit registers. `GT6_SPU_VECLOOP`: 2 (default), 1 one
  pass as before, 0 as lifted. After an SPU lift the script runs as always.
- **How.** Most registers only hand a value to the next pass; the pair's second pass
  takes it from the first. Only counters and one running sum are done one by one.
  Reads of later passes now come before writes of earlier ones, so the copy looks on
  entry whether a write could hit such a read and declines if so. Where a table
  look-up's reach is not known on entry, the largest one is noted, and if the output
  could have touched the table it is put back and the one-pass copy does the row.
- **Offline**, 96 recordings of each loop: first 45 to 31 ns a pass, second 22.5 to
  14.5. Another game or program ran beside some of these runs; repeated runs agree
  within about 10%.
- **In a race**, 1080p, the two versions taking turns each second:

  | | one pass | two passes |
  | --- | --- | --- |
  | city: picture job | 7.58 ms | 5.59 ms |
  | city: mean frame | 28.73 ms, 34.8 fps | 26.81 ms, 37.3 fps |
  | kart hall: picture job | 6.81 ms | 5.00 ms |
  | kart hall: mean frame | 27.08 ms, 36.9 fps | 25.69 ms, 38.9 fps |

  Each old turn against its two neighbours: 2.1 ms (+-0.7) and 1.5 ms (+-0.6) less.
  The city recording includes slower seconds at the start of the race.
- **Checked.** Recordings: registers and local store identical to the one-pass copy,
  576 cases a loop. `scripts/test/spu_vecloop.py`: the wide operations and a made-up
  loop with a running sum, delayed copies, a table and overlapping output; 0 differ.
  The normal build then drove a third course, a permanent circuit: about 50 fps over
  the last 20 s (1080p), no errors. Pictures of all three races look right.
- **Failed on the way.** Two passes in one long chain: only 12% and 22% faster, as the
  next pair could not start early. Cutting the chain into stages helped the first
  loop; dropping plain register copies shortened it further. The second loop's entry
  check refused every row until the look-up was noted instead. More than three stages:
  no better.
- **Test script trap.** The race scripts stop the game by the process name `gt6`. A
  test build named `ab.exe` was left running and the user's save not yet put back;
  nothing was lost. Test builds must be called `gt6.exe`.
- **Not from this change.** `native_eiger`, `native_cull`, `native_spu_extra`, `spu_fill`
  and `spu_clear` need SPU code or hooks of the game upstream supports, and
  `spu_codegen_parity` a script that is not in the repo.
- **Files.** `scripts/spu_vecloop.py`, `src/gt6_spu_vec.h`, `src/gt6_spu_native.c`,
  `scripts/test/spu_vecloop.py`.

## 2026-12-22 - Setup program: download, install, build from your own disc

- **Wanted.** A setup file on the GitHub page, so people can install the port.
- **Limit.** `gt6.exe` holds code converted from the disc, so no setup program may
  contain it. Setup installs the launcher, the port's source and the runtime; the
  player's own PC lifts and compiles the game.
- **What stood in the way.** `lift_spu_jobs.py` needed 16 SPU images captured by
  running the game on this machine. All 16 are plain slices of `EMAIN.ELF`, so
  `config/spu_images_bcus98296.json` lists address, size and fingerprint, and
  `scripts/player/extract_spu_images.py` copies them out of the player's file.
  Output is byte-identical to the captures.
- **New.**
  - `scripts/player/build_game.py`: checks the ELF, lifts, patches, compiles; log in
    `logs/build_game.log`. Compiles at once: cores, but 3 GB of memory each.
  - `scripts/player/build_game.ps1`: finds Visual Studio 2022 (any edition), LLVM 18+,
    Python 3.10+, CMake and Ninja; asks before installing missing ones with winget.
  - Launcher (both versions): **Build the game** button while there is no engine.
  - `scripts/release/stage_installer.py`, `packaging/installer/`,
    `scripts/release/check_installer.py`, `.github/workflows/release.yml`: a tag
    `slipstream-v<version>` makes a draft release. The prefix keeps clear of
    upstream's `v0.x` tags.
  - `scripts/build.cmd`: uses Build Tools when Community is not at its default path.
- **Found on the way.** The pinned ps3recomp repository carries PS3 firmware modules
  (`fw_spu/*.prx`). The game-file check stopped them; the installer leaves the
  folder out, and nothing in the build uses it.
- **An update clears `build/` and `generated/`.** The compiler goes by file dates, and
  an update's files can be older than the last build.
- **Checked.**
  - Files staged as setup installs them, in a path with a space: lift 4.8 min. SPU
    code identical to the tested build's; PPU code differs only in the encoding of a
    dash in comments (setup's builder reads and writes UTF-8).
  - `gen_hle_nids.py --all` would add a few of the runtime's own helpers to
    `src/gen/ppu_hle_nids.cpp`; the builder keeps the tested file instead.
  - Setup (6.9 MB, Inno Setup 6.7.3): installs, updates over itself, uninstalls, keeps
    saves, holds no game files. Launcher button tried in the real launcher window.
  - That build compiled in 6 min (9 files at once, Ryzen 7 5700X; `--no-downloads`),
    then ran 50 s from its own folder: 60 frames a second at the first screen,
    15 job images registered, no job misses. No race driven with it.
- **Not checked.** A PC without the tools (the winget step), other graphics cards, the
  GitHub workflow itself. A setup build has no PGO profile, which cannot be shared.
- **How to test.** Run the setup program on a PC with your disc copy: launcher, disc
  check, Build the game, Play.

## 2026-12-22 - Finding: at 1080p the graphics card slows itself down (no change to the game yet)

- **Question.** The indoor kart hall drives at about 35-39 fps at 1080p. Is the
  GPU the limit?
- **Answer.** No. It is busy 27% of a race frame (kart hall 7.0 of 25.8 ms, city
  6.1 of 21.5 ms). The main thread, the SPU jobs, the replay and the GPU mostly take
  turns, so each millisecond on the GPU still counts.
- **Cause of slow GPU work.** Because it is mostly idle, the driver runs the RTX
  3070 at 825-1155 MHz (state P3, `nvidia-smi` each second in the kart hall race);
  its limit is 2100 MHz.
- **Estimates, not measurements** (`scratch/sim.py`, from recorded batch times; end
  of the SPU wait to the scene copy; the model reads 0.5-1 ms short of the recording).
  Kart hall 12.5 ms: GPU twice as fast 10.0, overlapping batches 11.0, both 9.5. City
  9.3 ms: 7.0, 8.2, 6.6.
- **Wrong guess on the way.** The wait for the GPU at the start of each replay looked
  like the cause. It is 0.02 ms a batch: the walker has already waited in
  `rt_submit`, because there are two sets of upload buffers. Overlap needs a third
  set and care for texture staging, views and readbacks. Not started: small gain
  once the clock is up.
- **Between draws.** About 1.24 of 1.68 GPU ms a batch falls between draws (copies,
  clears, resolves), measured with a timer around every draw, which itself adds some.
- **To try.** NVIDIA Control Panel, program setting for `gt6.exe`, power management
  "Prefer maximum performance". Not tried yet; uses more power.
- **New diagnostics (off unless set).** Timeline kinds `z` (a batch's true start and
  end on the GPU), `y` (replay), `u` (hand-over); `RSX_GPU_DRAWTIME=3` lists the GPU
  time between draws.
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c`, `libs/spurs/cellSpurs.c`,
  `include/ps3emu/timeline.h`; patches.

## 2026-12-22 - Faster: the game no longer waits for the scene's copies (13-16% less time a frame at 1080p)

- **Symptom.** About 9 ms of each race frame passed between the renderer reaching
  the copies of the scene for the SPUs and the game's main thread waking.
- **Cause.** GT6 copies the scene out in three pieces, one right after the other
  (720p: 1024x648, 128x648, and 480x270 of the glow), then signals the game. Each
  piece was replayed, waited for on the GPU and converted on its own, and the
  signal came after all three. Nobody needs the pixels that soon: on three tracks
  the first reader was always an SPU job, 5 ms or more after the signal
  (`RSX_BLIT_READBACK_WATCH=1`, new, off by default).
- **Fix.** `RSX_READBACK_MODE` (GT6: 2). 1: the pieces are one batch, still waited
  for. 2: only the replay is waited for; the present thread writes the pixels when
  the GPU is done, and an SPU transfer that touches them earlier waits. 0: as before.
- **Limit.** Reads by the main processor are not held back. So 2 applies only after
  the same group has come 60 times in a row, starting in a display buffer;
  anything else (one-off pictures) is waited for as in 1. Not tried: replays,
  photo mode, race end, GT Auto. A showroom was right.
- **Result** (mean frame, modes taking turns each second within one race):
  - 1080p, 0 then 2: city 26.65 to 22.41 ms (37.5 to 44.6 fps), permanent circuit
    30.12 to 26.21 (33.2 to 38.2). The recordings may hold a few seconds from
    before the start.
  - Kart hall, 1080p: not measured while driving. Both recordings fell on the pages
    before the race (no difference there). It drives at about 35 fps.
  - Default build, city, 1080p, driving: about 47 fps.
  - 720p city, 0, 1, 2: 22.09, 20.86, 19.05 ms (45.3, 47.9, 52.5 fps).
- **Checked.** `scripts/test/readback_groups.py` (new): no early read in some 700
  million; 11 other game-free tests; no D3D errors, pictures right.
- **Wrong turn.** The first 720p runs on the other two tracks never entered mode 2:
  switching to 0 every second reset the count of 60. Those figures are not used.
- **Not a lead.** Job image `jCB9BD024` tops the profile again. It is audio.
- **Next.** The kart hall at 1080p, slower than the other two.
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c`, `libs/video/cellGcmSys.c`,
  `runtime/spu/spu_dma.h`, `runtime/spu/spu_channels.c`,
  `include/ps3emu/timeline.h`; `src/main.cpp`, `src/gt6_debug_export.cpp`,
  `scripts/test/readback_groups.py`.

## 2026-12-22 - Correction: the race figures since 2026-12-20 are 720p, not 1080p

- **What was wrong.** The race tests read the user's `gt6_settings.toml`, which has
  said `resolution = "720p"` since 2026-12-19. The entries called it 1080p.
- **How noticed.** The scene copy is 1024x648 in every recording since then; at
  1080p it is 1024x972 (see 2026-12-15).
- **Fix.** The figures below are relabelled 720p. The comparisons stand, for 720p.
  "Race picture at the window's full size" (2026-12-20) set its own resolutions
  and is not touched.
- **Also.** A sleeping monitor holds the game to about 7.6 presents a second, from
  the menus on; the GPU is idle meanwhile. The race scripts now wake it first and
  stop when the menu is that slow. The game keeps the monitor on while it runs, so
  this only happens when it is started on a dark one. Whether it explains the
  21 fps race in the PGO entry is not known.

## 2026-12-22 - Faster: the build learns from real races (PGO, about 4% more frames)

- **Symptom.** The main thread works about 8 ms a frame before it starts the
  picture jobs, with almost no waits: the lifted code itself has to be faster.
- **Cause.** GT6 was built without a profile; `cmake/LocalPGO.cmake` only used one
  for GT5 01.04.
- **Fix.** A profile from two races on the counting build (city, permanent
  circuit); BCUS98296 uses `scratch/pgo/gt6.profdata` when it is there.
  `-DGT6_PGO_AUTO=OFF` builds without. The profile stays out of the repo.
- **Result** (720p, driving only, normal then PGO): city 38.7 and 39.8 fps against
  40.4 and 41.9; an earlier city set 40.4 against 41.4 and 41.5; indoor kart hall,
  not in the profile, 36.6 against 38.5 (one race each). Pictures the same, no
  D3D errors. One normal race at 21 fps was left out: it was slow from the menus
  on, cause not found.
- **Also.** A leftover crash probe (`[POISON-DMA]`) read every word each SPU stored
  to memory, the most-run loop in the counts. It needs `SPU_POISON_DMA=1` now.
  Offline 890 ns per 16 KB, an estimated 1.5% of one core; no visible gain claimed.
- **Tried, dropped.** Looking render targets up in a packed list instead of the
  table: 19 to 9 ns a lookup, an estimated 0.1 ms a frame or less.
- **Files.** `cmake/LocalPGO.cmake`, `docs/pgo.md`; runtime `runtime/spu/spu_dma.h`.

## 2026-12-22 - Faster: drawing starts after 75 draws, not 300 (about 5% more frames)

- **Symptom.** The copy of the scene back for the SPUs still took about 6 ms of a
  27 ms race frame.
- **Cause.** The GPU only gets the scene once 300 draws are queued
  (`RSX_EARLY_FLUSH`), so much of it is still to do at the copy.
- **Fix.** `RSX_EARLY_FLUSH=75` for GT6 (`=300` is the old value, `=0` off).
- **How measured.** New: a list (`RSX_EARLY_FLUSH=75,300`) takes turns, one second
  each, within one race; timeline kind `x` marks the turns. Separate races differ
  by more than the gain, which is likely why 150 looked no better than 300 before.
- **Result** (mean frame, 720p, about 28 s of one race each, 300 then 75): city
  27.66 to 25.74 ms, permanent circuit 27.44 to 26.24, indoor kart hall 28.07 to
  26.78. City also: 150 gave 25.98, 40 gave 25.71 (no better than 75).
- **Checked.** One full race at 75: no faults, pictures right, save unchanged.
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c`, `include/ps3emu/timeline.h`;
  `src/main.cpp`.

## 2026-12-20 - Faster: the five picture jobs go one to each SPU lane (about 8% more frames)

- **Symptom.** Each race frame waits about 11 ms for SPU work; the last 3 ms of
  it ran on one lane alone while the others found nothing.
- **Cause.** Timeline kind `B` (new) times every job body. Workload 5 starts with
  five equal jobs (body `0x012F2D00`, about 4 ms each) for five lanes. The job
  manager takes its next job while one still runs, and the first lane starts
  0.2 ms ahead to set the list up, so it took two and the fifth lane none: 263 of
  264 frames. On the console the SPUs start together.
- **Fix.** `SPURS_LANE_SHARE=5` (default for GT6; `=0` off). For that workload all
  lanes are sent, 0.2 ms after the first, and a lane with a job waits before
  taking another until every lane sent has taken one or left, at most 0.6 ms
  after the dispatch. Two hooks in the job manager's take (`spu_native_hooks`,
  `0x23F0` and `0x30D8`): run `scripts/spu_native_patch.py` after an SPU lift.
- **Result** (city course, 720p, driving only, off/on/on/off; off is five lanes at
  0.2 ms): 33.6, 36.7, 36.0, 33.8 fps. Recorded frame 29.8 to 26.7 ms, SPU wait
  10.8 to 8.5 ms. No faults; pictures right; save unchanged.
- **Other tracks** (off, then on; last 15 s): 32.1 and 35.5 fps on a permanent
  circuit, 31.2 and 34.1 in the indoor kart hall (one run each). No faults.
- **First version, corrected.** 36 of 295 frames were still uneven. The hook sat
  at `0x24E0`, where the claim is stored, so a lane counted as served even when
  that store failed (two lanes claiming at once) and had to be repeated; the
  waiting lane was let go and took the last job. It sits at `0x30D8` now, after
  the claim. Sending the empty lane back in at once was tried first: no change
  (37 of 297), because it already counted as served. Removed. With the hook moved,
  284 of 284 recorded frames were even.
- **Failed on the way.** `spu_startup_clear.py` stopped linking (the hooks call the
  runtime); it and four C tests that include `gt6_spu_native.c` have stand-ins now.
- **Tests.** `scripts/test/spurs_lane_share.py` (new, real threads, no game files).
- **Files.** Runtime `libs/spurs/cellSpurs.c`, `runtime/spu/spu_drain.c`,
  `include/ps3emu/timeline.h`; `src/gt6_spu_native.c`, `src/main.cpp`,
  `src/gt6_debug_export.cpp`, `config/targets.json`, tests, patches.

## 2026-12-20 - Texture change checks: only written pages are hashed (replay 0.5 ms less, no fps gain)

- **Symptom.** Hashing held textures was about a sixth of the replay thread's work.
- **Cause.** `RSX_TEX_WW_STATS=1` now counts bytes hashed by reason: about 1,770 MB
  in 5 s of driving (10 MB a game frame) because pages had been written, 50 MB for
  the safety net, 5 MB for the rolling check. One written page had its whole
  texture hashed, and only about 60 pages a game frame were written.
- **Fix.** `RSX_TEX_WW_PAGES` (on; `=0` off): a hash per guest page, taken at upload;
  a written texture has only its written pages compared. Textures read from a
  draw-time copy are still hashed whole.
- **Result** (city course, 720p, driving only, off/on/on/off): hashed for writes
  1,770 to 7 MB in 5 s; replay 8.00, 7.60, 7.37, 8.01 ms a game frame; 32.7, 32.0,
  33.3, 33.0 fps, so no measurable frame-rate gain. Kept: same answers, less work.
- **Also kept.** `RSX_TEX_WW_SUBS` (on; `=0` off): the clean check steps over
  unwritten 256 KB blocks whole; 92 to 11 ns a check in the test.
- **Tried and removed.** A safety-net hash after 768 skips instead of 128 (the count
  is per batch, about six a game frame). Together with the block skipping
  32.9, 32.9, 32.6, 32.9 fps: no gain, and a missed write would have shown longer.
- **Checks.** `scripts/test/tex_ww_pages.py` and `tex_ww_subs.py` (new, game-free)
  and six other game-free tests; no faults, stale textures or D3D errors; pictures
  right; save unchanged. One course, about 15 s of driving a run.
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c`; `src/gt6_debug_export.cpp`;
  `scripts/test/tex_ww_pages.py`, `scripts/test/tex_ww_subs.py`; patches.

## 2026-12-20 - Faster: each texture view is made once and copied (about 3% in a race)

- **Symptom.** The replay thread's work (about 8.8 ms a game frame, most of it on
  the frame's critical path at the scene copy) spent about 23% writing texture
  views. `PERF=1000`: 3,000-4,000 `CreateShaderResourceView` calls a game frame.
- **Cause.** `RSX_SRV_CACHE` skips a write when the draw's slot already holds the
  view, by draw position. Every batch starts at slot 0 and GT6 makes about six
  different batches a game frame, so each overwrote the slots of the one before:
  about a third of the writes missed.
- **Fix.** `RSX_SRV_VIEWS` (on; `=0` off): a view is created once in a CPU-only heap
  and copied into the draw's slot and the interpreter's mirror. Entries hold a
  reference on their texture and are dropped after 600 batches without use.
- **Result** (city course, 720p, cockpit, driving only, off/on/on/off): 32.0, 33.1,
  33.6, 32.8 fps; replay 9.0, 8.1, 7.7, 8.6 ms a game frame. All with
  `SPURS_LANE_PRUNE=0 SPURS_LANE_STAGGER_US=200`. One course, about 15 s each.
- **Checks.** `scripts/test/srv_views.py` (new, game-free: 600,000 random steps with
  freed and reused addresses) and five other game-free tests; pictures right, no
  faults, save unchanged.
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c`; `src/gt6_debug_export.cpp`;
  `scripts/test/srv_views.py`; patches.

## 2026-12-20 - Shorter path for indirect calls (no measurable gain), and all five SPU lanes (2-3%, off)

- **Measured while driving.** The race of the test starts about 215 s into a
  run, so earlier averages of the last eight 5 s windows mostly covered the
  scene before the start, which looks capped at 30 fps. That includes the
  26.5 to 30 fps of the vector loops below. From here on: the last four
  windows (city course, 720p, cockpit view, about the first 15 s).
- **The frame while driving** (`PS3_TIMELINE=215,8`, medians, 32.1 ms): 4.0 ms
  from the end of the SPU wait to the large copy, 7.8 ms copy, main thread 8.6 ms
  from waking to starting workload 5, 8.3 ms until the wait ends. The main
  thread is not blocked in its 8.6 ms; its 150 or so SPU kicks mostly cost 1-3 us.
- **Indirect calls.** Symptom: `ps3_indirect_call` and its helpers were 13% of
  the working samples of a busy game thread, taken to be the main thread. Cause:
  each call passed about a dozen diagnostic switches. Fix: `ps3_icall_fast`,
  used when none is set and the target is known; anything else goes the old
  way. `PPU_ICALL_FAST=0`: off. 17.6 to 10.9 ns per call in the test. Race,
  off/on/on/off: 32.7, 32.0, 32.8, 31.8 fps: no measurable gain. Kept, because
  behaviour is identical (`scripts/test/ppu_icall_fast.py`, 2.4 million calls).
- **Five lanes for workload 5.** `SPURS_LANE_PRUNE=0 SPURS_LANE_STAGGER_US=200`:
  32.5, 32.1, 31.4 fps against 31.4, 31.1, 31.2; the SPU wait went from 12.2 to
  11.1 ms. Alone, prune 30.9 and stagger 31.5: no clear gain. Not the default:
  a start delay of 0 once deadlocked a list set-up (`docs/progress.md`), and
  200 us needs more running time. Seven races so far, no fault.
- **Checks.** Pictures right, no faults, save unchanged in all runs.
- **Files.** Runtime `runtime/ppu/ppu_loader.cpp`, `src/gt6_debug_export.cpp`
  (names in the debug export), `scripts/test/ppu_icall_fast.py`, patches.

## 2026-12-20 - Race picture at the window's full size (1080p, 1440p, 4K)

- **Symptom.** At 1080p and above GT6 draws 1440x1080 and stretches it to the
  window, so races and menus were soft sideways, with stair-stepped edges.
  Antialiasing never applied to the race: the surface was not window-sized.
- **Cause.** Native scaling only knew surfaces of the display's width or 2/3
  of it. GT6's are 3/4. Scaling alone loses the glow: the SPUs take a
  1296x972 copy of the scene, add the glow and store it over the picture.
- **Change.** `RSX_SCENE_WIDE=1440` makes those surfaces window-sized. The
  SPUs get a filtered copy of the size they expect; only the difference they
  make to it is added to the sharp picture. `RSX_SCENE_WIDE=0`: as before.
- **Defaults.** `src/main.cpp` sets it for BCUS98296 at 1080p, 1440p and
  4K, not at 21:9; at 1080p it also turns native scaling on. 720p: nothing
  changes. To switch it off set `RSX_SCENE_WIDE=0` before starting the game.
- **Checked.** Races on High Speed Ring by day with the rebuilt game and its
  own defaults at 720p, 1080p (on and off), 1440p and 4K. Glow, mirror and
  interface right, no stalls.
- **Cost.** 1080p, game flips per 5 s (last six): 139 on (27.9 fps), 146 off
  (29.1 fps); 1440p 144 on (28.8 fps), 4K 131 on (26.2 fps). One run each
  and the car stood in different places.
- **Renderer tests.** 19 of 25 pass; the same 6 (`dxbc_bundle_native`,
  `gpu_stamp`, `self_read_share`, `shader_compiler`,
  `texture_slot_policy_native`, `vp_fallback_pso`) fail without the change.
- **White band at 1440p** (also with the switch off, so older than this
  change). The glow's 480x270 picture had junk in rows 247-269. Its levels
  are packed in one surface and end at rows 540, 607 and 623. At 1440 rows
  623 becomes 830.67, and a frame capture shows row 830 is not drawn: it
  keeps an old, very bright picture. The edge clamp stopped at 830.0, half
  way into it. `tex_window_edge` now stops at the last pixel centre that is
  not past the guest's last texel centre, which the same draw must cover.
  An unscaled target (1080 rows) keeps the same value.
  Checked: 1440p race, glow rows clean and no band; 4316 level sizes at
  1080, 1440, 1620 and 2160 rows (`scripts/test/texture_window_edge.py`).
- **Failed attempt.** Stopping at the last pixel the level should fill by
  its viewport (830.5) cleaned the 120x67 level only: the band stayed, less
  its brightest four rows. Why the draw leaves out row 830 is not known.
- **Not the cause.** A missing clamp on windows that don't start at the
  target's corner: the passes all read from the corner (frame capture).
- **Not tested then.** DLSS and 21:9: see the entry of 2026-12-23.
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c`; `src/main.cpp`,
  `src/gt6_debug_export.cpp`; `scripts/test/texture_window_edge.py`;
  `patches/incremental/gt6-scene-wide.patch`.

## 2026-12-20 - Investigating: a 1080p race frame is one serial chain

- **Source.** Two 6 s `PS3_TIMELINE` recordings of 2026-12-17 (city course,
  the user's 1080p settings), read again. They are older than today's faster
  SPU loops, so the SPU part is shorter now. No new run.
- **One frame, about 38 ms (medians), each step after the one before:**
  1. The scene is copied back for the SPUs: about 5 ms replaying recorded
     draws, 2.5 ms waiting for the GPU, 0.6 ms converting; two small copies.
  2. The game's main thread wakes about 0.4 ms after the last copy (that the
     copy is what wakes it is an assumption from the timing) and works for
     about 9 ms before it starts SPU workload 5. It sleeps 29 ms per frame.
  3. Workload 5 runs about 14 ms. The renderer has been waiting for its label
     since 3-3.5 ms before the workload was even started.
  4. About 4.5 ms later the next copy begins.
- **Lanes.** Workload 5 has 1.8 of its 5 lanes in on average during the wait,
  never more than 3: lanes 1 and 2 come in 1.5 and 2.4 ms after the first,
  lanes 3 and 4 about 14.5 ms after it, when the work is over. The sampler's
  "4-5 contexts running" counts all workloads and says nothing about this one.
- **So.** Time saved in any step should shorten the frame. Next: what the main
  thread does in its 9 ms, and why lanes 3 and 4 come so late.
- **Already tried.** Smaller early batches (150 draws, 2026-12-15): no better.
  `SPURS_LANE_STAGGER_US=200`: no clear gain.

## 2026-12-20 - Native memory fill at the start of most GT6 job bodies

- **Symptom.** With the two picture loops faster, address 0x04124 of workload
  5 still holds about 3% of the SPU samples taken during the frame's wait.
- **Cause.** 51 of the lifted job bodies begin with the same loop, which
  fills memory 16 bytes per pass, with its registers in memory.
- **Change.** `gt6_spu_startup_clear` (`src/gt6_spu_native.c`) fills all but
  the last 16 bytes at once; the lifted loop does the last pass.
  `scripts/spu_native_patch.py` hooks it into every body whose block is that
  loop word for word (`spu_startup_clear` in `config/targets.json`).
  `GT6_SPU_NATIVE=0` turns it off. `spu_native_patch.py` and `spu_vecloop.py`
  give the same file whichever runs last.
- **Offline.** 64 KB: 14900 -> 500 ns.
- **In a race: no measurable gain.** City course, 720p, one program
  with the switch off, on, on, off: 29.8, 30.2, 30.3, 30.2 game frames per
  second. The fill's 1-6% of the samples is gone from the sampler's list, but
  the difference is within what two equal runs show. Kept, since the result is
  identical and it costs nothing.
- **Tests.** `scripts/test/spu_startup_clear.py` (no game files): 6000 states,
  registers and local store the same, also with the switch off.
- **Files.** `src/gt6_spu_native.c`, `scripts/spu_native_patch.py`,
  `scripts/spu_vecloop.py`, `config/targets.json`,
  `scripts/test/spu_startup_clear.py`.

## 2026-12-20 - Two hot picture loops of job body 0x012F2D00 as vector code

- **Symptom.** See 2026-12-19: at 1080p the game waits about 18 ms of each
  40 ms race frame for SPU workload 5, and two loops at 0x06700 and 0x06E88
  hold about 40% of the SPU samples taken during that wait.
- **Cause.** As lifted, every SPU register lives in memory and several
  operations work one value at a time, so each pass costs far more
  instructions than the SPU needed.
- **Change.** `scripts/spu_vecloop.py` (listed loops: `spu_vec_loops` in
  `config/targets.json`) writes a copy of each loop, made from the user's own
  lifted file, that keeps the registers in host registers and uses
  `src/gt6_spu_vec.h`. It runs all passes but the last; the lifted block does
  the last one. Needs AVX2 and FMA, otherwise it stays off.
  `GT6_SPU_VECLOOP=0` turns it off. Run the script after every SPU lift, after
  `spu_region.py`.
- **Checked.** 96 recordings of each loop during a race: the second loop is
  identical in registers and local store. The first differs in 9 bytes, 0
  against 1, on nearly black pixels. There the loop divides by zero; the SPU
  gives its largest number, the PC a NaN, and turning a NaN into an integer is
  undefined in C: a plain rebuild of the same lifted text differs from the
  original in the same 9 bytes. The new code holds the value to the largest
  number. The lifted code still has the fault (last pass of each row, and
  with the switch off).
- **Offline speed, per pass.** First loop 69.5 -> 49.6 ns, second 53.4 ->
  27.7 ns, with another game running beside it.
- **In a race.** City course, 720p, one program with the
  switch off, on, on, off; mean of the last eight 5 s windows:

  | | off | on |
  | --- | --- | --- |
  | game frames per second | 26.5, 26.6 | 29.9, 29.6 |
  | samples in the first loop | 19-20% | 16-18% |
  | samples in the second loop | 15-16% | 8-9% |

  About 12% more frames. The race pictures look the same in all four runs.
  One course, one car view, and only the first 15 seconds of a race.
- **Second step, after those races.** Shuffles that read one register twice or
  need no constant bytes use fewer instructions (the copy checks the controls
  on entry), and the integer-to-float and reciprocal steps are shorter. Same
  results on the recordings; offline 49 -> 46 ns and about 25 -> 24 ns per
  pass. Too small to show in a race, so not raced against the first step.
  LLVM's analyser gives about 180 cycles per pass for the first loop on a
  Ryzen 7 5700X, against about 200 measured: little is left there without
  working on two passes at once.
  The normal build with this step ran one race on the same course: 30.1 game
  frames per second over the last eight windows, no faults logged.
- **Failed on the way.** Registers in plain union locals: 0.76x on the first
  loop. Vector helpers alone, registers still in memory: 1.06-1.15x. A first
  set of recordings was taken before the race began and proved nothing.
- **Tests.** `scripts/test/spu_vecloop.py` (no game files): every operation
  against its helper, and a made-up loop patched against plain.
- **Files.** `scripts/spu_vecloop.py`, `src/gt6_spu_vec.h`,
  `src/gt6_spu_native.c`, `config/targets.json`, `scripts/pgo/pgo.py`,
  `scripts/release/clean_build.py`, `scripts/test/spu_vecloop.py`.

## 2026-12-20 - Fixed: most of the 3-7 s freeze on a track's first loading screen

- **Symptom / cause.** See 2026-12-15: each draw into a one-off picture waited
  for its own vertex shader before the next draw could ask for its shader, so
  the compiles ran one after another.
- **Fix.** Such a draw is recorded without waiting and noted with its program.
  Before the batch goes to the replay, the walker waits once (at most 3 s) for
  all noted shaders, which have been compiling side by side by then. A draw
  whose shader is still missing is left out, as before. `RSX_VSWAIT_BATCH=0`
  restores the one-by-one wait.
- **Measured.** Second original course, empty shader cache, order old, new,
  new, old:

  | | shader waits | stall-report lines |
  | --- | --- | --- |
  | one by one | 5781 ms, 5718 ms | 331, 331 |
  | batched | 1689 ms, 1734 ms | 0, 0 |

  No shader missed the wait, and the race pictures look right in both new runs.
- **Not checked.** One course only. The case the wait was first added for (the
  car picture made when a car is bought or painted) was not repeated.
- **Tests.** The 8 game-free tests that were run pass; the patch stack rebuilds
  the runtime exactly.
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c`.

## 2026-12-19 - Mouse and keyboard, fifth pass: edge scrolling, lists, nothing selected

The user, after the fourth pass: My Home scrolls far too fast at the side of
the screen; the Windows cursor shows over the game's; some menus (car select,
race start, pause) take no clicks; with the cursor over nothing, nothing
should be selected; "make the keyboard support absolutely seamless".

- **My Home scrolling.**
  - **Cause:** the game pans a pane by how far its cursor is outside the
    middle quarter and pulls the cursor back (`func_0058D074`,
    `func_0069E2C4`). We put the cursor back at the pointer every frame, so
    the whole distance was added every frame.
  - **Fix:** both are hooked. The pane's widgets are updated as before
    (`func_0066632C`), then we set its place: still, until the pointer is
    within 150 units (of 1920) of the edge, then speeding up to 1100 a second.
    The wheel pans too. `GT6_KBM_EDGE`, `GT6_KBM_PAN` (0: the game's own),
    `GT6_KBM_WHEEL=0`.
- **Two cursors.** The Windows cursor is hidden over the picture while the
  game's follows the mouse. `GT6_KBM_HIDE_CURSOR=0` shows it.
- **No clicks on some menus.**
  - **Cause:** `mListBox` (race start, pause, results, car list) and
    `mIconBox` (courses) keep a selected index of their own, which hovering
    does not move. A press acts on that index.
  - **Fix:** the item under the cursor sets the index through the game's
    setter and change event (`func_00607BE4` + `func_0060D294`,
    `func_00630524` + `func_006364FC`). `GT6_KBM_ITEMS=0` turns it off.
  - A list longer than its box re-centres on each selection, which slid the
    next item under the cursor and ran to the end. Its alignment (`+0x1EC`)
    is now set so that a visible item stays where it is; the wheel, or the
    pointer held at an end, brings in the next.
  - In the car list, clicking a row now also leaves the category column
    first (Right, then Cross). `GT6_KBM_LIST=0`.
  - Over the course grid the wheel and the side arrows turn the page, by
    setting the index: the grid ignores L1/R1 while it has no focus.
- **Nothing under the cursor, nothing selected.** The focus is cleared, and
  Cross by click does nothing. A list's bar gets opacity 0; a grid's tile is
  unlit by its change event with -1. The last items of each page are
  remembered, so a key press starts from there.
- **Name dialog:** a click on a name field did nothing. The label with the
  example name (`mTextFace`) lies over the field (`mInputTextFace`, its
  sibling) and took the focus. The field behind such a label now gets it.
- **Keyboard gaps fixed:** holding W while a race loads called the start menu
  back; after Continue, Escape went to Circle instead of Start and the cursor
  stayed on screen; a drive key held while a menu opens no longer moves it;
  Back with nothing selected closed the whole page; a right-click out of the
  course grid left the focus on the hidden grid, so the next one did nothing
  (Back by mouse is now timed from its release, like a key).
- **Failed attempts:** faking the cursor position for the game's own pan (it
  leaked into the drawn cursor); index -1 to unselect (a list draws no items,
  a grid jumps to page 1); moving a list's bar directly (the script re-places
  it in every draw, so its two halves are shifted inside it instead); Cross
  on the car list's categories (does nothing; Right is needed).
- **Known:** on page 2 and later of the course grid the page dots show page 1
  while the cursor is off the tiles.
- **Checked live, with posted input (not a real mouse):** My Home, Garage, car
  list, course grid (hover, wheel, arrows, Back twice), race start, pause and
  results menus; W, A, S, D and Escape in a race.
  Also the name dialog up to its confirmation, Q/E and D on My Home, Q/E on
  the course grid, and the off switches `GT6_KBM_ITEMS` and `GT6_KBM_WHEEL`.
- **Not checked:** the hidden Windows cursor in real use; the other off
  switches since these changes; a car list with several cars.
- **Files:** `src/gt6_kbm.cpp`, `src/gt6_settings.cpp` (a comment).

## 2026-12-19 - Launcher: setup makes EMAIN.ELF by itself

- **Symptom.** First-time setup asked the player for a decrypted `EMAIN.ELF`
  or their own `rpcs3.exe`, so most players had to install RPCS3 first.
- **Change.** The executable step now defaults to "Make it for me". Setup
  downloads the official RPCS3, checks its size and SHA-256, unpacks it in a
  temporary folder, runs `--decrypt` on a copy of `EMAIN.SELF`, checks the
  ELF's SHA-256, installs it and deletes the folder, also after a failure or
  a cancel. "Use my own file" takes an `EMAIN.ELF` or an `rpcs3.exe`.
- **Why not decrypt in the launcher.** That needs Sony's keys in our code.
  The inherited GT5 launcher fetches RPCS3 the same way, and the pins are
  shared with it (`rpcs3_*`, `sevenzip_*` in `config/slipstream-player.json`).
  7-Zip's extractor is fetched only where Windows' tar cannot read `.7z`.
- **Offline.** `SLIPSTREAM_RPCS3_ARCHIVE=<file>` uses a local copy of the same
  pinned archive.
- **Checked.** `cargo test` (17) and `scripts/test/launcher_modern.py`, with
  stand-ins for RPCS3: success, no connection, changed archive, wrong result,
  cancel, clean-up. The page was clicked through on a fake disc.
- **Checked live (Rust launcher, Windows 11).** The real download, then the
  real RPCS3 (v0.0.43-20583) on the real `EMAIN.SELF`, with no PS3 firmware
  installed in it: the ELF matched its SHA-256 and RPCS3 was deleted. 12 s in
  all, 8 s of it the download. `decrypt.err` then holds two harmless "Log file
  open failed" lines. To repeat: set `SLIPSTREAM_TEST_DISC` to a folder with
  `PS3_GAME` and run `cargo test live_decrypt -- --ignored --nocapture`.
- **Not yet checked.** The Python launcher's own download, the 7-Zip fallback
  (Windows 10), and the whole setup by hand from an `.iso`.
- **Files.** `launcher/rust/src/{fetch,setup,api,disc,main}.rs`,
  `launcher/rust/build.rs`, `launcher/modern/slipstream_launcher.py`,
  `launcher/modern/ui/{index.html,app.js}`, `scripts/test/launcher_modern.py`,
  `README.md`.

## 2026-12-19 - Investigating: half of each 1080p race frame waits for the SPUs (no fix yet)

- **Symptom.** 1080p race, user's settings: about 25 presents/s. The FIFO walk
  waits about 18 ms of each ~40 ms frame for label 0x530/0x550, and about
  8 ms for the picture copies before it. `RSX_MSAA=1` changes nothing, so
  it isn't the GPU's pixel load.
- **What the wait is for (from a 6 s `PS3_TIMELINE`).** Workload 5 has on
  average 1.8 lanes in during the waits. Its long passes ask for five lanes,
  but the first entry of each lane is at 0.0, 1.5, 2.6, 3.5 and 4.6 ms
  (medians). That matches `SPURS_LANE_STAGGER_MS` (default 1: lane k starts
  k ms late), which `main.cpp` turns off for GT5 only. Lanes 3 and 4 find
  little work (14% and 9% of a pass).
- **To try.** `SPURS_LANE_STAGGER_US=200` (all later lanes 0.2 ms after the
  first). Not `SPURS_LANE_STAGGER_MS=0`: `docs/progress.md` records that it
  deadlocked a job list's set-up in GT5 Prologue.
- **Tried 2026-12-20, no clear gain.** City course, 720p, game flips per 5 s
  over the last 20 s: 131 with the default, 131 and 134 with
  `SPURS_LANE_STAGGER_US=200`. Two runs each were made, but the second
  default run stopped on the starting grid and is not counted. The
  default is unchanged. (A first set of four runs was void: the refreshed test
  save opens on another menu position, so the scripted keys never reached a
  race.)
- **Where the time is (2026-12-20).** `SPU_PC_SAMPLE=1` in four runs: two
  addresses of workload 5, 0x06700 and 0x06E88, hold about 22% and 18% of all
  SPU samples taken during the waits. Only job body 0x012F2D00 has loops at
  both. They work on four pixels per pass; from the code they look like the
  edge smoothing and a later colour pass (assumption). Next: faster versions,
  checked against recorded race data.
- **Wrong turn.** Job image 13 (`jCB9BD024`) looked like the cause: 9.9 ms of
  it ran inside each 18.7 ms wait. But it is busy 49% of the time, so chance
  alone gives about 9 ms, and its 186 runs/s are the audio block rate
  (48000 / 256). Its share inside and outside the waits is the same (ratio
  1.03). No native version was written. Compare with the rate outside the
  wait before calling an overlap a cause.
- **New diagnostics (off by default).** `SPU_PC_SAMPLE=<ms>` samples which
  lifted SPU code runs, per workload and image, counting samples during a
  label wait apart from the rest. Timeline kind `N`: one lifted SPURS job
  (image id, us).
- **Files.** Runtime `runtime/spu/spurs_job.c`, `runtime/spu/spurs_policy.c`,
  `libs/spurs/cellSpurs.c`, `libs/video/cellGcmSys.c`,
  `include/ps3emu/timeline.h`.

## 2026-12-17 - Fixed: white glow down the right side and bottom in races at 1080p+

- **Symptom.** The user, with a screenshot: in races at 1080p and above, a
  white glow fades in towards the right edge and along the bottom of the
  picture. Menus are fine. My own 1080p runs never showed it.
- **Why my runs missed it.** They boot with `GT6_NO_SETTINGS=1`. The user's
  `gt6_settings.toml` has `shader_interp = true`. With the user's settings
  and save (new `scratch/abdirt_u.ps1`, `scratch/sweepu2.sh`) the glow shows
  on the first race picture.
- **Where it comes from.** Dropping fragment programs one at a time in a
  live race (`DRAW_LIMIT=@file` with program list): without 0x04E706C1,
  the bloom combine that writes the 480x270 picture into 0x02200000, the
  glow is gone. The bloom levels (480x270, 120x67, 30x16) sit in the
  corner of a 1920x1458 half-float target. Right of column 480 and below
  row 540 that target holds old, very bright pictures. The game reads each
  level as a texture declared at the level's size with clamp-to-edge, so
  on the PS3 those pixels are never sampled.
- **Cause.** `RSX_TEX_WINDOW_CLAMP` (the backend's emulation of that edge
  clamp, added for exactly this glow at 720p) was switched off whenever the
  fragment interpreter is configured, because the interpreter read the
  scale/origin constants without the clamp rule. `[RTTEX]` lines showed
  origin 0 for every clamp-addressed window. With the clamp off, the blurs
  sampled past the levels' right and bottom edges into the bright leftovers.
- **Fix.** The interpreter's `rsx_i_unnorm` follows the same rule as the
  compiled shaders' `rsx_uvw` (a negative origin is the last texel centre:
  `min(uv, -origin)`), and the clamp stays on with the interpreter. The
  packed border form (`RSX_TEX_WINDOW_BORDER`) stays off with the
  interpreter, which can't decode it. `RSX_TEX_WINDOW_CLAMP=0` still turns
  the clamp off.
- **Side effect.** The shader cache is keyed by source text, so race
  shaders compile again once (the "Compiling shaders" notice shows on the
  first race of each course).
- **Not it (ruled out on the way).** The early hand-over
  (`RSX_EARLY_FLUSH=0`: glow stays); coordinate scale of the 1368x1026
  view of the 1440x1080 scene (0.95, correct); the 8-bit/half-float
  surfaces sharing 0x02200000 (each pass reads the format it declares).
- **Files.** Runtime `libs/video/rsx_d3d12_backend.c`
  (`tex_window_clamp_on`, `tex_window_border_on`),
  `libs/video/rsx_fp_interp_hlsl.inc` (regenerated);
  `scripts/test/gen_fp_interp_hlsl.py`.
- **Checked.** User's settings and save, 1080p, a city course: three race
  pictures, no glow at the right or bottom edge; 118-142 game flips per 5 s.
- **Test.** 1080p, `shader_interp = true`, any race: no glow at the right
  or bottom edge.

## 2026-12-17 - Mouse and keyboard, fourth pass: cursor lag, cursor drift, Escape

The user, after the third pass: "there is still a lot of delay and the cursor
doesn't always track exactly where the mouse is, it often gets offset after
some use. Another issue is that the esc key doesn't always function as the
pause/start button".

- **Drift (symptom):** after some use the game's cursor sat away from the
  pointer.
  - **Cause:** the third pass mapped the mouse relative to where the cursor
    had last been, and relocked an idle page, which put the cursor on the
    item's hot spot. Each relock left a permanent offset.
  - **Fix:** the mapping is absolute now: the pointer's place in the picture
    gives the cursor's place, every frame. The idle relock is off by default
    (`GT6_KBM_HOVER_MS=<ms>` turns it back on).
- **Display area (cause found):** the game draws its menus at the size chosen
  in its own screen-size option. Comparing a save drawn at 90% with one drawn
  full size, the menu app object's `+0x274` holds that scale (0.9 or 1.0).
  The mapping now reads it every frame instead of assuming 0.9.
  `GT6_KBM_SAFE=<0.5..1>` still forces a value.
  - Checked: Garage, full size: a click on Test Drive opened Test Drive
    (kbmG5). My Home, 90%: the cursor landed on the aimed tile (kbmT6).
- **Lag (symptom):** the drawn cursor eased towards the mouse.
  - **Cause:** the stick move (`func_005A5BD0`) writes easing records at root
    `+0x194..+0x1A8`. `setMousePosition` writes only the position, so the
    drawn cursor glided after it.
  - **Fix:** after placing the cursor, the records are set to their end value
    as well (`GT6_KBM_SNAP`, on by default; `=0` turns it off).
  - Not measurable from here: the user has to judge whether it now feels
    immediate.
- **Escape (symptom):** Escape sometimes went back instead of pausing.
  - **Cause:** the race guess (driven within the last 15 s) was wrong in the
    pre-race menu and on the second press.
  - **Fix:**
    - The menu framework's update runs 60 times a second in a drive too, but
      with no focused item. Menus, the pause menu included, have one. So
      Escape is Start when nothing has had the focus for 300 ms, and Start
      again to resume the pause it opened. Elsewhere it is Circle.
    - The resume timer counts from the press, not from when the focus went.
  - Checked in a Free Run test drive: Escape paused, Escape again resumed
    (kbmR7).
- **Failed attempts:**
  - **Relative mapping with a relock when idle:** it caused the drift above.
  - **Moving the cursor with its item when the item moved
    (`slide_with_item`):** meant for My Home's scrolling strip, but in the
    Garage the focus passing to the next same-size button looks the same as a
    move. The cursor ran down the whole list to Driver Number. Three variants
    were tried and all removed:
    - only small steps;
    - only frames without mouse input;
    - tracking the parent containers' rects.
  - **Relocking the page while its content scrolls:** never fired and could
    have relocked pages whose highlight animates. Removed.
  - **Searching the page and window objects for the scale:** nothing there.
    It was found in the app object by a memory diff between the two saves.
- **Files touched:** `src/gt6_kbm.cpp`, `docs/LOG.md`.

## 2026-12-16 - Mouse and keyboard, third pass: a free menu cursor on every page

The user, after the second pass: "there is still no free mouse movement ...
you must develop FULL mouse and keyboard support".

- **Symptom.** The mouse moved the game's cursor only on pages where the
  game itself leaves it free. My Home, the event lists and the dialogs are
  all locked (traced: root +0x2A4/+0x2A5 = 1 1 on My Home), so there the
  mouse did nothing and a click was Cross on whatever had the focus.
- **Cause.** Free or locked is the page's own flag: bit 0x00200000 of the
  word at page+0x1DC. `func_005BD8A4` sets the root's axis locks to "not
  that bit", and the pad handler `func_005B149C` takes its free path (the
  stick moves the cursor, the game's hover gives the focus to the widget
  under it) only when it is set. The page that takes input is the topmost
  on the root's stack (+0x118..+0x11C) with 0x00100000 set and 0x00004000
  clear (`func_005AAB20`).
- **Fix.** A mouse move sets that bit on the page and frees both axes, so
  the game's own hover moves the focus to what is under the pointer. Once
  the mouse has been still for 120 ms (`GT6_KBM_HOVER_MS`), the page is put
  back to its lock, along with the root's +0x2A8 (a hover flag the game sets
  and never clears on a locked page). A click is then Cross on the item the
  mouse picked. Only pages this code freed are put back.
  Checked: on My Home the cursor followed the mouse and focused the tile
  under it (National B). A move from Novice across to Dealerships and a
  click opened Dealerships; a click on Paint opened the Paint shop.
- **Scrolling pages.** My Home scrolls the focused column into view. With
  a free cursor, the item that slid under the still pointer took the focus,
  then the next, and so on. The page ended on Tools when the mouse had only
  moved onto Dealerships. Fixes, in the order tried:
  1. Hover only while moving (above): it still chained during the move.
  2. A hover that moves the focus locks the cursor at once, so it rides
     with the item as it scrolls.
  3. Moves after a lock continue from the focused item by the mouse's own
     movement, not from where the pointer was left (relative from the
     item).
  4. While the lock holds, the hidden Windows pointer is moved onto the
     cursor (`GT6_KBM_WARP`, only with the window in front and the pointer
     over the picture; its own `WM_MOUSEMOVE` is ignored).
  With 2 and 3 the trip to Dealerships landed on Dealerships. 4 can't be
  checked by the background test runs; it needs the user.
- **Mapping fix.** The menus are drawn at 90% of the picture, centred: the
  cursor's 1920x1080 space covers only that inner part (from item rects:
  the First Name field at 739,403 401x40 is drawn at 516,309 in 1280x720,
  that is 64 + 0.6x, 36 + 0.6y). The earlier mapping used the whole picture,
  so the cursor drifted from the pointer towards the edges. `GT6_KBM_SAFE`
  overrides the 0.9. Also, my test clicks had been 31 px low (coordinates
  read off screenshots that include the title bar).
- **Pages that stay locked.** The name dialog's First Name field is five
  sibling widgets: two `mFrameImageFace`, the `mInputTextFace` that acts,
  an `mImageFace` (the pencil) and an `mTextFace` label over it all. The
  hover takes the topmost, the label, and Cross then does nothing. So a page
  whose focused widget has a label, picture or frame above it, covering half
  of it or more, is not freed. On it the keys move the focus and a click is
  Cross on the focused item (checked again: the click opened the First Name
  box).
- **Failed attempt: moving the focus by hand.** When the hover landed on a
  label, writing the input widget into the focus words (root +0x15C, page
  +0x1E8/+0x1EC) made Cross work for a moment. Then the game quit with a NULL
  read in `func_005E74A8`: the input widget had been destroyed (its vtable
  had become a base class's) while still referenced. These words are
  references the game releases. Removed.
- **Not verified:** the pointer warp (needs the window in front), pages
  other than the name dialog, My Home, the Sunday Cup cards and Dealerships,
  and racing with the mouse in use.
- **Switches:** `GT6_KBM_FREEPAGE=0` (no freeing, the second pass's
  behaviour), `GT6_KBM_HOVER_MS`, `GT6_KBM_WARP=0`, `GT6_KBM_SAFE`.
  Diagnostic: `GT6_KBM_DUMP=1` lists the focused widget's siblings (class,
  rect, whether under the cursor) when a page is freed and locked again.
- **Files:** `src/gt6_kbm.cpp`, `docs/LOG.md`. No runtime change this pass.

## 2026-12-16 - Mouse and keyboard, second pass: double presses, the menu cursor

The user's first test: "the buttons tend to double press, the mouse also
doesn't control the in-game cursor".

- **Double press: symptom.** `logs/play.err` showed the text box reopening
  straight after it closed: "confirmed by Enter", then a new box, sometimes
  "confirmed by Enter (0 characters)" several times in a row.
- **Cause.** Enter is Cross in the `[keyboard]` table. cellPad doesn't poll the
  keyboard while the box is open, so when the box closed, the settings UI's
  release wait saw no pad button held and gave the input straight back. The
  game then got the Enter still held as Cross and opened the box again. Key
  auto-repeat (`WM_CHAR` '\r') then confirmed the new box at once.
- **Fix.** The release wait also waits for every `[keyboard]` table key and
  Escape to come up (`keyboard_table_held`). A repeated Enter or Escape
  character no longer counts in the box, only its first press.
  `src/gt6_settings_ui.cpp`, `src/gt6_kbm.cpp`.
- **Mouse: what the game does.** The menu cursor (an arrow, `MCursorFace`) is
  a free cursor moved by the left stick: `func_005A56D0` reads the stick and
  `func_005A5BD0` moves the cursor by that delta. Its root object keeps the
  position at +0x29C/+0x2A0 in a 1920x1080 picture, axis locks at
  +0x2A4/+0x2A5 (+0x2A6 is 1 while either is locked), and free-cursor mode at
  +0x2A7. +0x280..+0x28C is the focused item's hot spot. The game's script
  call `setMousePosition` is `func_005A7024` and moves only an unlocked axis.
  Fed cellMouse moves never reached the cursor.
- **Runtime fixes on the way.** `cellMouseGetDataList` wrote its entries 8
  bytes apart, but `CellMouseData` is 6 and GT6 reads at 6, so every entry after
  the first was garbage. It also dropped whatever exceeded ±127 per read.
  Separately, buttons added to a pad by the port's hook (or by the keyboard
  beside a controller) had their bit set but pressure 0; every other injector
  in cellPad sets pressure 255. Both fixed (`cellMouse.c`, `cellPad.c`).
- **Fix (port).** `func_005E74A8` (the menu framework's per-frame update, a
  virtual method, so it can be hooked; its object's +0x1D4 is the cursor
  root) now first puts the cursor where the Windows pointer is, through the
  game's own `setMousePosition`, whenever the pointer has moved. A left click
  is Cross and a right click Circle (from 100 ms to 260 ms after the button
  goes down), so a click selects what the cursor is on. Switches:
  `GT6_KBM_CURSOR=0`, `GT6_KBM_CLICK=0`.
- **Locked pages.** The name dialog locks both axes: its cursor sits on the
  focused item and the stick moves the focus. There the mouse leaves the
  cursor alone, and a click is Cross on the focused item (checked: a click
  opened the First Name box, `OskFinished` at 70.8 s with no scripted press
  after 44 s).
- **Failed attempt: unlocking locked pages** (`GT6_KBM_UNLOCK=1`, off). Clearing
  the locks on a mouse move lets the pointer move the cursor there, and the
  game's own hit test moves the focus (moving onto OK focused OK). But
  afterwards the page took no Cross at all: not the click's, and not a
  scripted Cross ten seconds later. It made no difference to put the lock and
  +0x2A6 back, move the cursor onto the item's hot spot first, or wait
  100 ms before the click's Cross. Also tried: forcing free-cursor mode
  (+0x2A7, through `func_005A5CFC`). It was already on, so it changed nothing,
  and it was removed.
- **Not verified:** a page where the game itself leaves the cursor unlocked
  (My Home and other menus, as far as the stick-moved arrow suggests;
  assumption). The scripted runs only reach the name dialog. Whether a click's
  Cross there selects the item under the cursor needs the user's test.
- **Test aids:** `GT6_KBM_ASSUME_FOCUS=1` lets posted mouse messages count
  without the window in front, and drops the real pointer's moves.
  `GT6_KBM_SNAP_TRACE=1` traces reads of the game's mouse manager
  (`func_00A4CFF4`). `GT6_KBM_TRACE=1` logs cursor placement and flags.
- **Files:** `src/gt6_kbm.cpp`, `src/gt6_settings_ui.cpp`, `CMakeLists.txt`
  (build-info include for `gt6_kbm.cpp`); runtime `libs/input/cellMouse.c`,
  `libs/input/cellPad.c` (main patch sections and
  `patches/incremental/gt6-kbm.patch` refreshed); `docs/LOG.md`.

## 2026-12-16 - Mouse and keyboard play: no controller needed

- **Goal:** boot, type a name, move through the menus with the mouse, race on
  W/A/S/D and pause with Escape, all without a controller. On by default;
  `[input] mouse_keyboard = false` (or `GT6_KBM=0`) turns all of it off.
- **Mouse: symptom.** GT6 polls a USB mouse (`cellMouseInit`, then
  `cellMouseGetInfo` / `cellMouseGetDataList` every frame on its input thread,
  `func_00A4D11C`), and its menu framework has a mouse cursor (executable strings
  `getMousePosition`, `setMousePosition`, `DefaultFreeCursorMode`,
  `PDISTD::MouseManager`). Nothing fed cellMouse. Once moves were fed, the game
  still never read them.
- **Cause.** The game calls `cellMouseInit(7)`. The runtime refused
  `max_connect > 2` (`CELL_MOUSE_MAX_MICE`), so the module stayed uninitialised,
  `GetInfo` returned early and the game saw no mouse. Found by wrapping the poll
  (object `0x0164AD18`, enabled byte 1, about 66 Hz) and `HLE_BT_NID` on GetInfo.
- **Fix (runtime).** `cellMouseInit` accepts up to 127 and uses 2. A large move
  that exceeds one read's ±127 now carries over to the next read instead of being
  clamped and lost. Window-thread events and the game's reads are serialised by a
  lock. Traces: `[cellMouse] GetInfo: N connected`, first GetDataList.
- **Fix (port), `src/gt6_kbm.cpp`.** Subclasses the game window. Mouse moves go
  in as deltas in the 1280x720 picture (`GT6_KBM_MOUSE_SCALE` percent). A PS3
  mouse is relative, so when the cursor enters the picture the game's pointer is
  sent into its top-left corner first, then to the cursor's place
  (`GT6_KBM_HOME=0`: don't). Buttons go in as 1-3 and the wheel as notches.
  `GT6_KBM_HIDE_CURSOR=1` hides the Windows cursor.
- **Keys.** A new `g_pad_extra_hook` in cellPad adds the port's buttons and
  sticks to pad 0. W/S are accelerate/brake (Cross/Square, or R2/L2 under Modern
  controls) and A/D the left stick, eased over `GT6_KBM_STEER_MS` (default 110).
  I/K/J/L are the right stick. Rebind them in `[keyboard]` (`throttle`, `brake`,
  `steer_left`, `steer_right`, `look_*`). The sixteen pad buttons have new defaults
  that don't collide with WASD: Cross Enter, Circle Backspace, Square F,
  Triangle R, L1 Q, R1 E, L2 Z, R2 X, L3 C, R3 V, Start P, Select Tab, plus the
  arrows. A settings file still holding the old defaults is moved to the new ones
  (a note is printed); custom bindings are kept. The `[keyboard]` table now works
  beside a connected controller too (`g_pad_keyboard_with_pad`).
- **Escape.** Escape presses Start in a race (pause and resume) and Circle
  elsewhere (back/cancel). Shift+Escape asks to quit, as Escape used to;
  `[input] escape = "quit"` restores the old behaviour.
- **Typing.** When the game opens its on-screen keyboard (`cellOskDialogLoadAsync`),
  the runtime asks the port first (`g_osk_host_open`). The settings overlay then
  draws a "Text Entry" box in the picture: type, Backspace, Ctrl+V pastes, Enter
  confirms, Escape cancels, and the mouse or pad picks Cancel/OK. The text goes
  back through `cellOskDialog_host_finish`. `PS3_OSK_TEXT` (tests) still wins.
  `[input] type_in_game = false` (`GT6_KBM_OSK=0`) brings back the Windows input box.
  Checked in a run: "Ben" typed in the box reached the game's name.
- **Bug found while testing:** Enter and Backspace are bound to Cross and Circle,
  so while typing, the keyboard pad confirmed or cancelled the box after one
  letter. The box now drops pad buttons whose bound key is held.
- **No race detection on BCUS98296.** `targets.json` has no `screen_roles` for
  GT6 (GT.VOL files are opened by offset), so `s_in_race` is never set and the
  port can't tell a race from a menu (checked with `GT6_SETTINGS_UI_DBG`: no screens
  logged). So on GT6 W/A/S/D always drive: in menus W is Cross and S is Square,
  not the stick. Escape counts as "in a race" when a drive key was held in the last
  `GT6_KBM_RACE_MS` (default 15000 ms). That is a guess, not detection
  (assumption: driving keys are held within 15 s of pressing Escape in a race,
  and not in menus). Targets with screen roles use real detection.
- **Native USB keyboard (finding, off by default).** With raw HID codes fed to
  cellKb (`GT6_KBM_GAME_KB=1`), the game itself dismissed the boot banners on
  Enter, moved focus on the arrows, and Enter on a name field started inline
  typing with a caret (no on-screen keyboard). Not on by default, because the pad
  route covers the same keys and what else the game does with a keyboard hasn't
  been tested.
- **Failed / unconfirmed:**
  - Posted moves on the name dialog did not visibly move a pointer, and clicks on
    the banners did nothing (the modal banner ignores the mouse). **Whether the
    free cursor follows the mouse in My Home / Arcade is not yet confirmed**: the
    scripted runs couldn't reach those menus. It needs a manual check.
  - Escape as the game's own USB-keyboard Escape (`GT6_KBM_ESC=game`): two
    presses in the intro race did not visibly pause it (the car still drove at
    26 mph in the next picture). Left as an env-only option.
  - Driving was checked: holding W in the intro race drove the car (21-26 mph,
    on track).
- **Tests:** `scripts\build.cmd` builds. Game-free tests passed:
  `modern_controls.py`, `issues_89_91.py`, `recomplauncher_manifest.py`,
  `launcher_modern.py`, `debug_export.ps1`. `controls_ports.ps1` and
  `hotplug.ps1` could not run on this machine (no real `SDL2.dll` in `build/` or
  `third_party/`); they compile `cellPad.c`, so run them where SDL2 is present.
- **Files:** `src/gt6_kbm.cpp`, `src/gt6_kbm.h` (new), `src/gt6_keymap.cpp/.h`,
  `src/gt6_settings.cpp/.h`, `src/gt6_settings_ui.cpp`, `CMakeLists.txt`;
  runtime `libs/input/cellMouse.c`, `cellKb.c`, `cellPad.c`,
  `libs/misc/cellOskDialog.c`, carried in `patches/ps3recomp-5244db9-local.patch`
  (only those four sections were refreshed) and the new
  `patches/incremental/gt6-kbm.patch` (+ README row); `docs/LOG.md`.

## 2026-12-15 - New icon: the Slipstream "PS" mark replaces the PT5 logo

- **What:** the program icon (Explorer, title bar, taskbar, Alt+Tab) was still
  upstream's "PT5" logo. It is now the user's silver and red mark.
- **How:** from the user's 135x100 picture, a 110x110 square around the mark (the
  partial letter at its right edge left out; the rows above and below filled by
  mirroring the dark background), scaled to 512x512 as
  `assets/branding/slipstream-logo.png`, then to 16-256 pixels in
  `assets/branding/slipstream.ico` (PNG entries, written without Pillow).
- **Where it shows:** `gt6.exe` (rebuilt; the icon read back from the exe is the new
  one) and the launcher (`launcher/rust/launcher.rc`; shows after the launcher is
  rebuilt; it was running, so its exe could not be replaced).
- **Limit:** scaled up from about 110 pixels, the large sizes are soft. A bigger
  original would fix that; `scripts/make_app_icon.py` remakes the ICO from the PNG.
- **Files:** `assets/branding/slipstream-logo.png`, `slipstream.ico`, `README.md`;
  `docs/LOG.md`.

## 2026-12-15 - New README and launcher banner

- **What:** the user's new banner (silver wordmark, red underline, dark forest track
  with a castle ruin) replaces the old one as `assets/banner.png`.
- **How:** the 1983x793, 1.85 MB source was resized to 1280x512 (866 KB), the size
  the README shows and the old banner had. The launcher builds this file into its
  exe (`launcher/rust/src/api.rs`, `/hero.png`), so it only shows after the launcher
  is rebuilt. The README's alt text now describes the new picture.
- **Checked:** same 2.5:1 shape, so the launcher's crop (`.banner`, `object-fit:
  cover`, `center 40%`, at most 380 px tall) keeps the wordmark in view. No trademarks
  in it; `scripts/check_no_game_files.py` already allows the file.
- **Files:** `assets/banner.png`, `README.md`, `docs/LOG.md`.

## 2026-12-15 - Faster: the GPU starts on the scene while the frame is still recorded

- **Symptom:** races ran at about 22 game frames a second at 720p and 17 at 1080p
  (the window title's FPS counts batches, about four per game frame; the game's own
  rate is the "N game flips" of `[present-thread]` / 5 s).
- **Where the time went** (`PS3_TIMELINE`, city course, 1080p, per game frame of
  about 60 ms), one after another on the FIFO walker:
  - about 33 ms at the copy of the scene back to the guest for the SPUs (1024x972;
    1024x648 at 720p, 18 ms): the walker replays everything recorded so far, then
    waits for the GPU. About half replay, half GPU (new timeline mark `Q` a = 1).
  - about 27 ms waiting at label `0x530`/`0x550` for the SPU chain that processes
    that copy (18 ms at 720p). Workload 5 does most of it, about 2 lanes busy at a
    time out of 5.
- **Fix:** `RSX_EARLY_FLUSH=<draws>` (GT6 default 300, `src/main.cpp`): once the
  frame being recorded holds that many draws, and the replay thread is idle and the
  GPU past the batch before last (so the walker waits for nothing), the draws are
  replayed now as an offscreen batch. At the copy only the last part is left.
  `RSX_EARLY_FLUSH=0`: off.
  - Not while the batch draws a one-off picture (the car picture), so that one
    stays in one batch with its pipeline waits.
  - Two ages counted in batches ("three batches ago" for the copy's source, the
    one-off window) now count only the title's own cuts (`s_cut_epoch`), not the
    early ones.
- **Result** (same course and window, game frames per 5 s):
  - 720p: about 109 -> 130 (22 -> 26 FPS).
  - 1080p: about 87 -> 99 (17 -> 20 FPS); a second course 65-88 -> 91-106.
  - The copy wait at 1080p: 33 -> 11 ms per frame. The SPU wait is unchanged and is
    now the largest single cost.
  - Chunks of 150 draws: no better than 300.
  - 4x antialiasing off (`RSX_MSAA=1`): copy wait 33 -> 25 ms, but no change in the
    game's rate, so not changed.
- **Checked:** pictures of two races at 1080p; with an empty shader cache, a paint job
  in GT Auto, then Arcade: the "Current Car" picture is in colour. 7 of 7 game-free
  tests; 8 of 8 boots to the menu.
- **1440p:** the right picture, about 92 game frames per 5 s on the same course. The
  game's 1440x1080 frame is scaled up to 2560x1440 (not drawn at that size: the
  backend's native scaling knows GT5's 1280-wide race surface, not GT6's 1440).
  2160p (4K) not run.
- **Next ideas, not done:** spread workload 5 over more lanes; draw GT6's 1440-wide
  surfaces natively at 1440p/4K; cheaper replay (texture lookups).
- **Files:** runtime `libs/video/rsx_d3d12_backend.c`,
  `include/ps3emu/timeline.h`; `src/main.cpp`, `src/gt6_debug_export.cpp`.

## 2026-12-15 - Launcher: second design pass, removing the "AI-made" look

- **Symptom:** the launcher looked generated. Compared against published lists
  of AI-design tells (pixelslop's pattern catalog, the ux-skill "anti AI slop"
  ban list, capitalandcompute's "fix AI slop" post), it had about 20 at once:
  tracked caps "eyebrow" labels over every heading; slogan headlines ("Let's get
  you on the grid.", "Ready to race."); icon-in-a-square + title + blurb cards;
  a row of equal tiles numbered 01-05 with a "GO" watermark; glows, gradient
  buttons and gradient (silver) text; glass blur on the bars; a blurred
  background with radial washes and grain; staggered fade-and-rise on nearly
  every element; looping start lights and pulsing dots; a theme motif (-10 deg
  slant, kerb stripes) on every control; a decorative clock; keycaps in buttons.
- **Fix:** rewrote `styles.css` and the markup as a plain desktop tool:
  - One accent (red) for the main button and the current selection; flat
    grey surfaces, hairline rules instead of cards; 3 px radius on controls only.
  - Bahnschrift only for headings, sentence case, no italics or caps; Segoe UI
    for the rest. No letter-spaced labels.
  - Native-style controls: radio dots, a drop-down list for long choice lists
    (was a left/right cycler with dots), a small round switch, the browser's
    range slider in the accent colour.
  - Home: the banner as a plain image, then the title, the disc details and a
    status sentence, Play and two folder buttons on the left and a small
    "Current settings" table on the right (7:4 split). The five tiles and the
    "timing board" are gone.
  - Setup: plain numbered step list; "You'll need" as a bullet list; check
    results and progress as plain rows with ✓/✗. Headings say what the step
    is ("Your copy of the game", "Setup finished", "Setup stopped").
  - Motion: none, apart from 100-150 ms colour/opacity feedback.
  - Removed: clock, eyebrows, icons, tile numbers, speed lines, start lights,
    glows, blur, grain, sliding tab underline, kbd chip in buttons. The
    controller hint bar now shows only after a controller is used.
- **Checked:** in the browser pane at 1366x820 against the fake disc (Python
  harness): home, every settings section, key bindings, Game files, all setup
  steps through "Setup finished", the running screen and the hint bar (shown
  by script). No console errors. `cargo test` (14) and
  `scripts/test/launcher_modern.py` (46) pass; the Rust exe was rebuilt with
  the new page.
- **Left as is:** `assets/banner.png` is the project's own banner, so it was
  kept, but its glossy chrome lettering and misty track are themselves typical
  of generated art. A real screenshot of the game running would look more
  genuine.
- **Files:** `launcher/modern/ui/index.html`, `styles.css`, `app.js`.

## 2026-12-15 - Fixed: at 1080p the picture filled only the left three quarters

- **Symptom:** with `resolution = "1080p"` the race and menus sat in the left
  1440 columns of a 1920x1080 window, black on the right, everything too narrow.
- **Cause:** told the display is 1080p, GT6 sets the video output to mode 11,
  1440x1080 (`cellVideoOutConfigure`), and draws 1440x1080 frames. The console's
  video output stretches such a mode to 1920 wide. The present (`RSX_DISPLAY_SPLIT`)
  showed the display buffer pixel for pixel. GT5 sent full 1920 frames, so it
  never came up there.
- **Fix:** when the configured mode is narrower than the display at the same height,
  the present stretches its columns to the full width (bicubic, the output pass's
  filter). `RSX_SCANOUT_STRETCH=0`: pixel for pixel, as before. 720p is unchanged
  (mode and display are both 1280 wide).
- **Checked:** a race at 1080p fills the window at the right shape (round gauges),
  inside the game's own 90 % display-size frame.
- **Files:** runtime `libs/video/cellVideoOut.c`, `cellVideoOut.h`,
  `rsx_d3d12_backend.c`.

## 2026-12-15 - Checks: track sweep, part 2

- Eight more tracks, one fresh start each (group 3, the dirt and snow courses,
  and three more city courses): all loaded and raced, about 65 to 105 FPS.
- One picture at the start of a dirt race (group 3, third course) showed black
  stair-shaped blocks, a smeared course map and the car-intro banner still at the
  top, in a frame of one draw call. The picture 6 s later was right. Probably the
  game's tile wipe from the intro into the race, caught half-way; not compared
  with a PS3 (assumption).
- On this build: 7 of 7 game-free tests pass; 8 of 8 boots to the menu (no hang).

## 2026-12-15 - Launcher rewritten in Rust (one exe, no Python)

- **Why:** the Python launcher needs Python installed and opens Edge in app mode
  beside a local HTTP server. Speed was not the reason: its slow parts are disk
  copies and hashing, which take the same time in any language.
- **What:** `launcher/rust`, a port of `launcher/modern/slipstream_launcher.py`
  with the same API, so the same page (`launcher/modern/ui`) and settings list
  (`settings_schema.json`) are built into the exe. Both launchers show one page.
  - Window: tao + wry (WebView2), 1366x820, the project icon, dark until the
    page draws. The page and API are served on the window's own `slipstream://`
    protocol (`http://slipstream.localhost/` inside WebView2), so **no network
    port is opened**. That replaces the Python version's token and Host checks.
    Links cannot navigate away and no new windows open.
  - Requests run off the window thread, so inspecting a disc or a file picker
    never freezes the window. Pickers (rfd) open on top of the launcher.
  - Closing during setup asks first; yes cancels setup (a half-made copy is
    removed, a running RPCS3 decrypt is stopped) and the launcher exits once it
    has stopped.
  - Same rules as before: the disc is checked against `docs/TARGET.md` before
    anything is written; ISO mounting is still Windows' `Mount-DiskImage`
    (read-only, through an environment variable, never in the script text);
    GT.VOL is hard-linked when it can be, else copied with progress, free-space
    check and cancel; settings are edited line by line keeping comments.
  - Release build: 3.1 MB, LTO, stripped. A debug build also reads
    `SLIPSTREAM_TEST_TARGET=<json>` so it can be tried on a fake dump; a release
    build accepts only the locked target.
- **Tests:** `cargo test` (14, game-free): SFO parsing, the TOML line editor,
  every setting is one `src/gt6_settings.cpp` reads, value checks, the settings
  file, the full setup on fake dumps (link, copy, re-run, the player's ELF,
  missing or wrong ELF, the SELF hint), wrong title / version / short GT.VOL
  refused with nothing written, cancel mid-copy leaves nothing, and the API.
  `python scripts/test/launcher_modern.py` still passes (46).
- **Checked by hand** (debug build, fake disc, empty folder): welcome, folder
  check (all five checks), executable step skipped (ELF beside the dump), link,
  1440p + borderless, install to "You're all set"; GT.VOL is a hard link to the
  dump; `gt6_settings.toml` got exactly the chosen keys; Settings > Graphics
  MSAA 8x saved at once; the close button exits. Release build: opens and shows
  "Setup needed" for the fake files, as it should.
- **Not yet checked:** a real disc, an `.iso`, RPCS3 decryption, Play with a
  built `gt6.exe`, a controller, file pickers by hand.
- **Note:** a program started from a minimised console opens minimised
  (Windows passes the console's start state to its first window). Double-click
  or a shortcut is unaffected.
- **Files:** `launcher/rust/` (Cargo.toml, Cargo.lock, build.rs, launcher.rc,
  launcher.manifest, src/*.rs), `.gitignore` (`launcher/rust/target/`),
  `README.md` (Launcher section).

## 2026-12-15 - Investigated: the 3-7 s freeze on a track's first loading screen (not fixed)

- **Symptom:** the first time a track loads (empty shader cache), the loading screen
  and the window stop for 3 to 7 s, then carry on. Not every track; not seen on
  the one second visit checked (2026-12-14).
- **Where the time goes** (new diagnostic `GT6_WALK_SAMPLE_MS`, below): the FIFO
  walker, which also presents, waits while recording draws into surfaces in use
  for the first time. A one-off draw waits up to 500 ms for its vertex shader
  (added with the white car picture fix, `RSX_PSO_WAIT_ONESHOT`). On the autumn
  track 37 to 46 such waits came one after another, 110 to 190 ms each, 5.8 to
  6.9 s in all. 30 of them draw into one 512x512 surface, probably something the
  game composes once per race, so leaving those draws out is not safe.
- **Why so slow:** each wait is one vertex shader compile. The next draw asks for
  its shader only when the walker gets to it, so the compiles cannot overlap.
- **Tried, no gain, taken out again:**
  - The pre-pass also asks for the pipeline variant the replay will use (no depth
    buffer on small targets, sample count). Total replay waits 2.0 to 2.3 s
    either way, cold, the eighth original course, one run each.
  - The walker's wait moves its shader to the front of the compile queue and
    lifts the workers' race cap and low priority, as the replay's wait does.
    Waits stayed 110 to 190 ms: the time is the compile itself.
  - More shader workers (`RSX_PSO_DEMAND_THREADS=10`): no gain (2026-12-14 entry).
- **What would fix it:** record such a draw without waiting, and wait for all of a
  batch's pending vertex shaders together before the batch is replayed, so they
  compile in parallel. That changes how draws are recorded; not done.
- **Not a cause:** the pipeline disk cache works (each pipeline is written at
  once); it misses on a second visit mostly because the rival cars differ.
- **New diagnostics (off unless set):**
  - `GT6_WALK_SAMPLE_MS=<ms>`: once one FIFO walk has run that long, the host
    stacks of the present and present-replay threads every 100 ms, as
    module+offset. A suspended thread is only copied (registers, stack); the
    unwinding is done after it runs again, so a lock it holds cannot stop the
    sampler. The first version (commit e9439a6) unwound while the thread was
    suspended and hung a run within a minute. Names: `llvm-symbolizer
    --obj=build/gt6.exe` on a build linked with `/DEBUG`.
  - `RSX_VSWAIT_DBG=1`: each one-off vertex-shader wait with its surface and time;
    `RSX_PSO_TIMING` adds a total every 5 s (`[pso-vswait]`).
- **Files:** runtime `libs/video/rsx_d3d12_backend.c`; `src/gt6_present.cpp`,
  `src/gt6_debug_export.cpp`.

## 2026-12-15 - Launcher: design pass

- **Why:** the first launcher look was clean but generic (system font, soft
  rounded cards).
- **Change:** one direction throughout, "night race from the pit wall".
  Bahnschrift (ships with Windows, nothing bundled or downloaded) for
  headings, condensed caps for labels and tabular figures for numbers;
  buttons, chips, toggles, sliders and step numbers lean at -10 degrees like
  the logo; red/white kerb stripes under the brand, along the hero and on the
  Start tile; numbered menu tiles with a cut corner; a timing-board strip for
  the current settings; speed lines on the Start tile on hover; views slide
  in sideways, content in a short stagger. Reduced-motion still turns
  animation off.
- **Fixed on the way:** the browser's focus outline showed as a stray white
  line under a focused settings row (the row clips it); rows use their own
  marker instead. Tiles draw focus inside, since their cut corner clips an outline.
- **Checked:** home, settings, setup welcome and step 1 in the browser pane
  at 1366x820, keyboard focus, no console errors; `scripts/test/launcher_modern.py` passes.
- **Files:** `launcher/modern/ui/styles.css`, `launcher/modern/ui/index.html`.

## 2026-12-15 - New: a launcher with first-time setup and settings

- **Need:** GT6 had no player-facing setup. `slipstream.exe` (inherited) still
  checks for the GT5 disc and update, so the only route was the manual steps in
  `docs/DEV_SETUP.md` (extract, decrypt with RPCS3, copy into `input/`).
- **What it is:** `Slipstream Launcher.cmd` runs `launcher/modern/slipstream_launcher.py`
  (Python standard library only), which serves `launcher/modern/ui/` on
  127.0.0.1 and opens it in a chromeless Edge window (`--browser` for the
  default browser). Layout ideas from the game's own menus (status bar, hero,
  row of big tiles, list-style options with values on the right), in the
  project's own charcoal / silver / red. No game logos or art.
- **Setup:** takes an `.iso` (mounted read-only with Windows' `Mount-DiskImage`)
  or an extracted folder; checks `PARAM.SFO` (title ID and version), `EMAIN.SELF`
  (SHA-256) and `GT.VOL` (size) against `docs/TARGET.md`; takes the decrypted
  `EMAIN.ELF` from beside the dump, from the player, or makes it with the
  player's own `rpcs3.exe --decrypt` on a temporary copy (ELF SHA-256 checked);
  hard-links `GT.VOL` when the dump is on the same drive, else copies it
  (progress, cancel, no partial file left). Writes `input/EMAIN.ELF`,
  `input/pkg/PARAM.SFO`, `input/pkg/USRDIR/GT.VOL`, `input/target`. Nothing is
  downloaded. Wrong game, version or a short `GT.VOL` is refused before anything is written.
- **Settings:** 70 options in 10 groups, edited in `gt6_settings.toml` line by
  line so comments and unknown keys survive. `launcher/modern/settings_schema.json`
  lists them with the engine's defaults and accepted values; the test checks
  every key is one `src/gt6_settings.cpp` reads.
- **Play:** starts `build/gt6.exe` with `GT6_ROOT` and `GT6_SETTINGS`; output in
  `logs/play.out` / `play.err`.
- **Safety:** API calls need a per-run random token and our own `Host` header
  (no other web page can drive it); static files only from `ui/`.
- **Tested:** `scripts/test/launcher_modern.py` (46 checks, game-free: fake
  dumps through the real pipeline, link/copy/cancel, refusals, TOML editing,
  schema vs engine, server token/Host checks). UI walked through in a browser
  against a fake dump: setup to done, settings saved, key rebinding, search,
  keyboard navigation. First try had focus landing on the wrong settings row
  (focus set before the rows loaded); fixed by focusing after they render.
  **Not tested:** a real `.iso`, the RPCS3 decrypt route, a real 15 GB copy,
  starting the real engine from the launcher, a physical game controller.
- **Files:** `Slipstream Launcher.cmd`, `launcher/modern/` (new),
  `scripts/test/launcher_modern.py`, `README.md`, `docs/LOG.md`.

## 2026-12-14 - Checks: track sweep

- One fresh start per track, arcade race, rental car, three pictures each:
  19 tracks (eight world circuits, eight original, three city; day, dusk and night).
  All loaded, no picture fault found, 66 to 97 FPS.
- **A pause of 5 to 9 s on the loading screen, once per track, on 4 of the 19.** Not a hang:
  the game bakes textures in one frame, and draws of such a one-time surface wait
  for their shaders (`RSX_PSO_WAIT_ONESHOT`, 2.2 and 2.9 s in one frame). On the second
  visit to the same track the shaders come from the disk cache and no 5 s window
  lost a frame. `GT6_STALL_DUMP` writes a `[stall]` report for it all the same.
- Tried against that pause: more shader workers (`RSX_PSO_DEMAND_THREADS=10`, the runtime
  takes 8) with an empty shader cache. No gain (148 frames in the slow 5 s window, 174
  with the default of 3), so the default stays.
- A pit wall that looks pure white is sunlit and textured before the SPUs add the glow;
  the glow takes it to white. Not compared with a PS3.

## 2026-12-14 - Fixed: the car came and went in replays, and a dark line crossed its doors

Both seen in the London replay (trackside cameras, close-ups of the car).

**The car was missing, only its shadow was there**

- **Symptom:** for many frames in a row the car and the motion blur were gone; at
  times a faint red ghost was left.
- **Cause:** a draw that reads the surface it draws to gets a snapshot of it.
  `RSX_SELF_EPOCH` let such draws share one snapshot as long as the game had not
  invalidated its texture cache. GT6 draws car glass over the scene behind it
  (snapshot), then the car, then one draw that puts the scene back with its blur. When
  no invalidate fell in between, that last draw read the glass's snapshot, from
  before the car was drawn.
- **Fix:** a snapshot is shared only by draws that follow each other directly and
  read it through the same units. `RSX_SELF_EPOCH=2`: as before, `=0`: never shared.
- **Cost:** about 8 snapshots a batch in this replay, which ran at 77 batches a second.

**The thin dark line across the door**

- **Symptom:** a black line, 2 to 4 pixels high, slid over the lower door, the
  sill and the wheel arch as the camera moved.
- **Cause:** the GPU method `SET_WINDOW_OFFSET` was not handled. Surfaces start on a
  4 KB line; the faces of the reflection cube do not, so the game draws face n
  (0 to 5) with an offset of n rows. We drew every face without it, up to five rows
  too high, and the cube then took as many foreign rows along the lower edge of a face.
- **Fix:** the offset is added to viewport, scissor and clears.
  `RSX_WINDOW_OFFSET=0`: ignored, as before.
- **Check:** average brightness of a face's last row against its border row.
  Before: 255 against 0, 2 against 85, 0 against 253. After: 116 against 117, 89
  against 89, 117 against 116. No line in the same close-ups.
- In the menus and a night race (Matterhorn) no other surface used an offset.

- **New diagnostics:** `RSX_FLIPDBG=<from>-<to>` (what each batch draws and which
  buffer it shows), `RSX_WINOFF_DBG=1` (window offsets per surface).
- **Also checked on this build:** all four driving views in London (bumper, cockpit with
  mirrors and dials, roof, chase), a night race and its replay, seven tests, 8 of 8 boots
  under load.
- **Not compared** with a PS3 or RPCS3.
- **Files:** runtime `rsx_d3d12_backend.c`, `rsx_commands.c/.h`;
  `src/gt6_debug_export.cpp`.

## 2026-12-14 - Fixed: headlights lit nothing

- **Symptom:** at dusk and at night the lamps glowed, but no light fell on the road,
  barriers or people (Brands Hatch 20:00, Matterhorn 23:50).
- **Cause:** two faults in a row.
  (1) The game draws the light of the car lamps into a small cube map (six 32x32
  faces at 0x04DC0000, a second one at 0x04DD8000) and the track programs read it by
  direction. Such a cube has to be copied from its six targets. A draw remembered only
  one cube to copy, and these draws also have the reflection cube bound (unit 14), which
  came last. So the lamps' cube was never filled and stayed black.
  (2) With that fixed the light was still about a hundred times too weak. The cube is
  half-float and holds values around 100 (the road divides by 100), but it is drawn with
  the sRGB write flag on, and our encode stops at 1.
- **Fix:** a draw refreshes every cube of this kind that it uses. A face is copied again
  once it was drawn since its last copy, no longer once a frame, as the reflection draws
  read the lamps' cube before the frame has drawn it. `RSX_CUBE_RT_MULTI=0`: as before.
  No sRGB encode into float targets (`RSX_SRGB_FLOAT=1`: as before). In a captured frame
  the lamps' cubes are the only float targets with the flag on. That the console skips
  the encode there is an assumption; the values fit it.
- **Checked:** Matterhorn at 23:50, same start: pitch black with the first fix off; road,
  kerbs, barriers, boards and spectators lit with both, at the same speed. The first fix
  also at Brands Hatch at 20:00 and in a night replay. Not compared with a PS3 or RPCS3.
- **New diagnostic:** `RSX_CAP_FP=1` writes every fragment program of a captured frame and
  the constants of each draw. `FP_DUMP_DIR` misses programs loaded from the disk cache.
  Captures also keep small half-float targets unclipped (`.f16`).
- **Files:** runtime `libs/video/rsx_d3d12_backend.c`; `src/gt6_debug_export.cpp`.

## 2026-12-14 - Fixed: red blot in the bottom right corner (Drift Trial, Brands Hatch)

- **Symptom:** a soft red glow stayed in the bottom right corner, in the menu before the
  start and while driving. Its colour came from a picture shown earlier.
- **Cause:** our own 16x anisotropic filter (`RSX_ANISO`; the game asks for none). The
  glow is built from ever smaller pictures in the corner of one surface, and a texture
  read is clamped at the picture's edge. In the last row that clamp shortens one side of
  the pixel's footprint, so the filter spreads its samples along the other. For the very
  last pixel they ran past the edge into old contents beside the picture.
- **Fix:** a read clamped to a window passes gradients of zero, which is plain
  filtering. Other textures keep the anisotropic filter. `RSX_TEX_WINDOW_ANISO=1`: as
  before.
- **Proof:** the glow program left out in a capture, the only wrong pixel of each small
  picture was its last. With the fix the corner is clean on the same route.
- **Ruled out on the way:** the coordinates the game sends, the edge clamp itself, the
  copy of the surface a draw reads from.
- **New diagnostic:** `RSX_CAP_GEOM_FP=<program>,<target>,<row>` (hex, with
  `RSX_CAP_GEOM=1`) prints the vertices of small draws, once per rectangle.
- **How to test:** Arcade, Drift Trial, World Circuits, Brands Hatch Indy. Corners of
  the picture must be clean.
- **Test:** `scripts/test/texture_window.py` runs the rewritten shader on WARP, no game
  needed. From a black picture the old filter read 102, the new one 0. It covers the
  border colour fix below too (1000 before, at most 1 now).
- **Files:** runtime `libs/video/rsx_d3d12_backend.c`; `scripts/test/texture_window.py`,
  `texture_window.cpp`.

## 2026-12-14 - Fixed: green line at the edge of replays

- **Symptom:** in replays with motion blur 2 to 4 columns at the right edge turned green
  for a moment, mostly in the close-up at the start.
- **Cause:** the game blurs a 640x360 picture that sits in one corner of a larger
  surface, and asks for the border colour outside it. The renderer tested the edges of
  the surface instead of the picture, so samples past the right or bottom edge read
  whatever else the surface held.
- **Fix:** for such a window the sample stops at the window's edge and the border colour
  is blended in over the last texel. `RSX_TEX_WINDOW_BORDER=0`: as before.
- **Result:** no green edge in 112 screenshots of two races and a replay start.
- **Left as it is:** a dark fade at the left edge while the camera pans. The game asks
  for a border there, so this is taken for its own look (assumption, not compared with
  RPCS3 or a PS3).
- **How to test:** finish or leave a race and watch the replay's edges.
- **Files:** runtime `libs/video/rsx_d3d12_backend.c`.

## 2026-12-14 - Fixed: flicker at display size 100 %

- **Symptom:** with Display Size at 100 the left 1024 columns went black every other
  frame, on the pause screen too.
- **Cause:** one display buffer lies at video memory offset 0. The renderer files it
  under key 1, because 0 means "none". A copy out of offset 0 looked for key 0, found no
  surface and read stale memory; a copy from column 1024 was read one column off.
- **Fix:** the copy path turns key 1 back into offset 0 (`rt_key_off`).
- **Failed first version:** it cleared all low bits of the key. Bit 1 marks half-float
  surfaces, so the glow copy took the wrong one and a loading picture's leftovers showed
  as a faint light band. Only key 1 is changed now.
- **How to test:** START, Options, Display, Display Size, HD 100. Race and pause: the
  picture must stay steady.
- **Files:** runtime `libs/video/rsx_d3d12_backend.c`.

## 2026-12-14 - Fixed: menu hang after changing Display Size

- **Symptom:** after a change of Display Size, My Home came back without its top bar,
  START span forever and the setting was not saved. 3 of 3 tries.
- **Cause:** the game asks the system which picture modes the TV supports. The answer
  lacked the block with the TV's colour data, so the list of modes was read from the
  wrong place and looked empty. The menu script then stopped at "Array index out of
  range (index 0 array size 0)", `getResolution` in `option/ScreenRoot.ad`.
- **Fix:** the block is there, modes start at byte 32, refresh rates are filled in, and
  1080p is listed only when the game runs at 1080p.
- **Result:** the dialog closes, START opens, the setting is saved and survives a
  restart.
- **Not verified:** the port type and state values in the same answer.
- **Tip:** the black frame round the picture is the game's default size of 90 %.
  Display Size, HD 100 fills the window.
- **Files:** runtime `libs/video/cellVideoOut.h`, `cellVideoOut.c`.

## 2026-12-14 - Checks

- Eiger, London, Toscana, Chamonix (snow), time trial, day rain, night, two-player menus,
  Stats page and 8 of 8 boots under load passed. These ran before the four entries of
  this day above the dirt race one, except Chamonix.
- Drift Trial (Brands Hatch, 70 to 105 FPS), snowfall at Chamonix (about 60 FPS), car
  wash, rear wing preview: passed on the current build. Goodwood, Photo Travel and the
  online menus are locked by the game at this point of the career.
- Rain streaks are hardly visible at night. May be the game's look (assumption).
- Not checked: licence tests (they need 15 stars), sound by ear, brightness against a PS3.

## 2026-12-14 - Fixed: the "Current Car" picture was a white cut-out

- **Symptom:** Arcade, Car Selection shows the car as a plain white shape. The small
  picture of the same car on the Stats page was right.
- **Cause:** the game renders a car's picture once, when the car is bought or painted,
  and keeps it as a PNG in the game data. It draws the car at 1440x810, shrinks it with
  two draws and reads it back. A draw whose pipeline is still being built is left out;
  normally the next frame makes that good, but here there is none. The first shrinking
  draw was the first ever to use its program, so the saved picture was the white of the
  clear, for good. The small picture came after it and found the program ready.
- **Proof:** with `RSX_PSO_ASYNC=0` and `RSX_SHADER_ASYNC=0` the picture was right.
- **Fix:** draws wait for their pipeline (up to 500 ms each, as small targets already
  did) when their surface was not in use for the last 240 batches, or when the batch
  ends in a readback not seen in that time. Display buffers are exempt.
  `RSX_PSO_WAIT_ONESHOT=0`: as before.
- **Correction:** the note below of the same day took the white shape for the game's
  intention. That was wrong.
- **A picture already saved white stays white** until the game makes it again: repaint
  the car in GT Auto, or buy another.
- **New diagnostics (off unless set):** `RSX_CAP_BLIT=<width>` captures a frame that
  reads back, or draws through a viewport, of that width (negative: readbacks only);
  `RSX_BLIT_READBACK_DUMP_W=<width>` limits the readback dump to that width.
- **How to test:** GT Auto, Paint, paint the car and wait for "Completing work" to end.
  Then Arcade, Single Race, any course: the current car must be in colour.
- **Files:** runtime `libs/video/rsx_d3d12_backend.c`.

## 2026-12-14 - Fixed: giant dark shapes over the sky in the Toscana dirt race

- **Symptom:** for about the first 35 s of the race flat brown and dark shapes covered
  the sky and distant ground, sometimes the mirror too.
- **Cause:** car positions are arrays of three numbers; the fourth (`w`) must be 1. The
  renderer filled it from the constant vertex register, which another draw can leave at
  something else. With `w` = 0 a car loses its place in the world and its parts cover
  the whole open sky at the far plane. (That the register held 0 is inferred from the
  picture and the cure; the value itself was not printed.)
- **Fix:** components an enabled array does not supply are 0, 0, 0, 1. The register is
  used only where there is no array. Three places: the shared reader, the planned CPU
  reader and the defaults sent to the GPU reader. `RSX_VTX_FILL=0`: as before.
- **Result:** depth pictures of the first seconds: sky covered 88-100 % before, 8 %
  (hills, trees, cars) after.
- **Why it hid:** `RSX_VTX_GPU=check` compares two readers that shared the mistake, so
  it reported 1.7 billion reads and no difference.
- **Ruled out on the way:** depth not cleared; old textures or haze tables; skipped
  colour writes; depth buffers mixed up; the vertex compaction of 2026-12-14; the CPU
  vertex path; copying to video memory (`RSX_VRAM_FRAME=0`); shared constant slots
  (`RSX_VCB_REUSE=0`); unrolled vertex reads (`RSX_VFETCH_LOOP=0`); wrong viewport;
  stand-in shaders.
- **New diagnostics (off unless set):** `RSX_GPU_DRAWTIME=2` prints the pixels each draw
  covers (`RSX_GPU_DRAWPIX` = smallest shown, `RSX_GPU_DRAWPIX_EVERY` = frames between);
  `DRAW_LIMIT=@<file>` reads the limit, and programs to leave out, while running;
  `RSX_CAP_REARM=1` takes one capture per trigger file; `RSX_CAP_VPC_OPS` saves the
  vertex constants of a range of draws; the manifest shows a viewport transform that
  differs from its rectangle.
- **How to test:** Arcade, Single Race, Dirt/Snow, Toscana. The sky must be clear from
  the countdown on.
- **Files:** runtime `libs/video/rsx_vertex_fetch.c`, `rsx_vertex_fetch.h`,
  `rsx_d3d12_backend.c`; `scripts/test/vertex_missing_components.py`.

## 2026-12-14 - Fixed: tuning shop at 5 FPS, car there without rear rims

The wheel and aero pages of GT Auto show the car at its highest detail. Picture
rate there 5 -> 28 FPS; the car is complete.

**1. One SPU did the work of five**

- **Symptom:** five lanes started each pass of workload 5, four left within 25 ms
  and the last ran alone for 350 ms, while no thread of the PC was busy.
- **Cause:** the list holds about 100 commands. Between the car jobs stand some 30
  waits (type 5) on GPU progress flags. An SPU that meets a flag still set leaves
  and lowers the ready count. The GPU's report clears the flag but kicks nobody.
- **Fix:** the kernel thread sends lanes back into a running pass when the next
  command of the list can run, and a list restarted without a kick gets all its
  lanes instead of one. `SPURS_WWS_RECALL=0`: as before. 412 -> 206 ms.
- **Tried first:** `SPURS_LANE_STAY=1` (lanes keep retrying): also about twice as
  fast, but lanes still dropped out after their retries.

**2. The float check cost half of the job time**

- **Cause:** the check for SPU values above the PC's range (added for the missing
  body panels) was one large function. It was called for every float instruction
  and saved ten registers each time, nearly always to find nothing.
- **Fix:** the test is inline and looks at the result only (the PC turns any Inf or
  NaN operand into such a result). The rare case is out of line and no longer calls
  the C library. Results are unchanged: `scripts/test/audio_extended.py`, six
  modes. 206 -> 100 ms.

**3. Rear rims, side windows, lamps and badge missing**

- **Cause:** the frame's vertices did not fit the renderer's two buffers (64 and
  48 MB). Draws that found no room were left out without a word, so whatever the
  game draws last was missing. Most of the room was wasted:
  - a batch of some 870 triangle corners copied the whole span between its lowest
    and highest index, 180 KB on average;
  - indexed quads were converted corner by corner, at four times the game's size.
- **Fix:** a batch with far apart indices copies only the vertices it uses, packed
  (`RSX_VTXGPU_COMPACT=0` off). Indexed quads take the same path as triangles
  (`RSX_QUADS_INDEXED=0` off) and their batches join into one draw. Room for 8
  instead of 4 million indices, `RSX_VTXGPU_MB=128` for GT6, and a line in the log
  when a frame still does not fit (vertices or draws).
- **Result:** wheel shop 84 + 119 MB -> 1 + 24 MB, 2,851 -> 796 draws, 19 -> 28 FPS.
  Paint shop's garage scene, which did not even fit 128 + 160 MB: 1 + 72 MB, 883
  draws, 10 -> 20 FPS and more.
- **Tried first:** only larger buffers. Enough for the wheel shop, not for the
  garage scene, whose windows were drawn as shards.
- **Checked:** `RSX_VTX_GPU=check` compares each value the GPU reads with the old
  conversion: 2.3 billion, no difference.

**4. Dark strip beside the driver in GT Auto's Racing Gear page**

- **Cause:** the SPUs finish that small picture in video memory. The renderer noted
  what they wrote in steps of 32 pixels; the picture starts between two steps, so
  24 pixels of old memory came along.
- **Fix:** steps of 4 pixels.

- **Checked:** all four sides in the wheel shop; showroom 56 FPS (Fit) and about 117
  (simpler cars); a purchase with its delivery scene about 100 FPS (Honda Today, not
  the Fit that ran at 9 to 21); race 88 to 115 FPS; replay.
- **Menus checked:** dealerships (two purchases, "insufficient credits"), tuning
  parts, custom parts, racing gear, paint, pit service (wash), garage, car list,
  gallery, arcade race at Brands Hatch (80 to 95 FPS). 12 of 12 boots under load
  reached the menu with the new SPU scheduling.
- **Assumption:** the dotted dark lines at the doors and sill of the Fit are its panel
  gaps, under a pixel wide and drawn without edge smoothing. Judged from one enlarged
  picture; not compared with a PS3 or RPCS3.
- **Wrong assumption, fixed above:** the white car next to "Current Car" in the arcade
  menu was taken for a silhouette the game intends.
- **How to test:** My Home, Custom Parts, Wheels. The car must show all four rims and
  L1/R1 must turn it without long waits.
- **Files:** `src/gt6_spu_audio_math.h`, `src/main.cpp`, `src/gt6_debug_export.cpp`;
  runtime `libs/spurs/cellSpurs.c`, `libs/video/rsx_d3d12_backend.c`.

## 2026-12-14 - Fixed: replay cameras flat grey or blurred all over

First full race finished (Sunday Cup race 1, two laps, 6th): results, replay,
prize 1,000 Cr, star, automatic save and back to the menu. The race itself ran for
about 12 minutes at 80 to 120 FPS. Its replay showed three faults.

**1. Trackside cameras flat grey, only dark details visible**

- **Cause:** GT6 blurs what is out of focus in half-float colour at `0x02200000`,
  where bright things are far above 1.0. Straight after that it reduces the picture
  for its light meter in 8-bit colour at the same address. The renderer makes its
  targets before the frame is drawn, one per address, so the last format won and
  the blur was cut off at 1.0. The meter then read a dark picture and the game
  raised its exposure to its limit (60; a normal value is 1 to 5).
- **Fix:** an address drawn in both formats within a few batches keeps a target for
  each, and a texture reads the one of its own format. `RSX_RT_FMT_SPLIT=0`: as
  before.
- **Failed first attempt:** reads by an address inside the surface still took the
  8-bit target. The motion blur reads its second step like that, so the world went
  black behind the cars. The inner lookup now goes by format too.

**2. The same cameras then showed everything out of focus**

- **Cause:** the blur reads the scene's depth at `0x01980000`. GT6 also uses that
  address for the faces of its reflection cubes. The renderer remembered the first
  user, a 258x529 cube face, and gave the blur a copy of the shared window-sized
  depth buffer. The scene (1440x1080) is drawn with a depth buffer of its own, so
  the copy held nothing of it.
- **Fix:** such a read gets the own depth buffer of the last large enough target
  drawn with that address. `RSX_OWN_DEPTH_TEX=0`: as before.

**3. Wrong blur while a caption is on screen**

- **Cause:** text is drawn through stencil masks, kept in a colour target under the
  depth surface's address. The blur got that target instead of the depth.
- **Fix:** a texture whose channels select the three depth bytes gets the depth, one
  that selects the stencil byte gets the mask. `RT_DEPTH_REMAP=0`: as before.

- **Checked:** 24 pictures over the first minute of a replay: 14 grey with the first
  fix off, none with all three on, and focus and motion blur look right.
  `scripts/test/surface_format_split.py` covers the first fix. Not compared with
  a real PS3 or RPCS3.
- **Diagnostics added:** `RSX_CAP_ALPHA=1` (frame capture also writes each target's
  alpha as a grey picture).
- **How to test:** finish a race, or pause and choose Exit, and watch the replay.
  Every camera must show the track, with the car sharp.
- **Files:** `scripts/test/surface_format_split.py`; runtime
  `libs/video/rsx_d3d12_backend.c`.

## 2026-12-14 - Fixed: car body panels missing, black showroom floor, striped glass

Three separate faults, all seen on the Honda Fit in the dealership.

**1. Doors, roof, front wings and a rear wing missing**

- **Symptom:** the black inner shell and the seats showed. First taken for black
  paint; a list of the frame's triangles showed the panels were never drawn.
- **Cause:** the SPU job that builds and culls the car meshes (image `b012BAF80`)
  met float values above the PC's range. On an SPU the largest exponent is an
  ordinary big number; on the PC it is infinity or NaN, every test against a NaN
  fails, so all triangles of a group were culled and the job wrote an empty
  command block. Inferred, not traced: the big value comes from a division by a
  list of zeros in the job's input. The fix working confirms the range part.
- **Fix:** the image is in the target's `spu_extended_range_images`.
  `GT6_AUDIO_EXTENDED_RANGE=0` turns that off for every image in the list.

**2. Black floor**

- **Cause:** the floor samples the mirrored room, drawn into `0x02200000`. The menu
  then uses corners of the same surface to blur its panels and clears only such a
  corner (scissor 391x333). The renderer ignored the scissor for off-screen colour
  clears and wiped the whole reflection.
- **Fix:** an off-screen colour clear keeps its scissor. `RSX_CLEAR_SCISSOR=0`: as
  before.

**3. Windows and lamps flickering with black and white stripes**

- **Cause:** the glass reads the scene behind it (texture unit 10) from the buffer
  it is drawn into. GT6 uses four buffers and one is at offset 0, kept under
  another key. The lookup for units 4 to 15 missed that, so in one frame of four
  the glass showed old guest memory.
- **Fix:** that lookup translates offset 0 like the one for units 0 to 3.

- **Checked:** 24 pictures over one camera turn: 10 striped before, 0 after.
  `scripts/test/scissored_clear.py` covers the off-screen rectangle.
- **Diagnostics added:** `RSX_CAP_GEOM=1` (triangle ranges and extents per draw in
  the capture manifest), `RSX_CAP_FILE=<path>` (capture once that file exists),
  `RSX_FP_TINT=all:<lo>-<hi>` (tint a range of shaders).
- **How to test:** My Home, a dealership, any car. The car must be complete, the
  floor light with the car mirrored in it, the glass steady while it turns.
- **Files:** `config/targets.json`, `scripts/test/scissored_clear.py`; runtime
  `libs/video/rsx_d3d12_backend.c`.

## 2026-12-14 - First lap finished, main menu, first car bought, first real race

- **Reached for the first time**, in one run (`lap4`): the opening lap to
  "FINISH" and "Nice work!", My Home, the dealerships, the purchase of the first
  car, two saves, the Sunday Cup menus, and a race with six cars on High Speed
  Ring at 73 to 89 FPS. The last 18 s of it only: the race was not finished.
- **The save works:** started again with that save, the game comes up in My Home
  30 s after launch, with the car and the credits.
- **Not a bug:** the opening lap starts over when Cross is pressed on. The game
  asks "Would you like to try again?" and Yes is selected.
- **Picture:** in the showroom and the delivery scene the floor was black and most
  of the car (doors, roof) missing: fixed, see the entry above. The delivery
  scene runs at 9 to 21 FPS (open).
- **How it was driven:** `PAD_LIVE=<name>` (new, `cellPad.c`) lets a test program
  drive port 0 over a `PAD_HOLD` script through shared memory. The program
  follows the driving line in the window's picture. It is not in the repo.
- **Files:** runtime `libs/input/cellPad.c`.

## 2026-12-14 - Fixed: no save could be loaded, "Load failed due to data being corrupted"

- **Symptom:** starting with a save in place shows that question on the warning
  screen. "Yes" tries again and fails again.
- **Cause:** GT6 reads each save file into a 16 MB buffer at `0x6xxxxxxx`, which
  it pages itself. `cellSaveData.c` gave that buffer to `fread`. Windows fails
  such a read when a page is absent instead of raising a fault, so the first file
  (304 bytes) ended in `0x8002B402`. The entry on memory pages below gave
  ordinary file reads a buffer of our own for this, but missed save data.
- **Fix:** `vm_paged_fread` and `vm_paged_fwrite` (`vm_paged.h`) copy through our
  own memory in those areas. Used for save data, `sys_fs_read`/`write` and the
  file calls in `ppu_fs.cpp`. Elsewhere nothing changes.
- **Old saves stay damaged:** saves of 5 and 13 December load, but then show
  "Insufficient free space ... 0x0000000b" twice: SQLite's "database is corrupt",
  the same both times. 5 of 5 saves written by the current build load without it.
  So the older builds wrote them damaged; probably the pages that read as zeros,
  not proven. The game goes on to the name screen and the first drive with
  either kind. This also closes the `0x0000001a` message of 2026-12-02.
- **Still asks for the name:** the only save of the opening is made before the
  name screen, so nothing later is in it yet.
- **Test:** `scripts/test/savedata_paged.py`, no game. `--before-fix` fails with
  the game's error number.
- **Files:** runtime `vm_paged.h`, `cellSaveData.c`, `sys_fs.c`, `ppu_fs.cpp`.

## 2026-12-14 - Fixed: "Loading..." for minutes, our own check locked out memory mapping

- **Symptom:** the loading dots keep moving at 60 FPS but nothing loads, for 35
  to 170 s, then the game goes on. 4 of 31 boots on a quiet PC, then 1 of 30.
- **What the stalls show:** in each, a game thread sits in
  `sys_mmapper_map_memory` or `sys_mmapper_unmap_memory` for the whole time.
  It holds our mapping lock, and the game's pager (`MpAnk`) waits for that lock,
  so every thread that touches an absent page waits too. The PC was 13% busy.
- **Cause:** `wws_addr_ok` (cellSpurs.c) asked `VirtualQuery` whether a job
  list may be read. `VirtualQuery` also works out how far the region goes. In a
  heap of about 100 MB that takes 0.4 ms, with the process's memory map locked.
  The flag checks of 2026-12-13 and of the entry below ask several times a pass,
  so the kernel thread did little else (100% of a core) and the map was almost
  never free for `VirtualAlloc` and `VirtualFree`.
- **Our own regression:** those two checks made it common. Whether the first
  "Loading..." hangs (`bk2`, `sh3`) had this cause is not known.
- **Fix:** try to read one byte with ReadProcessMemory instead, 0.4 us.
  `SPURS_WWS_QUERY=1`: the old way.
- **Test:** `scripts/test/wws_addr_contention.py`, no game. Mapping 1 MB takes
  0.01 ms. While another thread runs the old check, one such call waited 6 to 17
  s, and once over 150 s; with the new one, no difference. `--before-fix` shows it.
- **Boot loop with the fix:** into the first drive on a quiet PC, 45 of 45 without
  a stall, 44 of them in 75 s and one in 69 s. At the old rate (5 of 61) that
  would happen by luck about 1 time in 50. With 8 busy processes: 40 of 40,
  75 to 81 s.
- **Files:** runtime `libs/spurs/cellSpurs.c`.

## 2026-12-14 - GT6's pager took 10 seconds to answer, once

- **Symptom:** one boot of 45 into the first drive (4 busy processes) logged
  `[pager] fault at 0x63230000 by tid 42 was not recovered in 10000 ms; asking
  again`. The second question was answered and the boot went on. Not seen again
  in the next 40 boots.
- **Read so far:** the pager thread (`MpAnk`, `func_00F54400`) answers every
  valid question after `func_00A48024`/`func_00A48268` return, and its host
  priority is above an ordinary program's. So it was either busy inside those
  for that long, or the wake-up was lost on our side. Not known which.
  Very likely the entry above: the pager waits for the same lock.
- **Changed to find out:** `ps3_pager_fault` waits in 100 ms slices. If the page
  is there without a wake-up it goes on and says so; after 1 s without an answer
  it logs how many questions are unread in the pager's queue.
- **Not a symptom after all:** boots that took 96 to 114 s in the same loops.
  The kept log of one shows it in the drive at the usual time: the test waited
  for more than 620 pipelines and the scene had exactly 620. The others' logs
  were not kept. One boot of the quiet loop took 144 s to the name screen; that
  log was not kept either; probably the entry above, not proven.
- **Files:** runtime `ppu_loader.cpp`, `sys_event.c`.

## 2026-12-14 - Fixed: boot freeze at the logo, a wait on a flag that is gone

- **Symptom:** the picture freezes for good at the logo with the loading dots.
  It was the most common of the boot hangs, and far more common on a busy CPU.
- **Cause:** the one found on 2026-12-13 (below). GPUSyncArray (workload 5)
  waits on a type-2 flag. The flag is released, but we look at the list later
  than a PS3 would, and by then the game has put texture data over the flag
  (`65292429` every time). That never reads as zero. The fix of that day looked
  every millisecond instead of every 16, which made it rarer, not impossible.
- **What tells the two apart:** a live type-2 flag is "count, workload, kick
  size" and names the workload waiting on it. All 136 in the saved logs do
  (`0001 07 08` for workload 7). Texture data does not.
- **Fix:** when a list stands at a type-2 wait whose word no longer names its
  workload, twice in a row, the release has been: the command is pointed at a
  word that is always zero and the list goes on. Logged as `[wws] ... was
  reused`. `SPURS_WWS_DEAD_FLAG=0`: off.
- **Limit:** if the data that replaces the flag happens to name the same
  workload (1 in 256 for random data), the wait still never ends.
- **Checked:** with 8 busy processes on 16 threads, 1 of 6 boots froze before
  the fix. After it 12 of 12 were good, and in 6 of them the line above was
  logged: each of those would have waited for good, unless that memory had
  become zero again later. A longer run under the same load: 60 of 60, 24 of them with the line.
- **Test:** `scripts/test/wws_dead_flag.py` (the production code, no game).
- **Files:** runtime `libs/spurs/cellSpurs.c`.

## 2026-12-14 - GT6: rare boot hangs, memory pages that read as zeros for a moment

- **Symptom:** now and then a boot stops for good with the picture still moving
  (logo and loading dots, 47 to 60 FPS).
- **Caught one:** the main thread was in an endless loop in `func_005EF3C4`, a
  search in a tree of names whose first node read as zero. That node is at
  `0x6FFDFFB0`, in memory the game pages itself.
- **Cause:** GT6 has its own pager for `0x30000000` and `0x60000000` (256 MB
  each). It fills or empties a 64 KB block at `0x6FFE0000` and moves the block
  with unmap and map. On a PS3 that is one step: other threads find the page
  complete or absent, and an absent page faults and waits for the pager. We
  copied instead. On the way out the page was cleared and then taken away; on
  the way in it appeared empty and was then filled. A thread that read it in
  between got zeros. The same copying could lose a write made meanwhile.
- **Two more ways to get zeros there:** after the pager had served a fault, our
  handler committed the page again, so one that had already moved on came back
  empty. And SPU transfers to an absent page got an empty page without the
  pager being asked (seen in every boot looked at, at `0x601Axxxx` and up).
- **Fix:** in those areas a block is now shared memory that is mapped and
  unmapped in one step (`runtime/memory/vm_paged.h`, Windows placeholders). An
  SPU or other host thread that touches an absent page waits for the pager like
  the game's own threads. File reads and writes there go through a buffer,
  because Windows fails such a call instead of raising a fault.
- **Switch:** `PS3_VM_PAGED_AREAS=0` goes back to copying. GT6's default is
  `30000000,60000000`. It needs Windows 10 1803 or later; older ones copy.
- **What is shown and what is not:** the stress test below shows that the old
  code hands out zeros, and the caught hang had a zero where a node must be, in
  a page being swapped at that moment. It was caught once and not reproduced.
  Holding the clear-to-gone gap open for 1 ms hung 2 of 4 boots, but their stall
  dumps show the reused flag of the entry above, so they prove nothing here.
- **Test:** `scripts/test/paged_block_race.py`, no game needed. `--before-fix`
  reads millions of zeros in 20000 swaps; with the fix none.
- **Boot loop:** to the name screen, 100 of 100 good on a quiet PC. With 8 busy
  processes the sixth boot froze on the flag of the entry above; with that fixed
  too, 72 of 72. Into the first drive with 4 busy processes, 85 of 85.
- **The "Loading..." hang:** not seen in these boots, but a long stall at the
  same place was caught afterwards. See the top entry: another cause.
- **Failed first version of the fix:** boot 4 of its loop hung. The thread dump
  (`GT6_THREADS=2`) printed the 16 bytes behind a register that pointed at
  `0x6FFE0000` while that page was absent. The read went to the game's pager as
  a page fault for a page it does not know, and the boot stopped. Dumps now use
  ReadProcessMemory, which never faults. A host thread that is not an SPU waits
  up to 50 ms for the page first, and is logged (`touched by a HOST thread`).
- **Mistakes on the way:** a load generator from an earlier test kept running
  and made two boots so slow that they were first counted as hangs. One of them
  was shown to be only slow; the other was stopped before that was settled.
- **New diagnostics:** `GT6_WRITEWATCH` also prints the guest call chain;
  `PS3_THREAD_CREATE_BT=1` prints who starts each guest thread.
- **Files:** runtime `runtime/memory/vm_paged.h` (new), `runtime/memory/vm.h`,
  `runtime/ppu/ppu_sysprx.cpp`, `runtime/ppu/ppu_loader.cpp`,
  `runtime/spu/spu_dma.h`, `libs/filesystem/cellFs.c`,
  `runtime/syscalls/sys_ppu_thread.c`; `src/main.cpp`, `src/gt6_present.cpp`.
- **Tests repaired:** `vertex_write_watch` (needs the new header), `pso_async`
  (failed on a second run over its own files), `ppu_join_lifetime` (a missing
  symbol).

## 2026-12-13 - GT6: boot hang at the logo, a lock taken twice by one thread

- **Symptom:** the logo screen keeps animating but the game never goes on. Seen
  once in 68 boots, on the third boot after the CPU was loaded on purpose.
- **Cause:** the opening movie creates four SPU tasks per picture. When a task
  ends, `spu_taskset_task_exited` starts any task that is enabled, ready and not
  yet running, while it holds the run lock. Starting a task takes the same lock
  (`SPURS_TASK_MARK_EARLY`), so the thread waited for itself, and the game's
  next `cellSpursCreateTask2` waited with it. It needs a task to end in the
  short gap between a new task being registered and being marked as running.
- **Evidence:** in the stuck process both threads were spinning on that lock,
  and the log has `[taskset] start task 1 ... (after task 0 exited)`, which no
  good run checked has.
- **Fix:** a new task is registered and marked as running in one step under the
  lock, so an exit no longer starts it a second time. Tasks an exit does start
  are collected under the lock and started after it is released.
- **Second fault in the same place:** creating and ending a task both changed
  the same words of the "enabled" bits without a common lock. One change could
  be lost, and a wait for that task would never end. Not seen happening; the
  same lock now covers both.
- **No switch:** the old order could only hang.
- **Test:** `scripts/test/taskset_exit_race.py` runs the production code with
  synthetic tasks. `--before-fix HEAD` got stuck 3 times out of 3 (after 2751
  to 32093 rounds); with the fix 3 runs of 60000 rounds pass.
- **Files:** runtime `runtime/spu/spu_workload.c`, `libs/spurs/cellSpurs.c`.

## 2026-12-13 - GT6: rare boot hang, a wait on a flag whose memory was reused

> Correction, 2026-12-14: the fix below only made this hang rarer. See
> "boot freeze at the logo, a wait on a flag that is gone" above.

- **Symptom:** now and then a boot stops for good, at the logo or at
  "Loading..." after the name screen.
- **Caught one at the logo** (run 16 of a boot loop). The render thread waits
  for GPUSyncArray (workload 5), queue 0. That queue stands at its first
  command, a type-2 wait on the flag at `0x41D74F78`. The flag's memory holds
  compressed texture data, so it never becomes 0: the game had finished with
  the flag and reused the memory before our job manager looked again.
- **Why we look late:** a flag that clears without a kick is only found by the
  pending poll (`SPURS_WWS_PENDING_POLL_MS=1`). That poll used GetTickCount64,
  which moves in 15.6 ms steps, so "1 ms" was really up to 16 ms.
- **Fix:** the SPURS kernel thread looks at the flag itself on every pass
  (about 1 ms) and runs the list as soon as it is clear. While the flag is set
  the old slow rate stays. `SPURS_WWS_FLAG_PEEK=0`: as before.
- **Failed attempt:** polling at a true 1 ms by re-running the list. The lanes
  were then always busy, the GPU driver's threads got no time, and single
  frames took 20 to 60 seconds in every boot.
- **Checked:** of the 46 boots after this fix, 45 were good and one stopped at
  "Loading...", which has another cause (see the entry above). A later hang at
  the logo was a different fault again: a deadlock between SPU tasks.
- **Not proven:** the hangs at "Loading..." (`bk2`, `sh3`) looked different:
  frames kept coming, and in `bk2` the stuck queue was workload 7's. They may
  have the same cause, but none was caught with a thread dump.
- **Diagnostic:** `SPURS_WWS_PENDING_DBG=1` counts these re-runs and names the
  waits that last over 50 ms.
- **Tests repaired:** `pso_async` (two helpers had moved out of the extracted
  block) and `vertex_write_watch` (texture tracking, on by default since, hid
  the switch it tests). Still failing: `vp_fallback_pso` needs the DXC DLLs
  (`scripts/test/get_dxc.py`), `spurs_arg` uses addresses of GT5's job manager.
- **Files:** runtime `libs/spurs/cellSpurs.c`; `scripts/test/pso_async.c`,
  `scripts/test/vertex_write_watch.py`.

## 2026-12-13 - Fixed: black walls, buildings and road in the distance

- **Symptom:** far walls, far buildings, some fence posts and a patch of the
  road ahead were black; the same surfaces looked right close up.
- **Cause:** GT6 loads each track texture in two parts. An SPU job unpacks
  levels 0 to 2, and the GPU's copy engine (NV0039, on FIFO subchannel 1) moves
  the levels from 3 up into place. We only ran that engine for GT5, so for GT6
  the copies were dropped and those levels stayed zero. GT5 had the same fault
  (Phase 21, "texture tails").
- **Fix:** `GCM_SUBCH1_M2MF=1` is now the default for GT6 too. `=0`: as before.
- **Correction:** an earlier entry here says GT6 sends no NV0039 copies and
  that this switch changes nothing. That was tested before the drive loaded
  properly. A drive now sends more than 300.
- **Ruled out on the way:** exposure and the light meter, the SPU finishing
  pass, the sky ambient constants, and the 8x8 ambient cube on unit 11.
- **Wrong turn:** the ambient constants looked like zero because a frame dump
  (`RSX_CAP`) read the wrong half of the double-buffered constants when the
  present thread is on. The dump now reads the right half.
- **Checked:** every level of the textures sampled holds data, and two scripted
  drives show textured walls, stands and buildings to the horizon. Speed is
  about the same (74 to 81 game flips per 5 s in the first of them).
- **Files:** `src/main.cpp`; runtime `rsx_d3d12_backend.c` (the dump).

## 2026-12-13 - GT6: real shadows and reflections; late-lap black distance

- **Symptom:** late in the opening lap everything past about 60 m turned solid
  black. There were no tree or fence shadows anywhere.
- **Cause 1, flat shadow map:** GT6 blurs its shadow map with depth-only passes
  whose program writes r1.z as depth (SET_SHADER_CONTROL bits 1-3). The export
  was ignored, so the map was 0.5 everywhere.
- **Cause 2, map never bound:** materials read the map as X16 (`0x94`) on unit
  12. That format was rejected, so the unit kept an older "always lit" texture.
- **Cause 3, reflection cube:** its faces have a one-texel border, so a face is
  529 rows, not 511. Five of six faces were not found. The smaller levels are
  made in one pass over all six faces (258x3174), but the target had 720 rows.
- **Fix:** depth export, X16 reads of depth buffers, bordered cubes, and
  targets sized to such a sheet that first take in the faces drawn separately.
  Switches, all `=0` for the old behaviour: `RSX_FP_DEPTH_EXPORT`,
  `RSX_X16_DEPTH`, `RSX_CUBE_RT_BORDER`, `RSX_RT_SHEET`.
- **Files:** runtime `rsx_d3d12_backend.c`, `rsx_fp_interp_backend.inc`.
- **Checked:** captures show a real sun view in the shadow map and six complete
  faces with all levels. Scripted drives (`sh1`, `sh4`, `sh5`) passed the old
  fault area without the solid black. The game-free tests were not rerun after
  this change, and no long drive was done with it.
- **Open at the time:** far walls, far buildings, some fence posts and the road
  ahead were still black. Fixed in the entry above.
- **Rare hang (see the entry of 2026-12-14):** 2 of about 33 boots (`bk2`, `sh3`) stayed at "Loading..."
  after the name screen. In `bk2` the SPURS lanes polled job queue `0x4008C000`;
  in `sh3` the log ends just after thread 42 (`0x014E0898`) starts. Restarting
  gets past it.
- **Open, older test failures:** `vp_fallback_pso`, `vertex_write_watch`,
  `pso_async` and `spurs_arg` fail, and failed before this work too.
  (The middle two: repaired, see the entries above.)

## 2026-12-13 — Fixed: rows of tiny black spectators hanging in trees and sky

- **Symptom:** at the first corner of the opening race, sheets of small dark
  figures (three rows of about fifteen) floated in front of the trees and in the
  sky, also in the mirror. Not in every run.
- **Cause:** the spectators are drawn into a 256x256 sheet at `0x0800AE00` with
  its mip levels below it. The game then draws three single pixels just past the
  last level, which made our render target 256x514, up to `0x0808B600`. In most
  runs a 1024x1024 compressed tree texture is loaded at `0x0808AA00`, inside
  that range, and a texture inside a target's range was taken from the target.
  The tree cards showed the spectator sheet.
- **Fix:** a block-compressed texture is never looked up inside a render target
  (no draw can produce one). `RSX_RT_WINDOW_BC=1`: as before.
- **Wrong turn:** painting suspect shaders in solid colours made the sheets
  vanish for two of three sets, which looked like proof against one shader. The
  tree texture had simply loaded elsewhere in those runs (their captures have no
  texture at `0x0808AA00`).
- **Checked:** one drive with the texture at the bad address again (22 draws):
  real trees, no figures.
- **Files:** runtime `rsx_d3d12_backend.c`.

## 2026-12-13 — Faster: render-target copies and readback (about 12 -> 17 game frames/s)

- **The window title's FPS is not the game's frame rate**: it counts batches,
  about four per game frame. The true rate is the new "N game flips" at the end
  of each `[present-thread]` line, divided by 5 s.
- **Cause 1:** GT6 uses the surface at `0x02200000` in two pixel formats every
  frame, and each change released and created a full-size D3D12 texture. **Fix:**
  the unused one is kept and swapped back in (`RSX_RT_FORMAT_PARK=0`: off).
  Replay 9.3 -> 4.2 ms per batch, 58 -> 80 flips per 5 s.
- **Cause 2:** the pictures read back for the SPUs were converted pixel by pixel
  in floating point (about 5 ms a frame). **Fix:** whole rows with SSE2 when the
  target has the guest's own size. The vector division was checked against
  `(v + 128) / 257` for all 65,536 values (two simpler forms were each wrong for
  128 values). 80 -> about 85 flips per 5 s.
- **Where the rest goes** (58-62 ms a frame while driving, Ryzen 7 5700X, RTX
  3070, before cause 2 was fixed; no thread is CPU-bound, the busiest near 20%):
  - about 28 ms: replay and GPU wait for the 1024x648 copy of the scene, which
    is synchronous (about 13 ms of it looking up textures, about 8,000 a frame,
    10 ms GPU). Two smaller copies add about 3 ms.
  - about 18 ms: the FIFO waits on labels `0x530`/`0x550`, released at the end of
    a chain of SPU workloads (wid 7, 0, 2, then 5).
- **Tried without effect:** `SPURS_SPU_KICK_WAKE=1`, also with
  `SPURS_LANE_RETRY=0`.
- **Next ideas, not done:** cheaper repeated texture lookups, one wait for all
  three copies, the SPU chain above.
- **Files:** runtime `rsx_d3d12_backend.c`, `cellGcmSys.c`, `timeline.h`
  (timeline kinds `A` label waits, `Q` scene copy).

## 2026-12-13 — Fixed: GT6 was completely silent

- **Symptom:** no sound at any point. `AUDIO_PEAK=1` showed a peak of 0 in
  every block and 1,536 of 2,048 invalid samples per block from boot
  (six of port 0's eight channels). The mixer throws such a block away.
- **Cause:** the two SPU arithmetic differences found on GT5
  (`docs/audio.md`): exponent 255 is an ordinary large number on an SPU, not
  NaN/Inf, and SPU single precision truncates. The fixes are listed per target
  and GT6 had none. GT6 uses four of GT5 2.11's audio images unchanged
  (`j9804ABA8`, `jCB9BD024`, `jF523F26F`, `jFDFFAAC1`) and three images of its
  own (`j2836AF27`, `j459ACBD1`, `jC1E79DAD`).
- **Fix:** `config/targets.json` lists the three new images in
  `spu_extended_range_images` (full range check), the four shared ones in the
  new `spu_extended_zero_images` (only `0 x extended = 0`, much cheaper), and
  `j9804ABA8`'s five constructor calls in `spu_audio_round_zero_calls`.
  **`python scripts/spu_native_patch.py` must be run after every SPU lift of
  GT6**, with `GT6_TARGET=BCUS98296`.
- **Tried first:** the full range check in all seven images. The sound was
  right, with four gaps of about 40 ms while driving. With the split above, none.
- **Checked:** boot to about two minutes of driving, with
  `AUDIO_NONFINITE_SCRUB=0`: 0 invalid-sample reports, 0 `[audio-gap]` lines.
  In the recording of the first version: music from 15 s, no repeated blocks,
  no offset, no steps at block edges. **Not checked:** nobody has listened to
  it; peaks reach 1.0 in some driving passages.
- **Which of the three new images needs the full check is not known** (not
  tested one by one).
- **Files:** `CMakeLists.txt`, `config/targets.json`.

## 2026-12-13 — Fixed: the SPUs' finished picture was never shown, and its glow had a bright edge

- **Symptom:** the 3D picture was too dark and had no glow.
- **Cause:** GT6 finishes its picture on the SPUs. The GPU copies the scene
  (1152x648) and the blurred highlights (480x270) to main memory, SPU jobs
  combine them and store the result into the display buffer in video memory,
  the FIFO waits on label `0x540`, then the interface is drawn on top. Our
  display buffer lives in a GPU texture that never saw those stores.
- **Fix:** the renderer marks video memory the SPUs write. After each label the
  FIFO waited on, and before a flip, the marked rectangles of a display buffer
  are copied into its texture, in command order. `RSX_SPU_PIXELS=0`: off.
  - Only for a display texture of the guest's own size without multisampling.
    At a higher internal resolution the picture is left as it was (one message
    says so); the SPU result would be a 1152x648 picture stretched over it.
- **Second cause, seen once the first was fixed:** a white band on the right and
  bottom edges. The blur passes read small pictures out of the corner of a
  1280x720 surface with clamp-to-edge. The host clamps at the edge of the
  surface, not of the small picture, so the blur pulled in whatever was beside it.
- **Fix:** such a texture is now clamped at its own last texel
  (`RSX_TEX_WINDOW_CLAMP=0`: off). Only for windows that start at the surface's
  corner, and not with the fragment interpreter (GT5's setting).
- **Files:** runtime `rsx_d3d12_backend.c/.h`, `cellGcmSys.c`, `spu_dma.h`,
  `spu_channels.c`.

## 2026-12-13 — Fixed: the light meter never got a reading, so exposure stood still

- **Symptom:** brightness at the same corner differed from run to run and did
  not follow the scene.
- **How the game does it:** it shrinks the picture to 16x2 pixels, copies them
  with NV3089 into a three-slot ring in main memory, and averages them. Zero
  means "no reading".
- **Three causes, all needed:**
  1. One game frame reaches the renderer as several batches. The search for
     "the newest draw into that surface this frame" looked in one batch only
     and nearly always found nothing.
  2. The game's 480x270 copy of the same surface was written back over the
     meter's pixels before the next copy read them.
  3. The old contents of guest memory were copied to the ring first, and the
     game read those.
- **Fix:** recently drawn surfaces are remembered across three batches
  (`RSX_BLIT_READBACK_CUT=0`: off); the pixels go straight to the copy's
  destination (`RSX_BLIT_READBACK_DST=0`: off); the stale copy is skipped.
- **Result:** exposure now moves between 1.5 and about 4.9 and reacts to dark
  walls. **Not checked:** no comparison with a real PS3 or RPCS3.
- **Files:** runtime `rsx_d3d12_backend.c/.h`, `cellGcmSys.c`.

## 2026-12-13 — Fixed: no road, no ground, no shadows

- **Cause:** the shadow-map job `0x01227880` divides by zero on purpose. An SPU
  gets a large finite number; the lifted code got Inf, then NaN, and wrote NaN
  shadow matrices into fragment constants `c246-c249` and `c254`. Every material
  that uses them came out black or flat.
- **Fix:** images listed in `spu_extended_range_images` are compiled with the
  SPU's own float range (`src/gt6_spu_audio_math.h`, now with float-to-integer
  conversion too). `GT6_AUDIO_EXTENDED_RANGE=0`: off at run time.
- **Ruled out before that:** missing textures, sub-rectangle render-target
  binding, texture memory location, NV0039 copies (the entry of 2026-12-05).
- **Files:** `src/gt6_spu_audio_math.h`, `CMakeLists.txt`, `config/targets.json`.

## 2026-12-13 — Fixed: the freeze when the first drive starts (and some movie stalls)

- **Cause:** the FIFO walker did not wait at NV406E ACQUIRE (a label wait)
  unless `GCM_SEMA_ACQUIRE=1`. GT6 uses one to hand each movie frame to its SPU
  converter. Without the wait the hand-over label was overwritten and the
  converter, and later the render thread, waited for ever. It is probably also
  why "only one of two sync reports" was seen on 2026-12-05 (not proven).
- **Failed attempt:** `GCM_SEMA_ACQUIRE=1` alone. The stuck-FIFO guard skipped
  ahead after about 8 ms; the converter needs about 140 ms.
- **Fix:** a label wait counts as waiting, not as stuck; the SPU's write wakes
  it; it gives up after `GCM_SEMA_TIMEOUT_MS` (10000) with one message. On by
  default for GT6 (`GCM_SEMA_ACQUIRE=0`: off).
- **Also needed on the way:**
  - The repeated-transfer watchdog halted an SPU that was polling a label. It
    now compares command and size too (`spu-dma-repeat-command.patch`).
  - `RSX_DISPLAY_SPLIT=1` and `GCM_PREPARE_FLIP_ID=1` are GT6 defaults: each
    display buffer keeps its own picture, and the prepared flip shows the right one.
  - The movie frame converter's SPU task was not lifted; a jump table in it was
    cut short by the lifter's window (`scripts/lift_spu_jobs.py`).
- **Files:** runtime `cellGcmSys.c`, `rsx_commands.c`, `rsx_d3d12_backend.c`,
  `spu_dma.h`, `cellSpurs.c`; `src/main.cpp`, `src/gt6_present.cpp`,
  `scripts/lift_spu_jobs.py`, `src/gen/spu_workloads_bcus98296.c`.
- **Not a bug:** `RSX_CAP` often saves a black `backbuffer.bmp` in this game. It
  captures the batch with the most draws, which is not the one presented. Use a
  window screenshot for the final picture.

## 2026-12-13 — Renamed the inherited Tourline / PT5 / GT5P names

- **Why:** user request. The code still carried upstream's project and game
  names. No behaviour is meant to change except the defaults listed below.
- **Mapping** (older entries below and the dated notes in `docs/progress*.md`
  and `CHANGELOG.md` keep the old names; translate with this table):

  | Old | New |
  | --- | --- |
  | `GT5P_*`, `GT5_*` switches, macros, CMake options | `GT6_*` |
  | `gt5p_*`, `gt5_*` symbols and files (`src/gt5p_present.cpp`) | `gt6_*` (`src/gt6_present.cpp`) |
  | log tag `[GT5P]` | `[GT6]` |
  | `gt5p_settings.toml` | `gt6_settings.toml` |
  | `gt5.exe`, `gt5p.exe`, `gt5_211.exe` | `gt6.exe`, `gt6_211.exe` |
  | `scripts/test/gt5boot.ps1`, `gt5_reset.py`, `gt5_sweep.ps1`, `audio_gt5.*` | `gt6boot.ps1`, `gt6_reset.py`, `gt6_sweep.ps1`, `audio_gt6.*` |
  | `PT5_*`, `pt5_*`, `pt5-*`, `pt5.ico` | `SLIPSTREAM_*`, `slipstream_*`, `slipstream-*`, `slipstream.ico` |
  | `tourline5.exe`, `%LOCALAPPDATA%\ProjectTourline5` | `slipstream.exe`, `%LOCALAPPDATA%\ProjectSlipstream` |
  | `../ps3recomp-tourline5` | `../ps3recomp-slipstream` |

- **Defaults changed:** with no `input/target` and no `GT6_TARGET`, the scripts
  and CMake now pick BCUS98296 (was the Prologue PSN build). Crash reports,
  the RecompLauncher manifest and the release scripts point at this repository
  instead of upstream's.
- **Trap fixed on the way:** the runtime's fast-lookup tag compared
  `strncmp(name, "GT5P_ULTRAWIDE", 14)`; the new name is one character shorter,
  so the length is now 13. Left at 14 it would have stopped matching
  `GT6_ULTRAWIDE_*`.
- **Kept on purpose:**
  - Credits and licences (Tourline 5, Tourline Prologue, `gt5-recomp`).
  - "GT5" in comments and docs that state something measured on GT5, GT5 title
    IDs, update packages, save names (`GT5.0`) and the `gt5` test in
    `src/main.cpp`, which selects defaults for GT5's title ID.
  - The launcher's and `packaging/START-HERE.txt`'s GT5 wording: they check
    GT5's disc, updates and hashes, so "GT6" there would be false until GT6
    support is written.
  - On-disk format ids (`GT5PDXBD`/`GT5PDXBI`, `GT5FPLK1`, `gt5p-pso-v1`,
    `fp-lookup-gt5-v1-*`, `GT5PACK1`, `PT5VMAP1`): new ids would orphan existing
    shader caches and packs.
- **Still to do:** `assets/branding/slipstream-logo.png` and `slipstream.ico`
  are still upstream's "PT5" artwork under a new name.
- **Upstream merges** will now conflict on most files; apply the same mapping
  to an upstream change before merging it.
- **Files touched:** about 270 tracked files, 8 in the runtime (main patch
  regenerated), and the local `generated/` tree.
- **Verified:** full build from an empty build folder links `gt6.exe`; the
  regenerated patch applies to a clean `5244db9`; the game-file check passes
  (tracked, history, staged). Game-free tests: 46 of the 74 run pass; the 28
  others fail for reasons older than the rename (no GT5 lifted code here,
  missing arguments or DXC download, stale test stubs), checked against a
  pre-rename copy of the tree. `dma_fastpaths.py` needs a stub for
  `SPU_LINE_HIST`. Not run: the game itself, the launcher build (GT5 targets
  only), and the four tests that start the game or delete its data.

## 2026-12-05 — First drive: flat/black ground and a freeze on the first race frame (investigation, not fixed)

- **Solved later:** see the five "Fixed" entries of 2026-12-13.
- **User report:** after the name screen the first driving tutorial loads.
  The ground has no textures and there are other glitches; when the drive
  starts, everything except the UI goes black and the game freezes.
- **How I reproduce it:** first-run path with no saves, `PS3_OSK_TEXT`,
  scripted Cross (`!OskFinished` until the name, then DOWN/CROSS to confirm,
  then CROSS every 5 s). Frames are captured with `RSX_CAP`, using
  `RSX_CAP_MIN=700`, `RSX_CAP_RT=43F9000` and `RSX_CAP_AFTER=OskFinished,60000`
  to land on race frames. The user's save from that run is in
  `savedata.user_tutorial_20261205/`.
- **Freeze (reproduced in 2 of 9 runs: `tut5`, `tut11`):**
  - Guest flips stop for good at about 1,960 presents. The present thread then
    re-shows the last frame at about 300 fps, so the window stays alive. The
    last activity is the first track draws (workload 2 starts).
  - The other runs pause for 11 s at the same load (about 3,100 presents) and
    recover; `tut1` then drove for minutes.
  - The stall dump points at GPUSyncArray (wid 5) again. Queue 1's head is 30,
    but the SPU has only reached 28. Job 28 is a type-5 wait on `0x4010131C`
    (the end of sync slot `0x40101310`).
  - The GPU FIFO is empty (`get == put`). The report ring shows slots written
    in pairs per buffer: `0x40101200`, `0x40101210`, then `0x40101300`, plus a
    `0x401018x0` series. No GET_REPORT for `0x40101310` was ever submitted.
  - The render thread (tid 30) is in `func_00B6E4E8` at `lr 0x00B6E52C`. That
    function flips GPUSyncArray's buffer index (`+0xD4`), then waits in
    `func_00A6EBD8` for the SPUs to finish what was last queued on that
    buffer. That batch contains the wait on `0x40101310`, so the render thread
    waits on a report that it would itself have to emit.
  - The pending poll (`SPURS_WWS_PENDING_POLL_MS`) can't help here: the flag
    really is never cleared.
  - Open question: why does buffer 1's frame emit only one of its two sync
    reports? Next step: log every GET_REPORT (`GCM_REPORTDBG`) and every call
    of the render step / `func_00B5C470` with its slot, to see which pass
    skips its report on that frame.
- **Ground and sky (two separate looks):**
  - In the drive (`tut1`, 16 frames), the road, grass and kerbs are one flat
    grey-white and the cockpit interior is black. Trees, people, fences and
    sky are textured.
  - In the auto-drive intro (`tut7`, `tut10`), the road and sky are black and
    the buildings are lit and textured.
- **Ground/sky, findings so far:**
  - Every texture format in the frames is one the renderer supports. The only
    rejected binds are 16-bit depth and X16 shadow-type buffers (`RSX_TEXREJ`).
  - With `RSX_CAP_TEXNZ=1` (new diagnostic), every main-view texture with
    empty memory is a render-target alias or the shadow map. The ground's
    DXT textures have data. So the black/flat comes from shading or
    render-target binding, not from missing uploads.
  - Units 4-15 bind a render target only at its exact start and size (only
    units 0-3 get scale/offset constants). GT6's `t10` (258x534 at
    `0x043FA900`, row 5 of the sky target at `0x043F9000`) and `t14`
    (256x256 corner of the 1280x720 target at `0x040C0000`) fail that check,
    so they sample empty memory (confirmed with `RT_TEXDBG_RAW`).
  - **Failed attempt:** binding them anyway (`RT_UNIT4_ANY=1`, new diagnostic)
    makes the buildings brighter and more detailed, but the road and sky stay
    black. Not the main cause; a proper fix (copying the sub-rectangle to its
    own texture) is still worth doing later.
  - **Failed attempt:** `TEX_PROBE=1` + `TEX_RESOLVE_AUTO=1` turns the ground
    and sky into bright green/blue stripes. Wrong memory; not the cause.
  - **Failed attempt:** `GCM_SUBCH1_M2MF=1` (GT5's texture-move fix) changes
    nothing; GT6 sends no NV0039 copies. (Wrong, see 2026-12-13: it does once
    the drive loads.)
  - **Not finished:** `RSX_FP_TINT` (new diagnostic, paints up to 8 fragment
    programs in fixed colours) to identify the road's program. The one run
    with it froze before the drive.
- **Seen, not followed up:** `[hle] unresolved NID` for `0xE800F586`,
  `0xB53C54FA`, `0x75370397` (cellOskExtUtility / OSK extras), `0xA5D06BF0`,
  `0x41F20828`, `0xFAA275A4`, `0x2DDBCC0A`.
- **Files touched:** runtime `libs/video/rsx_d3d12_backend.c` (diagnostics
  only, all off by default: `RSX_CAP_TEXNZ`, `RT_UNIT4_ANY`, `RSX_FP_TINT`;
  not in the patch yet), `docs/LOG.md`.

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
  user's own install (`<RPCS3>`), firmware installed by the user, the
  same disc extracted from the ISO with 7-Zip into
  `<RPCS3>\games\BCUS98296` (14.36 GiB; `EMAIN.SELF` 8,843,160 B,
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
