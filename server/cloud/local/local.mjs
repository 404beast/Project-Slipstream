// The Cloudflare service on this PC, without Cloudflare: for trying it out and
// for the tests. Needs Node 22.13 or newer and nothing else.
//
//     node server/cloud/local/local.mjs [--port 8787] [--data FILE] [--trace]
//
// then server = "http://127.0.0.1:8787" under [online]. It runs src/worker.js
// as it is, on a stand-in for what Cloudflare gives it, and counts what
// Cloudflare would. It also brings a STUN and TURN server (turn.mjs).
import http from 'node:http';
import { DatabaseSync } from 'node:sqlite';
import { fileURLToPath } from 'node:url';
import worker, { SlipstreamHub } from '../src/worker.js';
import { frames, chunks, ROOMS, WEB, Reader, text } from '../src/wire.js';
import { Socket } from './websocket.mjs';
import * as turn from './turn.mjs';

/** Cloudflare's `sql.exec`, on node:sqlite. */
class Sql {
  constructor(file) { this.db = new DatabaseSync(file); this.count = { read: 0, statements: 0, written: 0 }; }
  exec(q, ...values) {
    if (values.length > 100) throw new Error('Cloudflare binds at most 100 values');
    if (!values.length && /;\s*\S/.test(q)) { this.db.exec(q); return { toArray: () => [] }; }
    const s = this.db.prepare(q);
    this.count.statements++;
    let rows = [];
    if (s.columns().length) { rows = s.all(...values); this.count.read += rows.length; }
    if (!/^\s*(SELECT|CREATE)/i.test(q)) this.count.written += s.columns().length ? rows.length : Number(s.run(...values).changes);
    return { toArray: () => rows.map(r => ({ ...r })) };
  }
}

/** evict: build the object anew before every message, as after a pause; what isn't kept with the connections is then gone. */
export async function start({ port = 8787, host = '127.0.0.1', file = ':memory:', env = {}, trace = false, evict = false, clock, relay = {} } = {}) {
  const sockets = new Set(), sql = new Sql(file), count = { connects: 0, messages: 0, bytesIn: 0, bytesOut: 0, wakes: 0, kinds: {} };
  // In no order to rely on: Cloudflare's runtime was seen to give the newest first.
  const ctx = { storage: { sql }, getWebSockets: () => [...sockets].reverse(), acceptWebSocket: () => {} };
  const stand = relay && await turn.start({ host, ...relay });
  env = { STUN: stand ? `${host}:${stand.port}` : undefined, TURN_LOCAL: stand ? `${host}:${stand.port} local local` : undefined, ...env };
  let object, line = Promise.resolve();
  const live = () => {
    if (!object || evict) { object = new SlipstreamHub(ctx, env); if (clock) object.hub.clock = clock; count.wakes++; }
    return object;
  };
  // One thing at a time, as in a Durable Object.
  const turnFor = run => (line = line.then(run).catch(e => { console.error(e); count.faults = (count.faults || 0) + 1; }));
  const kind = data => {
    const names = [];
    try {
      for (const [c, part] of chunks(new Uint8Array(data))) {
        if (c === ROOMS) for (const [t] of frames(part)) names.push(`0x${t.toString(16)}`);
        else if (c === WEB) { const r = new Reader(part); r.u32(); names.push(`${text(r.blob())} ${/<command>([^<]*)/.exec(new TextDecoder().decode(r.rest()))?.[1] || ''}`.trim()); }
      }
    } catch { names.push('broken'); }
    return names;
  };
  const on = {
    message: (ws, data) => turnFor(async () => {
      count.messages++;
      count.bytesIn += data.byteLength ?? data.length;
      const names = kind(data);
      for (const n of names) count.kinds[n] = (count.kinds[n] || 0) + 1;
      if (trace) console.log(new Date().toTimeString().slice(0, 8), `message ${count.messages}`, ws.name, names.join(', '));
      await live().webSocketMessage(ws, data);
    }),
    // On Cloudflare the connection may already be missing from getWebSockets when this comes.
    close: (ws, code) => turnFor(async () => { sockets.delete(ws); if (trace) console.log(ws.name, 'left', code); await live().webSocketClose(ws, code); }),
  };
  const headers = q => ({ get: k => { const v = q.headers[k.toLowerCase()]; return v === undefined ? null : String(v); } });

  const server = http.createServer(async (q, res) => {
    env.HUB = { idFromName: n => n, get: () => ({ fetch: r => live().fetch(r) }) };
    const r = await worker.fetch({ url: `http://${q.headers.host}${q.url}`, headers: headers(q) }, env);
    res.writeHead(r.status, Object.fromEntries(r.headers));
    res.end(Buffer.from(await r.arrayBuffer()));
  });
  server.on('upgrade', async (q, socket, head) => {
    let hub = false;
    env.HUB = { idFromName: n => n, get: () => ({ fetch: () => { hub = true; return { status: 101 }; } }) };
    const r = await worker.fetch({ url: `http://${q.headers.host}${q.url}`, headers: headers(q) }, env);
    if (!hub) { socket.end(`HTTP/1.1 ${r.status} No\r\nContent-Length: 0\r\nConnection: close\r\n\r\n`); return; }
    turnFor(async () => {
      count.connects++;
      const h = headers(q), ws = new Socket(q, socket, head, on);
      ws.name = h.get('X-Slipstream-Name');
      const { hub } = live();
      sockets.add(ws);
      if (trace) console.log(new Date().toTimeString().slice(0, 8), ws.name, 'connects');
      hub.enter(ws, { name: ws.name, key: h.get('X-Slipstream-Key'), addr: h.get('CF-Connecting-IP') || socket.remoteAddress.replace('::ffff:', ''),
        friends: h.get('X-Slipstream-Friends'), blocked: h.get('X-Slipstream-Blocked'),
        pair: h.get('X-Slipstream-Pair') === '1' });
    });
  });
  await new Promise((ok, bad) => { server.once('error', bad); server.listen(port, host, ok); });
  return { set evict(v) { evict = v; }, port: server.address().port, count, sql, sockets, stand, get hub() { return live().hub; }, idle: () => line,
    close() { for (const s of sockets) s.socket.destroy(); server.close(); server.closeAllConnections(); stand?.close(); } };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const arg = (n, other) => { const i = process.argv.indexOf(`--${n}`); return i < 0 ? other : process.argv[i + 1]; };
  const s = await start({ port: Number(arg('port', 8787)), file: arg('data', ':memory:'), trace: process.argv.includes('--trace'), env: { ADMIN_KEY: arg('admin', '') } });
  console.log(`Slipstream on http://127.0.0.1:${s.port}  (this PC only; Ctrl+C ends it)`);
  const says = () => console.log(`\n${s.count.connects} connections and ${s.count.messages} messages came in: Cloudflare would count ` +
    `${(2 * s.count.connects + s.count.messages / 20).toFixed(1)} requests; ${s.sql.count.written} rows written.\n`, s.count.kinds, s.stand.stats);
  process.on('SIGINT', () => { says(); process.exit(); });
  if (process.argv.includes('--trace')) { let last = 0; setInterval(() => { if (last !== s.count.messages) { last = s.count.messages; says(); } }, 60000); }
}
