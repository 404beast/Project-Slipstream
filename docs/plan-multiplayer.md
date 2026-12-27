# Multiplayer: how it works and what is left

For playing and hosting see [ONLINE.md](ONLINE.md). This file is for developers.
Addresses are guest addresses in `EMAIN.ELF` of the locked target (BCUS98296
01.00, see `TARGET.md`). "Read" means seen in the code, "seen" means it happened
in a run, "assumed" means neither.

**Rule:** never contact the original servers. Compatible replacements run by
players or the community are allowed (user decision 2026-12-26).

## The parts

| Part | Where | Job |
| --- | --- | --- |
| Guard | runtime `libs/network/net_guard.c` | Refuses every address outside the player's server, its rooms and local networks. All sockets, name look-ups and web calls pass it |
| Identity | runtime `np_psnr.c`, `sceNp.c` | Online name, player key, sign-in ticket made from the key |
| Web client | runtime `cellHttp.c` | The game's web calls, plain HTTP, to the player's server only |
| Rooms | runtime `sceNpMatching2.c`, `psnr/` | PSN rooms and lobbies over a small protocol (`psnr/README.md`) |
| Friends, messages, invitations | runtime `sceNpBasic.c` | Everybody the server knows is a friend; an invitation is a message by name |
| Voice | runtime `cellSysutilAvc2.c`, `np_voice.c` | The lounge's voice chat, over the race socket |
| Race traffic | runtime `sysNet.c` | The game's own peer-to-peer packets, with hole punching and a relay as the fallback |
| Service on Cloudflare | `server/cloud/` | The same rooms and web services for everybody, over one WebSocket a player |
| Its line | runtime `np_cloud.c` | That WebSocket, and a web server inside the game that answers what it can by itself |
| Ways between players | runtime `np_path.c`, `np_stun.c`, `np_stream.c` | With that service: addresses, hole punching, the relay (TURN), streams over the race socket |
| Hook | `src/gt6_online.cpp` | Web address, Online menus on, optional unlock, the invitation notice |
| Server | `server/slipstream_server.py`, `services.py`, `matching.py`, `events.py` | Rooms and relay (36100), sign-in and web services (36180), Quick Match and its races |

## State

