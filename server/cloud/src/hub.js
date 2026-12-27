// Who is on, their rooms and lobbies, and Quick Match. The rules are those of
// server/slipstream_server.py; what differs comes from where this runs:
//
//  - Cloudflare counts messages that come in, not ones that go out, and time
//    only while something happens. So the players' PCs ask as little as they
//    can, everything they would have to ask for twice is told to them, and
//    nothing here runs on a timer.
//  - Between two messages this object may be put away and built again. All it
//    knows of who is on hangs on their connections (keep / adopt); only what
//    outlives a connection is in the database (services.js).
//  - Races never pass through here. A player says where they can be reached,
//    the others in the room are told, and the PCs talk to each other.
import { Reader, Refused, E, text, u8, u16, u32, u64, blob, name16, ip4, join, frame, chunk, chunks, frames,
  ROOMS, WEB, NOTE, NOTE_STALE, NOTE_MATCH } from './wire.js';
import { Services, TABLES, element, grim, result, number } from './services.js';

// requests, replies and pushes: libs/network/psnr/psnr.h
const HEARTBEAT = 0x02, CREATE_ROOM = 0x10, SEARCH = 0x11, JOIN_ROOM = 0x12, LEAVE_ROOM = 0x13, SET_ROOM_DATA = 0x14,
  ROOM_MESSAGE = 0x15, KICK = 0x16, SET_MEMBER_DATA = 0x17, GRANT_OWNER = 0x18, ROOM_CHAT = 0x19,
  RECORD_SCORE = 0x20, GET_RANKING = 0x21, GET_RANKING_BY_ID = 0x22,
  LOBBY_LIST = 0x40, JOIN_LOBBY = 0x41, LEAVE_LOBBY = 0x42, LOBBY_DATA = 0x43, LOBBY_CHAT = 0x44, USER_INFO = 0x45,
  SET_USER_INFO = 0x46, SEND_TO_USER = 0x47, FRIENDS = 0x48, SET_PRESENCE = 0x49,
  ENDPOINT = 0x4A, RELAY_KEY = 0x4B, REACH_ME_AT = 0x4C;
const HELLO_ACK = 0x81, ERROR = 0x8F, ROOM_JOINED = 0x90, ROOM_LIST = 0x91, OK = 0x93, SCORE_RECORDED = 0xB0, RANKING = 0xB1,
  LOBBY_ENTRIES = 0xC0, LOBBY_JOINED = 0xC1, USERS = 0xC2, FRIEND_LIST = 0xC3, RELAY_KEY_IS = 0xC4;
const FRIEND_CHANGED = 0xA0, MEMBER_JOINED = 0xA1, MEMBER_LEFT = 0xA2, ROOM_DATA = 0xA3, ROOM_MSG = 0xA4, KICKED = 0xA5,
  ROUTE = 0xA7, MEMBER_DATA = 0xA8, ROOM_CHAT_MSG = 0xA9, OWNER_CHANGED = 0xAA, LOBBY_MEMBER_IN = 0xAB,
  LOBBY_MEMBER_OUT = 0xAC, LOBBY_MEMBER_DATA = 0xAD, LOBBY_CHAT_MSG = 0xAE, USER_MSG = 0xAF;

const ROUTE_AT = 2;                     // ROUTE flag: this is where that player can be reached
const ROUTE_PAIR = 4;                   // ROUTE flag: the token is these two players' own, and nobody else has it
const HIDDEN = 1;                       // ENDPOINT flag: only through the relay, on their own wish
const FLAG_CLOSED = 0x40000000;
const NOTHING = new Uint8Array(0);

const LOBBIES = 4, LOBBY_SLOTS = 64;
const MAX_PLAYERS = 5000, MAX_ROOMS = 1000, MAX_PER_ADDRESS = 8, MAX_NEW_NAMES = 5;
const MAX_MESSAGE = 1 << 20;
// Cloudflare keeps at most 16384 bytes with a connection; these stay below that together.
const MAX_SHARED = 4096, MAX_OWN = 1024, MAX_SMALL = 512, MAX_NAMES = 90, MAX_PAIRS = 16;
const NAME = /^[A-Za-z][A-Za-z0-9_-]{2,15}$/;
const KEY = /^[0-9a-f]{64}$/;

const same = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);
const parts4 = ip => /^\d{1,3}(\.\d{1,3}){3}$/.test(ip) ? ip.split('.').map(Number) : null;
/** An address one home has: IPv4 as it is, of IPv6 the half that is given to a home, which can use all the rest. */
export function home(addr) {
  const v4 = /^(?:::ffff:)?(\d+(?:\.\d+){3})$/i.exec(addr);
  if (v4 || !addr.includes(':')) return v4 ? v4[1] : addr;
  const [a, b] = addr.toLowerCase().split('::').map(s => s ? s.split(':') : []);
  const all = b ? [...a, ...Array(Math.max(0, 8 - a.length - b.length)).fill('0'), ...b] : a;
  return all.slice(0, 4).map(h => h.replace(/^0+(?=.)/, '')).join(':') + '::/64';
}
/** 'world' an address on the internet, 'near' one inside a home or a PC, '' one that is no single PC's. */
export function kindOf(ip) {
  const p = parts4(ip);
  if (!p || p.some(n => n > 255) || p[0] === 0 || p[0] >= 224) return '';
  const [a, b] = p;
  return a === 10 || a === 127 || (a === 172 && b >= 16 && b < 32) || (a === 192 && b === 168) || (a === 169 && b === 254) ||
    (a === 100 && b >= 64 && b < 128) || (a === 198 && (b & 0xFE) === 18) ? 'near' : 'world';
}
const names = s => (s || '').split(',').map(n => n.trim().toLowerCase()).filter(n => NAME.test(n)).slice(0, MAX_NAMES);

