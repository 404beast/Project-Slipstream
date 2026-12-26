# Online play

The game's own Online menus, talking to a server that a player runs. Races go
directly between the players' PCs. The server only signs players in, keeps the
list of rooms and lobbies, and passes race traffic on for two players whose
routers will not let them reach each other.

The original servers are never contacted: with online play on, every address
of theirs is refused inside the engine (`net_guard.c` in the runtime), and with
it off the game has no network at all.

**State: works between two games on one PC.** Nobody has tried it between two PCs or
over the internet yet, or with more than two players. Details:
[plan-multiplayer.md](plan-multiplayer.md).

## Play on somebody's server

In the launcher, **Settings > Online**:

| Setting | Value |
|---|---|
| Play online | on |
| Server address | what the host gave you, such as `play.example.org` or `192.168.1.20` |
| Online name | 3 to 16 letters, digits, `-` or `_`, starting with a letter |

or the same in `gt6_settings.toml`:

```toml
[online]
enabled = true
server = "192.168.1.20"
name = "YourName"
```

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
Where the players cannot reach each other the server's relay takes over.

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
- Everybody the server knows is on everybody's friends list.
- Voice goes from player to player, unencrypted, and is never stored.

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
| `PSNR_SERVER=host[:36100]` | the room server |
| `PS3_WEB_SERVER=host[:36180]` | the web side, if it is not on the same host |
| `PS3_NP_ONLINE_ID` | the online name |
| `PS3_NP_PLAYER_KEY` | 64 hex digits instead of `player_key.txt` |
| `PS3_NET_P2P_PORT` | the race port (3658) |
| `PS3_NET_TRACE=1` | log socket calls and room messages (`=2`: with the bytes of race packets) |
| `PS3_NET_RELAY=1` | everything between players through the server, as if they could not reach each other |
| `PS3_OPEN_PSID` | 32 hex digits: the console id, which two copies must not share |
| `GT6_ONLINE_UNLOCK=1` | the Online tiles without the career rule |
| `PS3_NP_VOICE=1` | the microphone may be used |
| `GT6_NOTICE_TEST=1` | shows the invitation notice once at start |
| `PS3_OSK_TEXT` | types this text on every on-screen keyboard |

Without the game: `python scripts/test/online_server.py`.