| Step | State |
| --- | --- |
| Sign-in, server list, services on entering a menu | works (seen) |
| Lobby: search, filters, event settings, creating a room | works (seen) |
| Lounge of the host: member list, chat panel, track view | opens (seen) |
| Second player: sees the room, joins, host is told | works (seen) |
| Joining by room number (globe button) | works (seen) |
| Second player gets into the lounge, both in the member list | works (seen) |
| Both on track, each sees the other's car | works (seen) |
| Start of a race, countdown, leaving it, watching the other | works (seen) |
| Quick Match: two players matched, raced two laps with both cars, back for the next race | works (seen) |
| Lounge chat | works (seen) |
| Friends list, invitation from a lounge to a player at My Home | works (seen) |
| Voice chat | joins in both games (seen); no speech tried through the game |
| The host leaves in the middle of a race | the other player is back in the Lobby (seen) |
| Three or more players in the games | not tried (the server's test has more) |
| Seasonal Events, Community | not on this disc: `SeasonalEventsRoot` and `CommunityRoot` are missing in 1.00 |
| Service on Cloudflare, in its stand-in on this PC: lobby in the list, joining, practice, a race, leaving it | works (seen) |
| The same with no direct way: joined and drove practice laps through a relay | works (seen) |
| The same, Quick Match: matched, connected, up to the screens before the race | works (seen); that race was not driven |
| The service in Cloudflare's own runtime (`wrangler dev`) on this PC: both tests, and a real pause | works (test clients, not the game) |
| The service put online at Cloudflare: lobby in the list, joining, practice, a race with both cars, leaving it; a lobby silent for 40 s (test clients) | works (seen), both games on one PC |
| An online name other than the one in the save | GT6 refuses its Online pages (`LoginUtil::makeSureLogin`): "You cannot go any further without signing in" |
| After everybody has left a race early | the lounge goes on saying that the event is under way, and the host's Start Race did nothing within half a minute; with both kinds of server |
| Race list of a host who was on track before the other came | the other's line has no name; with both kinds of server |
| Over the internet, through real routers | not tried |

## Login (seen)

1. `sceNpManagerGetStatus`, then `RequestTicket2`; event `0xFF` brings the ticket.
2. `GET /init/.../serverlist.xml`. The base address is the pointer at
   `0x0159CD40`, which the hook fills. The game treats an address as complete only
   when it contains the text at `0x0106DE58` (`https://`), so the hook changes
   that too.
3. `POST /ap/ticket/login/<number>/` with the ticket. The reply has `result`,
   `user_id`, `nickname`, `user_no`.
4. Before every online screen `POST /ap/misc/extend/`. **0 means "sign in again"**;
   the answer must be another number.

Other requests are `<grim><command>..</command><params>..` to `/ap/<service>/`.
Unknown ones are answered with `<result>0</result>` and logged.

**The best debugging aid:** the game reports faults of its own menu scripts in the
`x-gt-log` header of `GET /log/us/`. The server prints them as `a game menu failed`.
Error numbers on screen are `<login step>:<number>`; 518 is a bad address, 543 a
failed name look-up, 11 an HTTP 403.

## The menu scripts

They are compiled and packed in `GT.VOL`. `mCode::read` (`func_009E2B2C`) builds
each function in memory: 4-byte instructions, `op << 24 | line`. The hook changes
three things as they load: `main::DAYONE` (false on the disc, which keeps
everything online shut), and with `unlock` the career condition of the Online tiles
(`GTModeRoot.ad` lines 718, 743, 765). Two tiles stay locked because their screens are not on
this disc: line 697 is Community (`CommunityRoot`), line 789 Seasonal Events
(`SeasonalEventsRoot`).

## Rooms (read, and seen to matter)

Layouts that public headers do not give, read from the code that uses them:

- The upper half of a request id is the server id. The Lobby takes it from there.
- `RoomMemberDataInternal` is 80 bytes: next 0, user info 4, join date 48, member id
  56, team 58, group 60, NAT type 64, flags 68, attributes 72, their count 76.
- Internal attributes are 24 bytes. A member's: date 0, attribute 8. A room's: date
  0, member who set it 8, attribute 12. Update events carry a list of pointers to them.
- Callbacks run on the library's own thread, and the game does its work in them.

Three timings matter:

- The newcomer sends its first room message in the callback of the join. The host
  drops it (`0x0096779C`) unless the newcomer counts as connected, so for GT6 the
  "established" event comes at once (`PS3_NP_SIGNALING_DELAY_MS=0`, set by the hook).
- The Lobby adds the number of rooms it expects after the search call. An answer
  that comes in the same frame makes it wait for ever, so answers are at least
  100 ms old when the game gets them.
- An on-screen keyboard that finishes in the frame it opened is not noticed.
  `PS3_OSK_TEXT` therefore waits half a second.

**Getting into the lounge takes a message by name** (read). After the join the
newcomer asks the host for the race's settings (type `0x27`), every 8 seconds for up
to 45, and the host answers (type `0x28`, `0x0096755C`). These go through
`sceNpBasicLimited`, a library with one export, NID `EB42E2E6`. Its name is unknown;
the runtime calls it `sceNpBasicLimitedSendMessage`. The server passes them on by
online name (`SEND_TO_USER`, 512 bytes at most), and the receiver fetches them with
`sceNpBasicGetEvent`. Without them the newcomer stays on "Joining lounge...".

**Then the two introduce themselves** (read). A player's record (type 2, 0x88 bytes:
name, number, 64-bit id) goes to the whole room from the newcomer, and from each
member already there to the newcomer alone (`0x00967180`, on "member joined"). It
fills the table at `0x015D38B0` that later gives a player's address (`0x00A9D8F4`).
In the player list the host's own address is 0.0.0.0, which is normal; without the
record the newcomer uses it as it is, and is dropped after 35 seconds.
`castType` is 1 for everyone, 2 for one member, 3 for a list, 4 for a team.