/** So many at once, and so many a second after that. */
class Bucket {
  constructor(clock, most, rate) { this.clock = clock; this.most = this.has = most; this.rate = rate; this.at = clock(); }
  take(n = 1) {
    const now = this.clock();
    this.has = Math.min(this.most, this.has + (now - this.at) / 1000 * this.rate) - n;
    this.at = now;
    return this.has >= 0;
  }
}

/** Quick Match (server/matching.py): brings players who want the same race into one room. The game asks every five
 *  seconds; its PC answers that itself from what `tell` last said, and asks here only when a wait is over. */
class Match {
  constructor(hub) { this.hub = hub; }
  static WAIT_S = 30;         // from the second player on, for more to come
  static OPENING_S = 60;      // the chosen player's time to open the room

  waiting(event) {
    return [...this.hub.players.values()].filter(p => p.match?.event === event).sort((a, b) => a.match.at - b.match.at || a.id - b.id);
  }
  rooms(event) { return [...this.hub.rooms.values()].filter(r => r.match?.event === event); }

  /** Work out where everybody who wants this race stands, and tell them. */
  settle(event) {
    const now = this.hub.clock(), told = new Map();
    const tell = (p, state, room, left, again, all) => {
      const body = grim(element('result', 0), element('state', state), element('room_id', room), element('remaining_time', '@@'),
        element('polling_time', 5), ...all.map((w, i) => element('user', null, { user_id: w.name, user_no: w.no, eligible_migration: 1,
          pdi_user_id: w.match.blob, grid_order: i })));
      told.set(p, body.replace('@@', left));
      this.hub.note(p, NOTE_MATCH, blob(Buffer8(event)), u16(left), u16(again), Buffer8(body));
    };
    for (const p of this.waiting(event)) {      // a room with a place for them?
      const room = this.rooms(event).find(r => r.match.open && !this.hub.shuns(r, p) &&
        Math.max(r.members.size, r.match.sent.length + 1) < Math.min(r.slots, p.match.most));
      if (!room) continue;
      room.match.sent.push(p.id);
      this.hub.keepRoom(room);
      p.match = null;
      this.hub.keep(p);
      tell(p, 'join', room.id, 0, 0xFFFF, []);
    }
    let all = this.waiting(event);
    const late = all.find(p => p.match.host && now - p.match.host > Match.OPENING_S * 1000);
    if (late) { late.match = null; this.hub.keep(late); all = this.waiting(event); }
    if (!all.length) return told;
    let host = all.find(p => p.match.host), until = all[0].match.until;
    if (all.length < 2 && !host) until = 0;
    else if (!until) until = now + Match.WAIT_S * 1000;
    if (!host && all.length > 1 && (now >= until || all.length >= Math.min(...all.map(p => p.match.most)))) {
      host = all[0];
      host.match.host = now;
    }
    for (const p of all) { p.match.until = until; this.hub.keep(p); }
    const left = until ? Math.max(0, Math.ceil((until - now) / 1000)) : Match.WAIT_S;
    all.forEach((p, i) => {
      if (p === host) tell(p, 'create', 0, 0, 0xFFFF, all);
      else if (host) tell(p, 'matching', 0, 0, Match.OPENING_S + 1 + i * 8, all);
      // Everybody knows when the wait ends. The first one asks then; the next only if that one did not.
      else tell(p, 'matching', 0, left, until ? left + i * 8 : 0xFFFF, all);
    });
    return told;
  }

  event(q) { return String(number(q.params.event_id)); }

  enter(q) {
    const was = q.p.match?.event, event = this.event(q), most = number(q.params.max_entry);
    q.p.match = { event, at: this.hub.clock(), blob: (q.params.pdi_user_id || '').slice(0, 256), until: 0, host: 0,
      most: most > 0 ? Math.min(Math.max(most, 2), 16) : 16 };
    this.hub.keep(q.p);
    if (was && was !== event) this.settle(was);
    this.settle(event);
    return result();
  }
  ask(q) {
    const said = this.settle(this.event(q)).get(q.p);
    return said || grim(element('result', 0), element('state', 'nohost'), element('room_id', 0), element('remaining_time', 0), element('polling_time', 5));
  }
  created(q) {
    const event = this.event(q), room = this.hub.rooms.get(number(q.params.room_id));
    const good = !!room && this.hub.memberOf(room, q.p)?.id === room.owner;
    if (good) {
      room.match = { event, open: true, sent: [] };
      this.hub.keepRoom(room);
      q.p.match = null;
      this.hub.keep(q.p);
      this.settle(event);
    }
    return grim(element('result', 0), element('state', good ? 'create' : 'error'));
  }
  joinable(q) {
    const room = this.hub.rooms.get(number(q.params.room_id));
    if (room?.match && this.hub.memberOf(room, q.p)) {
      room.match.open = !['', '0', 'false'].includes(q.params.joinable || '');
      if (room.match.open) room.match.sent = [];      // who is inside is counted by the room itself
      this.hub.keepRoom(room);
      this.settle(room.match.event);
    }
    return result();
  }
  leave(q) { this.drop(q.p); return result(); }
  drop(p) {
    const event = p.match?.event;
    p.match = null;
    this.hub.keep(p);
    if (event) this.settle(event);
  }
  status() {
    const events = new Set([...this.hub.players.values()].map(p => p.match?.event).concat([...this.hub.rooms.values()].map(r => r.match?.event)).filter(Boolean));
    return grim(element('result', 0), ...[...events].map(e => element('event', null, { event_id: e, room_count: this.rooms(e).length,
      user_count: this.waiting(e).length + this.rooms(e).reduce((n, r) => n + r.members.size, 0) })));
  }
}
const Buffer8 = s => new TextEncoder().encode(s);

