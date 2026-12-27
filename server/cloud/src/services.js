// What the game's menus ask once a player is signed in: the /ap/ commands and
// the pages. server/services.py is the same for a private server and says what
// is known about each; this one differs in three ways. Friends are the names a
// player listed, not everybody. A profile is one row, because Cloudflare counts
// rows written. And what the player's own PC can answer never gets here
// (libs/network/np_cloud.c in the runtime): sign-in, the server list, the time.
import * as events from './events.js';

const MAX_TEXT = 4096;
const MAX_GIFT = 256 << 10;
const KEEP = { mail: 200, item: 100, comment: 300, thread: 100 };   // per player or board; the oldest go first
const FROM_ONE = { mail: 50, item: 20 };                            // of those, from one player to another
const LOUNGE_BOARD = 1_000_000_000;     // + the owner's number: the comment board of their lounge

export const TABLES = `
  CREATE TABLE IF NOT EXISTS player(no INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE, key TEXT,
    seen INTEGER, banned INTEGER DEFAULT 0, profile TEXT DEFAULT '{}');
  CREATE TABLE IF NOT EXISTS mail(id INTEGER PRIMARY KEY AUTOINCREMENT, sender TEXT COLLATE NOCASE,
    receiver TEXT COLLATE NOCASE, subject TEXT, body TEXT, at INTEGER,
    sender_gone INTEGER DEFAULT 0, receiver_gone INTEGER DEFAULT 0);
  CREATE INDEX IF NOT EXISTS mail_to ON mail(receiver);
  CREATE INDEX IF NOT EXISTS mail_from ON mail(sender);
  CREATE TABLE IF NOT EXISTS item(id INTEGER PRIMARY KEY AUTOINCREMENT, sender TEXT COLLATE NOCASE,
    receiver TEXT COLLATE NOCASE, type INTEGER, stats TEXT, comment TEXT, at INTEGER);
  CREATE INDEX IF NOT EXISTS item_to ON item(receiver);
  CREATE TABLE IF NOT EXISTS thread(id INTEGER PRIMARY KEY AUTOINCREMENT, board INTEGER,
    name TEXT COLLATE NOCASE, title TEXT, at INTEGER, changed INTEGER);
  CREATE INDEX IF NOT EXISTS thread_of ON thread(board);
  CREATE TABLE IF NOT EXISTS comment(id INTEGER PRIMARY KEY AUTOINCREMENT, board INTEGER, thread INTEGER,
    name TEXT COLLATE NOCASE, words TEXT, at INTEGER);
  CREATE INDEX IF NOT EXISTS comment_of ON comment(board, thread);
  CREATE TABLE IF NOT EXISTS lounge(name TEXT PRIMARY KEY COLLATE NOCASE, stats TEXT, at INTEGER, changed INTEGER);
  CREATE TABLE IF NOT EXISTS lap(board INTEGER, name TEXT COLLATE NOCASE, score INTEGER, stats TEXT,
    comment TEXT, at INTEGER, PRIMARY KEY(board, name));
  CREATE INDEX IF NOT EXISTS lap_of ON lap(board, score);
  CREATE TABLE IF NOT EXISTS race(world TEXT, no INTEGER, time INTEGER, at INTEGER, PRIMARY KEY(world, no));
  CREATE TABLE IF NOT EXISTS score(board INTEGER, name TEXT COLLATE NOCASE, score INTEGER, comment BLOB,
    at INTEGER, PRIMARY KEY(board, name));
  CREATE TABLE IF NOT EXISTS report(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, about TEXT, words TEXT, at INTEGER);
  CREATE TABLE IF NOT EXISTS relay(day INTEGER PRIMARY KEY, n INTEGER);
  CREATE TABLE IF NOT EXISTS newname(addr TEXT, day INTEGER, n INTEGER, PRIMARY KEY(addr, day));
  CREATE TABLE IF NOT EXISTS unknown(what TEXT PRIMARY KEY, body TEXT, at INTEGER);
`;