Two more room systems use the web server: `/ap/matching2/` (Quick Match) and
`/ap/private_room/` (a player's own lounge).

## Quick Match (read)

`OnlineEventRoot` asks for `/event/us/event_list.xml` and looks for folder 8, then for
that folder's races as XML (`GameParameterUtilImpl.ad` reads it; numbers and words in
`value="..."`, a course as `<course_code label="...">`, texts by language. An unknown
label becomes Tsukuba, a missing one is a script error). Entering a race puts the
player on the grid in a free run and asks the server (`ModuleOnlineEvent.ad`):

1. `matching.enterGame`, then `matching.joinGame` every 5 seconds.
2. The answer's `<state>`: `matching` (wait; `remaining_time` is shown), `create` (open
   a room, then `matching.createGame` with its number, answered with `create`), `join`
   (go to `room_id`). Anything else is "Matching failed.".
3. `matching.setJoinable` from the room's owner, `matching.leaveGame` at the end.

Who waits for whom is ours to decide: `server/matching.py`. The first in the queue
opens the room 30 seconds after a second player has come, or at once when the race
is full; whoever comes later joins an open room.

## Friends and invitations (seen, except where noted)

A server is a circle of people who know its address, so everybody on it is a friend.
`FRIENDS` and `SET_PRESENCE` carry the list and what each is doing (seen in the game:
the friend mark in the lounge). `sceNpBasicSendMessageGui` opened the console's own
window; here it sends at once, to the players named or to everybody outside the room.
A player gets it only while signed in, and the game signs in when an Online page
opens. So the engine signs in at the start (`stay_signed_in`), and again after a lost
connection.
The game takes a received invitation as event 14 with an attachment, but no script
seen in 1.00 asks for it, so the notice in the corner is ours (`gt6_notice`).

## Voice (seen joining in both games; no speech sent through the game yet)

`PDIPS3::AVChatPS3` uses 27 functions of `cellSysutilAvc2`. The room's members are the
chat's. A packet is 172 bytes, 50 a second while somebody talks: 16 kHz, IMA ADPCM,
marked `PSVC`, on the race socket, through the relay where races need it.
`IsMicAttached` has one argument, not two as the old stub assumed.

Whether a room has voice is `voice_chat` (+0x84 of the room settings), which nothing in
1.00 sets. `gt6_online.cpp` lets it follow `voice_quality` (+0x60) at `func_000CC570`.
On its way to the other players the game mixes it up with another setting; see "Room
settings" below.

## Room settings (seen)

The host sends its settings through `func_002C43D8` (pack) and `func_002C5968`
(unpack). Ten yes/no settings are packed from bit 0 up and unpacked from bit 7 down, so
the guests got wrong ones: voice, collisions, who starts the race, rented or garage
cars only. `config/patches_bcus98296.json` corrects the unpacking.

## Race traffic

`PDINetwork::CopUdp` opens one PSN peer-to-peer UDP socket on port 3658
(`0x00AA7390`). Topologies: Mesh, Star, Hybrid. Race setup has `hostMigration` and
`eligibleBackupHost` (read).

A newcomer also opens a **TCP** stream to the host's port 3658 and gets the room's
settings and pictures over it, some kilobytes (seen). Hole punching does not help a
TCP connection, so without help a home router would stop every join. The server
therefore tells two players on different PCs (`ROUTE`, when one joins the other's
room) to open streams through it. Race packets still go directly.

What a relayed stream must look like to the game (seen):

- The socket's peer (`getpeername`) is the player, not the server. The host leaves a
  newcomer unanswered whose stream comes from a stranger.
