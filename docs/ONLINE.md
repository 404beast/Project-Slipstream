# Online play

The game's own Online menus, with the game's own Lobby as the server browser. Races
go directly between the players' PCs. A server only signs players in and keeps
the list of rooms and lobbies. There are two kinds, and the server address says
which one a game uses:

| | The service on Cloudflare | A player's own server |
|---|---|---|
| Server address | `https://...` | `play.example.org`, `192.168.1.20` |
| For | public lobbies that anybody can join | a private group, a local network |
| To set up in a router | nothing, for anybody | the host opens three ports |
| Who runs it | one person with a free Cloudflare account ([how](../server/cloud/README.md)) | whoever hosts, on their own PC ([below](#run-a-server)) |
| Encrypted | yes; from player to player when both have a version of 2026-12-27 or later | no |
| Friends | those who list each other | everybody |

The original servers are never contacted: with online play on, every address
of theirs is refused inside the engine (`net_guard.c` in the runtime), and with
it off the game has no network at all.

**State: works between two games on one PC**, with both kinds of server; for the one on
Cloudflare with the service really online. Nobody has tried it between two PCs in
different homes yet, or with more than two players. Details:
[plan-multiplayer.md](plan-multiplayer.md).

## Play on somebody's server

In the launcher, **Settings > Online**:

| Setting | Value |
|---|---|
| Play online | on |
| Server address | what you were given, such as `https://slipstream.example.workers.dev` or `192.168.1.20` |
| Online name | 3 to 16 letters, digits, `-` or `_`, starting with a letter |

No Online page there? Then the launcher is older than the online work: the settings list is
built into its exe. Build it again (`cargo build --release` in `launcher/rust`, with the
launcher closed).

Or the same in `gt6_settings.toml`:

```toml
[online]
enabled = true
server = "https://slipstream.example.workers.dev"
name = "YourName"
```

Then My Home > Lobby shows every open lobby on that server, and **Create New** opens
one that everybody sees. A lobby with a password can be seen, but not entered
without it.

**No game update is needed.** Sign-in, the Lobby and its rooms are all on the
disc. Two things differ from what you may remember:

- As in the original game, the Online tiles on My Home open once you have the
  National B class in career mode. **Open Online from the start** (`unlock = true`)
  opens them with the first car.
- The Community and Seasonal Events tiles stay locked: their screens are not on
  the disc and came with later updates.

Then start the game. The first time, the engine writes `player_key.txt` beside
the settings file. It proves the name is yours, so keep it, and give it to
nobody. Moving to another PC: copy the file along.

Choose the name once. The game writes the first name it goes online with into
your save, and that save cannot go online under another one. This is the
original game's own rule.

**Quick Match** needs at least two players in the same race. The race starts 30
seconds after the second one enters; until then you drive on the empty course.

**Invitations.** An invitation from a lounge appears in the corner of the other
players' screens, with the name of the room. Go to My Home > Lobby to join it.

**Voice chat** is on in a new lounge. The host turns it off by setting **Voice Chat
Quality** to 0 in the event settings before creating the lounge. You
hear the others without doing anything. For them to hear you, turn on **Use my microphone** (`voice = true`
under `[online]`); it is off by default, and then the microphone is never opened.
Windows must also allow it: Settings > Privacy > Microphone > desktop apps.

UDP port 3658 is the one races use. Most home routers need nothing done.
Where the players cannot reach each other the server's relay takes over, if it
has one.

### Playing with strangers

These work with an `https://` server:

- **Friends** (`friends = "anna, Ben_22"`): their online names. You are friends once they
  list you, too. Friends see where you are and can invite you. The service reads the first
  90 names of this list and of the next.
- **Blocked players** (`blocked = "..."`): you and they never see each other's lobbies,
  messages or addresses. A room is hidden from you, and closed to you, while anybody in it
  has blocked you or is blocked by you.
- **Hide my internet address** (`hide_address = true`). Players in one room are connected
  directly, so they could find out each other's address, as in most games of this kind.
  With this on, all your traffic goes through the service's relay: some delay, and it
  works only if the service has a relay.
- Chat is limited to one line a second, after the first ten. Whoever floods the
  service is disconnected.
- Races, voice and everything else between two players' PCs are encrypted and signed: nobody on
  the way can read or change them, and nobody else in the room can pass for one of the two. Both
  need a version that can. With an older one it is as before, and the log says
  `player N: reached, not encrypted (an older version)` instead of `reached, encrypted`.
- What stays open: you have to trust who runs the service. They could hand out false keys. A ban is by name, so whoever is
  banned can come back under a new one. If somebody makes trouble, leave the room, block them,
  and report them in the game.

### How few requests it takes

For whoever runs the service on Cloudflare: its free plan allows 100,000 requests a day.
Signing in is one, and after that 20 messages from a player count as one. What the
service sends to players is free. Measured with two copies of the game on one PC,
against the stand-in:

| What two players did | Messages, both together |
|---|---|
| Signed in, up to My Home | 2 |
| One opened a lobby, the other found it in the list and joined, both drove practice laps | 41 |
| Started a race, drove, left it | 22 |
| of which while driving, in 50 seconds | 0 |
| **All of it** | **65, which with the two sign-ins count as 5 to 6 requests** |
| Asking for the relay, when there is no direct way | 2 more |
| From My Home into a Quick Match race | 23 |

The race itself, voice and the relay's traffic never pass the service. The game made
18 web requests per player in the first test; 17 were answered on the player's own PC.

Worked out from that, not measured: a player who signs in once and drives ten races takes
about 8 requests, so the free plan carries some 12,000 such players a day. Lobbies with more
than two players have not been counted.

## Run a server

Double-click `server\host.cmd` (**Host an online server** in the Start menu of an
installed game). It shows this PC's addresses to give to the others and runs
until its window is closed. By hand, with Python 3.10 or newer and nothing else:

```powershell
python server/slipstream_server.py
```

Open or forward these on the host's router and firewall:

| Port | Kind | For |
|---|---|---|
| 36100 | TCP and UDP | rooms, lobbies, chat, the relay |
| 36180 | TCP | sign-in and the web services |

Options worth knowing:

- `--host 127.0.0.1`: this PC only, for trying things out.
- `--public-address 203.0.113.9`: the server's address as the internet sees it.
  Needed when somebody plays on the server's own network while others join from
  outside.
- `--no-relay`: never carry race traffic.
- `--trace`: show every web request in full. For finding faults.
- `--data FOLDER`: keep the server's files somewhere else than `server_data`.
- `--forget NAME`: free a name whose owner lost their key, then exit.

Names, profiles and rankings live in `server_data/`. Requests from the game that
the server does not know yet land in `server_data/unknown_requests.log`; that
file is what to send when something online does not work. It holds no keys, but
can hold chat and profile text. The game also reports faults in its own menus;
the server shows those as `a game menu failed: ...`.

When a room opens, the window shows its **room number**. Somebody who does not see
the room in the Lobby can type it there: the globe button beside **Create New**.

### Your own Quick Match races

The server offers five races of its own (`server/events.py`). To offer others, put
files of the game's own kind into `server_data/events/`: `event_list.xml` for the
folders and `event_8.xml` for the races of folder 8, which is the one Quick Match
shows. They replace the built-in ones. Take the output of `server/events.py` as a
pattern.

### What a host should know

- **Nothing is encrypted.** Someone who can watch the network between a player
  and the server can read chat and copy that player's key for this server (not
  for any other: each server is given a different one).
- Players in a room learn each other's IP addresses. That is how a direct
  connection works.
- The first PC to use a name owns it on that server.
- **Give the address only to people you know.** The server slows down whoever asks too much, keeps
  thrown out players out of the room, takes at most 20 new names a day from one address, and limits
  how much one player can send another. But it has no list of who may come in.
- Never forward more than the three ports named above.
- **Choose your online name before you go online for the first time.** GT6 writes the first
  name into its save and then refuses the Lobby to any other: "You cannot go any
  further without signing in". Going back to the first name helps.
- Everybody the server knows is on everybody's friends list.
- Races and voice go from player to player, on this kind of server unencrypted. Voice is never stored.

## Try it on one PC

Developers can run two copies of the game against a local server. Each needs a
name and a race port of its own:

```powershell
python server/slipstream_server.py --host 127.0.0.1
```

```powershell
$env:PS3_NET_ONLINE='1'; $env:PSNR_SERVER='127.0.0.1'; $env:PS3_NP_ONLINE_ID='PlayerTwo'; $env:PS3_NET_P2P_PORT='3659'; build\gt6.exe
```

| Variable | Meaning |
|---|---|
| `PS3_NET_ONLINE=1` | sockets and sign-in on |
| `PSNR_SERVER=host[:36100]` | the room server; `https://host` is the service on Cloudflare, `http://127.0.0.1:8787` its stand-in on this PC ([README](../server/cloud/README.md#try-it-on-this-pc)) |
| `PS3_WEB_SERVER=host[:36180]` | the web side, if it is not on the same host |
| `PS3_NP_ONLINE_ID` | the online name |
| `PS3_NP_PLAYER_KEY` | 64 hex digits instead of `player_key.txt` |
| `PS3_NET_P2P_PORT` | the race port (3658) |
| `PS3_NET_TRACE=1` | log socket calls and room messages (`=2`: with the bytes of race packets) |
| `PS3_NET_RELAY=1` | everything between players through the server, as if they could not reach each other. `=2`, with an `https://` server only: every player's first address answers nothing, so the relay has to be asked for |
| `PS3_NP_FRIENDS`, `PS3_NP_BLOCKED` | names with commas between them (`https://` servers) |
| `PS3_NET_HIDE=1` | the others never learn this PC's address (`https://` servers) |
| `PS3_OPEN_PSID` | 32 hex digits: the console id, which two copies must not share |
| `GT6_ONLINE_UNLOCK=1` | the Online tiles without the career rule |
| `PS3_NP_VOICE=1` | the microphone may be used |
| `GT6_NOTICE_TEST=1` | shows the invitation notice once at start |
| `PS3_OSK_TEXT` | types this text on every on-screen keyboard |

Without the game: `python scripts/test/online_server.py`.