// What a player may set about themselves, and others are shown.
const PROFILE = new Set(`comment nickname number gt_friend_list photo_avatar photo_bg band_test band_up band_down
  band_update_time country stats menu_color menu_matiere menu_helmet menu_suit helmet helmet_color wear
  wear_color bspec_level aspec_level license_level profile_level comment_level playtime_level playtime
  welcomemessage aspec_exp bspec_exp achievement credit win_count car_count trophy odometer license_gold
  license_silver license_bronze start_session`.split(/\s+/));

export class Denied extends Error {     // an HTTP error, which the game shows to the player
  constructor(status = 403) { super(`denied ${status}`); this.status = status; }
}

// Characters XML cannot hold would make the game drop the whole answer.
const esc = s => String(s).replace(/[\0-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]/g, '').replace(/&/g, '&amp;')
  .replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/[\n\r\t]/g, c => `&#${c.charCodeAt(0)};`);
export function element(tag, words, attrs = {}) {
  const a = Object.entries(attrs).map(([k, v]) => ` ${k}="${esc(v)}"`).join('');
  return words === undefined || words === null ? `<${tag}${a}/>` : `<${tag}${a}>${esc(words)}</${tag}>`;
}
export const grim = (...parts) => `<?xml version="1.0" encoding="UTF-8"?>\n<grim>${parts.join('')}</grim>`;
export const result = (n = 0) => grim(element('result', n));
const stamp = t => new Date(t * 1000).toISOString().slice(0, 19) + 'Z';
const words = s => (s || '').split(/[,\s]+/).filter(Boolean);
const list = (names) => names.map(() => '?').join();

/** A whole number, or the default. */
export function number(s, other = 0) {
  if (s === undefined || s === null || !/^\s*[+-]?\d+(\.\d*)?\s*$/.test(s)) return other;
  const n = Math.trunc(Number(s));
  return Number.isSafeInteger(n) ? n : other;
}

const unescape = s => s.replace(/&(#x?[0-9a-fA-F]+|\w+);/g, (all, e) => {
  if (e[0] === '#') {
    const n = e[1] === 'x' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
    return n > 0 && n < 0x110000 ? String.fromCodePoint(n) : '';
  }
  return { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" }[e] ?? all;
});

/** <grim><command>x</command><params><param key="a">b</param>...: the only thing the game sends. */
export function command(xml) {
  const name = /<command>([^<]{0,64})<\/command>/.exec(xml);
  const params = Object.create(null);
  let n = 0;
  for (const m of xml.matchAll(/<param\s+key="([^"<]{1,64})"\s*(?:\/>|>([^<]*)<\/param>)/g)) {
    if (++n > 100) break;
    params[unescape(m[1])] = unescape(m[2] || '');
  }
  return [name ? name[1].trim() : null, params];
}

export class Services {
  /** hub: who is on, their rooms, and Quick Match (hub.js). */
  constructor(sql, hub, clock) {
    this.sql = sql;
    this.hub = hub;
    this.now = () => Math.floor(clock() / 1000);
    this.totals = null;
    this.commands = this.table();
  }

  rows(q, ...values) { return this.sql.exec(q, ...values).toArray(); }
  row(q, ...values) { return this.rows(q, ...values)[0]; }

  /** One web request: [status, body]. p is who asks. */
  answer(p, path, body) {
    try {
      if (path.startsWith('/ap/')) {
        const [name, params] = command(body);
        const run = name && Object.hasOwn(this.commands, name) && this.commands[name];
        if (!run) { this.note(`${path} ${name || ''}`, body); return [200, result()]; }
        return [200, run({ p, name: p.name, command: name, params })];
      }
      const page = this.page(p, path);
      if (page !== null) return [200, page];
      this.note(path, '');
      return [404, ''];
    } catch (e) {
      if (e instanceof Denied) return [e.status, ''];
      throw e;
    }
  }

  /** What nothing here answers, once each: how the missing ones are found. */
  note(what, body) {
    if (this.row('SELECT COUNT(*) AS n FROM unknown').n < 200)
      this.sql.exec('INSERT OR IGNORE INTO unknown VALUES(?,?,?)', what.slice(0, 200), body.slice(0, 2000), this.now());
  }

