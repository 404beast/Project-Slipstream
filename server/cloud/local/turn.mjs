// A small STUN and TURN server (RFC 8489, RFC 8656), so that finding one's
// address and the relay can be tried without Cloudflare. UDP and IPv4 only,
// one user, no limits: for this PC, not for the internet.
import dgram from 'node:dgram';
import { createHash, createHmac, randomBytes } from 'node:crypto';

const COOKIE = 0x2112A442;
const A = { USERNAME: 0x06, INTEGRITY: 0x08, ERROR: 0x09, CHANNEL: 0x0C, LIFETIME: 0x0D, PEER: 0x12, DATA: 0x13, REALM: 0x14, NONCE: 0x15,
  RELAYED: 0x16, TRANSPORT: 0x19, MAPPED: 0x20 };

function attributes(m) {
  const out = new Map();
  for (let at = 20; at + 4 <= m.length;) {
    const type = m.readUInt16BE(at), n = m.readUInt16BE(at + 2);
    if (!out.has(type)) out.set(type, m.subarray(at + 4, at + 4 + n));
    if (type === A.INTEGRITY) { out.at = at; break; }
    at += 4 + (n + 3 & ~3);
  }
  return out;
}
const attr = (type, value) => {
  const b = Buffer.alloc(4 + (value.length + 3 & ~3));
  b.writeUInt16BE(type, 0); b.writeUInt16BE(value.length, 2); value.copy(b, 4);
  return b;
};
const xored = (ip, port) => {
  const b = Buffer.alloc(8), a = ip.split('.').map(Number), k = [0x21, 0x12, 0xA4, 0x42];
  b[1] = 1; b.writeUInt16BE(port ^ 0x2112, 2);
  a.forEach((x, i) => { b[4 + i] = x ^ k[i]; });
  return b;
};
const unxored = v => [[0x21, 0x12, 0xA4, 0x42].map((k, i) => v[4 + i] ^ k).join('.'), v.readUInt16BE(2) ^ 0x2112];
const u32 = n => { const b = Buffer.alloc(4); b.writeUInt32BE(n >>> 0); return b; };

function message(type, id, attrs, key) {
  const body = Buffer.concat(attrs), h = Buffer.alloc(20);
  h.writeUInt16BE(type, 0); h.writeUInt32BE(COOKIE, 4); id.copy(h, 8);
  h.writeUInt16BE(body.length + (key ? 24 : 0), 2);
  const m = Buffer.concat([h, body]);
  return key ? Buffer.concat([m, attr(A.INTEGRITY, createHmac('sha1', key).update(m).digest())]) : m;
}

