// For the tests only, never published: src/worker.js as it is, in Cloudflare's
// own runtime, with counters around it. Started by cloudflare.mjs.
//
// Each test gets an object of its own, named by the header X-Test-Hub or by the
// end of a player's name (Homer_h3), so that many run at once in one process.
import worker, { SlipstreamHub as Service } from '../src/worker.js';
import { Hub } from '../src/hub.js';

const tests = new Map();        // outlives an object that is put to sleep, as a Durable Object's own fields don't
const about = name => tests.get(name) ?? tests.set(name, { env: {}, evict: false, now: 0, connects: 0, messages: 0, faults: 0, built: 0, cursors: [], read: 0, written: 0 }).get(name);
const hubOf = r => r.headers.get('X-Test-Hub') || /_(h\d+)$/.exec(r.headers.get('X-Slipstream-Name') || '')?.[1] || 'main';

export default {
  fetch(request, env) {
    const id = env.HUB.idFromName(hubOf(request)), stub = env.HUB.get(id);
    if (new URL(request.url).pathname.startsWith('/test/')) return stub.fetch(request);
    return worker.fetch(request, { ...env, ...about(hubOf(request)).env, HUB: { idFromName: () => id, get: () => stub } });
  },
};

export class SlipstreamHub extends Service {
  constructor(ctx, env) {
    const t = about(ctx.id.name), sql = ctx.storage.sql;
    const seen = {
      storage: { sql: { exec: (...a) => { const c = sql.exec(...a); t.cursors.push(c); return c; } } },
      getWebSockets: () => ctx.getWebSockets(), acceptWebSocket: ws => { t.connects++; ctx.acceptWebSocket(ws); },
    };
    super(seen, { ...env, ...t.env });
    Object.assign(this, { t, seen, given: env });
    this.dress();
    t.built++;
  }
  dress() { if (this.t.now) this.hub.clock = () => this.t.now; }
  rebuild() { this.t.built++; this.hub = new Hub(this.seen, { ...this.given, ...this.t.env }); this.dress(); }
  add() { for (const c of this.t.cursors.splice(0)) { this.t.read += c.rowsRead; this.t.written += c.rowsWritten; } }

  async fetch(request) {
    const { pathname } = new URL(request.url), { t } = this;
    if (pathname === '/test/set') { Object.assign(t, await request.json()); this.rebuild(); }
    if (pathname.startsWith('/test/')) { this.add(); const { cursors, env, ...rest } = t; return Response.json(rest); }
    if (t.evict) this.rebuild();
    return super.fetch(request);
  }
  async guard(run) {
    if (this.t.evict) this.rebuild();
    try { await run(); } catch (e) { this.t.faults++; console.error(e.stack); throw e; }
    this.add();
  }
  webSocketMessage(ws, data) { this.t.messages++; return this.guard(() => super.webSocketMessage(ws, data)); }
  webSocketClose(ws, code) { return this.guard(() => super.webSocketClose(ws, code)); }
}