  page(p, path) {
    let m = /^\/(user|private_room)\/(no\/)?([\w-]{1,32})\.xml$/.exec(path);
    if (m) {
      const who = m[2] ? this.row('SELECT name FROM player WHERE no=?', number(m[3]))?.name : this.known(m[3]);
      if (!who) return null;
      return m[1] === 'user' ? this.profiles([who]) : this.lounge(who);
    }
    m = /^\/event\/[\w-]+\/event_(list|\d{1,9})\.xml$/.exec(path);
    if (m) return m[1] === 'list' ? grim(events.folderList()) : events.folder(Number(m[1])) || grim();
    if (/^\/(news|event|greeting|photo\/list|course\/list|race\/list|replay|used_car|patch)\/.*\.xml$/.test(path)) return grim();
    return null;
  }

  table() {
    const ok = () => result();
    const refuse = () => { throw new Denied(); };
    const own = f => f.bind(this);
    return {
      'profile.update': own(this.updateProfile), 'profile.update2': own(this.updateProfile),
      'profile.getListFriend': q => this.profiles(this.friends(q.p)),
      'profile.getsimplefriendlist': q => this.profiles(this.friends(q.p)),
      'profile.updatefriendlist': ok, 'profile.getspecialstatus': () => grim(),
      'profile.setpresence': own(this.setPresence), 'profile.getpresence': own(this.getPresence),
      'profile.getuserstatistics': own(this.statistics), 'profile.getuserstatisticsall': own(this.statistics),
      'mail.getlist': own(this.mailList), 'mail.send': own(this.mailSend), 'mail.read.to': ok,
      'mail.delete.to': q => this.mailMark(q, 'receiver_gone', 'receiver'),
      'mail.delete.from': q => this.mailMark(q, 'sender_gone', 'sender'),
      'itembox.send': own(this.itemSend), 'itembox.receive': own(this.itemReceive), 'itembox.getlist': own(this.itemList),
      'itembox.getidlist': q => grim(...this.rows('SELECT id FROM item WHERE receiver=? ORDER BY id', q.name).map(r => element('item', null, { id: r.id }))),
      'itembox.getyourlist': q => grim(...this.items('sender=? AND receiver=?', q.name, q.params.user_id || '')),
      'bbs2.getThreadList': own(this.threadList), 'bbs2.createThread': own(this.threadCreate),
      'bbs2.deleteThread': own(this.threadDelete), 'bbs2.getCommentList': own(this.commentList),
      'bbs2.getCommentListOlder': own(this.commentList), 'bbs2.getCommentListNewer': own(this.commentList),
      'bbs2.createComment': own(this.commentCreate), 'bbs2.deleteComment': own(this.commentDelete),
      'room.createPrivateRoom': own(this.loungeSet), 'room.updatePrivateRoom': own(this.loungeSet),
      'ranking.getCount': q => result(this.row('SELECT COUNT(*) AS n FROM lap WHERE board=?', this.board(q)).n),
      'ranking.get': own(this.rankOne), 'ranking.calc': q => result(this.rankOf(q)), 'ranking.calc2': own(this.rankOne),
      'ranking.calcTemporary': q => result(1 + this.row('SELECT COUNT(*) AS n FROM lap WHERE board=? AND score<?', this.board(q), number(q.params.score)).n),
      'ranking.getList': own(this.rankList), 'ranking.getList2': q => grim(...this.ranksOf(this.board(q), words(q.params.user_id_csv).slice(0, 90))),
      'ranking.getListFriend': q => grim(...this.ranksOf(this.board(q), [...this.friends(q.p).slice(0, 89), q.name])),
      'ranking.getListMultiBoard': own(this.rankBoards), 'ranking.update': own(this.rankUpdate),
      'raceumpire.putResult': own(this.racePut), 'raceumpire.getResult': own(this.raceGet),
      'misc2.unique_id': () => result(this.hub.random()), 'report.sendreport': own(this.report),
      'matching.enterGame': q => this.hub.match.enter(q), 'matching.joinGame': q => this.hub.match.ask(q),
      'matching.createGame': q => this.hub.match.created(q), 'matching.setJoinable': q => this.hub.match.joinable(q),
      'matching.leaveGame': q => this.hub.match.leave(q), 'matching.getLobbyStatus': () => this.hub.match.status(),
      'matching.startGame': ok, 'matching.heartbeat': ok,
      'lock.lock': ok, 'lock.unlock': ok, 'band.set': ok, 'log.send': ok, 'eula.agreement': ok,
      'actionlog.putActionLog': ok, 'activity.put': ok, 'activity.get': () => grim(),
      // Not kept here. An error, so that the game does not say it worked.
      'photo.upload': refuse, 'course.upload': refuse, 'race.upload': refuse, 'thumbnail.upload': refuse,
      'car.thumbnail.upload': refuse, 'entitlement.checkEntitlement': refuse,
    };
  }

