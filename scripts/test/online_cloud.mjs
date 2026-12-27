// server/cloud, without the game and without Cloudflare.
//
//     node scripts/test/online_cloud.mjs [--cloudflare FOLDER]
//
// Runs the service on server/cloud/local and plays several players: names and
// keys, rooms, friends and blocking, limits, the menus' web requests, Quick
// Match, the relay's addresses. Everything twice, the second time with the
// object built anew before every message, as Cloudflare does after a pause.
// --cloudflare: in Cloudflare's own runtime instead of the stand-in, and with a
// real pause; FOLDER is where `npm install wrangler` was done.
import assert from 'node:assert/strict';
import * as local from '../../server/cloud/local/local.mjs';
import { runtime } from '../../server/cloud/local/cloudflare.mjs';
import { Reader, u8, u16, u32, u64, blob, name16, ip4, join, frame, chunk, chunks, frames, ROOMS, WEB, NOTE } from '../../server/cloud/src/wire.js';

const given = process.argv.indexOf('--cloudflare');
const host = given < 0 ? local : await runtime(process.argv[given + 1]);
process.on('exit', () => host.stop?.());
const enc = s => new TextEncoder().encode(s), dec = b => new TextDecoder().decode(b);
const KEY = n => String(n).repeat(64).slice(0, 64);
const OK = 0x93, ERROR = 0x8F;