/** seen: how the server says it sees a client, for playing routers: (ip, port) => [ip, port] */
export async function start({ port = 0, host = '127.0.0.1', user = 'local', secret = 'local', realm = 'slipstream', seen = (i, p) => [i, p],
  nonceLife = Infinity } = {}) {
  const key = createHash('md5').update(`${user}:${realm}:${secret}`).digest();
  const main = dgram.createSocket('udp4'), all = new Map();      // "ip:port" of a client -> its allocation
  const stats = { binding: 0, allocated: 0, relayedIn: 0, relayedOut: 0, refused: 0, stale: 0, dropped: 0 };
  let nonce = randomBytes(8).toString('hex'), used = 0;

  function toClient(a, ip, from, data) {
    if (!a.may.has(ip)) { stats.dropped++; return; }
    stats.relayedOut++;
    const n = a.channels.get(`${ip}:${from}`);
    if (n) {
      const h = Buffer.alloc(4);
      h.writeUInt16BE(n, 0); h.writeUInt16BE(data.length, 2);
      main.send(Buffer.concat([h, data]), a.port, a.ip);
    } else main.send(message(0x17, randomBytes(12), [attr(A.PEER, xored(ip, from)), attr(A.DATA, data)]), a.port, a.ip);
  }

  main.on('message', async (m, from) => {
    const me = `${from.address}:${from.port}`, a = all.get(me);
    if (m.length >= 4 && m[0] >= 0x40 && m[0] < 0x80) {        // channel data
      const peer = a?.numbers.get(m.readUInt16BE(0));
      if (!peer) return;
      stats.relayedIn++;
      a.socket.send(m.subarray(4, 4 + m.readUInt16BE(2)), peer[1], peer[0]);
      return;
    }
    if (m.length < 20 || m.readUInt32BE(4) !== COOKIE || m.readUInt16BE(2) + 20 !== m.length) return;
    const type = m.readUInt16BE(0), id = m.subarray(8, 20), t = attributes(m);
    const reply = (kind, attrs, k) => main.send(message(kind, id, attrs, k), from.port, from.address);
    const error = (code, more = []) => { stats.refused++; reply(type | 0x110, [attr(A.ERROR, Buffer.from([0, 0, Math.floor(code / 100), code % 100])), ...more]); };
    if (type === 0x01) { stats.binding++; reply(0x101, [attr(A.MAPPED, xored(...seen(from.address, from.port)))]); return; }
    if (type === 0x16) {        // Send indication
      const [ip, port] = unxored(t.get(A.PEER));
      if (a && a.may.has(ip)) { stats.relayedIn++; a.socket.send(t.get(A.DATA), port, ip); } else stats.dropped++;
      return;
    }
    const challenge = () => [attr(A.REALM, Buffer.from(realm)), attr(A.NONCE, Buffer.from(nonce))];
    if (!t.has(A.INTEGRITY)) { error(401, challenge()); return; }
    const signed = Buffer.from(m.subarray(0, t.at));
    signed.writeUInt16BE(t.at - 20 + 24, 2);
    if (t.get(A.USERNAME)?.toString() !== user || !createHmac('sha1', key).update(signed).digest().equals(t.get(A.INTEGRITY))) { error(401, challenge()); return; }
    if (t.get(A.NONCE)?.toString() !== nonce || ++used > nonceLife) {
      if (used > nonceLife) { nonce = randomBytes(8).toString('hex'); used = 0; }
      stats.stale++;
      error(438, challenge());
      return;
    }
    if (type === 0x03) {        // Allocate
      if (a) { error(437); return; }
      if (t.get(A.TRANSPORT)?.[0] !== 17) { error(442); return; }
      const socket = dgram.createSocket('udp4'), made = { ip: from.address, port: from.port, socket, may: new Set(), channels: new Map(), numbers: new Map() };
      all.set(me, made);
      socket.on('message', (d, peer) => toClient(made, peer.address, peer.port, d));
      socket.on('error', () => {});
      await new Promise(ok => socket.bind(0, host, ok));
      stats.allocated++;
      reply(0x103, [attr(A.RELAYED, xored(host, socket.address().port)), attr(A.MAPPED, xored(...seen(from.address, from.port))), attr(A.LIFETIME, u32(600))], key);
    } else if (!a) error(437);
    else if (type === 0x04) {   // Refresh
      const life = t.has(A.LIFETIME) ? t.get(A.LIFETIME).readUInt32BE(0) : 600;
      if (!life) { a.socket.close(); all.delete(me); }
      reply(0x104, [attr(A.LIFETIME, u32(life))], key);
    } else if (type === 0x08) { a.may.add(unxored(t.get(A.PEER))[0]); reply(0x108, [], key); }
    else if (type === 0x09) {   // ChannelBind
      const n = t.get(A.CHANNEL).readUInt16BE(0), [ip, port] = unxored(t.get(A.PEER)), had = a.numbers.get(n);
      if (n < 0x4000 || n > 0x4FFF || (had && had.join(':') !== `${ip}:${port}`) || (a.channels.get(`${ip}:${port}`) ?? n) !== n) { error(400); return; }
      a.may.add(ip); a.numbers.set(n, [ip, port]); a.channels.set(`${ip}:${port}`, n);
      reply(0x109, [], key);
    } else error(400);
  });
  main.on('error', () => {});
  await new Promise(ok => main.bind(port, host, ok));
  return { port: main.address().port, stats, allocations: all, close() { for (const a of all.values()) a.socket.close(); main.close(); } };
}