  // -- players

  known(name) { return name ? this.row('SELECT name FROM player WHERE name=?', name)?.name : undefined; }

  /** name in lower case -> what they set about themselves */
  records(names) {
    const out = new Map();
    for (let i = 0; i < names.length; i += 90)      // Cloudflare binds at most 100 values
      for (const r of this.rows(`SELECT name, profile FROM player WHERE name IN (${list(names.slice(i, i + 90))})`, ...names.slice(i, i + 90)))
        out.set(r.name.toLowerCase(), { ...JSON.parse(r.profile), _name: r.name });
    return out;
  }
  nicknames(names) {
    const have = this.records([...new Set(names)]);
    return n => have.get(n.toLowerCase())?.nickname || n;
  }

  /** Records for the game's full reader and attributes for its short one at once. */
  profiles(names) {
    const have = this.records(names);
    return grim('<profile-list>', ...names.filter(n => have.has(n.toLowerCase())).map(n => {
      const { _name, ...p } = have.get(n.toLowerCase());
      if (!p.nickname) p.nickname = _name;
      return element('profile', null, { id: _name, aspec_level: p.aspec_level || 0, bspec_level: p.bspec_level || 0 }).slice(0, -2) +
        '>' + element('id', _name) + Object.entries(p).map(([k, v]) => element(k, v)).join('') + '</profile>';
    }), '</profile-list>');
  }

  updateProfile(q) {
    const was = this.row('SELECT profile FROM player WHERE no=?', q.p.no).profile;
    const now = JSON.parse(was);
    for (const [k, v] of Object.entries(q.params)) if (PROFILE.has(k) && v.length <= MAX_TEXT) now[k] = v;
    const text = JSON.stringify(now);
    if (text !== was && text.length < 64 << 10) this.sql.exec('UPDATE player SET profile=? WHERE no=?', text, q.p.no);
    return result();
  }

  /** The names this player listed that are players here. */
  friends(p) { return [...this.records(p.friends).values()].map(r => r._name); }

  setPresence(q) { q.p.said = (q.params.stats || '').slice(0, 256); this.hub.keep(q.p); return result(); }

  getPresence(q) {
    return grim(...words(q.params.user_id).slice(0, 100).flatMap(n => {
      const on = this.hub.byName(n);
      return on ? [element('user_presence', null, { id: on.name, stats: on.said || '' })] : [];
    }));
  }

  /** Sums over everybody read every player's row, so they are worked out once in ten minutes. */
  statistics() {
    if (!this.totals || this.now() - this.totals.at > 600) {
      const f = k => `COALESCE(SUM(CAST(json_extract(profile,'$.${k}') AS INTEGER)),0) AS ${k}`;
      this.totals = { at: this.now(), ...this.row(`SELECT COUNT(*) AS n, ${f('license_gold')}, ${f('odometer')}, ${f('start_session')} FROM player`) };
    }
    const t = this.totals;
    return grim(element('user_statistics', null, { country: '', license_gold: t.license_gold, odometer: t.odometer,
      start_session: t.start_session, user_count: t.n }));
  }

  // -- messages

  mailList(q) {
    const rows = this.rows(`SELECT id, sender, receiver, subject, body, at FROM mail WHERE id>? AND receiver=? AND NOT receiver_gone
      UNION SELECT id, sender, receiver, subject, body, at FROM mail WHERE id>? AND sender=? AND NOT sender_gone ORDER BY id LIMIT 200`,
      number(q.params.mail_id), q.name, number(q.params.mail_id), q.name);
    const nick = this.nicknames(rows.flatMap(r => [r.sender, r.receiver]));
    return grim(...rows.map(r => element('gtmail', null, { mail_id: r.id, from: r.sender, to: r.receiver, from_nickname: nick(r.sender),
      to_nickname: nick(r.receiver), subject: r.subject, body: r.body, create_time: stamp(r.at) })));
  }

