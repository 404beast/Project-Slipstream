"""server/slipstream_server.py, without the game.

    python scripts/test/online_server.py [--runtime ../ps3recomp-slipstream]

Starts the server on free ports of this PC and plays both sides: web sign-in,
names and their keys, the server list, rooms (owner leaving, kick, refusals),
who gets which address, the relay, malformed input. With clang on the PATH or
at its default place it also builds the runtime's test_np_online.c and runs
the game's own room code against the server.
"""
import argparse
import asyncio
import os
import re
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
import slipstream_server as S                                              # noqa: E402
from matching import Matching                                              # noqa: E402

KEY_A, KEY_B = bytes([7]) * 32, bytes([9]) * 32


class Client:
    def __init__(self, port): self.port, self.req, self.pushes = port, 0, []

    async def open(self, name, key=bytes(32), p2p=3658):
        self.r, self.w = await asyncio.open_connection("127.0.0.1", self.port)
        kind, b = await self.call(S.HELLO, b"NPWR00000_00" + S.name16(name) + S.u16(p2p) + key)
        if kind == S.HELLO_ACK:
            self.id, self.token = struct.unpack(">I4xI", b[:12])
        return kind, b

    async def frame(self):
        kind, n = struct.unpack(">BH", await asyncio.wait_for(self.r.readexactly(3), 5))
        return kind, await self.r.readexactly(n)

    async def call(self, kind, body=b""):
        self.req += 1
        body = S.u32(self.req) + body
        self.w.write(bytes([kind]) + S.u16(len(body)) + body)
        while True:
            k, b = await self.frame()
            if k & 0xF0 == 0xA0:
                self.pushes.append((k, b))
                continue
            assert b[:4] == S.u32(self.req)
            return k, b[4:]

    async def hears(self, kind):
        while True:
            for i, (k, b) in enumerate(self.pushes):
                if k == kind:
                    del self.pushes[i]
                    return b
            self.pushes.append(await self.frame())


async def http(port, method, path, body=b"", cookie=None, chunked=False):
    r, w = await asyncio.open_connection("127.0.0.1", port)
    head = f"{method} {path} HTTP/1.1\r\nHost: play.example:{port}\r\n"
    if cookie:
        head += f"Cookie: {cookie}\r\n"
    if chunked:
        head += "Transfer-Encoding: chunked\r\n"
        body = b"".join(b"%x\r\n%s\r\n" % (len(c), c) for c in (body[:3], body[3:]) if c) + b"0\r\n\r\n"
    else:
        head += f"Content-Length: {len(body)}\r\n"
    w.write(head.encode() + b"\r\n" + body)
    data = await asyncio.wait_for(r.read(), 5)
    w.close()
    head, _, body = data.partition(b"\r\n\r\n")
    jar = [l.split(b": ", 1)[1].split(b";")[0].decode() for l in head.split(b"\r\n") if l.startswith(b"Set-Cookie")]
    return int(head.split()[1]), body, jar[0] if jar else None


def ticket(name, key): return b"SLPT" + S.u32(1) + S.name16(name) + S.u64(0) + b"UP9000".ljust(24, b"\0") + key


def command(name, **params):
    return (f"<grim><command>{name}</command><params>"
            + "".join(f'<param key="{k}">{v}</param>' for k, v in params.items()) + "</params></grim>").encode()


def error(answer):
    assert answer[0] == S.ERROR, answer
    return int.from_bytes(answer[1], "big")


def new_room(slots, password=b""): return bytes([slots]) + S.u32(0) + S.blob(b"") * 3 + password


