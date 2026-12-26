// The server's half of a WebSocket (RFC 6455) on a socket of Node's http
// server, with the parts of Cloudflare's own that hub.js uses. For local.mjs only.
import { createHash } from 'node:crypto';
import { serialize, deserialize } from 'node:v8';

export const MAX_ATTACHMENT = 16384;     // what Cloudflare keeps with a connection

export class Socket {
  constructor(request, socket, head, on) {
    Object.assign(this, { socket, on, held: head, parts: [], kind: 0, attachment: null, over: false, sent: 0, received: 0 });
    const accept = createHash('sha1').update(request.headers['sec-websocket-key'] + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest('base64');
    socket.write(`HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ${accept}\r\n\r\n`);
    socket.setNoDelay(true);
    socket.on('data', d => { this.held = Buffer.concat([this.held, d]); this.read(); });
    socket.on('error', () => {});
    socket.on('close', () => this.end(1006));
    setImmediate(() => this.read());
  }
  serializeAttachment(v) {
    const b = serialize(v);
    if (b.length > MAX_ATTACHMENT) throw new Error(`attachment of ${b.length} bytes`);
    this.attachment = b;
  }
  deserializeAttachment() { return this.attachment && plain(deserialize(this.attachment)); }

  frame(op, data) {
    const n = data.length, h = n < 126 ? Buffer.from([0x80 | op, n]) : n < 65536 ? Buffer.from([0x80 | op, 126, n >> 8, n & 255]) : Buffer.alloc(10);
    if (n >= 65536) { h[0] = 0x80 | op; h[1] = 127; h.writeBigUInt64BE(BigInt(n), 2); }
    if (this.socket.writable) this.socket.write(Buffer.concat([h, data]));
  }
  send(data) {
    if (this.over) throw new Error('closed');
    this.sent++;
    this.frame(typeof data === 'string' ? 1 : 2, Buffer.from(data));
  }
  close(code = 1000, why = '') {
    if (this.over) return;
    this.over = true;
    this.frame(8, Buffer.concat([Buffer.from([code >> 8, code & 255]), Buffer.from(why)]));
    this.socket.end();
  }
  end(code) { if (!this.ended) { this.ended = this.over = true; this.on.close(this, code); } }

  read() {
    for (;;) {
      const b = this.held;
      if (b.length < 2) return;
      let n = b[1] & 127, at = 2;
      if (n === 126) { if (b.length < 4) return; n = b.readUInt16BE(2); at = 4; }
      else if (n === 127) { if (b.length < 10) return; n = Number(b.readBigUInt64BE(2)); at = 10; }
      if (!(b[1] & 128) || n > 33 << 20) { this.socket.destroy(); return; }     // a client masks what it sends
      if (b.length < at + 4 + n) return;
      const mask = b.subarray(at, at + 4), data = Buffer.from(b.subarray(at + 4, at + 4 + n));
      for (let i = 0; i < n; i++) data[i] ^= mask[i & 3];
      this.held = b.subarray(at + 4 + n);
      const op = b[0] & 15;
      if (op === 8) { this.over = true; this.frame(8, data.subarray(0, 2)); this.socket.end(); return; }
      if (op === 9) { this.frame(10, data); continue; }
      if (op === 10) { this.pongs = (this.pongs || 0) + 1; continue; }
      if (op) this.kind = op;
      this.parts.push(data);
      if (b[0] & 128) {
        const all = Buffer.concat(this.parts);
        this.parts = [];
        this.received++;
        this.on.message(this, this.kind === 1 ? all.toString() : all.buffer.slice(all.byteOffset, all.byteOffset + all.length));
      }
    }
  }
}

/** v8 gives Buffers' bytes back as Uint8Arrays that share memory; hub.js wants its own. */
function plain(v) {
  if (v instanceof Uint8Array) return new Uint8Array(v);
  if (Array.isArray(v)) return v.map(plain);
  if (v && typeof v === 'object') return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, plain(x)]));
  return v;
}