  /** What others get to read counts as chat does. */
  spoken(q) { if (!q.p.chat.take()) throw new Denied(); }

  mailSend(q) {
    this.spoken(q);
    const to = this.known(q.params.to);
    if (!to) throw new Denied(404);
    if (this.hub.blockedBy(to, q.name)) return result();        // not told
    this.sql.exec('INSERT INTO mail(sender, receiver, subject, body, at) VALUES(?,?,?,?,?)', q.name, to,
      (q.params.subject || '').slice(0, 256), (q.params.body || '').slice(0, MAX_TEXT), this.now());
    // First the sender's own, so that nobody can push others' mail out of a box alone.
    this.sql.exec(`DELETE FROM mail WHERE receiver=? AND sender=? AND id<=(SELECT id FROM mail WHERE receiver=? AND sender=?
      ORDER BY id DESC LIMIT 1 OFFSET ?)`, to, q.name, to, q.name, FROM_ONE.mail);
    this.trim('mail', 'receiver', to);
    this.hub.stale(to, 'mail.');
    return result();
  }

  mailMark(q, column, side) {
    this.sql.exec(`UPDATE mail SET ${column}=1 WHERE id=? AND ${side}=?`, number(q.params.mail_id), q.name);
    this.sql.exec('DELETE FROM mail WHERE id=? AND sender_gone AND receiver_gone', number(q.params.mail_id));
    return result();
  }

  trim(table, column, value) {
    this.sql.exec(`DELETE FROM ${table} WHERE ${column}=? AND id<=(SELECT id FROM ${table} WHERE ${column}=?
      ORDER BY id DESC LIMIT 1 OFFSET ?)`, value, value, KEEP[table]);
  }

  // -- gifts

  items(where, ...values) {
    return this.rows(`SELECT * FROM item WHERE ${where} ORDER BY id LIMIT 200`, ...values).map(r => element('item', null, {
      itembox_id: r.id, sender: r.sender, receiver: r.receiver, type: r.type, stats: r.stats, comment: r.comment, create_time: stamp(r.at) }));
  }

  itemSend(q) {
    this.spoken(q);
    const to = this.known(q.params.receiver);
    if (!to) throw new Denied(404);
    // A full box refuses: dropping the oldest would lose somebody's car.
    if ((q.params.stats || '').length > MAX_GIFT || this.hub.blockedBy(to, q.name) ||
        this.row('SELECT COUNT(*) AS n FROM item WHERE receiver=?', to).n >= KEEP.item ||
        this.row('SELECT COUNT(*) AS n FROM item WHERE receiver=? AND sender=?', to, q.name).n >= FROM_ONE.item) throw new Denied();
    this.sql.exec('INSERT INTO item(sender, receiver, type, stats, comment, at) VALUES(?,?,?,?,?,?)', q.name, to,
      number(q.params.type), q.params.stats || '', (q.params.comment || '').slice(0, MAX_TEXT), this.now());
    this.hub.stale(to, 'itembox.');
    return result();
  }

  itemList(q) {
    const want = q.params.itembox_id;
    return grim(...(want ? this.items('receiver=? AND id=?', q.name, number(want)) : this.items('receiver=?', q.name)));
  }

  /** Taken once: gone from the box as it is handed over. */
  itemReceive(q) {
    const got = this.items('receiver=? AND id=?', q.name, number(q.params.itembox_id));
    if (!got.length) throw new Denied(404);
    this.sql.exec('DELETE FROM item WHERE id=? AND receiver=?', number(q.params.itembox_id), q.name);
    return grim(element('result', 0), ...got);
  }

  // -- comment boards