async def services(port, homer, folder, web):
    """Every service, as the game asks it: two players and what they can and can't do to each other."""
    _, _, marge = await http(port, "POST", "/ap/ticket/login/0/", ticket("marge", KEY_B))

    async def ask(who, name, expect=200, **params):
        status, body, _ = await http(port, "POST", "/ap/x/", command(name, **params), who)
        assert status == expect, (name, status)
        return ElementTree.fromstring(body) if body else None

    async def page(path, expect=200, who=homer):
        status, body, _ = await http(port, "GET", path, b"", who)
        assert status == expect, (path, status)
        return ElementTree.fromstring(body) if body else None

    # Quick Match: one waits, two are brought together, a third comes along, a stranger is told no
    now = [0.0]
    rooms = {}
    m = Matching(rooms.get, lambda: now[0])
    m.enter(1, "a", 1)
    assert m.ask(1, "a")[0] == "matching" and m.ask(1, "x")[0] == "nohost"
    now[0] = 15
    m.ask(1, "a")
    m.enter(1, "b", 2)
    now[0] = 30
    assert m.ask(1, "a")[:3] == ("matching", None, 15) and m.ask(1, "b")[0] == "matching"
    now[0] = 45
    assert m.ask(1, "b")[0] == "matching" and m.ask(1, "a")[0] == "create" and m.ask(1, "b")[0] == "matching"
    assert not m.created(1, "a", 7)
    rooms[7] = (1, 16)
    assert m.ask(1, "a")[0] == "create" and m.created(1, "a", 7)
    assert m.ask(1, "b")[:2] == ("join", 7)
    m.enter(1, "c", 3)
    assert m.ask(1, "c")[:2] == ("join", 7)
    m.joinable(1, "a", 7, False)
    m.enter(1, "d", 4)
    assert m.ask(1, "d")[0] == "matching" and m.busy(1) == (1, 2)
    del rooms[7]                                                             # the room closed
    m.enter(1, "e", 5)
    now[0] += 19
    m.ask(1, "e")
    now[0] += 11
    assert m.ask(1, "e")[0] == "matching" and list(m.game(1).waiting) == ["e"]   # d went silent
    assert (await ask(homer, "matching.enterGame", event_id="800001", max_entry="16", nat_type="2",
                      pdi_user_id="aG9tZXI="))[0].text == "0"
    said = await ask(homer, "matching.joinGame", event_id="800001")
    assert said.findtext("state") == "matching" and int(said.findtext("remaining_time")) > 0
    assert said.find("user").get("user_id") == "homer" and said.find("user").get("pdi_user_id") == "aG9tZXI="
    await ask(homer, "matching.createGame", event_id="800001", room_id="99999")
    await ask(homer, "matching.leaveGame", event_id="800001")
    assert (await ask(homer, "matching.joinGame", event_id="800001")).findtext("state") == "nohost"

    # profiles, friends, presence
    await ask(homer, "profile.update", comment="hi &amp; bye", aspec_level="7", secret="x", user_id="marge")
    for path in ("/user/HOMER.xml", "/user/no/1.xml"):
        p = (await page(path)).find("profile-list/profile")
        assert p.findtext("comment") == "hi & bye" and p.find("secret") is None and p.findtext("nickname") == "homer"
        assert p.get("id") == p.findtext("id") == "homer" and p.get("aspec_level") == "7"
    assert (await page("/user/marge.xml")).find("profile-list/profile").find("comment") is None
    await page("/user/nobody.xml", 404)
    await page("/user/homer.xml", 403, None)
    await page("/user/..%2fserver.xml", 404)
    offers = (await page("/event/us/event_list.xml")).findall("event_list/event")
    quick = next(e for e in offers if e.findtext("id") == "8")               # what Quick Match looks for
    races = (await page("/event/us/event_8.xml")).findall("GameParameter/events/event")
    assert [r.find("event_id").get("value") for r in races] == quick.findtext("event_id_list").split(",")
    assert len(await page("/event/us/event_7.xml")) == 0
    own = Path(folder) / "events"                                            # a host's own instead
    own.mkdir()
    (own / "event_7.xml").write_text("<grim><mine/></grim>")
    assert (await page("/event/us/event_7.xml")).find("mine") is not None
    assert len((await page("/event/us/event_8.xml")).findall("GameParameter/events/event")) == len(races)
    assert [p.get("id") for p in (await ask(homer, "profile.getsimplefriendlist", order="A")).iter("profile")] == ["marge"]
    await ask(homer, "profile.setpresence", stats="in a lounge")
    seen = list(await ask(marge, "profile.getpresence", user_id="homer,marge,nobody"))
    assert [(e.get("id"), e.get("stats")) for e in seen] == [("homer", "in a lounge")]
    assert (await ask(homer, "profile.getuserstatisticsall")).find("user_statistics").get("user_count") == "2"

    # messages
    await ask(homer, "mail.send", 404, to="nobody", subject="", body="x")
    await ask(homer, "mail.send", to="Marge", subject="s", body="&lt;b&gt; \u00e9")
    m = (await ask(marge, "mail.getlist", mail_id="0", by="x")).find("gtmail")
    assert (m.get("from"), m.get("to"), m.get("body")) == ("homer", "marge", "<b> \u00e9") and "T" in m.get("create_time")
    assert len(await ask(marge, "mail.getlist", mail_id=m.get("mail_id"))) == 0
    await ask(homer, "mail.delete.to", mail_id=m.get("mail_id"))           # not the receiver: nothing happens
    assert len(await ask(marge, "mail.getlist", mail_id="0")) == 1
    await ask(marge, "mail.delete.to", mail_id=m.get("mail_id"))
    assert len(await ask(marge, "mail.getlist", mail_id="0")) == 0 and len(await ask(homer, "mail.getlist", mail_id="0")) == 1

    # gifts: taken once, and only by the one they are for
    await ask(homer, "itembox.send", receiver="marge", type="2", stats="car", comment="enjoy", mac="0")
    gift = (await ask(marge, "itembox.getidlist")).find("item").get("id")
    await ask(homer, "itembox.receive", 404, itembox_id=gift)
    assert (await ask(marge, "itembox.getlist")).find("item").get("stats") == "car"
    assert (await ask(marge, "itembox.receive", itembox_id=gift)).find("item").get("type") == "2"
    await ask(marge, "itembox.receive", 404, itembox_id=gift)

    # one player can't fill another's boxes, whatever they send
    await ask(homer, "itembox.send", 403, receiver="marge", type="2", stats="x" * (257 << 10))
    talk = web.services.talk
    for i in range(60):
        talk.clear()
        await ask(homer, "mail.send", to="marge", subject="", body=f"m{i}")
    assert [m.get("body") for m in await ask(marge, "mail.getlist", mail_id="0") if m.get("from") == "homer"] == [f"m{i}" for i in range(10, 60)]
    for i in range(21):
        talk.clear()
        await ask(homer, "itembox.send", 403 if i == 20 else 200, receiver="marge", type="2", stats="car")
    talk.clear()
    assert [(await http(port, "POST", "/ap/x/", command("mail.send", to="marge", body="x"), homer))[0] for _ in range(12)] == [200] * 10 + [403] * 2
    talk.clear()

    # a lounge and its comment board
    await page("/private_room/homer.xml", 404)
    lounge = await ask(homer, "room.updatePrivateRoom", user_id="marge", stats="open")
    assert lounge.findtext("user_id") == "homer"                            # one's own, whatever was asked
    lounge = await page("/private_room/homer.xml", who=marge)
    board = lounge.findtext("bbs_board_id")
    assert lounge.findtext("stats") == "open" and int(board) > 0
    ids = [(await ask(marge, "bbs2.createComment", board_id=board, thread_id="0", comment=f"c{i}")).findtext("result")
           for i in range(3)]
    listed = [c.get("comment") for c in await ask(homer, "bbs2.getCommentList", board_id=board, thread_id="0")]
    assert listed == ["c0", "c1", "c2"]
    older = await ask(homer, "bbs2.getCommentListOlder", board_id=board, thread_id="0", comment_id=ids[1])
    newer = await ask(homer, "bbs2.getCommentListNewer", board_id=board, thread_id="0", comment_id=ids[1])
    assert [c.get("comment") for c in older] == ["c0"] and [c.get("comment") for c in newer] == ["c2"]
    await ask(homer, "bbs2.deleteComment", thread_id="0", comment_id=ids[0])                # not the writer
    assert len(await ask(homer, "bbs2.getCommentList", board_id=board, thread_id="0")) == 3
    await ask(marge, "bbs2.deleteComment", thread_id="0", comment_id=ids[0])
    assert len(await ask(homer, "bbs2.getCommentList", board_id=board, thread_id="0")) == 2
    thread = (await ask(homer, "bbs2.createThread", board_id="5", title="t", comment="first")).findtext("result")
    t = (await ask(marge, "bbs2.getThreadList", board_id="5", thread_type="0")).find("thread")
    assert (t.get("thread_id"), t.get("title"), t.get("comment_count")) == (thread, "t", "1")

    # rankings: the best time stays
    for who, ms in ((homer, 90500), (marge, 90000), (homer, 91000)):
        await ask(who, "ranking.update", board_id="77", score=str(ms), stats="s", comment="")
    rows = [(r.get("rank"), r.get("user_id"), r.get("score")) for r in await ask(homer, "ranking.getList", board_id="77", begin="1", end="10")]
    assert rows == [("1", "marge", "90000"), ("2", "homer", "90500")]
    assert (await ask(homer, "ranking.getCount", board_id="77")).findtext("result") == "2"
    assert (await ask(marge, "ranking.calc2", board_id="77", user_id="homer")).find("ranking").get("rank") == "2"
    assert len(await ask(marge, "ranking.calc2", board_id="78", user_id="homer")) == 0
    assert (await ask(homer, "ranking.calcTemporary", board_id="77", score="89999")).findtext("result") == "1"
    assert [r.get("user_id") for r in await ask(homer, "ranking.getList2", board_id="77", user_id_csv="homer")] == ["homer"]
    assert len(await ask(homer, "ranking.getListFriend", board_id="77")) == 2
    await ask(homer, "ranking.update", 403, board_id="77", score="fast")

    # a race's result
    await ask(homer, "raceumpire.putResult", world_id="w1", my_time="5000", put_timer_ms="1")
    rows = await ask(marge, "raceumpire.putResult", world_id="w1", my_time="4000", put_timer_ms="1")
    assert [(r.get("rank"), r.get("user_no"), r.get("time")) for r in rows] == [("1", "2", "4000"), ("2", "1", "5000")]

    # what the server does not keep says so; lists nobody fills are empty
    await ask(homer, "photo.upload", 403)
    assert len(await page("/news/us/list.xml")) == 0
    await ask(homer, "ranking.getList", board_id="9" * 40, begin="-5", end="x")
    await ask(homer, "report.sendreport", user_id="marge", comment="rude\nline")


