// The game's side of the Cloudflare service, without the game.
//
//     node --no-warnings scripts/test/online_cloud_client.mjs [--runtime ../ps3recomp-slipstream] [--keep FOLDER]
//
// Builds the runtime's test_np_cloud.c with clang and runs it against the service of server/cloud and a relay, both in
// this process and on this PC only: two players in a room, for every way they can reach each other, at the same time.
import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import * as local from '../../server/cloud/local/local.mjs';
import { runtime as cloudflare } from '../../server/cloud/local/cloudflare.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const arg = (n, other) => { const i = process.argv.indexOf(`--${n}`); return i < 0 ? other : process.argv[i + 1]; };
const runtime = path.resolve(arg('runtime', path.join(ROOT, '../ps3recomp-slipstream')));
const clang = existsSync('C:/Program Files/LLVM/bin/clang.exe') ? 'C:/Program Files/LLVM/bin/clang.exe' : 'clang';
const folder = arg('keep') || mkdtempSync(path.join(tmpdir(), 'slipstream-cloud-'));
const exe = path.join(folder, 'test_np_cloud.exe'), before = path.join(folder, 'test_np_cloud_before.exe'), net = path.join(runtime, 'libs/network');

// The second as the game was before players' packets were encrypted: the two still meet.
for (const [to, ...more] of [[exe], [before, '-DNP_SEAL_NONE']]) execFileSync(clang, [...more, '-std=gnu17', '-g', '-O1', '-fsanitize=undefined', '-fsanitize-trap=undefined', '-w', '-D_CRT_SECURE_NO_WARNINGS',
  '-I', path.join(runtime, 'include'), '-o', to, path.join(net, 'tests/test_np_cloud.c'),
  ...['np_psnr.c', 'np_cloud.c', 'np_path.c', 'np_seal.c', 'np_stream.c', 'np_stun.c', 'net_guard.c', 'psnr/psnr.c'].map(f => path.join(net, f)), '-lws2_32'], { stdio: 'inherit' });

// --cloudflare FOLDER: against Cloudflare's own runtime, from an `npm install wrangler` in FOLDER.
const host = arg('cloudflare') ? await cloudflare(arg('cloudflare')) : local, start = host.start;
process.on('exit', () => host.stop?.());
const running = new Set();
function player(service, args, env, key) {
  if (service.test && args[1]) args[1] += `_${service.test}`;          // which object it talks to
  const p = spawn(env.BEFORE ? before : exe, args, { env: { ...process.env, PS3_NET_ONLINE: '1', PSNR_SERVER: `http://127.0.0.1:${service.port}`, PS3_NP_PLAYER_KEY: key.repeat(64), ...env } });
  running.add(p);
  p.text = '';
  p.stdout.on('data', d => { p.text += d; });
  p.stderr.on('data', d => { p.text += d; });
  p.done = new Promise(ok => p.on('exit', code => { running.delete(p); ok(code); }));
  p.says = async what => {
    for (let i = 0; i < 600; i++) { const m = what.exec(p.text); if (m) return m[1]; if (p.exitCode !== null) break; await new Promise(ok => setTimeout(ok, 50)); }
    throw new Error(`${args.join(' ')} never said ${what}:\n${p.text}`);
  };
  return p;
}