export class Hub {
  /** ctx and env as Cloudflare gives them to a Durable Object; clock for the tests. */
  constructor(ctx, env, clock = Date.now) {
    this.ctx = ctx;
    this.env = env || {};
    this.clock = clock;
    this.sql = ctx.storage.sql;
    this.sql.exec(TABLES);
    this.players = new Map();   // id -> player
    this.sockets = new Map();   // WebSocket -> player
    this.rooms = new Map();     // id -> room
    this.lobbies = new Map(Array.from({ length: LOBBIES }, (_, i) => [i + 1, { id: i + 1, slots: LOBBY_SLOTS, members: new Map() }]));
    this.out = new Map();       // player -> chunks to send when this message is done
    this.asked = 0;             // messages that came in since this object was built, for /admin/status
    this.match = new Match(this);
    this.services = new Services(this.sql, this, clock);
    this.handlers = {
      [HEARTBEAT]: () => [OK, NOTHING], [CREATE_ROOM]: this.create, [SEARCH]: this.search, [JOIN_ROOM]: this.join, [LEAVE_ROOM]: this.leave,
      [SET_ROOM_DATA]: this.setRoomData, [ROOM_MESSAGE]: (p, r) => this.say(p, this.inRoom(p, r), r, ROOM_MSG, false),
      [ROOM_CHAT]: (p, r) => this.say(p, this.inRoom(p, r), r, ROOM_CHAT_MSG, true), [KICK]: this.kick, [SET_MEMBER_DATA]: this.setMemberData,
      [GRANT_OWNER]: this.grant, [RECORD_SCORE]: this.record, [GET_RANKING]: this.ranking, [GET_RANKING_BY_ID]: this.rankingById,
      [LOBBY_LIST]: this.lobbyList, [JOIN_LOBBY]: this.joinLobby, [LEAVE_LOBBY]: (p, r) => { this.inLobby(p, r); this.leaveLobby(p); return [OK, NOTHING]; },
      [LOBBY_DATA]: this.lobbyData, [LOBBY_CHAT]: (p, r) => this.say(p, this.inLobby(p, r), r, LOBBY_CHAT_MSG, false), [USER_INFO]: this.userInfo,
      [SET_USER_INFO]: (p, r) => { p.info = r.blob(MAX_OWN); this.keep(p); return [OK, NOTHING]; }, [SEND_TO_USER]: this.sendToUser,
      [FRIENDS]: this.friends, [SET_PRESENCE]: this.setPresence, [ENDPOINT]: this.setEndpoint, [REACH_ME_AT]: this.reachMeAt,
    };
    for (const ws of ctx.getWebSockets()) this.adopt(ws);
    for (const room of this.rooms.values()) this.sort(room);
    for (const lobby of this.lobbies.values()) this.sort(lobby);
  }

  // ---- what is kept with each connection

  /** After anything about a player changes. */
  keep(p) {
    if (p.gone) return;
    const { ws, slow, chat, gone, room, ...rest } = p;
    const shared = room && { id: room.id, slots: room.slots, flags: room.flags, ext: room.ext, inside: room.inside, password: room.password,
      owner: room.owner, kicked: room.kicked, match: room.match };
    try { ws.serializeAttachment({ ...rest, room: shared }); }
    catch (e) { console.log(`cannot keep ${p.name}: ${e.message}`); this.drop(p, 1011, 'too much to keep'); }
  }
  /** Every member keeps the whole room, so that it outlives its owner's line. */
  keepRoom(room) { for (const m of room.members.values()) this.keep(m.p); }

  adopt(ws) {
    const a = ws.deserializeAttachment();
    if (!a || this.players.has(a.id)) return null;
    const p = this.ready({ ...a, ws, room: null });
    if (a.room) {
      let room = this.rooms.get(a.room.id);
      if (!room) this.rooms.set(a.room.id, room = { ...a.room, members: new Map() });
      room.members.set(p.seat.id, { id: p.seat.id, p });
      p.room = room;
    }
    if (p.desk) this.lobbies.get(p.desk.lobby).members.set(p.desk.id, { id: p.desk.id, p });
    return p;
  }
  ready(p) {
    p.slow = new Bucket(this.clock, 120, 4);    // anything at all
    p.chat = new Bucket(this.clock, 10, 1);     // what others get to read
    this.players.set(p.id, p);
    this.sockets.set(p.ws, p);
    return p;
  }
  /** Those who have been in it longest come first. */
  sort(group) {
    const seat = group.slots === LOBBY_SLOTS && !group.owner ? 'desk' : 'seat';
    group.members = new Map([...group.members].sort((a, b) => a[1].p[seat].since - b[1].p[seat].since));
  }

  // ---- sending: one message to each player for all that one message caused

  put(p, channel, ...parts) {
    if (p.gone) return;
    if (!this.out.has(p)) this.out.set(p, []);
    this.out.get(p).push(chunk(channel, join(...parts)));
  }
  push(p, type, body) { this.put(p, ROOMS, frame(type, body)); }
  note(p, kind, ...parts) { this.put(p, NOTE, u8(kind), ...parts); }
  flush() {
    const out = this.out;
    this.out = new Map();
    for (const [p, parts] of out) try { p.ws.send(join(...parts)); } catch { /* it is closing; webSocketClose comes */ }
  }