async def web_side(port, folder, web):
    status, body, _ = await http(port, "GET", "/init/us/serverlist.xml")
    servers = {e.findtext("name"): e for e in ElementTree.fromstring(body).iter("server")}
    assert status == 200 and {"grim_http", "gt5", "gt5p"} <= set(servers)
    main = servers["grim_http"]         # the address the player used
    assert main.findtext("url") == f"http://play.example:{port}" and main.findtext("host") == "play.example"
    assert {o.get("key"): o.get("value") for o in main.iter("option")}["maintenance"] == "0"

    # Before signing in the game asks for the time, in the one format it reads, and names its language.
    _, body, _ = await http(port, "POST", "/ap/locale/", command("servertime.get"))
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", ElementTree.fromstring(body).findtext("result"))
    _, body, _ = await http(port, "POST", "/ap/locale/", command("language.set", language="US/../x"))
    assert ElementTree.fromstring(body).findtext("result") == "USx"
    assert (await http(port, "GET", "/log/us/?QM=0"))[0] == 200

    assert (await http(port, "POST", "/ap/profile/", command("x")))[0] == 403          # not signed in
    status, body, cookie = await http(port, "POST", "/ap/ticket/login/0/?r=1", ticket("homer", KEY_A), chunked=True)
    assert status == 200 and cookie and ElementTree.fromstring(body).findtext("user_id") == "homer"
    assert (await http(port, "POST", "/ap/ticket/login/0/", ticket("HOMER", KEY_B)))[0] == 403
    assert (await http(port, "POST", "/ap/ticket/login/0/", ticket("a<b", KEY_B)))[0] == 403
    assert (await http(port, "POST", "/ap/ticket/login/0/", b"junk"))[0] == 403

    await services(port, cookie, folder, web)

    status, body, _ = await http(port, "POST", "/ap/nothing/", command("no.such"), cookie)
    assert status == 200 and ElementTree.fromstring(body).findtext("result") == "0"
    noted = (Path(folder) / "unknown_requests.log").read_text()
    assert "no.such" in noted and "SLPT" not in noted and KEY_A.decode() not in noted
    assert (await http(port, "GET", "/../../etc/passwd"))[0] == 404
    bomb = b'<!DOCTYPE a [<!ENTITY b "bbbb">]><grim><command>&b;</command></grim>'
    assert (await http(port, "POST", "/ap/x/", bomb, cookie))[0] == 200     # answered, never expanded
    for coding in ("utf-8", "utf-16", "cp037"):                              # nor hidden in another encoding
        try:
            S.parse(f'<?xml version="1.0" encoding="{coding}"?>'.encode("utf-16" if coding == "utf-16" else "ascii")
                    + bomb.decode().encode("utf-16-le" if coding == "utf-16" else coding))
            raise AssertionError(coding)
        except S.ElementTree.ParseError as e:
            assert coding == "cp037" or "DOCTYPE" in str(e), (coding, e)
    assert S.clean("a\x1b[2J\nb\x9b\u202e") == "a\\x1b[2J\\nb\\x9b\\u202e"        # nothing a player sends reaches the window raw
    # Asked before every Online screen: not 0, or the game signs in again.
    status, body, _ = await http(port, "POST", "/ap/misc/extend/", b"", cookie)
    assert status == 200 and b"<result>1</result>" in body
    assert (await http(port, "POST", "/ap/misc/extend/", b""))[0] == 403
    assert (await http(port, "POST", "/ap/ticket/logout/", b"", cookie))[0] == 200
    assert (await http(port, "POST", "/ap/x/", b"", cookie))[0] == 403