let ports = 41000 + process.pid % 500 * 20;
async function meet(name, { host = {}, guest = {}, options = {}, swap = false }, check) {
  if (!host.BEFORE && !guest.BEFORE) { host = { ...host, TEST_SEALED: '1' }; guest = { ...guest, TEST_SEALED: '1' }; }
  const s = await start({ port: 0, ...options }), pa = ports++, pb = ports++;
  try {
    // The one with the lower number asks for the relay: let either be the host.
    const early = swap ? player(s, ['web', 'early', String(ports++)], {}, '9') : null;
    if (early) await early.done;
    const h = player(s, ['host', 'homer', String(pa)], host, 'a'), room = await h.says(/ROOM (\d+)/);
    const g = player(s, ['guest', 'bart', String(pb), room], guest, 'b');
    const [ch, cg] = await Promise.all([h.done, g.done]);
    assert(ch === 0 && cg === 0 && /DONE/.test(h.text) && /DONE/.test(g.text), `${name}: ${ch} ${cg}\n--- host\n${h.text}\n--- guest\n${g.text}`);
    await new Promise(ok => setTimeout(ok, 100));
    await s.refresh?.();
    assert(!s.count.faults, `${name}: the service had errors`);
    const from = p => /FROM (.*)/.exec(p.text)[1].split(/\s+/).map(Number);
    const old = host.BEFORE || guest.BEFORE;
    for (const p of [h, g]) assert.match(p.text, old ? /player \d+: .*, not encrypted/ : /player \d+: .*, encrypted/);
    check({ s, h, g, pa, pb, hostSaw: from(h), guestSaw: from(g) });
    console.log(`${name.padEnd(34)} ${/REACHED.*/.exec(g.text)[0].trim()}; ${/STREAM.*/.exec(g.text)[0].trim()}; ` +
      `${s.count.messages} messages; ${s.stand.stats.relayedIn + s.stand.stats.relayedOut} packets relayed ${process.argv.includes("--kinds") ? JSON.stringify(s.count.kinds) : ""}`);
  } finally { s.close(); }
}
const direct = ({ s, pa, pb, hostSaw, guestSaw }) => {
  assert(guestSaw.includes(pa) && hostSaw.includes(pb));
  assert.equal(s.stand.stats.allocated, 0);
  assert(s.count.messages <= 9, `${s.count.messages} messages: ${JSON.stringify(s.count.kinds)}`);
};
const relayed = ({ s }) => { assert(s.stand.stats.relayedIn > 50 && s.stand.stats.relayedOut > 50); };
let limit;
try {
  assert.match(execFileSync(exe, ['hash']).toString(), /DONE/);
  limit = setTimeout(() => { console.error('it takes too long'); for (const p of running) { console.error(p.text); p.kill(); } process.exit(1); }, 100000);
  const web = async () => {
    const s = await start({ port: 0 });
    const p = player(s, ['web', 'marge', String(ports++)], {}, 'c');
    assert.equal(await p.done, 0, p.text);
    await s.refresh?.();
    console.log(`web side: ${/WEB (.*)/.exec(p.text)[1].trim()} in ${s.count.messages} messages; Quick Match counted down to ${/LEFT (.*)/.exec(p.text)[1].trim()} s`);
    s.close();
  };
  const all = await Promise.allSettled([
    web(),
    meet('direct', {}, direct),
    meet('an older host', { host: { BEFORE: '1' } }, direct),
    meet('an older guest', { guest: { BEFORE: '1' } }, direct),
    meet('direct, one packet in five lost', { host: { TEST_LOSS: '20' }, guest: { TEST_LOSS: '20' } }, ({ s }) => assert.equal(s.count.messages <= 12, true)),
    meet('the host hides', { host: { PS3_NET_HIDE: '1' } }, r => { relayed(r); assert(!r.guestSaw.includes(r.pa), 'the guest saw where the host is'); }),
    meet('the guest hides', { guest: { PS3_NET_HIDE: '1' } }, r => { relayed(r); assert(!r.hostSaw.includes(r.pb), 'the host saw where the guest is'); }),
    meet('both hide', { host: { PS3_NET_HIDE: '1' }, guest: { PS3_NET_HIDE: '1' } }, r => { relayed(r); assert(!r.guestSaw.includes(r.pa) && !r.hostSaw.includes(r.pb)); }),
    meet('no direct way', { host: { PS3_NET_RELAY: '2' }, guest: { PS3_NET_RELAY: '2' } }, relayed),
    meet('no direct way, with loss', { host: { PS3_NET_RELAY: '2', TEST_LOSS: '10' }, guest: { PS3_NET_RELAY: '2', TEST_LOSS: '10' } }, relayed),
    meet('the relay changes its nonce', { host: { PS3_NET_RELAY: '1' }, options: { relay: { nonceLife: 1 } } }, relayed),
    meet('no address service', { options: { env: { STUN: '127.0.0.1:9' } } }, direct),
  ]);
  const bad = all.filter(r => r.status === 'rejected');
  for (const r of bad) console.error(r.reason.message);
  assert(!bad.length, `${bad.length} of ${all.length} failed`);
  console.log('online_cloud_client: all passed');
} finally {
  clearTimeout(limit);
  for (const p of running) p.kill();
  host.stop?.();
  if (!arg('keep')) rmSync(folder, { recursive: true, force: true, maxRetries: 5 });
}