  // ---- connections

  random() { return crypto.getRandomValues(new Uint32Array(1))[0]; }
  byName(name) { const n = name.toLowerCase(); for (const p of this.players.values()) if (p.name.toLowerCase() === n) return p; }

  /** A new WebSocket. who: name, key, friends, blocked, addr (worker.js took them from the request). Who a player is
   *  comes with the request itself, so a connection that is nobody's costs nothing here. */
  enter(ws, who) {
    const refuse = code => { ws.send(chunk(ROOMS, frame(ERROR, join(u32(1), u32(code))))); ws.close(1008, `refused ${code}`); };
    if (!NAME.test(who.name) || !KEY.test(who.key)) return refuse(E.BAD_REQUEST);
    const no = this.claim(who);
    if (typeof no !== 'number') return refuse(no.refused);
    const old = this.byName(who.name);      // the same PC back after a dropped line
    if (old) this.drop(old, 1000, 'signed in again');
    if (this.players.size >= MAX_PLAYERS || [...this.players.values()].filter(p => home(p.addr) === home(who.addr)).length >= MAX_PER_ADDRESS)
      return refuse(E.LIMIT);
    let id;     // 17 bits: the players' PCs make an address of it (np_psnr.c)
    do id = 1 + this.random() % 0x1FFFE; while (this.players.has(id));
    // token: with it a player's PC proves to those in the room that a packet is this player's. Everybody in the room
    // knows it, so where both PCs can (pair), two players get one of their own instead: pairToken.
    const p = this.ready({ ws, id, no, token: this.random() || 1, name: who.name, addr: who.addr, friends: names(who.friends), blocked: names(who.blocked), at: null,
      room: null, seat: null, desk: null, info: NOTHING, presence: NOTHING, said: '', watches: false, match: null, pair: !!who.pair, pairs: {} });
    this.keep(p);
    const [host, port] = (this.env.STUN || 'stun.cloudflare.com:3478').split(':');
    // HELLO_ACK, then what only this service says: STUN server, player number.
    this.push(p, HELLO_ACK, join(u32(1), u32(p.id), ip4(/^\d+(\.\d+){3}$/.test(p.addr) ? p.addr : ''), u32(p.token), u8(this.relays() ? 1 : 0),
      blob(Buffer8(host)), u16(Number(port) || 3478), u32(p.no)));
    this.tellFriends(p);
    this.flush();
  }

  /** The player's number, or why not. A name is whoever's key came with it first. */
  claim({ name, key, addr }) {
    const row = this.sql.exec('SELECT no, name, key, seen, banned FROM player WHERE name=?', name).toArray()[0];
    const day = Math.floor(this.clock() / 86400000);
    if (row?.banned) return { refused: E.LIMIT };
    if (row) {
      if (row.key !== key) return { refused: E.NAME_TAKEN };
      // A row a day, not one a sign-in. The game compares names letter by letter, so how it writes its own is how it is.
      if (row.seen !== day) this.sql.exec('DELETE FROM newname WHERE day<?', day);
      if (row.seen !== day || row.name !== name) this.sql.exec('UPDATE player SET seen=?, name=? WHERE no=?', day, name, row.no);
      return row.no;
    }
    // In the database, or every pause would start it over. Gone the next day.
    const from = home(addr);
    if (this.services.row('SELECT n FROM newname WHERE addr=? AND day=?', from, day)?.n >= MAX_NEW_NAMES) return { refused: E.LIMIT };
    this.sql.exec('DELETE FROM newname WHERE day<?', day);
    this.sql.exec('INSERT INTO newname VALUES(?,?,1) ON CONFLICT(addr, day) DO UPDATE SET n=n+1', from, day);
    this.services.tidy();
    return this.sql.exec('INSERT INTO player(name, key, seen) VALUES(?,?,?) RETURNING no', name, key, day).toArray()[0].no;
  }

  /** End a player's connection from this side. */
  drop(p, code, why) {
    this.gone(p);
    try { p.ws.close(code, why); } catch { /* it was closed already */ }
  }
  gone(p) {
    if (this.players.get(p.id) !== p) return;
    const event = p.match?.event;
    p.match = null;         // first, or a place in a room might still go to them
    this.leaveRoom(p);
    this.leaveLobby(p);
    p.gone = true;
    this.players.delete(p.id);
    this.sockets.delete(p.ws);
    this.out.delete(p);
    if (event) this.match.settle(event);
    this.tellFriends(p);
  }
  closed(ws) {
    const p = this.sockets.get(ws) || this.adopt(ws);
    if (p) this.gone(p);
    this.flush();
  }

  async message(ws, data) {
    const p = this.sockets.get(ws) || this.adopt(ws);
    if (!p) { ws.close(1008, 'unknown'); return; }
    this.asked++;
    if (typeof data === 'string' || data.byteLength > MAX_MESSAGE) { this.drop(p, 1009, 'not a message'); this.flush(); return; }
    try {
      for (const [channel, part] of chunks(new Uint8Array(data))) {
        if (channel === ROOMS) for (const [type, body] of frames(part)) { if (!p.gone) await this.request(p, type, body); }
        else if (channel === WEB && !p.gone) this.web(p, part);
      }
    } catch (e) {
      if (!(e instanceof Refused)) throw e;
      this.drop(p, 1002, 'broken message');
    }
    this.flush();
  }