async def limits(port, rooms, web):
    """What one player can do to the others by asking too much, or for what is not theirs."""
    a, b, c = Client(port), Client(port), Client(port)
    for who, name in ((a, "ann"), (b, "bob"), (c, "cat")):
        assert (await who.open(name, KEY_B))[0] == S.HELLO_ACK
    room = (await a.call(S.CREATE_ROOM, new_room(4, b"open sez")))[1][:8]
    number = int.from_bytes(room, "big")
    assert [web.seat_of(number, n) for n in ("Ann", "bob")] == ["owner", None] and web.seat_of(999, "ann") is None
    join = room + S.blob(b"") + b"open sez"
    assert (await b.call(S.JOIN_ROOM, join))[0] == S.ROOM_JOINED
    assert (await a.call(S.KICK, room + S.u16(2)))[0] == S.OK
    assert error(await b.call(S.JOIN_ROOM, join)) == S.E_NOT_OWNER           # thrown out stays out

    # Quick Match: only the owner offers a room, only who is in it opens and closes it
    q = lambda who, **p: type("Q", (), {"player": who, "params": {"event_id": "4", "room_id": str(number), **p}})()
    m = web.services
    m.match_created(q("bob"))
    assert not m.matching.game(4).rooms
    m.match_created(q("ann"))
    m.match_joinable(q("bob", joinable="0"))
    assert m.matching.game(4).rooms[number][1]
    m.match_joinable(q("ann", joinable="0"))
    assert not m.matching.game(4).rooms[number][1]
    for i in range(1000):
        m.matching.game(10000 + i)
    m.match_enter(q("bob", event_id="99"))                                   # asked for once each, they don't block the rest
    assert len(m.matching.games) < 10

    # too long for everybody else's answers
    big = bytes([4]) + S.u32(0) + S.blob(bytes(5000)) + S.blob(b"") * 2
    assert error(await c.call(S.CREATE_ROOM, big)) == S.E_BAD_REQUEST
    assert error(await a.call(S.SET_ROOM_DATA, room + b"\0" + S.blob(bytes(5000)))) == S.E_BAD_REQUEST
    pc = rooms.players[c.id]
    pc.send(S.USERS, bytes(70000), 77)
    kind, body = await c.frame()
    assert (kind, body) == (S.ERROR, S.u32(77) + S.u32(S.E_LIMIT))

    # chat, then anything at all
    lobby = S.u64(1)
    assert (await c.call(S.JOIN_LOBBY, lobby + S.blob(b"")))[0] == S.LOBBY_JOINED
    said = [(await c.call(S.LOBBY_CHAT, lobby + S.u16(0) + S.blob(b"spam")))[0] for _ in range(13)]
    assert said == [S.OK] * 10 + [S.ERROR] * 3
    for i in range(400):
        c.w.write(bytes([S.HEARTBEAT]) + S.u16(4) + S.u32(1000 + i))
    try:
        while await asyncio.wait_for(c.r.read(4096), 5):
            pass
    except ConnectionError:
        pass
    await asyncio.sleep(0.1)
    assert c.id not in rooms.players and (await a.call(S.HEARTBEAT))[0] == S.OK

    # new names from one address in a day; an address of the new kind counts by its home
    assert S.home("2001:db8:1:2:3::4") == S.home("2001:db8:1:2:ffff::1") != S.home("2001:db8:1:3::4")
    assert S.home("::ffff:198.51.100.1") == "198.51.100.1"
    for i in range(S.MAX_NEW_NAMES):
        rooms.store.claim(f"new{i}", KEY_A, "198.51.100.1")
    try:
        rooms.store.claim("onemore", KEY_A, "198.51.100.1")
        raise AssertionError
    except S.Refused as e:
        assert e.code == S.E_LIMIT
    assert rooms.store.claim("new1", KEY_A, "198.51.100.1") and rooms.store.claim("elsewhere", KEY_A, "198.51.100.2")
    web.rates["192.0.2.1"] = S.Bucket(2, 0)
    assert [web.let_in("192.0.2.1") for _ in range(3)] == [True, True, False]
    for x in (a, b):
        x.w.close()


