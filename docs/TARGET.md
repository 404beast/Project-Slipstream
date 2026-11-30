# Locked target

Support only this build until it works. Change this file (and log why in
`docs/LOG.md`) before targeting anything else.

| Field | Value | Source |
| --- | --- | --- |
| Title ID | **BCUS98296** | User's own disc image (stated 2026-11-30) |
| Region | US (BCUS prefix) | Title ID |
| Media | Disc, user-supplied `.iso` | User |
| `PARAM.SFO` | `VERSION` 01.00, `APP_VER` 01.00, `CATEGORY` DG, `PS3_SYSTEM_VER` 04.5000 | Read 2026-11-30 |
| Executable the port runs | **Disc executable** `PS3_GAME/USRDIR/EMAIN.SELF`, decrypted | User decision 2026-11-30 |
| Update version | None (no update installed) | |
| `EMAIN.SELF` (encrypted) | 8,843,160 bytes, SHA-256 `a6e344cc539a1e806e4af5640dc48d62b838a07a16ef3ef15e05d71e60e728a1` | Measured 2026-11-30 |
| `EBOOT.BIN` (encrypted) | 72,920 bytes, SHA-256 `8987edca962a67cf9f0ccc100aa2b9050f3fd908b16ee3706cc5cc5c17af54cb` | Measured 2026-11-30 |
| `GT.VOL` | 15,407,310,848 bytes | ISO listing |
| Decrypted `EMAIN.ELF` | 22,371,400 bytes, SHA-256 `fc834ef41709d38081a6aa01e5156a8295200600ae9214b87646da2f44f24f3f` | RPCS3 Decrypt PS3 Binaries, 2026-11-30 |
| `code_end` | `0xF9AC50` | Last executable section end; see `docs/GT5_vs_GT6.md` |

## Disc layout

Like GT5 Prologue (and unlike GT5), `USRDIR` has a small `EBOOT.BIN`
(72 KB, a loader) and the game itself in `EMAIN.SELF`. The port lifts
`EMAIN.SELF`. *(That EBOOT.BIN only loads EMAIN.SELF is an assumption from the
sizes and the GT5P precedent; not yet checked.)* Other disc contents:
`PS3_DISC.SFB`, `PARAM.SFO`, `LICDIR/LIC.DAT`, a trophy pack
(`NPWR04712_00`), and `USRDIR/GT.VOL`. No `INSDIR`, so no bundled update.

The image appears to be decrypted: both SELF files start with the `SCE\0`
magic and `PARAM.SFO`/`PS3_DISC.SFB` read normally. In an encrypted dump the
`USRDIR` files would read as noise. *(Inference; the first bytes of
`GT.VOL` look random, but GT.VOL is expected to be scrambled by the game's
own format anyway, so it does not decide this.)*
| `config/targets.json` key | *not yet added*; will be `BCUS98296` | |

## Executable choice

**Decided 2026-11-30: the disc executable.** It is available now from the
user's own image. The final update (CLAUDE.md's default; believed to be 1.22,
from memory, unverified) is deferred. Moving to it later means a second
`targets.json` entry (e.g. `BCUS98296-v122`) and re-deriving its addresses,
as GT5 did going from 01.00 to 01.04.

Assumption to check: the disc executable may expect data or behaviour that
only later updates provide, or may refuse to run without an update. If boot
logs show that, revisit this choice and log it.

## Disc image notes

- Keep the ISO and anything extracted from it outside this repository.
- Check whether the ISO is an encrypted dump before extracting it: files
  pulled from an encrypted image keep their sizes but not their contents
  (upstream GT5 issues #15 and #35).
