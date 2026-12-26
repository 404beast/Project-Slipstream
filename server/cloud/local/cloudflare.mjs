// The service in Cloudflare's own runtime (workerd), on this PC: what local.mjs
// stands in for, for the tests. Nothing is published and no account is used.
//
//     node scripts/test/online_cloud.mjs --cloudflare FOLDER
//
// FOLDER is one where `npm install wrangler` was done.
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync } from 'node:fs';
import net from 'node:net';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import * as turn from './turn.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const freePort = () => new Promise(ok => { const s = net.createServer().listen(0, '127.0.0.1', () => { const { port } = s.address(); s.close(() => ok(port)); }); });

export async function runtime(folder) {
  const program = path.join(path.resolve(folder), 'node_modules/wrangler/bin/wrangler.js');
  if (!existsSync(program)) throw new Error(`no wrangler in ${folder}`);
  const port = await freePort(), inspector = await freePort(), kept = mkdtempSync(path.join(tmpdir(), 'slipstream-workerd-'));
  const p = spawn(process.execPath, [program, 'dev', path.join(HERE, 'cloudflare_entry.js'), '--config', path.join(HERE, '../wrangler.toml'), '--local', '--ip', '127.0.0.1',
    '--port', String(port), '--inspector-port', String(inspector), '--persist-to', kept], { cwd: kept, stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, WRANGLER_SEND_METRICS: 'false', WRANGLER_HIDE_BANNER: 'true', CLOUDFLARE_CF_FETCH_ENABLED: 'false', WRANGLER_LOG_PATH: path.join(kept, 'logs') } });
  let said = '', hubs = 0;
  for (const s of [p.stdout, p.stderr]) s.on('data', d => { said += d; });
  const stop = () => {
    if (p.exitCode === null) process.platform === 'win32' ? spawnSync('taskkill', ['/T', '/F', '/PID', String(p.pid)]) : p.kill();
    try { rmSync(kept, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); } catch { /* the system clears its temporary folder */ }
  };
  for (const end = Date.now() + 40000; ;) {
    if (await fetch(`http://127.0.0.1:${port}/`).then(r => r.ok, () => false)) break;
    if (p.exitCode !== null || Date.now() > end) { stop(); throw new Error(`wrangler did not start:\n${said}`); }
    await new Promise(ok => setTimeout(ok, 200));
  }
  return {
    stop, log: () => said,
    /** Like start() of local.mjs. What it counts is only there after refresh(). */
    async start({ evict = false, clock, env = {}, relay = {} } = {}) {
      const hub = `h${++hubs}`, headers = { 'X-Test-Hub': hub }, stand = await turn.start({ host: '127.0.0.1', ...relay });
      const s = { port, test: hub, headers, stand, count: {}, sql: { count: {} }, close: () => stand.close() };
      const ask = async (what, body) => {
        const r = await fetch(`http://127.0.0.1:${port}/test/${what}`, { method: 'POST', headers, body: JSON.stringify(body ?? {}) });
        if (!r.ok) throw new Error(`/test/${what}: ${r.status} ${await r.text()}`);
        const t = await r.json();
        s.count = { connects: t.connects, messages: t.messages, wakes: t.built, faults: t.faults || undefined };
        Object.assign(s.sql.count, { read: t.read, written: t.written });
      };
      s.refresh = s.idle = () => ask('stats');
      s.set = what => ask('set', what);
      await s.set({ evict, now: clock?.() ?? 0, env: { STUN: `127.0.0.1:${stand.port}`, TURN_LOCAL: `127.0.0.1:${stand.port} local local`, ...env } });
      return s;
    },
  };
}