async def room_side(port, rooms):
    a, b, c = Client(port), Client(port), Client(port)
    assert error(await a.open("homer", KEY_B)) == S.E_NAME_TAKEN             # the web side's claim holds here
    assert (await a.open("homer", KEY_A))[0] == S.HELLO_ACK
    assert (await b.open("bart"))[0] == S.HELLO_ACK
    assert error(await c.open("bart")) == S.E_NAME_TAKEN
    assert (await c.open("lisa", p2p=3660))[0] == S.HELLO_ACK

    # a message to one player by name
    assert (await a.call(S.SEND_TO_USER, S.name16("Bart") + S.blob(b"hi")))[0] == S.OK
    assert await b.hears(S.USER_MSG) == S.name16("homer") + S.blob(b"hi")
    assert (await a.call(S.SEND_TO_USER, bytes(16) + S.blob(b"come")))[0] == S.OK     # to everybody else
    assert await b.hears(S.USER_MSG) == S.name16("homer") + S.blob(b"come")
    assert error(await a.call(S.SEND_TO_USER, S.name16("nobody") + S.blob(b"hi"))) == S.E_NOT_FOUND
    assert error(await a.call(S.SEND_TO_USER, S.name16("bart") + S.blob(bytes(513)))) == S.E_BAD_REQUEST

    kind, joined = await a.call(S.CREATE_ROOM, new_room(2))
    room = joined[:8]
    assert kind == S.ROOM_JOINED
    kind, joined = await b.call(S.JOIN_ROOM, room + S.blob(b"b"))
    assert kind == S.ROOM_JOINED and joined[8:12] == S.u16(2) + S.u16(1)
    assert (await a.hears(S.MEMBER_JOINED))[8:14] == S.u16(2) + S.u32(b.id)
    assert error(await c.call(S.JOIN_ROOM, room + S.blob(b""))) == S.E_ROOM_FULL
    assert error(await c.call(S.JOIN_ROOM, S.u64(999) + S.blob(b""))) == S.E_NOT_FOUND
    assert error(await c.call(S.ROOM_MESSAGE, room + S.u16(0) + S.blob(b"x"))) == S.E_NOT_IN_ROOM
    assert error(await b.call(S.KICK, room + S.u16(1))) == S.E_NOT_OWNER
    assert error(await b.call(S.SET_ROOM_DATA, room + b"\0" + S.blob(b"x"))) == S.E_NOT_OWNER
    assert error(await b.call(S.JOIN_ROOM, b"\1")) == S.E_BAD_REQUEST        # cut short
    assert error(await b.call(0x77, b"")) == S.E_BAD_REQUEST

    # A closed room takes nobody; the search still lists it with its flags.
    assert (await a.call(S.SET_ROOM_DATA, room + b"\2" + S.blob(S.u32(S.FLAG_CLOSED))))[0] == S.OK
    kind, found = await c.call(S.SEARCH, S.u16(0) + S.u16(10))
    assert kind == S.ROOM_LIST and found[:4] == S.u16(1) * 2 and found[30:34] == S.u32(S.FLAG_CLOSED)
    assert error(await c.call(S.JOIN_ROOM, room + S.blob(b""))) == S.E_NOT_OWNER

    # The relay: only between two people of one room, only with the right token.
    loop, got = asyncio.get_running_loop(), {}

    class Socket(asyncio.DatagramProtocol):
        def __init__(self, who): got[who] = asyncio.Queue(); self.who = who
        def datagram_received(self, d, addr): got[self.who].put_nowait(d)
    socks = {}
    for who in (a, b, c):
        socks[who], _ = await loop.create_datagram_endpoint(lambda: Socket(who), remote_addr=("127.0.0.1", port))
        socks[who].sendto(b"PSNR\1" + S.u32(who.id) + S.u32(who.token) + bytes([127, 0, 0, 1]))
        assert (await asyncio.wait_for(got[who].get(), 5))[:5] == b"PSNR\x81"
    relay = lambda who, token, to: socks[who].sendto(b"PSNR\3" + S.u32(who.id) + S.u32(token) + S.u32(to.id) + b"car")
    relay(c, c.token, a)                    # not in the room
    relay(b, b.token ^ 1, a)                # not bart
    relay(b, b.token, a)
    assert await asyncio.wait_for(got[a].get(), 5) == b"PSNR\3" + S.u32(b.id) + b"car"
    assert got[a].empty()
    for s in socks.values():
        s.close()

    # A stream between two players, by the same rules. Both here are on one PC,
    # so the server says "directly"; from two PCs it says "through the relay".
    assert (await b.hears(S.ROUTE)) == room + S.u32(a.id) + b"\0"
    assert (await a.hears(S.ROUTE)) == room + S.u32(b.id) + b"\0"
    pa, pb = rooms.players[a.id], rooms.players[b.id]
    pb.addr, sent, send = "198.51.100.7", [], pb.send
    pb.send = lambda kind, body, req=None: sent.append((kind, body))
    rooms.route(pb, pa)
    pb.addr, pb.send = pa.addr, send
    assert sent == [(S.ROUTE, room + S.u32(a.id) + b"\1")]

    async def leg(kind, who, token, rest):
        c = Client(port)
        c.r, c.w = await asyncio.open_connection("127.0.0.1", port)
        body = S.u32(1) + S.u32(who.id) + S.u32(token) + rest
        c.w.write(bytes([kind]) + S.u16(len(body)) + body)
        return c

    async def refused(*what):
        c = await leg(*what)
        kind, body = await c.frame()
        assert kind == S.ERROR and not await c.r.read(1)
        return error((kind, body[4:]))
    to_a = S.u32(a.id) + S.u16(3658)
    assert await refused(S.STREAM_CONNECT, b, b.token ^ 1, to_a) == S.E_NO_HELLO
    assert await refused(S.STREAM_CONNECT, c, c.token, to_a) == S.E_NOT_FOUND      # not in the room
    assert await refused(S.STREAM_ACCEPT, a, a.token, S.u32(77)) == S.E_NOT_FOUND

    async def stream():
        one = await leg(S.STREAM_CONNECT, b, b.token, to_a)
        offer = await a.hears(S.STREAM_OFFER)
        assert offer[4:] == S.u32(b.id) + S.u16(3658)
        two = await leg(S.STREAM_ACCEPT, a, a.token, offer[:4])
        assert (await one.frame())[0] == (await two.frame())[0] == S.STREAM_READY
        return one, two
    one, two = await stream()
    big = bytes(range(256)) * 1024
    one.w.write(big)
    two.w.write(b"hello")
    assert await asyncio.wait_for(two.r.readexactly(len(big)), 5) == big and await one.r.readexactly(5) == b"hello"
    one.w.close()
    assert await asyncio.wait_for(two.r.read(), 5) == b""
    two.w.close()
    one, two = await stream()               # and one still open when its room ends, below

    # The owner's line drops: the room passes on. The last one out closes it.
    a.w.close()
    assert (await b.hears(S.MEMBER_LEFT))[8:] == S.u16(1) + S.u16(2)
    assert (await b.call(S.LEAVE_ROOM, room))[0] == S.OK and not rooms.rooms
    assert await asyncio.wait_for(one.r.read(), 5) == await asyncio.wait_for(two.r.read(), 5) == b""
    assert not pa.streams and not pb.streams and not rooms.offers

    # The same PC coming back takes its old, dead connection's place.
    a2 = Client(port)
    await a.open("homer", KEY_A)
    assert (await a2.open("homer", KEY_A))[0] == S.HELLO_ACK
    assert len([p for p in rooms.players.values() if p.name == "homer"]) == 1

    rank = lambda b: int.from_bytes(b[1], "big")
    assert rank(await b.call(S.RECORD_SCORE, S.u32(5) + b"\0" + S.u64(100) + S.blob(b""))) == 1
    assert rank(await c.call(S.RECORD_SCORE, S.u32(5) + b"\0" + S.u64(200) + S.blob(b"!"))) == 1
    assert rank(await b.call(S.RECORD_SCORE, S.u32(5) + b"\0" + S.u64(50) + S.blob(b""))) == 2
    kind, board = await b.call(S.GET_RANKING, S.u32(5) + S.u32(1) + S.u16(10))
    assert kind == S.RANKING and board[:6] == S.u32(2) + S.u16(2) and board[10:14] == b"lisa"
    for x in (a2, b, c):
        x.w.close()