  async request(p, type, body) {
    const r = new Reader(body), req = r.u32();
    if (!p.slow.take()) { this.drop(p, 1008, 'too much'); return; }
    let type2 = ERROR, answer;
    try {
      const run = this.handlers[type];
      if (type === RELAY_KEY) [type2, answer] = await this.relayKey(p);
      else if (run) [type2, answer] = run.call(this, p, r);
      else throw new Refused(E.BAD_REQUEST);
    } catch (e) {
      if (!(e instanceof Refused)) throw e;
      type2 = ERROR;
      answer = u32(e.code);
    }
    if (answer.length > 65531) {        // longer than a frame can say: everything after it would be read wrongly
      if (type === JOIN_ROOM) this.leaveRoom(p);
      if (type === JOIN_LOBBY) this.leaveLobby(p);
      type2 = ERROR;
      answer = u32(E.LIMIT);
    }
    this.push(p, type2, join(u32(req), answer));
  }

  web(p, part) {
    const r = new Reader(part), id = r.u32(), path = text(r.blob(2048)).split('?')[0].replace(/\/{2,}/g, '/');
    if (!p.slow.take(2)) { this.drop(p, 1008, 'too much'); return; }
    const [status, body] = this.services.answer(p, path, new TextDecoder().decode(r.rest()));
    this.put(p, WEB, u32(id), u16(status), Buffer8(body));
  }

  /** Their PC keeps some answers; `word` ones are old now. */
  stale(name, word) { const p = this.byName(name); if (p) this.note(p, NOTE_STALE, Buffer8(word)); }

  // ---- where a player can be reached

  /** The address `viewer` should send race traffic for `p` to; zeros while nobody knows. */
  endpoint(viewer, p) {
    if (!p.at) return join(ip4(''), u16(0));
    const { ip, port, near, nearPort, flags } = p.at, v = viewer.at;
    if (v && !(flags & HIDDEN) && !(v.flags & HIDDEN) && v.ip === ip) // behind one router, or on one PC
      return join(ip4(v.near === near ? '127.0.0.1' : near), u16(nearPort));
    return join(ip4(ip), u16(port));
  }

  /** Tell viewer how to reach p, and how to know that it is p. */
  route(viewer, p, at = this.endpoint(viewer, p)) {
    const own = viewer.pair && p.pair && p.room.slots <= MAX_PAIRS;     // the game's rooms hold 16; more would be too much to keep
    this.push(viewer, ROUTE, join(u64(p.room.id), u32(p.id), u8(ROUTE_AT | (own ? ROUTE_PAIR : 0)), at, u32(own ? this.pairToken(viewer, p) : p.token)));
  }

  /** What only these two know, so that a third in the room cannot pass for one of them. Kept with the one of the lower number. */
  pairToken(a, b) {
    const [low, high] = a.id < b.id ? [a, b] : [b, a];
    if (!low.pairs[high.id]) { low.pairs[high.id] = this.random() || 1; this.keep(low); }
    return low.pairs[high.id];
  }

  /** An address a player gives as their own. Who comes from the internet can only name one there: others' PCs send to it. */
  mayBeAt(p, ip) { const kind = kindOf(ip); return kind === 'world' || (kind === 'near' && kindOf(home(p.addr)) === 'near'); }

  setEndpoint(p, r) {
    const at = { ip: r.take(4).join('.'), port: r.u16(), near: r.take(4).join('.'), nearPort: r.u16(), flags: r.u8() };
    if (!this.mayBeAt(p, at.ip)) throw new Refused(E.BAD_REQUEST);
    if (kindOf(at.near) !== 'near') { at.near = at.ip; at.nearPort = at.port; }
    p.at = at;
    this.keep(p);
    if (p.room) for (const m of p.room.members.values()) if (m.p !== p) {
      this.route(m.p, p);
      this.route(p, m.p);         // it depends on both
    }
    return [OK, NOTHING];
  }

  /** Two who hear nothing from each other: one gets a relay's address and has it told to the other. */
  reachMeAt(p, r) {
    const to = this.players.get(r.u32()), at = r.take(6);
    if (!to || !p.room || to.room !== p.room) throw new Refused(E.NOT_FOUND);
    if (!this.mayBeAt(p, at.subarray(0, 4).join('.'))) throw new Refused(E.BAD_REQUEST);
    this.route(to, p, at);
    return [OK, NOTHING];
  }

  relays() { return !!(this.env.TURN_LOCAL || (this.env.TURN_KEY_ID && this.env.TURN_KEY_TOKEN)); }

