"""The /ap/ services of the online server: what the game's menus ask once a
player is signed in.

The names of the commands, their parameters and the fields of the replies are
what the game itself sends and reads. What a value means is an assumption
wherever a comment says so. The game reads a reply in one of two ways: most
lists are elements with attributes (<gtmail mail_id=".." body=".."/>), single
records are elements with text (<comment>..</comment>).
"""
import os
import re
import time
from xml.sax.saxutils import escape, quoteattr

import events
from matching import Matching

ONLINE_S = 60               # presence older than this is somebody who left
MAX_TEXT = 4096
KEEP = {"mail": 500, "item": 200, "comment": 1000, "thread": 200}  # per player or board; the oldest go first
FROM_ONE = {"mail": 50, "item": 20}   # of those, from one player to another
MAX_GIFT = 256 << 10
MAX_PROFILE = 64 << 10
LOUNGE_BOARD = 1_000_000_000        # + the owner's number: the comment board of their lounge


def element(tag, words=None, /, **attrs):
    a = "".join(f" {k}={quoteattr(str(v))}" for k, v in attrs.items())
    return f"<{tag}{a}/>" if words is None else f"<{tag}{a}>{escape(str(words))}</{tag}>"


def grim(*parts):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<grim>' + "".join(parts) + "</grim>").encode()


def result(n=0):
    return grim(element("result", n))


def stamp(t=None):
    # The game reads times with cellRtcParseRfc3339.
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


class Denied(Exception):
    """Answered with an HTTP error, which the game shows to the player."""
    def __init__(self, status=403):
        self.status = status


# What a player may set about themselves, and others are shown.
PROFILE = """comment nickname number gt_friend_list photo_avatar photo_bg band_test band_up band_down
    band_update_time country stats menu_color menu_matiere menu_helmet menu_suit helmet helmet_color wear
    wear_color bspec_level aspec_level license_level profile_level comment_level playtime_level playtime
    welcomemessage aspec_exp bspec_exp achievement credit win_count car_count trophy odometer license_gold
    license_silver license_bronze start_session""".split()

TABLES = """
    CREATE TABLE IF NOT EXISTS mail(id INTEGER PRIMARY KEY AUTOINCREMENT, sender TEXT COLLATE NOCASE,
        receiver TEXT COLLATE NOCASE, subject TEXT, body TEXT, at INTEGER, read INTEGER DEFAULT 0,
        sender_gone INTEGER DEFAULT 0, receiver_gone INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS item(id INTEGER PRIMARY KEY AUTOINCREMENT, sender TEXT COLLATE NOCASE,
        receiver TEXT COLLATE NOCASE, type INTEGER, stats TEXT, comment TEXT, at INTEGER);
    CREATE TABLE IF NOT EXISTS thread(id INTEGER PRIMARY KEY AUTOINCREMENT, board INTEGER,
        name TEXT COLLATE NOCASE, title TEXT, at INTEGER, changed INTEGER);
    CREATE TABLE IF NOT EXISTS comment(id INTEGER PRIMARY KEY AUTOINCREMENT, board INTEGER, thread INTEGER,
        name TEXT COLLATE NOCASE, words TEXT, at INTEGER);
    CREATE TABLE IF NOT EXISTS lounge(name TEXT PRIMARY KEY COLLATE NOCASE, stats TEXT, at INTEGER, changed INTEGER);
    CREATE TABLE IF NOT EXISTS lap(board INTEGER, name TEXT COLLATE NOCASE, score INTEGER, stats TEXT,
        comment TEXT, at INTEGER, PRIMARY KEY(board, name));
    CREATE INDEX IF NOT EXISTS comment_of ON comment(board, thread);
    CREATE INDEX IF NOT EXISTS lap_of ON lap(board, score);
"""