def addresses():
    """Who is told to send where: one PC, one house, two houses, the host's own house."""
    class P:
        def __init__(self, addr, local, udp=None, reached="198.51.100.1", port=3658):
            self.addr, self.local_ip, self.udp, self.reached, self.p2p_port = addr, local, udp, reached, port
    rooms = S.Rooms.__new__(S.Rooms)
    rooms.public = "203.0.113.9"
    far1, far2 = P("192.0.2.1", "192.168.0.5", ("192.0.2.1", 50001)), P("192.0.2.7", "10.0.0.5", ("192.0.2.7", 61000))
    host = P("127.0.0.1", "127.0.0.1", ("127.0.0.1", 3658), "127.0.0.1")
    lan = P("192.168.1.20", "192.168.1.20", ("192.168.1.20", 3658), "192.168.1.10")
    # RFC 5737's example networks count as private to Python: name the far ones public here.
    real, S.private = S.private, lambda ip: not ip.startswith(("192.0.2.", "203.0.113."))
    try:
        e = rooms.endpoint
        assert e(far1, far2) == ("192.0.2.7", 61000)                 # through its router
        assert e(P("192.0.2.1", "192.168.0.6"), far1) == ("192.168.0.5", 3658)       # same house
        assert e(host, P("127.0.0.1", "127.0.0.1", port=3659)) == ("127.0.0.1", 3659)  # same PC
        assert e(lan, host) == ("192.168.1.10", 3658) and e(far1, host) == ("203.0.113.9", 3658)
        assert e(far1, lan) == ("203.0.113.9", 3658) and e(host, lan) == ("192.168.1.20", 3658)
    finally:
        S.private = real