  threadList(q) {
    const rows = this.rows('SELECT * FROM thread WHERE board=? ORDER BY changed DESC LIMIT 100', number(q.params.board_id));
    const nick = this.nicknames(rows.map(r => r.name));
    return grim(...rows.map(r => element('thread', null, { thread_id: r.id, user_id: r.name, nickname: nick(r.name), title: r.title, comment: '',
      comment_count: this.row('SELECT COUNT(*) AS n FROM comment WHERE board=? AND thread=?', r.board, r.id).n,
      create_time: stamp(r.at), update_time: stamp(r.changed) })));
  }

  threadCreate(q) {
    this.spoken(q);
    const board = number(q.params.board_id);
    const { id } = this.row('INSERT INTO thread(board, name, title, at, changed) VALUES(?,?,?,?,?) RETURNING id',
      board, q.name, (q.params.title || '').slice(0, 256), this.now(), this.now());
    if (q.params.comment) this.addComment(board, id, q.name, q.params.comment);
    this.trim('thread', 'board', board);
    return result(id);
  }

  threadDelete(q) {
    const gone = this.row('DELETE FROM thread WHERE id=? AND name=? RETURNING board', number(q.params.thread_id), q.name);
    if (gone) this.sql.exec('DELETE FROM comment WHERE board=? AND thread=?', gone.board, number(q.params.thread_id));
    return result();
  }

  addComment(board, thread, name, said) {
    const { id } = this.row('INSERT INTO comment(board, thread, name, words, at) VALUES(?,?,?,?,?) RETURNING id',
      board, thread, name, said.slice(0, MAX_TEXT), this.now());
    if (thread) this.sql.exec('UPDATE thread SET changed=? WHERE id=?', this.now(), thread);
    this.trim('comment', 'board', board);
    return id;
  }

  /** The newest 100, or 100 before or after one the game names. */
  commentList(q) {
    const [where, order] = { 'bbs2.getCommentListOlder': ['id<?', 'DESC'], 'bbs2.getCommentListNewer': ['id>?', 'ASC'] }[q.command] || ['id>?', 'DESC'];
    const rows = this.rows(`SELECT id, name, words, at FROM comment WHERE board=? AND thread=? AND ${where} ORDER BY id ${order} LIMIT 100`,
      number(q.params.board_id), number(q.params.thread_id), number(q.params.comment_id)).sort((a, b) => a.id - b.id)
      .filter(r => !q.p.blocked.includes(r.name.toLowerCase()));
    const nick = this.nicknames(rows.map(r => r.name));
    return grim(...rows.map(r => element('comment', null, { comment_id: r.id, user_id: r.name, nickname: nick(r.name), comment: r.words,
      photo_id: 0, create_time: stamp(r.at) })));
  }

  commentCreate(q) {
    if (!q.params.comment) throw new Denied();
    this.spoken(q);
    return result(this.addComment(number(q.params.board_id), number(q.params.thread_id), q.name, q.params.comment));
  }

  /** One's own, and any on the board of one's own lounge. */
  commentDelete(q) {
    this.sql.exec('DELETE FROM comment WHERE id=? AND (name=? OR board=?)', number(q.params.comment_id), q.name, LOUNGE_BOARD + q.p.no);
    return result();
  }

  // -- lounges: one per player; the room itself is hub.js's

  lounge(name) {
    const r = this.row('SELECT l.*, p.no FROM lounge l JOIN player p ON p.name=l.name WHERE l.name=?', name);
    return r ? grim(element('user_id', name), element('create_time', stamp(r.at)), element('update_time', stamp(r.changed)),
      element('bbs_board_id', LOUNGE_BOARD + r.no), element('stats', r.stats)) : null;
  }

  loungeSet(q) {      // only one's own, whatever user_id says
    this.sql.exec(`INSERT INTO lounge VALUES(?,?,?,?) ON CONFLICT(name) DO UPDATE SET stats=excluded.stats,
      changed=excluded.changed WHERE stats<>excluded.stats`, q.name, (q.params.stats || '').slice(0, MAX_TEXT), this.now(), this.now());
    return this.lounge(q.name);
  }

  // -- rankings. Assumption, as in services.py: a score is a time, so the lowest is the best.

  board(q) { return number(q.params.board_id); }