- On a non-blocking socket the first `connect` says "in progress", a repeated one
  "already connected". The game repeats it until it hears that; a second 0 opened a
  second stream.

## The service on Cloudflare

`PSNR_SERVER=https://...` turns it on; with any other address everything above is as it was.

**One object for everybody.** A Worker (`worker.js`) turns away what cannot be a player and
hands the WebSocket to one Durable Object, which holds all rooms. Everything that has to
outlive a pause hangs on the connections themselves (name, room, seat, address), so the
object can sleep whenever nobody speaks, and wakes without having lost a room. Names,
profiles, mail and rankings are in its SQLite. No timers.

**Messages** are rows of chunks, `channel u8 | length u32 | data`: the rooms protocol
(`psnr/README.md`) on channel 0, the game's web requests on 1, notes from the service on 2.
What it adds to the protocol is listed in `psnr.h` from `PSNR_ENDPOINT` on.

**What keeps the count low** (`np_cloud.c`):

- No heartbeat. The WebSocket's own pings are not counted.
- Room requests within 20 ms go as one message; presence and the like wait up to 5 s for
  another message to go with, and a newer one replaces an older one.
- Entering a room waits, 3 s at most, until this PC knows its address, so the others are
  told once.
- Sign-in, server list, time, `/ap/misc/extend/` and other requests whose answer is always
  the same are answered inside the game.
- Answers are kept: mail and items until the service says there is more, friends 5 minutes,
  a profile page 1 minute, races 6 hours. The game sends many updates that change nothing;
  those stay here.
- Quick Match asks every 5 seconds. The service says once how things stand, and the game's
  side counts the seconds down.

**Ways between players** (`np_path.c`). The game gets made-up addresses, 198.18.0.0/15 plus the
player's number, so it never sees a real one, and a way can change under it.

1. A STUN server says how the internet sees the game's race socket. The service tells the
   room (`ENDPOINT`, `ROUTE`). Two players behind one router get each other's inner address.
2. Both ping each other from that socket, which opens both routers. A ping carries a token that
   only the room was given. Race packets start once a ping was answered.
3. Nothing after 3 seconds: the one with the lower number asks for a relay key, gets a relay
   address and has the service tell it to the other (`REACH_ME_AT`). Only one of the two needs it.
4. The game's TCP stream to the host goes over the same way, in numbered pieces that are sent
   again until they are answered (`np_stream.c`).

**Encryption** (`np_seal.c`). At each sign-in a PC makes an ECDH key pair (P-256) and sends the
public half with `X-Slipstream-Public`. If both have one, `ROUTE` carries the other's
(`PSNR_ROUTE_KEY`), and each packet between the two, pings included, is AES-256-GCM with a key for
each direction. 26 bytes more a packet: `0xE5 | sender u24 | count u48 | ... | tag [16]`. The
count is one PC's for all it sends, so no nonce repeats; the last 1984 or more counts are remembered,
and a packet counts once. From a player with a key nothing unencrypted is taken, and a key that
is no good means silence. Windows' own CNG does the mathematics. An active service could still
put itself in between: it hands out the public halves. Self-hosted servers have none of this.

## Test it

- Without the game: `python scripts/test/online_server.py`. It runs the server, two
  or three small clients, and the game's room code (`test_np_online.c`).
- The service on Cloudflare: `node --no-warnings scripts/test/online_cloud.mjs` (the service alone,
  once kept running and once rebuilt before every message) and
  `node --no-warnings scripts/test/online_cloud_client.mjs` (the game's side: every way two players
  can reach each other, with lost packets, too). Node.js 22.13 or newer; the second needs clang.
  Both take `--cloudflare FOLDER` to run in Cloudflare's own runtime
  ([how](../server/cloud/README.md#try-it-on-this-pc)).
- With the game: two copies on one PC, see [ONLINE.md](ONLINE.md). The second needs
  its own work folder (`GT6_ROOT`), save, name, port and `PS3_OPEN_PSID`.
