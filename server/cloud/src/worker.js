// Slipstream's online service on Cloudflare: the way in. See ../README.md.
//
// A player's PC opens one WebSocket and keeps it. That is one request here and
// one to the Durable Object; all that follows are messages on it. Anything that
// can't be a player is turned away here, before it costs a second request.
import { Hub } from './hub.js';

const NAME = /^[A-Za-z][A-Za-z0-9_-]{2,15}$/, KEY = /^[0-9a-f]{64}$/;

async function isAdmin(request, env) {
  const said = (request.headers.get('Authorization') || '').replace(/^Bearer /, '');
  if (!env.ADMIN_KEY || env.ADMIN_KEY.length < 16) return false;
  const [a, b] = await Promise.all([said, env.ADMIN_KEY].map(s => crypto.subtle.digest('SHA-256', new TextEncoder().encode(s))));
  const x = new Uint8Array(a), y = new Uint8Array(b);     // hashes, so how long it takes says nothing
  return x.reduce((d, v, i) => d | (v ^ y[i]), 0) === 0;
}

export default {
  async fetch(request, env) {
    const path = new URL(request.url).pathname, h = request.headers;
    if (path === '/play') {
      if ((h.get('Upgrade') || '').toLowerCase() !== 'websocket') return new Response('a WebSocket, please\n', { status: 426 });
      if (h.get('X-Slipstream-Version') !== '1') return new Response('another version\n', { status: 409 });
      if (!NAME.test(h.get('X-Slipstream-Name') || '') || !KEY.test(h.get('X-Slipstream-Key') || '')) return new Response('who?\n', { status: 400 });
    } else if (!path.startsWith('/admin/') || !await isAdmin(request, env)) return new Response('Slipstream\n', { status: path === '/' ? 200 : 404 });
    // One object for everybody: they all see the same rooms, and nothing is asked twice.
    return env.HUB.get(env.HUB.idFromName('main')).fetch(request);
  },
};

/** The Durable Object. Hibernation: while nobody says anything it is not running, and costs nothing, with every
 *  connection still open. */
export class SlipstreamHub {
  constructor(ctx, env) { this.ctx = ctx; this.hub = new Hub(ctx, env); }

  async fetch(request) {
    const url = new URL(request.url), h = request.headers;
    if (url.pathname.startsWith('/admin/')) return Response.json(this.hub.admin(url.pathname.slice(7), url.searchParams.get('name')));
    const [client, server] = Object.values(new WebSocketPair());
    this.ctx.acceptWebSocket(server);
    this.hub.enter(server, { name: h.get('X-Slipstream-Name'), key: h.get('X-Slipstream-Key'), addr: h.get('CF-Connecting-IP') || '',
      friends: h.get('X-Slipstream-Friends'), blocked: h.get('X-Slipstream-Blocked'),
      pair: h.get('X-Slipstream-Pair') === '1' });
    return new Response(null, { status: 101, webSocket: client });
  }

  async webSocketMessage(ws, data) { await this.hub.message(ws, data); }
  async webSocketClose(ws, code) { this.hub.closed(ws); try { ws.close(code === 1005 || code === 1006 ? 1000 : code); } catch { /* closed already */ } }
  async webSocketError(ws) { this.hub.closed(ws); }
}
