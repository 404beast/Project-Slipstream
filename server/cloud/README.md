# The online service on Cloudflare

This is the service behind `https://…` addresses in **Settings > Online**: one
place where everybody sees the same lobbies. The game's own Lobby is the server
browser. Races do not go through it: once two players are in a room, their PCs
talk to each other directly.

It never contacts the original servers, and holds nothing of the game.

For a private group, `server/host.cmd` (a server on a player's own PC, see
[docs/ONLINE.md](../../docs/ONLINE.md)) still works as before.

## What it does and does not carry

| | |
|---|---|
| Through Cloudflare | sign-in, the list of lobbies, who is in a room, chat, mail, friends, profiles, Quick Match |
| PC to PC | race packets, voice, what the game sends between players in a room |
| Through the relay, if there is one | the same as PC to PC, for the few pairs whose routers make a direct way impossible, and for players who hide their address |

Players need nothing set up in their routers: both PCs learn from a STUN server
how the internet sees them, and then open the way from both sides at once.

## What it costs

On Cloudflare's free plan the limits are, as of December 2026, 100,000 requests a
day to Workers and 100,000 to Durable Objects. Past them the service refuses until
00:00 UTC; there is no bill. Check the
[current numbers](https://developers.cloudflare.com/durable-objects/platform/pricing/).

- Signing in is one request of each kind, and the connection stays open.
- After that, 20 messages from a player count as one request. What the service
  sends to players is free.
- Nothing is sent just to keep a connection alive, and while nobody says
  anything the object is asleep.

The game's side keeps the number of messages small; the measured numbers are in
[docs/ONLINE.md](../../docs/ONLINE.md#how-few-requests-it-takes).

The relay (Cloudflare Realtime TURN) is the one part that can cost money: it is
billed by the gigabyte past a free amount. Without its two secrets there is no
relay, and it can cost nothing. `TURN_KEYS_A_DAY` limits how often it is given out.

## Try it on this PC

Needs Node.js 22.13 or newer, nothing else. No account, and nothing leaves the PC:

```powershell
node --no-warnings server/cloud/local/local.mjs --trace
```

Then set the server address to `http://127.0.0.1:8787`. It prints every message
that comes in, and what Cloudflare would count. The tests:

```powershell
node --no-warnings scripts/test/online_cloud.mjs
```

```powershell
node --no-warnings scripts/test/online_cloud_client.mjs
```

The second one builds the game's side with clang and connects two players in every
way they can reach each other.

`local/` is a stand-in for Cloudflare written for these tests. Both tests also run
in Cloudflare's own runtime, on this PC, with no account and nothing published. It
is a download of about 200 MB unpacked; put it in an empty folder outside this
repository:

```powershell
npm install wrangler --ignore-scripts
```

Then add `--cloudflare FOLDER` to either test. The first one then also leaves the
service alone until Cloudflare's runtime puts it to sleep, and looks whether the
lobby is still there afterwards.

## Put it online

You need a Cloudflare account of your own (the free plan is enough) and Node.js.
`wrangler` is Cloudflare's own tool; `npx` downloads it from npm.

1. Sign in. A browser window opens:

   ```powershell
   npx wrangler login
   ```

2. In this folder (`server/cloud`), publish it:

   ```powershell
   npx wrangler deploy
   ```

   It prints the address, such as `https://slipstream.yourname.workers.dev`. That
   is what players put in as the server address. Everybody who has it can play.
   For the first minute a new address may answer `error code: 1042`.

   `yourname` is your account's own part, and every player sees it. Cloudflare may
   have made it from your e-mail address. To change it, open **Workers & Pages** in the
   dashboard and select **Change** next to **Your subdomain**. Do that before you give the
   address away: the old one stops working at once, and each player's key is made
   for one address, so whoever has a name already is refused it at the new one. Nothing
   has to be published again. The new address may fail to connect for a few
   minutes, until Cloudflare has made its certificate.

3. Optional: a key to look after the service, 16 characters or more.

   ```powershell
   npx wrangler secret put ADMIN_KEY
   ```

4. Optional: the relay. In the dashboard under **Realtime > TURN**, make a TURN key;
   then give its two parts:

   ```powershell
   npx wrangler secret put TURN_KEY_ID
   ```

   ```powershell
   npx wrangler secret put TURN_KEY_TOKEN
   ```

Never write these keys into a file of this repository.

To take it offline, `npx wrangler delete`. That also deletes the names and profiles.

## Looking after it

With the admin key, in PowerShell:

```powershell
Invoke-RestMethod https://slipstream.yourname.workers.dev/admin/status -Headers @{Authorization='Bearer YOUR-ADMIN-KEY'}
```

| Path | |
|---|---|
| `/admin/status` | players and rooms now, names known, relay keys given out a day |
| `/admin/reports` | what players reported about others |
| `/admin/unknown` | requests of the game this does not know yet |
| `/admin/ban?name=X`, `/admin/unban?name=X` | |
| `/admin/forget?name=X` | frees a name whose owner lost their key, and deletes what is kept about it |

## What it keeps, and who can see what

- Kept: online names, each player's key for this server (made from the secret on
  their PC, useless anywhere else), profiles, mail, rankings, reports.
  Rooms and who is online are not stored: they live in the connections. The log is
  switched off in `wrangler.toml`.
- Players in one room can find out each other's internet address, as in most
  games that connect players directly. **Hide my internet address** sends that
  player's traffic through the relay instead; without a relay, such a player can
  see lobbies but reach nobody.
- What players' PCs send each other is encrypted with keys the service does not see: it passes
  on the public halves only, and those live as long as the connection.
- A name belongs to the first key that used it. The key is different for every
  server, and is only ever sent encrypted.
- Limits against spam: chat, mail, gifts, comments and reports 10 at once and one a
  second after that; at most 50 messages and 20 gifts from one player waiting with
  another; 8 connections and 5 new names a day for one address (of IPv6, for one
  /64); whoever floods is disconnected. Blocked players never see each other's
  lobbies, messages or addresses, whoever owns the lobby.
- To count new names, the address they came from is kept with the day. It is deleted
  the next day, with the first player who signs in.

## Files

| | |
|---|---|
| `src/worker.js` | the way in; turns away what cannot be a player before it costs a second request |
| `src/hub.js` | players, rooms, lobbies, friends, limits, Quick Match |
| `src/services.js` | the game's web requests: profiles, mail, comments, race lists |
| `src/events.js` | the Quick Match races, the same as in `server/events.py` |
| `src/wire.js` | the messages |
| `local/` | the stand-ins for Cloudflare and its relay; `cloudflare.mjs` and `cloudflare_entry.js` run the tests in Cloudflare's own runtime |