  entry(board, rank, r) {
    return element('ranking', null, { board_id: board, user_id: r.name, score: r.score, rank, stats: r.stats, comment: r.comment,
      replay_id: 0, src_id: 0, create_time: stamp(r.at) });
  }

  /** Places first..last, read off the index: only those rows are counted. */
  ranks(board, first, last) {
    return this.rows('SELECT * FROM lap WHERE board=? ORDER BY score, at LIMIT ? OFFSET ?', board, Math.min(last - first + 1, 200), Math.min(first - 1, 10000))
      .map((r, i) => this.entry(board, first + i, r));
  }

  place(board, r) {
    return 1 + this.row('SELECT COUNT(*) AS n FROM lap WHERE board=? AND (score<? OR (score=? AND at<?))', board, r.score, r.score, r.at).n;
  }

  ranksOf(board, names) {
    if (!names.length) return [];
    return this.rows(`SELECT * FROM lap WHERE board=? AND name IN (${list(names)}) ORDER BY score, at`, board, ...names)
      .map(r => this.entry(board, this.place(board, r), r));
  }

  rankOf(q) {
    const r = this.row('SELECT * FROM lap WHERE board=? AND name=?', this.board(q), q.params.user_id || q.name);
    return r ? this.place(this.board(q), r) : 0;
  }
  rankOne(q) { return grim(...this.ranksOf(this.board(q), [q.params.user_id || q.name])); }

  rankList(q) {
    const first = Math.max(1, number(q.params.begin, 1));
    return grim(...this.ranks(this.board(q), first, Math.max(first, number(q.params.end, first + 99))));
  }

  rankBoards(q) {
    const first = Math.max(1, number(q.params.begin, 1));
    const last = Math.min(Math.max(first, number(q.params.end, first + 9)), first + 19);
    return grim(...words(q.params.board_id).slice(0, 20).flatMap(b => this.ranks(number(b), first, last)));
  }

  rankUpdate(q) {
    const score = number(q.params.score, null), board = this.board(q);
    if (score === null) throw new Denied();
    this.sql.exec(`INSERT INTO lap VALUES(?,?,?,?,?,?) ON CONFLICT(board, name) DO UPDATE SET score=excluded.score,
      stats=excluded.stats, comment=excluded.comment, at=excluded.at WHERE excluded.score<score`,
      board, q.name, score, (q.params.stats || '').slice(0, MAX_TEXT), (q.params.comment || '').slice(0, 256), this.now());
    return result(this.rankOf({ ...q, params: { board_id: q.params.board_id } }));
  }

  // -- who finished a race when, as every player's own PC measured it

  racePut(q) {
    const world = (q.params.world_id || '').slice(0, 64);
    if (this.row('SELECT COUNT(*) AS n FROM race WHERE world=?', world).n < 64)
      this.sql.exec('INSERT OR REPLACE INTO race VALUES(?,?,?,?)', world, q.p.no, number(q.params.my_time), this.now());
    return this.raceGet(q);
  }
  raceGet(q) {
    return grim(...this.rows('SELECT no, time FROM race WHERE world=? ORDER BY time', (q.params.world_id || '').slice(0, 64))
      .map((r, i) => element('raceumpire', null, { rank: i + 1, user_no: r.no, time: r.time })));
  }

  // -- the rest

  report(q) {     // for whoever runs the service to read: /admin/reports
    this.spoken(q);
    this.sql.exec('INSERT INTO report(name, about, words, at) VALUES(?,?,?,?)', q.name, (q.params.user_id || '').slice(0, 16),
      (q.params.comment || '').slice(0, 1000), this.now());
    return result();
  }

  /** Now and then, from hub.js: what nobody will ask for again. */
  tidy() {
    this.sql.exec('DELETE FROM race WHERE at<?', this.now() - 86400);
    this.sql.exec('DELETE FROM report WHERE at<?', this.now() - 90 * 86400);
  }

  forget(name) {
    for (const t of ['player', 'lounge', 'lap', 'score', 'thread', 'comment', 'report']) this.sql.exec(`DELETE FROM ${t} WHERE name=?`, name);
    for (const t of ['mail', 'item']) this.sql.exec(`DELETE FROM ${t} WHERE sender=? OR receiver=?`, name, name);
  }
}
