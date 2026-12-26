// The bytes on the line: big-endian fields, the room protocol's frames
// (type u8 | length u16 | body, as in the runtime's libs/network/psnr/psnr.h)
// and the chunks a WebSocket message is made of: channel u8 | length u32 | data.
// One message carries as many chunks as were waiting, because a message is
// what Cloudflare counts, not its size.
export const ROOMS = 0;         // room frames, one or more
export const WEB = 1;           // id u32 | path blob | body  ->  id u32 | status u16 | body
export const NOTE = 2;          // to the game's PC: kind u8 | ...
export const NOTE_STALE = 1;    //   word: forget what is kept of these answers
export const NOTE_MATCH = 2;    //   event blob | turn u8 | seconds left i16 | answer

export class Refused extends Error {
  constructor(code) { super(`refused ${code}`); this.code = code; }
}
export const E = { BAD_REQUEST: 1, NOT_FOUND: 2, ROOM_FULL: 3, NOT_OWNER: 4, NOT_IN_ROOM: 5, LIMIT: 6,
  NO_HELLO: 7, NAME_TAKEN: 8, NO_RELAY: 9, BAD_PASSWORD: 10 };

const ascii = new TextEncoder();
const latin = new TextDecoder('latin1');

export class Reader {
  constructor(bytes) { this.d = bytes; this.p = 0; }
  take(n) {
    if (this.p + n > this.d.length) throw new Refused(E.BAD_REQUEST);
    return this.d.slice(this.p, this.p += n);
  }
  num(n) { let v = 0; for (const b of this.take(n)) v = v * 256 + b; return v; }   // above 2^53 it matches nothing here
  u8() { return this.num(1); }
  u16() { return this.num(2); }
  u32() { return this.num(4); }
  u64() { return this.num(8); }
  blob(most = 65535) {
    const b = this.take(this.u16());
    if (b.length > most) throw new Refused(E.BAD_REQUEST);
    return b;
  }
  name() { return text(this.take(16)); }
  left() { return this.d.length - this.p; }
  rest() { return this.take(this.left()); }
}

export function text(bytes) {
  const end = bytes.indexOf(0);
  return latin.decode(end < 0 ? bytes : bytes.subarray(0, end));
}

function big(n, size) {
  const b = new Uint8Array(size);
  for (let i = size - 1; i >= 0; i--) { b[i] = n % 256; n = Math.floor(n / 256); }
  return b;
}
export const u8 = n => Uint8Array.of(n);
export const u16 = n => big(n, 2);
export const u32 = n => big(n, 4);
export const u64 = n => big(n, 8);
export const blob = b => join(u16(b.length), b);
export function name16(s) { const b = new Uint8Array(16); b.set(ascii.encode(s).subarray(0, 16)); return b; }
export const ip4 = s => Uint8Array.from((s || '0.0.0.0').split('.').map(Number));

export function join(...parts) {
  const all = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) { all.set(p, at); at += p.length; }
  return all;
}
export const frame = (type, body) => join(u8(type), u16(body.length), body);
export const chunk = (channel, data) => join(u8(channel), u32(data.length), data);

export function* chunks(bytes) {
  const r = new Reader(bytes);
  while (r.left()) { const channel = r.u8(); yield [channel, r.take(r.u32())]; }
}
export function* frames(bytes) {
  const r = new Reader(bytes);
  while (r.left()) { const type = r.u8(); yield [type, r.take(r.u16())]; }
}