  /** A key to the relay, for a few hours. Asked for only by who needs it: relayed traffic is what costs money. */
  async relayKey(p) {
    if (!this.relays()) throw new Refused(E.NO_RELAY);
    const day = Math.floor(this.clock() / 86400000), most = Number(this.env.TURN_KEYS_A_DAY) || 300;
    // In the database, not here: it guards a bill, so a pause must not start it over.
    if (this.services.row('SELECT n FROM relay WHERE day=?', day)?.n >= most) throw new Refused(E.LIMIT);
    this.sql.exec('INSERT INTO relay VALUES(?,1) ON CONFLICT(day) DO UPDATE SET n=n+1', day);
    let host, user, secret, ttl = 4 * 3600;
    if (this.env.TURN_LOCAL) [host, user, secret] = this.env.TURN_LOCAL.split(' ');
    else {
      try {
        const answer = await fetch(`https://rtc.live.cloudflare.com/v1/turn/keys/${this.env.TURN_KEY_ID}/credentials/generate-ice-servers`, {
          method: 'POST', headers: { Authorization: `Bearer ${this.env.TURN_KEY_TOKEN}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ ttl }) });
        const all = [(await answer.json()).iceServers].flat().filter(s => s?.username);
        const url = all.flatMap(s => s.urls).find(u => /^turn:[^?]+(\?transport=udp)?$/.test(u) && !/:53\b/.test(u));
        [host, user, secret] = [url.replace(/^turn:|\?.*$/g, ''), all[0].username, all[0].credential];
      } catch (e) { console.log(`no relay key: ${e.message}`); throw new Refused(E.NO_RELAY); }
    }
    return [RELAY_KEY_IS, join(blob(Buffer8(host)), blob(Buffer8(user)), blob(Buffer8(secret)), u32(ttl))];
  }

  // ---- rooms

  memberOf(room, p) { for (const m of room.members.values()) if (m.p === p) return m; }
  sit(room, p, seat, data) {
    if (room.members.size >= room.slots) throw new Refused(E.ROOM_FULL);
    let id = 1;
    while (room.members.has(id)) id++;
    // Later than everybody before, also within one millisecond: sort() puts them back in this order after a pause.
    const since = Math.max(this.clock(), ...[...room.members.values()].map(m => m.p[seat].since + 1));
    p[seat] = { id, data, since };
    room.members.set(id, { id, p });
    return id;
  }
  each(group, run, skip) { for (const m of [...group.members.values()]) if (m.p !== skip) run(m.p, m); }

  memberEntry(viewer, room, m) {
    return join(u16(m.id), u32(m.p.id), name16(m.p.name), this.endpoint(viewer, m.p), u8(m.id === room.owner ? 1 : 0), blob(m.p.seat.data));
  }
  joined(room, p) {
    return [ROOM_JOINED, join(u64(room.id), u16(p.seat.id), u16(room.owner), u8(room.slots), u32(room.flags), blob(room.ext), blob(room.inside),
      u8(room.members.size), ...[...room.members.values()].map(m => this.memberEntry(p, room, m)))];
  }

  create(p, r) {
    const slots = r.u8(), flags = r.u32(), ext = r.blob(MAX_SHARED), inside = r.blob(MAX_SHARED), mine = r.blob(MAX_OWN);
    const password = r.left() >= 8 ? r.take(8) : null;
    if (slots < 1 || slots > 64) throw new Refused(E.BAD_REQUEST);
    if (this.rooms.size >= MAX_ROOMS) throw new Refused(E.LIMIT);
    this.leaveRoom(p);
    let id;
    do id = this.random(); while (!id || this.rooms.has(id));
    const room = { id, slots, flags, ext, inside, password, owner: 1, kicked: [], match: null, members: new Map() };
    this.rooms.set(id, room);
    this.sit(room, p, 'seat', mine);
    p.room = room;
    this.keep(p);
    return this.joined(room, p);
  }

  join(p, r) {
    const room = this.rooms.get(r.u64()), mine = r.blob(MAX_OWN), password = r.left() >= 8 ? r.take(8) : new Uint8Array(8);
    if (!room) throw new Refused(E.NOT_FOUND);
    if (p.room === room) throw new Refused(E.BAD_REQUEST);
    if (room.flags & FLAG_CLOSED || room.kicked.includes(p.no) || this.shuns(room, p)) throw new Refused(E.NOT_OWNER);
    if (room.password && !same(room.password, password)) { p.slow.take(5); throw new Refused(E.BAD_PASSWORD); }      // guessing gets slow
    if (room.members.size >= room.slots) throw new Refused(E.ROOM_FULL);
    this.leaveRoom(p);
    const me = room.members.get(this.sit(room, p, 'seat', mine));
    p.room = room;
    this.keep(p);
    this.each(room, q => {
      this.push(q, MEMBER_JOINED, join(u64(room.id), this.memberEntry(q, room, me)));
      this.route(q, p);
      this.route(p, q);
    }, p);
    return this.joined(room, p);
  }

  leaveRoom(p) {
    const room = p.room;
    if (!room) return;
    const id = p.seat.id;
    room.members.delete(id);
    p.room = p.seat = null;
    p.pairs = {};
    this.keep(p);
    this.each(room, q => { if (q.pairs[p.id]) { delete q.pairs[p.id]; this.keep(q); } });
    if (!room.members.size) this.rooms.delete(room.id);
    else {
      if (room.owner === id) {
        room.owner = room.members.keys().next().value;      // the one who has been here longest
        this.keepRoom(room);
      }
      this.each(room, q => this.push(q, MEMBER_LEFT, join(u64(room.id), u16(id), u16(room.owner))));
    }
    if (room.match) this.match.settle(room.match.event);
  }

  inRoom(p, r, owner = false) {
    if (!p.room || p.room.id !== r.u64()) throw new Refused(E.NOT_IN_ROOM);
    if (owner && p.seat.id !== p.room.owner) throw new Refused(E.NOT_OWNER);
    return p.room;
  }
  leave(p, r) { this.inRoom(p, r); this.leaveRoom(p); return [OK, NOTHING]; }

  setRoomData(p, r) {
    const room = this.inRoom(p, r, true), which = r.u8(), data = r.blob(MAX_SHARED);
    if (which === 0) room.ext = data;
    else if (which === 1) room.inside = data;
    else if (which === 2 && data.length === 4) room.flags = new Reader(data).u32();
    else throw new Refused(E.BAD_REQUEST);
    this.keepRoom(room);
    this.each(room, q => this.push(q, ROOM_DATA, join(u64(room.id), u8(which), blob(data))), p);
    return [OK, NOTHING];
  }

  setMemberData(p, r) {
    const room = this.inRoom(p, r), m = room.members.get(r.u16()), data = r.blob(MAX_OWN);
    if (!m) throw new Refused(E.NOT_FOUND);
    if (m.p !== p && p.seat.id !== room.owner) throw new Refused(E.NOT_OWNER);
    m.p.seat.data = data;
    this.keep(m.p);
    this.each(room, q => this.push(q, MEMBER_DATA, join(u64(room.id), u16(m.id), blob(data))));
    return [OK, NOTHING];
  }

  /** echo: the sender hears it too. The title shows its own chat only when it comes back. */
  say(p, group, r, type, echo) {
    const to = r.u16(), said = r.blob(4096), chat = type !== ROOM_MSG;
    if (to && !group.members.has(to)) throw new Refused(E.NOT_FOUND);
    if (chat && !p.chat.take()) throw new Refused(E.LIMIT);
    const me = this.memberOf(group, p).id, body = join(u64(group.id), u16(me), u16(to), blob(said));
    this.each(group, (q, m) => {
      if (to ? m.id === to : echo || q !== p) if (!chat || q === p || !this.apart(p, q)) this.push(q, type, body);
    });
    return [OK, NOTHING];
  }

  kick(p, r) {
    const room = this.inRoom(p, r, true), m = room.members.get(r.u16());
    if (!m || m.p === p) throw new Refused(E.NOT_FOUND);
    room.kicked = [...room.kicked, m.p.no].slice(-50);      // and they stay out
    this.push(m.p, KICKED, u64(room.id));
    this.leaveRoom(m.p);
    this.keepRoom(room);
    return [OK, NOTHING];
  }

  grant(p, r) {
    const room = this.inRoom(p, r, true), now = r.u16(), was = room.owner;
    if (!room.members.has(now)) throw new Refused(E.NOT_FOUND);
    room.owner = now;
    this.keepRoom(room);
    this.each(room, q => this.push(q, OWNER_CHANGED, join(u64(room.id), u16(was), u16(now))));
    return [OK, NOTHING];
  }

  search(p, r) {
    const start = r.u16(), most = r.u16(), entries = [];
    const rooms = [...this.rooms.values()].filter(room => !this.shuns(room, p));
    let size = 0;
    for (const room of rooms.slice(start, start + most)) {
      const e = join(u64(room.id), name16(room.members.get(room.owner).p.name), u8(room.members.size), u8(room.slots), u32(room.flags), blob(room.ext));
      if ((size += e.length) > 60000) break;
      entries.push(e);
    }
    return [ROOM_LIST, join(u16(rooms.length), u16(entries.length), ...entries)];
  }

  // ---- lobbies

  lobbyList() {
    return [LOBBY_ENTRIES, join(u8(this.lobbies.size), ...[...this.lobbies.values()].map(l => join(u64(l.id), u16(l.members.size), u16(l.slots))))];
  }
  joinLobby(p, r) {
    const lobby = this.lobbies.get(r.u64()), data = r.blob(MAX_OWN);
    if (!lobby) throw new Refused(E.NOT_FOUND);
    this.leaveLobby(p);
    const entry = m => join(u16(m.id), name16(m.p.name), blob(m.p.desk.data));
    const me = lobby.members.get(this.sit(lobby, p, 'desk', data));
    p.desk.lobby = lobby.id;
    this.keep(p);
    this.each(lobby, q => this.push(q, LOBBY_MEMBER_IN, join(u64(lobby.id), entry(me))), p);
    return [LOBBY_JOINED, join(u64(lobby.id), u16(me.id), u16(lobby.slots), u16(lobby.members.size), ...[...lobby.members.values()].map(entry))];
  }
  leaveLobby(p) {
    if (!p.desk) return;
    const lobby = this.lobbies.get(p.desk.lobby), id = p.desk.id;
    lobby.members.delete(id);
    p.desk = null;
    this.keep(p);
    this.each(lobby, q => this.push(q, LOBBY_MEMBER_OUT, join(u64(lobby.id), u16(id))));
  }
  inLobby(p, r) {
    if (!p.desk || p.desk.lobby !== r.u64()) throw new Refused(E.NOT_IN_ROOM);
    return this.lobbies.get(p.desk.lobby);
  }
  lobbyData(p, r) {
    const lobby = this.inLobby(p, r);
    p.desk.data = r.blob(MAX_OWN);
    this.keep(p);
    this.each(lobby, q => this.push(q, LOBBY_MEMBER_DATA, join(u64(lobby.id), u16(p.desk.id), blob(p.desk.data))));
    return [OK, NOTHING];
  }

  // ---- players among themselves. Friends are two who both listed the other; one who blocks another is not seen by them.

  apart(a, b) { return a.blocked.includes(b.name.toLowerCase()) || b.blocked.includes(a.name.toLowerCase()); }
  /** Somebody in there and p have nothing to do with each other: inside, each would learn the other's address. */
  shuns(room, p) { return [...room.members.values()].some(m => m.p !== p && this.apart(m.p, p)); }
  blockedBy(name, who) { return !!this.byName(name)?.blocked.includes(who.toLowerCase()); }
  areFriends(a, b) { return a !== b && a.friends.includes(b.name.toLowerCase()) && b.friends.includes(a.name.toLowerCase()) && !this.apart(a, b); }

  sendToUser(p, r) {
    const name = r.name(), said = r.blob(MAX_SMALL), body = join(name16(p.name), blob(said));
    if (!name) {        // an invitation to nobody by name: to friends who are elsewhere
      if (!p.chat.take(3)) throw new Refused(E.LIMIT);
      for (const q of this.players.values()) if (this.areFriends(p, q) && (!p.room || q.room !== p.room)) this.push(q, USER_MSG, body);
      return [OK, NOTHING];
    }
    const to = this.byName(name);
    if (!to || this.apart(p, to)) throw new Refused(E.NOT_FOUND);
    // The host's game sends its settings to who joins like this, so in a room it is never too much.
    if ((!p.room || to.room !== p.room) && !p.chat.take()) throw new Refused(E.LIMIT);
    this.push(to, USER_MSG, body);
    return [OK, NOTHING];
  }

  /** name | 0 offline, 1 on, 2 on and says what they do | that, as the title wrote it */
  friendEntry(viewer, name, q) {
    const on = q && !q.gone && this.areFriends(viewer, q);
    return join(name16(on ? q.name : name), u8(on ? (q.presence.length ? 2 : 1) : 0), blob(on ? q.presence : NOTHING));
  }
  friends(p) {
    p.watches = true;
    this.keep(p);
    const on = new Map([...this.players.values()].map(q => [q.name.toLowerCase(), q]));
    const real = this.services.friends(p);      // as they write it themselves
    return [FRIEND_LIST, join(u8(real.length), ...real.map(n => this.friendEntry(p, n, on.get(n.toLowerCase()))))];
  }
  tellFriends(p) {
    for (const q of this.players.values()) if (q.watches && this.areFriends(p, q)) this.push(q, FRIEND_CHANGED, this.friendEntry(q, p.name, p));
  }
  setPresence(p, r) {
    const said = r.blob(MAX_SMALL);
    if (!same(said, p.presence)) { p.presence = said; this.keep(p); this.tellFriends(p); }
    return [OK, NOTHING];
  }

  userInfo(p, r) {
    const found = new Set();
    for (let n = r.u8(); n; n--) { const q = this.byName(r.name()); if (q && !this.apart(p, q)) found.add(q); }
    return [USERS, join(u8(found.size), ...[...found].map(q => join(name16(q.name), u64(q.desk?.lobby || 0), u64(q.room?.id || 0), blob(q.info))))];
  }

  // ---- rankings of the console's own service

  record(p, r) {
    const board = r.u32(), low = r.u8() === 1, score = Number(new DataView(r.take(8).buffer).getBigInt64(0)), comment = r.blob().slice(0, 64);
    if (!Number.isSafeInteger(score)) throw new Refused(E.BAD_REQUEST);
    this.sql.exec(`INSERT INTO score VALUES(?,?,?,?,?) ON CONFLICT(board, name) DO UPDATE SET score=excluded.score, comment=excluded.comment,
      at=excluded.at WHERE excluded.score${low ? '<' : '>'}score`, board, p.name, score, comment, Math.floor(this.clock() / 1000));
    const best = this.services.row('SELECT score, at FROM score WHERE board=? AND name=?', board, p.name);
    return [SCORE_RECORDED, u32(1 + this.services.row(`SELECT COUNT(*) AS n FROM score WHERE board=? AND (score${low ? '<' : '>'}? OR (score=? AND at<?))`,
      board, best.score, best.score, best.at).n)];
  }
  rankEntry(rank, e) {
    const score = new Uint8Array(8);
    new DataView(score.buffer).setBigInt64(0, BigInt(e.score));
    return join(u32(rank), name16(e.name), score, blob(new Uint8Array(e.comment)), u64(e.at));
  }
  scores(board) { return this.services.rows('SELECT * FROM score WHERE board=? ORDER BY score DESC, at LIMIT 1000', board); }
  ranking(p, r) {
    const all = this.scores(r.u32()), start = Math.max(r.u32(), 1), part = all.slice(start - 1, start - 1 + Math.min(r.u16(), 100));
    return [RANKING, join(u32(all.length), u16(part.length), ...part.map((e, i) => this.rankEntry(start + i, e)))];
  }
  rankingById(p, r) {
    const all = this.scores(r.u32()), out = [];
    for (let n = Math.min(r.u16(), 100); n; n--) {
      const name = r.name().toLowerCase(), i = all.findIndex(e => e.name.toLowerCase() === name);
      out.push(this.rankEntry(i + 1, i < 0 ? { score: 0, name: '', comment: NOTHING, at: 0 } : all[i]));
    }
    return [RANKING, join(u32(all.length), u16(out.length), ...out)];
  }

  // ---- for whoever runs the service (worker.js checked the key)

  admin(what, name) {
    if (what === 'status') return { players: this.players.size, rooms: this.rooms.size, messages: this.asked,
      names: this.services.row('SELECT COUNT(*) AS n FROM player').n,
      relayKeys: this.services.rows('SELECT * FROM relay ORDER BY day DESC LIMIT 30') };
    if (what === 'reports') return this.services.rows('SELECT * FROM report ORDER BY id DESC LIMIT 200');
    if (what === 'unknown') return this.services.rows('SELECT * FROM unknown');
    if (!NAME.test(name || '')) return { error: 'name?' };
    const on = this.byName(name);
    if (what === 'ban') {
      this.sql.exec('UPDATE player SET banned=1 WHERE name=?', name);
      if (on) { this.drop(on, 1008, 'banned'); this.flush(); }
    } else if (what === 'unban') this.sql.exec('UPDATE player SET banned=0 WHERE name=?', name);
    else if (what === 'forget') {
      if (on) { this.drop(on, 1000, 'forgotten'); this.flush(); }
      this.services.forget(name);
    } else return { error: 'status, reports, unknown, ban, unban or forget' };
    return { done: `${what} ${name}` };
  }
}