def game_side(runtime, port, folder):
    clang = shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe"
    src = runtime / "libs/network/tests/test_np_online.c"
    if not (os.path.exists(clang) and src.exists()):
        return "skipped (no clang or no runtime)"
    exe = Path(folder) / "test_np_online.exe"
    subprocess.run([clang, "-std=gnu17", "-g", "-fsanitize=undefined", "-fsanitize-trap=undefined", "-w",
                    "-D_CRT_SECURE_NO_WARNINGS", "-I", str(runtime / "include"), "-o", str(exe), str(src),
                    *(str(runtime / "libs/network" / f) for f in ("sceNpBasic.c", "np_psnr.c", "psnr/psnr.c", "net_guard.c", "np_cloud.c",
                                                                 "np_path.c", "np_seal.c", "np_stream.c", "np_stun.c"))]
                   + (["-lws2_32"] if os.name == "nt" else []), check=True)
    r = subprocess.run([str(exe)], env={**os.environ, "PSNR_SERVER": f"127.0.0.1:{port}"}, capture_output=True,
                       text=True, timeout=60)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    return "passed"


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runtime", type=Path, default=ROOT.parent / "ps3recomp-slipstream")
    a = ap.parse_args()
    addresses()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for port in range(36900, 36990):            # TCP and UDP both have to be free
            try:
                tcp, web, rooms = await S.start("127.0.0.1", port, 0, folder)
                break
            except OSError:
                continue
        side = rooms.web
        await web_side(web.sockets[0].getsockname()[1], folder, side)
        await room_side(port, rooms)
        await limits(port, rooms, side)
        rooms.store.forget("homer")                 # the game's side signs in under it with its own key
        await asyncio.sleep(0.2)
        print("the game's room code against the server:", await asyncio.to_thread(game_side, a.runtime, port, folder))
        tcp.close()
        web.close()
        rooms.store.db.close()
    print("online_server: all passed")


if __name__ == "__main__":
    asyncio.run(main())