class Client {
  constructor(port, name, key, more = {}) {
    Object.assign(this, { name, pushes: [], notes: [], replies: new Map(), pages: new Map(), req: 1, got: 0, closed: null });
    this.ws = new WebSocket(`ws://127.0.0.1:${port}/play`, { headers: { 'X-Slipstream-Version': '1', 'X-Slipstream-Name': name, 'X-Slipstream-Key': key, ...more } });
    this.ws.binaryType = 'arraybuffer';
    this.ws.onclose = e => { this.closed = e.code; this.poke?.(); };
    this.ws.onerror = () => { this.closed ??= 1006; this.poke?.(); };
    this.ws.onmessage = e => {
      this.got++;
      for (const [c, d] of chunks(new Uint8Array(e.data))) {
        if (c === ROOMS) for (const [t, b] of frames(d)) {
          if ((t & 0xF0) === 0xA0) this.pushes.push([t, b]); else { const r = new Reader(b); this.replies.set(r.u32(), [t, r.rest()]); }
        } else if (c === WEB) { const r = new Reader(d); this.pages.set(r.u32(), [r.u16(), dec(r.rest())]); }
        else { const r = new Reader(d); this.notes.push([r.u8(), r.rest()]); }
      }
      this.poke?.();
    };
  }
  async until(f) {
    for (const end = Date.now() + 5000; ;) {
      const v = f();
      if (v !== undefined) return v;
      if (this.closed !== null) return [null, this.closed];
      if (Date.now() > end) throw new Error(`${this.name} waited in vain`);
      await new Promise(ok => { this.poke = ok; setTimeout(ok, 500); });
    }
  }
  async hello() {
    const [t, b] = await this.until(() => this.replies.get(1));
    if (t === 0x81) { const r = new Reader(b); this.id = r.u32(); r.take(9); this.stun = dec(r.blob()); r.u16(); this.number = r.u32(); }
    return [t, b];
  }
  send(...parts) { this.ws.send(join(...parts)); }
  async call(type, body = new Uint8Array()) {
    const req = ++this.req;
    this.send(chunk(ROOMS, frame(type, join(u32(req), body))));
    return this.until(() => this.replies.get(req));
  }
  async ok(type, body) { const [t, b] = await this.call(type, body); assert.notEqual(t, ERROR, `refused ${t === ERROR && b[3]}`); return b; }
  async no(type, body, code) { const [t, b] = await this.call(type, body); assert.deepEqual([t, t && b[3]], [ERROR, code]); }
  async page(path, xml = '') {
    const id = ++this.req;
    this.send(chunk(WEB, join(u32(id), blob(enc(path)), enc(xml))));
    return this.until(() => this.pages.get(id));
  }
  async ask(command, params = {}, want = 200) {
    const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;');
    const [status, body] = await this.page('/ap/x/', `<grim><command>${command}</command><params>${
      Object.entries(params).map(([k, v]) => `<param key="${k}">${esc(v)}</param>`).join('')}</params></grim>`);
    assert.equal(status, want, `${command}: ${status}`);
    return body;
  }
  async hears(type) {
    return this.until(() => { const i = this.pushes.findIndex(p => p[0] === type); return i < 0 ? undefined : this.pushes.splice(i, 1)[0][1]; });
  }
  async quiet(type) { await this.call(0x02); assert(!this.pushes.some(p => p[0] === type), `${this.name} heard ${type.toString(16)}`); }
  async told(kind) { return this.until(() => { const i = this.notes.findIndex(n => n[0] === kind); return i < 0 ? undefined : this.notes.splice(i, 1)[0][1]; }); }
  close() { this.ws.close(); }
}
const attrs = (xml, tag) => [...xml.matchAll(new RegExp(`<${tag}(?![\\w-])([^>]*)`, 'g'))].map(m => Object.fromEntries([...m[1].matchAll(/([\w-]+)="([^"]*)"/g)].map(a => [a[1], a[2]])));
const inner = (xml, tag) => new RegExp(`<${tag}>([^<]*)</${tag}>`).exec(xml)?.[1];
const newRoom = (slots, { flags = 0, ext = 'ext', password } = {}) => join(u8(slots), u32(flags), blob(enc(ext)), blob(enc('in')), blob(enc('me')), password ? enc(password) : new Uint8Array());

async function everything(evict) {
  let now = Date.parse('2027-01-05T12:00:00Z');
  const s = await host.start({ port: 0, evict, clock: () => now, env: { ADMIN_KEY: 'correct horse battery', TURN_KEYS_A_DAY: '2' } });
  const go = async ms => { now += ms; await s.set?.({ now }); };
  const open = async (name, key, more) => { const c = new Client(s.port, name, key, { ...s.headers, ...more }); c.hi = await c.hello(); return c; };
  const at = (n, port = 3658) => ({ 'CF-Connecting-IP': `198.51.100.${n}` });
  const refusal = c => [c.hi[0], c.hi[1][3]];

  // who may come in
  const a = await open('Homer', KEY(1), { ...at(1), 'X-Slipstream-Friends': 'marge,bart, x!,', 'X-Slipstream-Blocked': 'moe' });
  assert.equal(a.hi[0], 0x81);
  assert.equal(a.stun, '127.0.0.1');
  assert.deepEqual(refusal(await open('HOMER', KEY(2), at(2))), [ERROR, 8]);           // taken, and the first stays
  assert.equal((await a.call(0x02))[0], OK);
  for (const [n, k, v] of [['a', KEY(1), '1'], ['Homer', 'xyz', '1'], ['Homer', KEY(1), '2']]) {   // not a player at all: never gets past the door
    const c = new Client(s.port, n, k, { ...s.headers, 'X-Slipstream-Version': v });
    assert.equal((await c.hello())[0], null);
  }
  await s.refresh?.();
  assert.equal(s.count.connects, 2);
  assert.equal((await fetch(`http://127.0.0.1:${s.port}/play`)).status, 426);
  assert.equal((await fetch(`http://127.0.0.1:${s.port}/admin/status`)).status, 404);
  const b = await open('Marge', KEY(3), { ...at(2), 'X-Slipstream-Friends': 'HOMER' });
  const c = await open('Moe', KEY(4), { ...at(3), 'X-Slipstream-Friends': 'homer' });
  const d = await open('Lisa', KEY(5), at(4));

  // friends: only two who both say so, and never one who is blocked
  const friends = async p => { const r = new Reader(await p.ok(0x48)); return Array.from({ length: r.u8() }, () => [r.name(), r.u8(), dec(r.blob())]); };
  assert.deepEqual(await friends(a), [['Marge', 1, '']]);          // Bart was never here
  assert.deepEqual(await friends(b), [['Homer', 1, '']]);
  assert.deepEqual(await friends(c), [['Homer', 0, '']]);
  await a.ok(0x49, blob(enc('racing')));
  await a.ok(0x49, blob(enc('racing')));
  assert.equal(dec((await b.hears(0xA0)).slice(19)), 'racing');
  await b.quiet(0xA0);                                             // said twice, told once
  await c.quiet(0xA0);
  await a.no(0x47, join(name16('moe'), blob(enc('hi'))), 2);
  await c.no(0x47, join(name16('homer'), blob(enc('hi'))), 2);
  await d.ok(0x47, join(name16('homer'), blob(enc('hi'))));
  assert.equal(dec((await a.hears(0xAF)).slice(18)), 'hi');
  await a.ok(0x47, join(name16(''), blob(enc('come'))));           // to nobody by name: to friends
  assert.equal(dec((await b.hears(0xAF)).slice(18)), 'come');
  await d.quiet(0xAF);

  // rooms, and where players are told to send
  const place = (n, port, near, flags = 0) => join(ip4(`198.51.100.${n}`), u16(port), ip4(near), u16(3658), u8(flags));
  await a.ok(0x4A, place(1, 50001, '192.168.0.5'));
  const joined = await a.ok(0x10, newRoom(3, { password: 'open sez' }));
  const room = joined.slice(0, 8), rid = new Reader(room).u64();
  assert(rid > 0 && rid < 2 ** 32);
  await c.no(0x12, join(room, blob(enc('')), enc('open sez')), 4);       // blocked by the owner
  const found = async p => new Reader(await p.ok(0x11, join(u16(0), u16(100)))).u16();
  assert.deepEqual([await found(b), await found(c), await found(d)], [1, 0, 1]);   // and does not see it
  await b.no(0x12, join(room, blob(enc('')), enc('open xxx')), 10);
  await b.no(0x12, join(room, blob(enc(''))), 10);
  await b.no(0x12, join(u64(99), blob(enc(''))), 2);
  await b.ok(0x12, join(room, blob(enc('B')), enc('open sez')));
  let e = await a.hears(0xA1);
  assert.deepEqual([...e.slice(8, 10), ...e.slice(30, 36)], [0, 2, 0, 0, 0, 0, 0, 0]);       // nobody knows yet where Marge is
  a.pushes.length = b.pushes.length = 0;
  await b.ok(0x4A, place(2, 60002, '10.0.0.7'));
  e = await a.hears(0xA7);
  assert.deepEqual([...e.slice(8, 19)], [...join(u32(b.id), u8(2), ip4('198.51.100.2'), u16(60002))]);
  const token = e.slice(19);                                             // how others know a packet is hers
  assert(token.length === 4 && token.some(x => x));
  await b.hears(0xA7);
  await d.ok(0x4A, place(1, 50009, '192.168.0.6'));                      // Lisa is in Homer's house
  e = new Reader(await d.ok(0x12, join(room, blob(enc('D')), enc('open sez'))));
  e.take(8 + 2 + 2 + 1 + 4); e.blob(); e.blob();
  assert.equal(e.u8(), 3);
  const list = Array.from({ length: 3 }, () => { const m = [e.u16(), e.u32(), e.name(), e.take(4).join('.'), e.u16(), e.u8()]; e.blob(); return m; });
  assert.deepEqual(list.map(m => [m[2], m[3], m[4], m[5]]), [['Homer', '192.168.0.5', 3658, 1], ['Marge', '198.51.100.2', 60002, 0], ['Lisa', '192.168.0.6', 3658, 0].map((x, i) => [x, '127.0.0.1', x][i] ?? x)]);
  await b.hears(0xA1);
  a.pushes.length = 0;
  await d.ok(0x4A, place(9, 7777, '0.0.0.0', 1));                        // hides behind a relay: also from the same house
  assert.deepEqual([...(await a.hears(0xA7)).slice(12, 19)], [...join(u8(2), ip4('198.51.100.9'), u16(7777))]);
  const t = new Reader(await b.ok(0x4B));                                // a key to the relay
  assert.deepEqual([dec(t.blob()), dec(t.blob()), dec(t.blob())], [`127.0.0.1:${s.stand.port}`, 'local', 'local']);
  await d.ok(0x4B);
  await b.no(0x4B, new Uint8Array(), 6);                                 // two a day here, also after a pause
  b.pushes.length = 0;
  await a.ok(0x4C, join(u32(b.id), ip4('203.0.113.5'), u16(4444)));
  assert.deepEqual([...(await b.hears(0xA7)).slice(8, 19)], [...join(u32(a.id), u8(2), ip4('203.0.113.5'), u16(4444))]);
  await a.no(0x4C, join(u32(c.id), ip4('203.0.113.5'), u16(4444)), 2);  // Moe is not in the room

  // data, messages, chat, the owner's rights
  await b.no(0x14, join(room, u8(0), blob(enc('x'))), 4);
  await a.ok(0x14, join(room, u8(0), blob(enc('new'))));
  assert.equal(dec((await b.hears(0xA3)).slice(11)), 'new');
  await a.ok(0x17, join(room, u16(2), blob(enc('car'))));
  assert.equal(dec((await b.hears(0xA8)).slice(12)), 'car');
  await a.ok(0x15, join(room, u16(2), blob(enc('psst'))));
  assert.equal(dec((await b.hears(0xA4)).slice(14)), 'psst');
  await d.quiet(0xA4);
  await b.ok(0x19, join(room, u16(0), blob(enc('hello'))));
  for (const p of [a, b, d]) assert.equal(dec((await p.hears(0xA9)).slice(14)), 'hello');
  await b.no(0x16, join(room, u16(1)), 4);
  await a.ok(0x16, join(room, u16(3)));
  assert.equal((await d.hears(0xA5)).length, 8);
  await d.no(0x12, join(room, blob(enc('')), enc('open sez')), 4);       // thrown out stays out
  assert.deepEqual([...(await b.hears(0xA2)).slice(8)], [0, 3, 0, 1]);
  await a.ok(0x18, join(room, u16(2)));
  assert.deepEqual([...(await b.hears(0xAA)).slice(8)], [0, 1, 0, 2]);
  await b.ok(0x18, join(room, u16(1)));

  // the line of the owner drops: the room lives on with all it had
  a.close();
  assert.deepEqual([...(await b.hears(0xA2)).slice(8)], [0, 1, 0, 2]);
  const r = new Reader(await d.ok(0x11, join(u16(0), u16(100))));
  assert.deepEqual([r.u16(), r.u16(), r.u64(), r.name(), r.u8(), r.u8(), r.u32(), dec(r.blob())], [1, 1, rid, 'Marge', 1, 3, 0, 'new']);
  await b.ok(0x13, room);
  assert.equal(await found(b), 0);

  // lobbies
  await b.ok(0x41, join(u64(2), blob(enc('m'))));
  await d.ok(0x41, join(u64(2), blob(enc('l'))));
  assert.equal(dec((await b.hears(0xAB)).slice(28)), 'l');
  await d.ok(0x44, join(u64(2), u16(0), blob(enc('hey'))));
  assert.equal(dec((await b.hears(0xAE)).slice(14)), 'hey');
  await d.ok(0x42, u64(2));
  assert.deepEqual([...(await b.hears(0xAC)).slice(8)], [0, 2]);

  // blocking counts for everybody in a room, not its owner alone: inside, players learn each other's address
  const n = await open('Ned', KEY(7), { ...at(7), 'X-Slipstream-Blocked': 'moe', 'X-Slipstream-Public': '1'.repeat(128) });
  const hall = (await d.ok(0x10, newRoom(8))).slice(0, 8);
  assert.equal(await found(c), 1);
  await n.ok(0x12, join(hall, blob(enc(''))));
  assert.equal(await found(c), 0);
  await c.no(0x12, join(hall, blob(enc(''))), 4);

  // two PCs that can encrypt what they send each other are told the other's public key, and only those two
  const PUB = n => String(n).repeat(128), hex = b => Buffer.from(b).toString('hex');
  const routes = async (p, count) => { const all = {}; for (let i = 0; i < count; i++) { const v = await p.hears(0xA7); all[new Reader(v.slice(8, 12)).u32()] = [v[12], hex(v.slice(23))]; } return all; };
  for (const p of [b, d, n]) p.pushes.length = 0;
  const o = await open('Otto', KEY(9), { ...at(8), 'X-Slipstream-Public': PUB(2) }), g = await open('Gil', KEY(9), { ...at(9), 'X-Slipstream-Public': PUB(3) });
  const odd = await open('Odd', KEY(9), { ...at(10), 'X-Slipstream-Public': PUB('z') });             // no key at all: an older one
  await o.ok(0x12, join(hall, blob(enc(''))));
  await g.ok(0x12, join(hall, blob(enc(''))));
  await odd.ok(0x12, join(hall, blob(enc(''))));
  const [tn, to, tg, td, tx] = [await routes(n, 3), await routes(o, 4), await routes(g, 4), await routes(d, 3), await routes(odd, 4)];
  assert.deepEqual([tn[o.id], tn[g.id], to[n.id], to[g.id], tg[o.id]], [[10, PUB(2)], [10, PUB(3)], [10, PUB(1)], [10, PUB(3)], [10, PUB(2)]]);
  assert.deepEqual([td[o.id], to[d.id], to[odd.id], tx[o.id]], Array(4).fill([2, '']));               // Lisa's PC is an older one, too
  await o.ok(0x4A, place(8, 4000, '10.0.0.8'));
  assert.deepEqual([(await routes(n, 1))[o.id], (await routes(d, 1))[o.id]], [[10, PUB(2)], [2, '']]);
  await o.ok(0x4C, join(u32(n.id), ip4('203.0.113.5'), u16(4444)));                                   // also with a relay's address
  assert.deepEqual((await routes(n, 1))[o.id], [10, PUB(2)]);
  odd.close();

  // nobody has race packets sent to where no player can be
  for (const ip of ['0.0.0.0', '10.0.0.1', '127.0.0.1', '224.0.0.1', '255.255.255.255']) {
    await o.no(0x4A, join(ip4(ip), u16(9), ip4('10.0.0.8'), u16(3658), u8(0)), 1);
    await o.no(0x4C, join(u32(n.id), ip4(ip), u16(9)), 1);
  }
  n.pushes.length = 0;
  const twin = await open('Twin', KEY(9), at(8));                        // in Otto's house: only an address inside it will do
  await twin.ok(0x4A, place(8, 4001, '10.0.0.9'));
  await twin.ok(0x12, join(hall, blob(enc(''))));
  twin.pushes.length = 0;
  await o.ok(0x4A, place(8, 4000, '203.0.113.77'));
  assert.deepEqual([...(await twin.hears(0xA7)).slice(13, 19)], [...join(ip4('198.51.100.8'), u16(4000))]);

  // one player can't fill another's boxes, whatever they send
  for (let i = 0; i < 60; i++) { await go(1000); await o.ask('mail.send', { to: 'gil', body: `m${i}` }); }
  assert.deepEqual(attrs(await g.ask('mail.getlist', { mail_id: 0 }), 'gtmail').map(x => x.body), Array.from({ length: 50 }, (_, i) => `m${i + 10}`));
  for (let i = 0; i < 21; i++) { await go(1000); await o.ask('itembox.send', { receiver: 'gil', type: 2, stats: 'car' }, i < 20 ? 200 : 403); }
  for (const p of [n, o, g, twin]) p.close();
  await d.ok(0x13, hall);
  await s.idle?.();

  // the menus. Homer comes back on the same key
  (await open('homer', KEY(1), at(1))).close();
  const h = await open('Homer', KEY(1), { ...at(1), 'X-Slipstream-Friends': 'marge', 'X-Slipstream-Blocked': 'moe' });
  assert.equal(h.number, a.number);
  await h.ask('profile.update', { comment: 'hi & <bye>', aspec_level: 7, secret: 'x' });
  await s.refresh?.();
  const wrote = s.sql.count.written;
  await h.ask('profile.update', { comment: 'hi & <bye>', aspec_level: 7 });
  await s.refresh?.();
  assert.equal(s.sql.count.written, wrote);                             // nothing new, nothing written
  let [status, body] = await b.page('/user/HOMER.xml');
  assert.equal(status, 200);
  assert(body.includes('<comment>hi &amp; &lt;bye&gt;</comment>') && !body.includes('secret'));
  assert.deepEqual(attrs(body, 'profile'), [{ id: 'Homer', aspec_level: '7', bspec_level: '0' }]);
  assert.equal((await b.page('/user/nobody.xml'))[0], 404);
  assert.equal((await b.page('/user/..%2fx.xml'))[0], 404);
  assert.deepEqual(attrs(await h.ask('profile.getsimplefriendlist'), 'profile').map(p => p.id), ['Marge']);
  await h.ask('mail.send', { to: 'nobody', body: 'x' }, 404);
  await h.ask('mail.send', { to: 'marge', subject: 's', body: '<b> \u00e9' });
  assert.equal(dec(await b.told(1)), 'mail.');
  const [m] = attrs(await b.ask('mail.getlist', { mail_id: 0 }), 'gtmail');
  assert.deepEqual([m.from, m.to, m.body], ['Homer', 'Marge', '&lt;b&gt; \u00e9']);
  assert.equal(attrs(await b.ask('mail.getlist', { mail_id: m.mail_id }), 'gtmail').length, 0);
  await b.ask('mail.delete.to', { mail_id: m.mail_id });
  assert.equal(attrs(await b.ask('mail.getlist', { mail_id: 0 }), 'gtmail').length, 0);
  assert.equal(attrs(await h.ask('mail.getlist', { mail_id: 0 }), 'gtmail').length, 1);
  await c.ask('mail.send', { to: 'homer', body: 'grr' });                // blocked: not told, and not delivered
  assert.equal(attrs(await h.ask('mail.getlist', { mail_id: 0 }), 'gtmail').length, 1);
  await h.ask('itembox.send', { receiver: 'marge', type: 2, stats: 'car' });
  const [gift] = attrs(await b.ask('itembox.getidlist'), 'item');
  await h.ask('itembox.receive', { itembox_id: gift.id }, 404);
  assert.equal(attrs(await b.ask('itembox.receive', { itembox_id: gift.id }), 'item')[0].stats, 'car');
  await b.ask('itembox.receive', { itembox_id: gift.id }, 404);
  await h.ask('room.updatePrivateRoom', { stats: 'open', user_id: 'marge' });
  [, body] = await b.page('/private_room/homer.xml');
  const board = inner(body, 'bbs_board_id');
  assert.equal(inner(body, 'stats'), 'open');
  const ids = [];
  for (const w of ['c0', 'c1', 'c2']) ids.push(inner(await b.ask('bbs2.createComment', { board_id: board, thread_id: 0, comment: w }), 'result'));
  const said = async (cmd, more) => attrs(await h.ask(cmd, { board_id: board, thread_id: 0, ...more }), 'comment').map(x => x.comment);
  assert.deepEqual(await said('bbs2.getCommentList'), ['c0', 'c1', 'c2']);
  assert.deepEqual(await said('bbs2.getCommentListOlder', { comment_id: ids[1] }), ['c0']);
  assert.deepEqual(await said('bbs2.getCommentListNewer', { comment_id: ids[1] }), ['c2']);
  await h.ask('bbs2.deleteComment', { comment_id: ids[0] });             // on one's own board
  assert.deepEqual(await said('bbs2.getCommentList'), ['c1', 'c2']);
  const thread = inner(await h.ask('bbs2.createThread', { board_id: 5, title: 't', comment: 'first' }), 'result');
  assert.deepEqual(attrs(await b.ask('bbs2.getThreadList', { board_id: 5 }), 'thread').map(x => [x.thread_id, x.comment_count]), [[thread, '1']]);
  for (const [p, ms] of [[h, 90500], [b, 90000], [h, 91000]]) { await go(1000); await p.ask('ranking.update', { board_id: 77, score: ms }); }
  const ranks = xml => attrs(xml, 'ranking').map(x => [x.rank, x.user_id, x.score]);
  assert.deepEqual(ranks(await h.ask('ranking.getList', { board_id: 77, begin: 1, end: 10 })), [['1', 'Marge', '90000'], ['2', 'Homer', '90500']]);
  assert.deepEqual(ranks(await b.ask('ranking.calc2', { board_id: 77, user_id: 'homer' })), [['2', 'Homer', '90500']]);
  assert.equal(ranks(await h.ask('ranking.getListFriend', { board_id: 77 })).length, 2);
  assert.equal(inner(await h.ask('ranking.calcTemporary', { board_id: 77, score: 89999 }), 'result'), '1');
  await h.ask('ranking.update', { board_id: 77, score: 'fast' }, 403);
  await h.ask('raceumpire.putResult', { world_id: 'w', my_time: 5000 });
  assert.deepEqual(attrs(await b.ask('raceumpire.putResult', { world_id: 'w', my_time: 4000 }), 'raceumpire').map(x => [x.rank, x.user_no]), [['1', String(b.number)], ['2', String(h.number)]]);
  assert.equal(attrs(await h.ask('profile.getuserstatisticsall'), 'user_statistics')[0].user_count, '9');
  await h.ask('photo.upload', {}, 403);
  assert((await h.ask('__proto__')).includes('<result>0</result>'));
  assert((await h.ask('no.such')).includes('<result>0</result>'));
  assert.equal((await h.page('/event/us/event_8.xml'))[1].match(/<event>/g).length, 5);
  await h.ask('report.sendreport', { user_id: 'moe', comment: 'rude' });

  // the console's own rankings
  const rank = async (p, n) => new Reader(await p.ok(0x20, join(u32(5), u8(0), u64(n), blob(enc('!'))))).u32();
  assert.deepEqual([await rank(h, 100), await rank(b, 200), await rank(h, 50)], [1, 1, 2]);
  const top = new Reader(await h.ok(0x21, join(u32(5), u32(1), u16(10))));
  assert.deepEqual([top.u32(), top.u16(), top.u32(), top.name(), top.u64()], [2, 2, 1, 'Marge', 200]);

  // Quick Match: the game's own polling never gets here; everybody is told what is new
  const stand = async p => { const q = new Reader(await p.told(2)); const v = [dec(q.blob()), q.u16(), q.u16(), dec(q.rest())]; return { left: v[1], again: v[2], state: inner(v[3], 'state'), room: inner(v[3], 'room_id'), waits: attrs(v[3], 'user').map(x => x.user_id) }; };
  const event = { event_id: 800001, max_entry: 16, pdi_user_id: 'aG9tZXI=' };
  await h.ask('matching.enterGame', event);
  assert.deepEqual(await stand(h), { left: 30, again: 65535, state: 'matching', room: '0', waits: ['Homer'] });
  await go(100000);                                                         // alone, however long
  await b.ask('matching.enterGame', event);
  assert.deepEqual(await stand(b), { left: 30, again: 38, state: 'matching', room: '0', waits: ['Homer', 'Marge'] });
  assert.equal((await stand(h)).again, 30);
  await go(30000);
  assert.equal(inner(await h.ask('matching.joinGame', event), 'state'), 'create');
  assert.equal((await stand(b)).state, 'matching');
  const track = new Reader(await h.ok(0x10, newRoom(16))).u64();
  h.notes.length = 0;
  await h.ask('matching.createGame', { event_id: 800001, room_id: track });
  assert.deepEqual(await stand(b), { left: 0, again: 65535, state: 'join', room: String(track), waits: [] });
  await d.ask('matching.enterGame', event);
  assert.equal((await stand(d)).room, String(track));                   // open to more
  await h.ask('matching.setJoinable', { event_id: 800001, room_id: track, joinable: 0 });
  await c.ask('matching.enterGame', event);
  assert.equal((await stand(c)).state, 'matching');
  const f = await open('Ned', KEY(7), at(7));
  await f.ask('matching.enterGame', event);
  assert.equal((await stand(f)).state, 'matching');
  assert.deepEqual(attrs(await h.ask('matching.getLobbyStatus'), 'event')[0], { event_id: '800001', room_count: '1', user_count: '3' });
  await h.ask('matching.setJoinable', { event_id: 800001, room_id: track, joinable: 1 });
  assert.equal((await stand(f)).state, 'join');
  assert.equal(inner(await f.ask('matching.joinGame', event), 'state'), 'nohost');
  assert.equal(inner(await c.ask('matching.joinGame', event), 'state'), 'matching');   // Moe is not sent to who blocked him
  await c.ask('matching.leaveGame', event);
  f.close();
  // the one chosen to open the room never does
  await b.ask('matching.enterGame', { ...event, event_id: 2 });
  await go(1);
  await d.ask('matching.enterGame', { ...event, event_id: 2 });
  await go(30000);
  assert.equal(inner(await d.ask('matching.joinGame', { event_id: 2 }), 'state'), 'matching');
  await go(61000);
  assert.equal(inner(await d.ask('matching.joinGame', { event_id: 2 }), 'state'), 'matching');
  assert.equal(inner(await b.ask('matching.joinGame', { event_id: 2 }), 'state'), 'nohost');

  // limits: chat, then anything. They only need to hold while somebody keeps the object busy
  if (s.set) await s.set({ evict: false }); else s.evict = false;
  await d.ok(0x41, join(u64(1), blob(enc(''))));
  let refused = 0;
  for (let i = 0; i < 14; i++) refused += (await d.call(0x44, join(u64(1), u16(0), blob(enc('spam')))))[0] === ERROR;
  assert.equal(refused, 4);
  assert.deepEqual([(await d.call(0x41, new Uint8Array(3)))[0], (await d.call(0x77))[0]], [ERROR, ERROR]);
  await d.no(0x10, newRoom(16, { ext: 'x'.repeat(5000) }), 1);           // more than can be kept
  await d.ok(0x10, join(u8(64), u32(0), blob(new Uint8Array(4096)), blob(new Uint8Array(4096)), blob(new Uint8Array(1024))));    // as much as can
  const many = c => Array.from({ length: 120 }, (_, i) => `${c}${i}`.padEnd(16, 'x')).join();
  const most = async (n, name, ip) => {                                  // two whose every field is full still fit
    const p = await open(name, KEY(n), { ...at(ip), 'X-Slipstream-Friends': many('f'), 'X-Slipstream-Blocked': many('b'), 'X-Slipstream-Public': 'a'.repeat(128) });
    await p.ok(0x41, join(u64(3), blob(new Uint8Array(1024))));
    await p.ok(0x46, blob(new Uint8Array(1024)));
    await p.ok(0x49, blob(new Uint8Array(512)));
    await p.ok(0x4A, place(ip, 60000, '192.168.100.100'));
    return p;
  };
  const full = [];
  for (let i = 0; i < 16; i++) full.push(await most(9, `Full${i}`, 100 + i));
  const packed = (await full[0].ok(0x10, join(u8(16), u32(0), blob(new Uint8Array(4096)), blob(new Uint8Array(4096)), blob(new Uint8Array(1024)), enc('open sez')))).slice(0, 8);
  for (const p of full.slice(1)) await p.ok(0x12, join(packed, blob(new Uint8Array(1024)), enc('open sez')));
  for (const p of full) { assert.equal((await p.call(0x02))[0], OK); p.close(); }
  for (let i = 0; i < 140; i++) d.send(chunk(ROOMS, frame(0x02, u32(5000 + i))));
  await d.until(() => d.closed !== null ? true : undefined);
  assert.equal(d.closed, 1008);
  b.ws.send(new Uint8Array([0, 0, 0, 0, 9, 1]));                         // cut short
  await b.until(() => b.closed !== null ? true : undefined);
  assert.equal(b.closed, 1002);
  assert.equal((await h.call(0x02))[0], OK);
  const flat = [];
  for (let i = 0; i < 7; i++) flat.push(refusal(await open(`Extra${i}`, KEY(8), at(50))));
  assert.deepEqual(flat.map(f => f[0] === 0x81), [true, true, true, true, true, false, false]);        // names made from one address in a day

  const six = n => ({ 'CF-Connecting-IP': `2001:db8:0:7:${n}::1` });      // one home's addresses of the new kind
  const house = [];
  for (let i = 0; i < 6; i++) house.push(refusal(await open(`Six${i}`, KEY(8), six(i))));
  assert.deepEqual(house.map(f => f[0] === 0x81), [true, true, true, true, true, false]);
  assert.equal((await open('Six9', KEY(8), { 'CF-Connecting-IP': '2001:db8:0:8::1' })).hi[0], 0x81);
  if (s.set) await s.set({ evict: true }); else s.evict = true;           // nor does a pause start the count over
  assert.deepEqual(refusal(await open('Extra9', KEY(8), at(50))), [ERROR, 6]);

  // whoever runs it
  const admin = async what => (await fetch(`http://127.0.0.1:${s.port}/admin/${what}`, { headers: { ...s.headers, Authorization: 'Bearer correct horse battery' } })).json();
  assert.equal((await admin('reports'))[0].words, 'rude');
  assert.equal((await admin('unknown')).length > 0, true);
  await admin('ban?name=moe');
  await c.until(() => c.closed !== null ? true : undefined);
  assert.deepEqual(refusal(await open('Moe', KEY(4), at(3))), [ERROR, 6]);
  await admin('unban?name=moe');
  assert.equal((await open('Moe', KEY(4), at(3))).hi[0], 0x81);
  await admin('forget?name=Moe');
  assert.equal((await open('Moe', KEY(6), at(3))).hi[0], 0x81);

  await s.idle();
  assert.equal(s.count.faults, undefined);
  const { connects, messages } = s.count;
  s.close();
  return `${connects} connections, ${messages} messages in, ${s.count.wakes} times built, ${s.sql.count.written} rows written`;
}

/** Nobody says anything for a while: Cloudflare throws the object away, and the connections stay. */
async function pause() {
  const s = await host.start();
  const a = new Client(s.port, 'Homer', KEY(1), s.headers), b = new Client(s.port, 'Marge', KEY(2), s.headers);
  await Promise.all([a.hello(), b.hello()]);
  const room = (await a.ok(0x10, newRoom(4))).slice(0, 8);
  await b.ok(0x12, join(room, blob(enc('B'))));
  await a.hears(0xA1);
  await s.refresh();
  const { wakes } = s.count;
  await new Promise(ok => setTimeout(ok, 15000));
  a.ws.send(chunk(ROOMS, frame(0x02, u32(900))));                     // the first word after it
  await a.until(() => a.replies.get(900));
  assert.equal(new Reader(await b.ok(0x11, join(u16(0), u16(100)))).u16(), 1);
  await b.ok(0x17, join(room, u16(2), blob(enc('BB'))));
  await a.hears(0xA8);
  b.close();
  await a.hears(0xA2);
  await s.refresh();
  assert(s.count.wakes > wakes, 'it never slept');
  assert.equal(s.count.faults, undefined);
  s.close();
  return `built ${s.count.wakes} times, room and players still there`;
}

const runs = { 'kept running': () => everything(false), 'built anew each time': () => everything(true), ...(given < 0 ? {} : { 'after a real pause': pause }) };
let failed = 0;
for (const [name, r] of (await Promise.allSettled(Object.values(runs).map(f => f()))).map((r, i) => [Object.keys(runs)[i], r])) {
  if (r.status === 'rejected') { failed++; console.error(`${name}:`, r.reason); } else console.log(`${name}: ${r.value}`);
}
if (failed) { console.error(host.log?.().slice(-3000) ?? ''); process.exit(1); }
console.log('online_cloud: all passed');
process.exit(0);