class Services:
    def __init__(self, store, room_of=lambda number: None, seat_of=lambda number, name: None):
        self.store, self.db, self.seat_of = store, store.db, seat_of
        self.talk = {}          # name -> [left, since]: what others get to read, 10 at once and one a second
        self.matching = Matching(room_of)
        self.db.executescript(TABLES)
        self.presence = {}      # name -> (stats, time)
        self.races = {}         # world id -> {player number: time}, and "at"
        self.unique = int(time.time())
        ok = lambda q: result()
        self.commands = {
            "servertime.get": lambda q: result(stamp()),
            # The answer is a part of the paths of translated files.
            "language.set": lambda q: result(re.sub(r"[^A-Za-z_-]", "", q.params.get("language", ""))[:16] or "us"),
            "profile.update": self.update_profile, "profile.update2": self.update_profile,
            "profile.getListFriend": self.friends, "profile.getsimplefriendlist": self.friends,
            "profile.updatefriendlist": ok, "profile.getspecialstatus": lambda q: grim(),
            "profile.setpresence": self.set_presence, "profile.getpresence": self.get_presence,
            "profile.getuserstatistics": self.statistics, "profile.getuserstatisticsall": self.statistics,
            "mail.getlist": self.mail_list, "mail.send": self.mail_send, "mail.read.to": self.mail_read,
            "mail.delete.to": self.mail_delete_to, "mail.delete.from": self.mail_delete_from,
            "itembox.send": self.item_send, "itembox.receive": self.item_receive, "itembox.getlist": self.item_list,
            "itembox.getidlist": self.item_ids, "itembox.getyourlist": self.item_sent,
            "bbs2.getThreadList": self.thread_list, "bbs2.createThread": self.thread_create,
            "bbs2.deleteThread": self.thread_delete, "bbs2.getCommentList": self.comment_list,
            "bbs2.getCommentListOlder": self.comment_list, "bbs2.getCommentListNewer": self.comment_list,
            "bbs2.createComment": self.comment_create, "bbs2.deleteComment": self.comment_delete,
            "room.createPrivateRoom": self.lounge_set, "room.updatePrivateRoom": self.lounge_set,
            "ranking.getCount": lambda q: result(self.count(q)), "ranking.get": self.rank_one,
            "ranking.calc": lambda q: result(self.rank_of(q)[0]), "ranking.calc2": self.rank_one,
            "ranking.calcTemporary": self.rank_would, "ranking.getList": self.rank_list,
            "ranking.getList2": self.rank_named, "ranking.getListFriend": self.rank_friends,
            "ranking.getListMultiBoard": self.rank_boards, "ranking.update": self.rank_update,
            "raceumpire.putResult": self.race_put, "raceumpire.getResult": self.race_get,
            "misc2.unique_id": self.unique_id, "report.sendreport": self.report,
            "matching.enterGame": self.match_enter, "matching.joinGame": self.match_ask,
            "matching.createGame": self.match_created, "matching.setJoinable": self.match_joinable,
            "matching.leaveGame": self.match_leave, "matching.startGame": ok, "matching.heartbeat": ok,
            "matching.getLobbyStatus": self.match_status,
            "lock.lock": ok, "lock.unlock": ok, "band.set": ok, "log.send": ok, "eula.agreement": ok,
            "actionlog.putActionLog": ok, "activity.put": ok, "activity.get": lambda q: grim(),
            # Not kept here. An error, so that the game does not say it worked.
            "photo.upload": self.refuse, "course.upload": self.refuse, "race.upload": self.refuse,
            "thumbnail.upload": self.refuse, "car.thumbnail.upload": self.refuse,
            # Bought content is between the player and the shop.
            "entitlement.checkEntitlement": self.refuse,
        }

    def page(self, q, path):
        """A plain GET; None when there is no such page."""
        m = re.fullmatch(r"/(user|private_room)/(?:(no)/)?([\w-]{1,32})\.xml", path)
        if m:
            if not q.player:
                raise Denied
            who = (self.db.execute("SELECT name FROM player WHERE no=?", (number(m[3]),)).fetchone() or [None])[0] \
                if m[2] else self.known(m[3])
            if not who:
                return None
            return self.profiles([who]) if m[1] == "user" else self.lounge(who)
        m = re.fullmatch(r"/event/[\w-]+/event_(list|\d{1,9})\.xml", path)
        if m:
            own = os.path.join(self.store.folder, "events", f"event_{m[1]}.xml")    # a host's own events
            if os.path.isfile(own):
                with open(own, "rb") as f:
                    return f.read()
            return grim(events.folder_list()) if m[1] == "list" else events.folder(int(m[1])) or grim()
        # Lists of what players made or the original service sent out: none.
        if re.fullmatch(r"/(news|event|greeting|photo/list|course/list|race/list|replay|used_car|patch)/.*\.xml", path):
            return grim()
        return None

    # -- helpers

    def refuse(self, q):
        raise Denied

    def spoken(self, q):
        t = time.monotonic()
        left, at = self.talk.get(q.player, (10, t))
        left = min(10, left + t - at)
        if left < 1:
            raise Denied
        self.talk[q.player] = left - 1, t

    def known(self, name):
        row = self.db.execute("SELECT name FROM player WHERE name=?", (name or "",)).fetchone()
        return row and row[0]

    def nickname(self, name):
        row = self.db.execute("SELECT value FROM profile WHERE name=? AND field='nickname'", (name,)).fetchone()
        return row[0] if row and row[0] else name

    def trim(self, table, column, value):
        """Keep the newest ones only."""
        self.db.execute(f"DELETE FROM {table} WHERE {column}=? AND id NOT IN (SELECT id FROM {table} "
                        f"WHERE {column}=? ORDER BY id DESC LIMIT ?)", (value, value, KEEP[table]))

    # -- players

    def profiles(self, names):
        """Records for the full reader and attributes for the short one at once."""
        out = []
        for n in names:
            have = dict(self.db.execute("SELECT field, value FROM profile WHERE name=?", (n,)))
            have.setdefault("nickname", n)
            short = element("profile", id=n, aspec_level=have.get("aspec_level", 0), bspec_level=have.get("bspec_level", 0))
            out.append(short[:-2] + ">" + element("id", n) + "".join(element(k, v) for k, v in have.items()) + "</profile>")
        return grim("<profile-list>", *out, "</profile-list>")

    def update_profile(self, q):
        have = dict(self.db.execute("SELECT field, LENGTH(value) FROM profile WHERE name=?", (q.player,)))
        for k, v in q.params.items():
            if k in PROFILE and len(v) <= MAX_TEXT and sum(have.values()) - have.get(k, 0) + len(v) <= MAX_PROFILE:
                have[k] = len(v)
                self.db.execute("REPLACE INTO profile VALUES(?,?,?)", (q.player, k, v))
        return result()

    def friend_names(self, name):
        """A server is a circle of people who know its address: all are friends."""
        return self.store.recent(100, name)

    def friends(self, q):
        return self.profiles(self.friend_names(self.known(q.params.get("user_id")) or q.player))

    def set_presence(self, q):
        self.presence[q.player] = (q.params.get("stats", "")[:MAX_TEXT], time.time())
        return result()

    def get_presence(self, q):
        out = []
        for n in words(q.params.get("user_id"))[:100]:
            n = self.known(n)
            stats, at = self.presence.get(n, ("", 0))
            if n and at > time.time() - ONLINE_S:
                out.append(element("user_presence", id=n, stats=stats))
        return grim(*out)

    def statistics(self, q):
        total = lambda f: self.db.execute("SELECT COALESCE(SUM(CAST(value AS INTEGER)),0) FROM profile WHERE field=?", (f,)).fetchone()[0]
        return grim(element("user_statistics", country="", license_gold=total("license_gold"), odometer=total("odometer"),
                            start_session=total("start_session"),
                            user_count=self.db.execute("SELECT COUNT(*) FROM player").fetchone()[0]))

    # -- messages

    def mail_list(self, q):
        """Messages newer than the newest one the game has, from and to the player."""
        rows = self.db.execute("""SELECT id, sender, receiver, subject, body, at FROM mail WHERE id>? AND
            ((receiver=? AND NOT receiver_gone) OR (sender=? AND NOT sender_gone)) ORDER BY id LIMIT 200""",
                               (number(q.params.get("mail_id")), q.player, q.player)).fetchall()
        return grim(*(element("gtmail", mail_id=i, **{"from": a, "to": b}, from_nickname=self.nickname(a),
                              to_nickname=self.nickname(b), subject=s, body=t, create_time=stamp(at))
                      for i, a, b, s, t, at in rows))

    def mail_send(self, q):
        self.spoken(q)
        to = self.known(q.params.get("to"))
        if not to:
            raise Denied(404)
        self.db.execute("INSERT INTO mail(sender, receiver, subject, body, at) VALUES(?,?,?,?,?)",
                        (q.player, to, q.params.get("subject", "")[:256], q.params.get("body", "")[:MAX_TEXT], now()))
        # First the sender's own, so that nobody can push others' mail out of a box alone.
        self.db.execute("DELETE FROM mail WHERE receiver=? AND sender=? AND id NOT IN (SELECT id FROM mail "
                        "WHERE receiver=? AND sender=? ORDER BY id DESC LIMIT ?)", (to, q.player, to, q.player, FROM_ONE["mail"]))
        self.trim("mail", "receiver", to)
        return result()

    def mail_mark(self, q, column, side):
        self.db.execute(f"UPDATE mail SET {column}=1 WHERE id=? AND {side}=?", (number(q.params.get("mail_id")), q.player))
        self.db.execute("DELETE FROM mail WHERE sender_gone AND receiver_gone")
        return result()

    def mail_read(self, q): return self.mail_mark(q, "read", "receiver")
    def mail_delete_to(self, q): return self.mail_mark(q, "receiver_gone", "receiver")
    def mail_delete_from(self, q): return self.mail_mark(q, "sender_gone", "sender")

    # -- gifts

    def items(self, where, *values):
        rows = self.db.execute(f"SELECT id, sender, receiver, type, stats, comment, at FROM item WHERE {where} ORDER BY id LIMIT 200", values)
        return [element("item", itembox_id=i, sender=a, receiver=b, type=t, stats=s, comment=c, create_time=stamp(at))
                for i, a, b, t, s, c, at in rows]

    def item_send(self, q):
        self.spoken(q)
        to = self.known(q.params.get("receiver"))
        if not to:
            raise Denied(404)
        # A full box refuses: dropping the oldest would lose somebody's car.
        count = lambda where, *v: self.db.execute(f"SELECT COUNT(*) FROM item WHERE {where}", v).fetchone()[0]
        if (len(q.params.get("stats", "")) > MAX_GIFT or count("receiver=?", to) >= KEEP["item"]
                or count("receiver=? AND sender=?", to, q.player) >= FROM_ONE["item"]):
            raise Denied
        self.db.execute("INSERT INTO item(sender, receiver, type, stats, comment, at) VALUES(?,?,?,?,?,?)",
                        (q.player, to, number(q.params.get("type")), q.params.get("stats", ""),
                         q.params.get("comment", "")[:MAX_TEXT], now()))
        return result()

    def item_list(self, q):
        want = q.params.get("itembox_id")
        return grim(*(self.items("receiver=? AND id=?", q.player, number(want)) if want else self.items("receiver=?", q.player)))

    def item_ids(self, q):
        return grim(*(element("item", id=i) for i, in self.db.execute("SELECT id FROM item WHERE receiver=? ORDER BY id", (q.player,))))

    def item_sent(self, q):
        return grim(*self.items("sender=? AND receiver=?", q.player, q.params.get("user_id", "")))

    def item_receive(self, q):
        """Taken once: gone from the box as it is handed over."""
        i = number(q.params.get("itembox_id"))
        got = self.items("receiver=? AND id=?", q.player, i)
        if not got:
            raise Denied(404)
        self.db.execute("DELETE FROM item WHERE id=? AND receiver=?", (i, q.player))
        return grim(element("result", 0), *got)

    # -- comment boards

    def thread_list(self, q):
        rows = self.db.execute("""SELECT t.id, t.name, t.title, t.at, t.changed,
            (SELECT COUNT(*) FROM comment c WHERE c.thread=t.id) FROM thread t WHERE board=? ORDER BY changed DESC LIMIT 100""",
                               (number(q.params.get("board_id")),)).fetchall()
        return grim(*(element("thread", thread_id=i, user_id=n, nickname=self.nickname(n), title=t, comment="", comment_count=c,
                              create_time=stamp(a), update_time=stamp(u)) for i, n, t, a, u, c in rows))

    def thread_create(self, q):
        self.spoken(q)
        board = number(q.params.get("board_id"))
        i = self.db.execute("INSERT INTO thread(board, name, title, at, changed) VALUES(?,?,?,?,?)",
                            (board, q.player, q.params.get("title", "")[:256], now(), now())).lastrowid
        if q.params.get("comment"):
            self.add_comment(board, i, q.player, q.params["comment"])
        self.trim("thread", "board", board)
        return result(i)

    def thread_delete(self, q):
        i = number(q.params.get("thread_id"))
        if self.db.execute("DELETE FROM thread WHERE id=? AND name=?", (i, q.player)).rowcount:
            self.db.execute("DELETE FROM comment WHERE thread=?", (i,))
        return result()

    def add_comment(self, board, thread, name, text):
        i = self.db.execute("INSERT INTO comment(board, thread, name, words, at) VALUES(?,?,?,?,?)",
                            (board, thread, name, text[:MAX_TEXT], now())).lastrowid
        self.db.execute("UPDATE thread SET changed=? WHERE id=?", (now(), thread))
        self.trim("comment", "board", board)
        return i

    def comment_list(self, q):
        """The newest 100, or 100 before or after one the game names."""
        at = number(q.params.get("comment_id"))
        where, order = {"bbs2.getCommentListOlder": ("id<?", "DESC"), "bbs2.getCommentListNewer": ("id>?", "ASC")
                        }.get(q.command, ("id>?", "DESC"))
        rows = self.db.execute(f"SELECT id, name, words, at FROM comment WHERE board=? AND thread=? AND {where} "
                               f"ORDER BY id {order} LIMIT 100",
                               (number(q.params.get("board_id")), number(q.params.get("thread_id")), at)).fetchall()
        return grim(*(element("comment", comment_id=i, user_id=n, nickname=self.nickname(n), comment=w, photo_id=0,
                              create_time=stamp(a)) for i, n, w, a in sorted(rows)))

    def comment_create(self, q):
        if not q.params.get("comment"):
            raise Denied
        self.spoken(q)
        return result(self.add_comment(number(q.params.get("board_id")), number(q.params.get("thread_id")),
                                       q.player, q.params["comment"]))

    def comment_delete(self, q):
        self.db.execute("DELETE FROM comment WHERE id=? AND name=?", (number(q.params.get("comment_id")), q.player))
        return result()

    # -- lounges: one per player, always there; the room itself is on the rooms side

    def lounge(self, name):
        row = self.db.execute("SELECT stats, at, changed FROM lounge WHERE name=?", (name,)).fetchone()
        if not row:
            return None
        no = self.db.execute("SELECT no FROM player WHERE name=?", (name,)).fetchone()[0]
        return grim(element("user_id", name), element("create_time", stamp(row[1])), element("update_time", stamp(row[2])),
                    element("bbs_board_id", LOUNGE_BOARD + no), element("stats", row[0]))

    def lounge_set(self, q):
        # Only one's own, whatever user_id says.
        self.db.execute("""INSERT INTO lounge VALUES(?,?,?,?) ON CONFLICT(name) DO UPDATE SET stats=excluded.stats,
            changed=excluded.changed""", (q.player, q.params.get("stats", "")[:MAX_TEXT], now(), now()))
        return self.lounge(q.player)

    # -- rankings. Assumption: a score is a time, so the lowest is the best.

    def board(self, q): return number(q.params.get("board_id"))

    def count(self, q): return self.db.execute("SELECT COUNT(*) FROM lap WHERE board=?", (self.board(q),)).fetchone()[0]

    def ranks(self, board, first=1, last=1 << 30, names=None):
        rows = self.db.execute("""SELECT * FROM (SELECT name, score, stats, comment, at,
            ROW_NUMBER() OVER (ORDER BY score, at) AS rank FROM lap WHERE board=?) WHERE rank BETWEEN ? AND ? LIMIT 1000""",
                               (board, first, last)).fetchall()
        if names is not None:
            names = {n.lower() for n in names}
            rows = [r for r in rows if r[0].lower() in names]
        return [element("ranking", board_id=board, user_id=n, score=s, rank=r, stats=t, comment=c, replay_id=0, src_id=0,
                        create_time=stamp(a)) for n, s, t, c, a, r in rows]

    def rank_of(self, q):
        name = q.params.get("user_id") or q.player
        row = self.db.execute("SELECT score, at FROM lap WHERE board=? AND name=?", (self.board(q), name)).fetchone()
        if not row:
            return 0, name
        return 1 + self.db.execute("SELECT COUNT(*) FROM lap WHERE board=? AND (score<? OR (score=? AND at<?))",
                                   (self.board(q), row[0], row[0], row[1])).fetchone()[0], name

    def rank_one(self, q):
        rank, _ = self.rank_of(q)
        return grim(*(self.ranks(self.board(q), rank, rank) if rank else ()))

    def rank_would(self, q):
        return result(1 + self.db.execute("SELECT COUNT(*) FROM lap WHERE board=? AND score<?",
                                          (self.board(q), number(q.params.get("score")))).fetchone()[0])

    def rank_list(self, q):
        first = max(1, number(q.params.get("begin"), 1))
        return grim(*self.ranks(self.board(q), first, min(number(q.params.get("end"), first + 99), first + 199)))

    def rank_named(self, q): return grim(*self.ranks(self.board(q), names=words(q.params.get("user_id_csv"))[:200]))
    def rank_friends(self, q): return grim(*self.ranks(self.board(q), names=self.friend_names(q.player) + [q.player]))

    def rank_boards(self, q):
        first = max(1, number(q.params.get("begin"), 1))
        last = min(number(q.params.get("end"), first + 9), first + 99)
        return grim(*(r for b in words(q.params.get("board_id"))[:50] for r in self.ranks(number(b), first, last)))

    def rank_update(self, q):
        score, board = number(q.params.get("score"), None), self.board(q)
        if score is None:
            raise Denied
        self.db.execute("""INSERT INTO lap VALUES(?,?,?,?,?,?) ON CONFLICT(board, name) DO UPDATE SET score=excluded.score,
            stats=excluded.stats, comment=excluded.comment, at=excluded.at WHERE excluded.score<score""",
                        (board, q.player, score, q.params.get("stats", "")[:MAX_TEXT], q.params.get("comment", "")[:256], now()))
        return result(self.rank_of(q)[0])

    # -- who finished a race when, as every player's own PC measured it

    def race_put(self, q):
        world = q.params.get("world_id", "")[:64]
        old = time.time() - 3600
        self.races = {k: v for k, v in self.races.items() if v["at"] > old}
        if world not in self.races and len(self.races) >= 1000:
            raise Denied
        race = self.races.setdefault(world, {"at": 0})
        race["at"] = time.time()
        if len(race) <= 64:
            race[self.number_of(q.player)] = number(q.params.get("my_time"))
        return self.race_get(q)

    def race_get(self, q):
        race = {k: v for k, v in self.races.get(q.params.get("world_id", "")[:64], {}).items() if k != "at"}
        return grim(*(element("raceumpire", rank=i, user_no=n, time=t)
                      for i, (n, t) in enumerate(sorted(race.items(), key=lambda e: e[1]), 1)))

    def number_of(self, name): return self.db.execute("SELECT no FROM player WHERE name=?", (name,)).fetchone()[0]

    # -- Quick Match (matching.py)

    def event_of(self, q):
        n = number(q.params.get("event_id"))
        if n not in self.matching.games and len(self.matching.games) >= 1000:
            self.matching.forget_idle()
            if len(self.matching.games) >= 1000:
                raise Denied
        return n

    def match_enter(self, q):
        self.matching.enter(self.event_of(q), q.player, self.number_of(q.player),
                            q.params.get("pdi_user_id", "")[:256], number(q.params.get("max_entry")))
        return result()

    def match_ask(self, q):
        state, room, left, waiting = self.matching.ask(self.event_of(q), q.player)
        return grim(element("result", 0), element("state", state), element("room_id", room or 0),
                    element("remaining_time", left), element("polling_time", 5),
                    *(element("user", user_id=e.name, user_no=e.number, eligible_migration=1, pdi_user_id=e.blob,
                              grid_order=i) for i, e in enumerate(waiting)))

    def match_created(self, q):
        room = number(q.params.get("room_id"))
        good = self.seat_of(room, q.player) == "owner" and self.matching.created(self.event_of(q), q.player, room)
        return grim(element("result", 0), element("state", "create" if good else "error"))

    def match_joinable(self, q):
        room = number(q.params.get("room_id"))
        if self.seat_of(room, q.player):
            self.matching.joinable(self.event_of(q), q.player, room, q.params.get("joinable", "") not in ("", "0", "false"))
        return result()

    def match_leave(self, q):
        self.matching.leave(self.event_of(q), q.player)
        return result()

    def match_status(self, q):
        # Nothing in 1.00 was seen to ask this; the names are the ones it reads.
        return grim(element("result", 0), *(element("event", event_id=n, room_count=r, user_count=u) for n, (r, u) in
                                            ((n, self.matching.busy(n)) for n in list(self.matching.games))))

    # -- the rest

    def unique_id(self, q):
        self.unique += 1
        return result(self.unique)

    def report(self, q):
        """A player reported another: for whoever runs the server to read."""
        self.spoken(q)
        file = os.path.join(self.store.folder, "reports.log")
        if not os.path.exists(file) or os.path.getsize(file) < 8 << 20:
            with open(file, "a", encoding="utf-8") as f:
                f.write(f"{stamp()} {q.player} about {q.params.get('user_id', '')[:16]!r}: {q.params.get('comment', '')[:1000]!r}\n")
        return result()


def now(): return int(time.time())
def words(s): return [w for w in re.split(r"[,\s]+", s or "") if w]


def number(s, default=0):
    """A whole number that fits the database, or the default."""
    try:
        n = int(float(s)) if "." in s else int(s)
    except (TypeError, ValueError, OverflowError):
        return default
    return n if -1 << 63 <= n < 1 << 63 else default
