"""Slipstream's own online server: sign-in, rooms, lobbies, chat and rankings.

    python server/slipstream_server.py [--host 0.0.0.0] [--port 36100] [--web-port 36180]
                                       [--data server_data] [--public-address A] [--no-relay]

One process, the standard library only, nothing from the game in it and no
connection to anybody else's server. Two sides share one list of players:

  rooms (TCP and UDP on --port)  the protocol of the runtime's
      libs/network/psnr/psnr.h: who is in which room, and how players reach
      each other. Race traffic goes between the players' PCs, and passes
      through here only where two of them can't reach each other (the relay).
  web (HTTP on --web-port)       what the game asks its web server: the server
      list, sign-in, and the /ap/ services.

A request the web side doesn't know is answered "result 0" and written to
<data>/unknown_requests.log, which is how the missing ones are found.

Nothing here is encrypted. Names belong to whoever used them first: each PC
sends a key made from its own secret and this server's name (so no other
server can use it), and the key's hash is kept beside the name. To free a
name, stop the server and run it once with --forget NAME.
"""
import argparse
import asyncio
import hashlib
import hmac
import ipaddress
import itertools
import os
import re
import secrets
import socket
import sqlite3
import struct
import sys
import time
from http.cookies import SimpleCookie, CookieError
from urllib.parse import parse_qs, unquote, urlsplit
from xml.etree import ElementTree

from services import Denied, Services, element, grim, result, stamp

ROOM_PORT, WEB_PORT = 36100, 36180
SILENT_S = 90               # the client says something every 20 s
MAX_BODY = 4 << 20          # a web request
MAX_PLAYERS, MAX_ROOMS, MAX_PER_ADDRESS = 1000, 500, 128
MAX_STREAMS = 64            # writers, two for each relayed stream
MAX_WEB_PER_ADDRESS = 64    # web requests under way at once
MAX_NEW_NAMES = 20          # a day, for one address
# What everybody in a room gets sent has to stay small, or one player makes the answers of all others too long to send.
MAX_SHARED, MAX_OWN, MAX_SMALL, MAX_SAID = 4096, 1024, 512, 4096
SESSION_S = 24 * 3600
LOBBIES, LOBBY_SLOTS = 4, 64

# requests
HELLO, HEARTBEAT = 0x01, 0x02
CREATE_ROOM, SEARCH, JOIN_ROOM, LEAVE_ROOM, SET_ROOM_DATA, ROOM_MESSAGE, KICK = range(0x10, 0x17)
SET_MEMBER_DATA, GRANT_OWNER, ROOM_CHAT = 0x17, 0x18, 0x19
RECORD_SCORE, GET_RANKING, GET_RANKING_BY_ID = 0x20, 0x21, 0x22
STREAM_CONNECT, STREAM_ACCEPT = 0x30, 0x31
LOBBY_LIST, JOIN_LOBBY, LEAVE_LOBBY, LOBBY_DATA, LOBBY_CHAT, USER_INFO, SET_USER_INFO, \
    SEND_TO_USER, FRIENDS, SET_PRESENCE = range(0x40, 0x4A)
# replies
HELLO_ACK, ERROR, ROOM_JOINED, ROOM_LIST, OK, STREAM_READY = 0x81, 0x8F, 0x90, 0x91, 0x93, 0x96
SCORE_RECORDED, RANKING, LOBBY_ENTRIES, LOBBY_JOINED, USERS, FRIEND_LIST = 0xB0, 0xB1, 0xC0, 0xC1, 0xC2, 0xC3
# pushes
FRIEND_CHANGED = 0xA0
MEMBER_JOINED, MEMBER_LEFT, ROOM_DATA, ROOM_MSG, KICKED = range(0xA1, 0xA6)
MEMBER_DATA, ROOM_CHAT_MSG, OWNER_CHANGED = 0xA8, 0xA9, 0xAA
LOBBY_MEMBER_IN, LOBBY_MEMBER_OUT, LOBBY_MEMBER_DATA, LOBBY_CHAT_MSG, USER_MSG = range(0xAB, 0xB0)
STREAM_OFFER, ROUTE = 0xA6, 0xA7

E_BAD_REQUEST, E_NOT_FOUND, E_ROOM_FULL, E_NOT_OWNER, E_NOT_IN_ROOM, E_LIMIT, \
    E_NO_HELLO, E_NAME_TAKEN, E_NO_RELAY, E_BAD_PASSWORD = range(1, 11)

# Room flags, as the title sets them (values from memory of RPCS3's headers).
FLAG_CLOSED = 0x40000000

NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{2,15}\Z")


class Refused(Exception):
    def __init__(self, code):
        self.code = code


class Reader:
    """Big-endian fields of one message; running past its end refuses it."""
    def __init__(self, data):
        self.d, self.p = data, 0

    def take(self, n):
        if self.p + n > len(self.d):
            raise Refused(E_BAD_REQUEST)
        self.p += n
        return self.d[self.p - n:self.p]

    def u8(self): return self.take(1)[0]
    def u16(self): return int.from_bytes(self.take(2), "big")
    def u32(self): return int.from_bytes(self.take(4), "big")
    def u64(self): return int.from_bytes(self.take(8), "big")
    def blob(self, most=0xFFFF):
        b = self.take(self.u16())
        if len(b) > most:
            raise Refused(E_BAD_REQUEST)
        return b

    def left(self): return len(self.d) - self.p


def u16(v): return struct.pack(">H", v)
def u32(v): return struct.pack(">I", v)
def u64(v): return struct.pack(">Q", v)
def blob(b): return u16(len(b)) + b
def name16(s): return s.encode("ascii").ljust(16, b"\0")
def text(b): return b.split(b"\0", 1)[0].decode("ascii", "replace")


def clean(s, keep=""):
    """What players send, for a log: a control character could rewrite the window it is shown in, or fake a line."""
    return "".join(c if " " <= c <= "~" or c in keep else c.encode("unicode_escape").decode() for c in str(s))


def log(*a):
    print(time.strftime("%H:%M:%S"), *map(clean, a), flush=True)


def home(addr):
    """One home's address: IPv4 as it is, of IPv6 the half a home is given, which can use all the rest."""
    a = ipaddress.ip_address(addr.split("%")[0])
    if a.version == 4:
        return str(a)
    return str(a.ipv4_mapped or ipaddress.ip_network((int(a) >> 64 << 64, 64)))


class Bucket:
    """So many at once, and so many a second after that."""
    def __init__(self, most, rate):
        self.most = self.has = most
        self.rate, self.at = rate, time.monotonic()

    def take(self, n=1):
        now = time.monotonic()
        self.has = min(self.most, self.has + (now - self.at) * self.rate) - n
        self.at = now
        return self.has >= 0

    def idle(self): return self.has + (time.monotonic() - self.at) * self.rate >= self.most


class NoDoctype(ElementTree.TreeBuilder):
    """The game never sends a DOCTYPE. In one, a few bytes can define gigabytes. Asked of the parser, not looked for
    in the bytes: those can be in any encoding."""
    def doctype(self, name, public, system):
        raise ElementTree.ParseError("a DOCTYPE")


def parse(body):
    return ElementTree.fromstring(body, ElementTree.XMLParser(target=NoDoctype()))


# --------------------------------------------------------------------------- storage

class Store:
    def __init__(self, folder):
        os.makedirs(folder, exist_ok=True)
        self.folder = folder
        self.made = {}          # (address, day) -> new names
        self.db = sqlite3.connect(os.path.join(folder, "server.db"), isolation_level=None)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS player(no INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE,
                key BLOB, seen INTEGER);
            CREATE TABLE IF NOT EXISTS profile(name TEXT COLLATE NOCASE, field TEXT, value TEXT,
                PRIMARY KEY(name, field));
            CREATE TABLE IF NOT EXISTS score(board INTEGER, name TEXT COLLATE NOCASE, score INTEGER,
                comment BLOB, at INTEGER, PRIMARY KEY(board, name));
        """)

    def claim(self, name, key, addr=None):
        """The player's number, or None when the name is another PC's. A name
        used without a key is open to all until a key claims it."""
        digest = hashlib.sha256(key).digest() if any(key) else None
        row = self.db.execute("SELECT no, key FROM player WHERE name=?", (name,)).fetchone()
        now = int(time.time())
        if not row:
            if addr:
                at = home(addr), now // 86400
                if self.made.get(at, 0) >= MAX_NEW_NAMES:
                    raise Refused(E_LIMIT)
                self.made = {k: v for k, v in self.made.items() if k[1] == at[1]}
                self.made[at] = self.made.get(at, 0) + 1
            return self.db.execute("INSERT INTO player(name, key, seen) VALUES(?,?,?)",
                                   (name, digest, now)).lastrowid
        if row[1] is not None and not (digest and hmac.compare_digest(row[1], digest)):
            return None
        self.db.execute("UPDATE player SET key=COALESCE(key, ?), seen=? WHERE no=?", (digest, now, row[0]))
        return row[0]

    def forget(self, name):
        n = self.db.execute("DELETE FROM player WHERE name=?", (name,)).rowcount
        Services(self)          # makes its tables, if this folder never had them
        for t in ("profile", "score", "lap", "lounge", "thread", "comment"):
            self.db.execute(f"DELETE FROM {t} WHERE name=?", (name,))
        for t in ("mail", "item"):
            self.db.execute(f"DELETE FROM {t} WHERE sender=? OR receiver=?", (name, name))
        return n

    def recent(self, n, but):
        """The names seen last, without this one."""
        return [r[0] for r in self.db.execute("SELECT name FROM player WHERE name<>? ORDER BY seen DESC LIMIT ?", (but, n))]

    def record(self, board, low_first, name, score, comment):
        old = self.db.execute("SELECT score FROM score WHERE board=? AND name=?", (board, name)).fetchone()
        if not old or (score < old[0] if low_first else score > old[0]):
            self.db.execute("REPLACE INTO score VALUES(?,?,?,?,?)", (board, name, score, comment, int(time.time())))
        return next((r for r, *e in self.ranking(board, low_first) if e[0].lower() == name.lower()), 0)

    def ranking(self, board, low_first=False):
        order = "ASC" if low_first else "DESC"
        rows = self.db.execute(f"SELECT name, score, comment, at FROM score WHERE board=? "
                               f"ORDER BY score {order}, at", (board,))
        return [(i, *r) for i, r in enumerate(rows, 1)]


# --------------------------------------------------------------------------- rooms

class Player:
    def __init__(self, writer):
        self.w = writer
        self.addr = writer.get_extra_info("peername")[0]
        self.reached = writer.get_extra_info("sockname")[0]   # what the player reached us at
        self.id = 0
        self.name = ""
        self.token = secrets.randbits(32) or 1
        self.p2p_port = 0
        self.udp = None          # (ip, port) its race socket is seen from
        self.local_ip = None
        self.room = self.lobby = None
        self.streams = set()     # writers of the relayed streams it is an end of
        self.info = b""
        self.presence = b""      # what the title says this player is doing
        self.watches = False     # wants to hear when a friend comes, goes or does something else
        self.heard = time.monotonic()
        self.slow = Bucket(240, 8)      # anything at all
        self.talk = Bucket(10, 1)       # what others get to read

    def speak(self, n=1):
        if not self.talk.take(n):
            raise Refused(E_LIMIT)

    def send(self, kind, body, req=None):
        """A reply carries the request's number, a push (0xAx) none."""
        if req is not None:
            body = u32(req) + body
        if len(body) > 0xFFFF:
            if req is None:
                return
            kind, body = ERROR, u32(req) + u32(E_LIMIT)     # or the game waits for an answer for ever
        if self.w.is_closing():
            return
        # Someone who stopped reading must not fill our memory.
        if self.w.transport.get_write_buffer_size() > 1 << 20:
            self.w.transport.abort()
            return
        self.w.write(bytes([kind]) + u16(len(body)) + body)


class Member:
    def __init__(self, player, number, data):
        self.player, self.id, self.data = player, number, data


class Group:
    """People who see each other: a room, or a lobby."""
    def __init__(self, number, slots):
        self.id, self.slots = number, slots
        self.members = {}
        self.owner = 0

    def add(self, player, data):
        if len(self.members) >= self.slots:
            raise Refused(E_ROOM_FULL)
        n = next(i for i in itertools.count(1) if i not in self.members)
        m = self.members[n] = Member(player, n, data)
        return m

    def of(self, player):
        m = next((m for m in self.members.values() if m.player is player), None)
        if not m:
            raise Refused(E_NOT_IN_ROOM)
        return m

    def push(self, kind, body, skip=None, to=0):
        for m in list(self.members.values()):
            if m.player is not skip and (not to or m.id == to):
                m.player.send(kind, u64(self.id) + (body(m.player) if callable(body) else body))


def room_number(room_id):
    """What a player types under Specify Room Number (the globe button in the
    Lobby). The game mixes the id with a fixed number of its own (0x0014994C)."""
    return room_id ^ 0xCC5CAEA6A4B30440


class Room(Group):
    def __init__(self, number, slots, flags, ext, internal, password):
        super().__init__(number, slots)
        self.flags, self.ext, self.internal, self.password = flags, ext, internal, password
        self.kicked = set()      # names; they stay out


def private(ip):
    a = ipaddress.ip_address(ip)
    return a.is_private or a.is_loopback


class Rooms:
    def __init__(self, store, relay=True, public_address=None):
        self.store, self.relay, self.public = store, relay, public_address
        self.players = {}       # id -> Player
        self.rooms = {}
        self.lobbies = {i: Group(i, LOBBY_SLOTS) for i in range(1, LOBBIES + 1)}
        self.next_player, self.next_room = itertools.count(1), itertools.count(1)
        self.per_addr = {}
        self.udp = None
        self.offers = {}        # stream id -> (for whom, future of who took it)
        self.next_stream = itertools.count(1)
        self.handlers = {
            HEARTBEAT: lambda p, r: (OK, b""), CREATE_ROOM: self.create, SEARCH: self.search,
            JOIN_ROOM: self.join, LEAVE_ROOM: self.leave, SET_ROOM_DATA: self.set_room_data,
            ROOM_MESSAGE: self.message, ROOM_CHAT: self.chat, KICK: self.kick,
            SET_MEMBER_DATA: self.set_member_data, GRANT_OWNER: self.grant,
            RECORD_SCORE: self.record, GET_RANKING: self.ranking, GET_RANKING_BY_ID: self.ranking_by_id,
            LOBBY_LIST: self.lobby_list, JOIN_LOBBY: self.join_lobby, LEAVE_LOBBY: self.leave_lobby,
            LOBBY_DATA: self.lobby_data, LOBBY_CHAT: self.lobby_chat,
            USER_INFO: self.user_info, SET_USER_INFO: self.set_user_info, SEND_TO_USER: self.send_to_user,
            FRIENDS: self.friends, SET_PRESENCE: self.set_presence,
        }

    # -- connections

    async def serve(self, reader, writer):
        p = Player(writer)
        if self.per_addr.get(p.addr, 0) >= MAX_PER_ADDRESS or len(self.players) >= MAX_PLAYERS:
            writer.close()
            return
        self.per_addr[p.addr] = self.per_addr.get(p.addr, 0) + 1
        try:
            while True:
                wait = SILENT_S if p.id else 10
                kind, n = struct.unpack(">BH", await asyncio.wait_for(reader.readexactly(3), wait))
                data = await asyncio.wait_for(reader.readexactly(n), wait)
                p.heard = time.monotonic()
                if n < 4 or not p.slow.take():
                    break
                req = int.from_bytes(data[:4], "big")
                try:
                    if kind == HELLO:
                        answer = self.hello(p, Reader(data[4:]))
                    elif not p.id and kind in (STREAM_CONNECT, STREAM_ACCEPT):
                        await self.stream(kind, Reader(data[4:]), p, req, reader)
                        break
                    elif not p.id:
                        raise Refused(E_NO_HELLO)
                    elif kind not in self.handlers:
                        raise Refused(E_BAD_REQUEST)
                    else:
                        answer = self.handlers[kind](p, Reader(data[4:]))
                    p.send(*answer, req=req)
                except Refused as e:
                    p.send(ERROR, u32(e.code), req)
                    if not p.id:
                        break
                await writer.drain()
        except (asyncio.IncompleteReadError, asyncio.TimeoutError, ConnectionError, OSError):
            pass
        finally:
            self.gone(p)
            self.per_addr[p.addr] -= 1
            if not self.per_addr[p.addr]:
                del self.per_addr[p.addr]
            writer.close()

    def hello(self, p, r):
        r.take(12)
        name, port = text(r.take(16)), r.u16()
        key = r.take(32) if r.left() >= 32 else bytes(32)
        if p.id or not NAME.match(name):
            raise Refused(E_BAD_REQUEST)
        if self.store.claim(name, key, p.addr) is None:
            raise Refused(E_NAME_TAKEN)
        for old in list(self.players.values()):
            if old.name.lower() == name.lower():
                # The same PC back after a dropped line replaces its old self;
                # without a key nobody can tell, so then the first one stays.
                if not any(key):
                    raise Refused(E_NAME_TAKEN)
                self.gone(old)
                old.w.close()
        p.id, p.name, p.p2p_port = next(self.next_player), name, port
        self.players[p.id] = p
        log(f"{name} is on, from {p.addr}")
        self.tell_friends(p)
        return HELLO_ACK, u32(p.id) + ipaddress.ip_address(p.addr).packed[-4:] + u32(p.token) + bytes([self.relay])

    def gone(self, p):
        if self.players.get(p.id) is not p:
            return
        self.leave_room(p)
        self.leave_group(p)
        del self.players[p.id]
        self.tell_friends(p, gone=True)
        log(f"{p.name} left")

    # -- where to reach a player

    def endpoint(self, viewer, peer):
        """The address `viewer` should send race traffic for `peer` to."""
        here = ipaddress.ip_address(peer.addr)
        port = peer.udp[1] if peer.udp else peer.p2p_port
        if here.is_loopback:                       # plays on the PC the server runs on
            if ipaddress.ip_address(viewer.addr).is_loopback:
                return "127.0.0.1", peer.p2p_port
            if private(viewer.addr):
                return viewer.reached, peer.p2p_port
            return self.public or viewer.reached, peer.p2p_port
        if viewer.addr == peer.addr:               # behind the same router, or the same PC
            return peer.local_ip or peer.addr, peer.p2p_port
        if private(peer.addr) and not private(viewer.addr) and self.public:
            return self.public, peer.p2p_port      # next to the server, seen from outside
        return (peer.udp[0] if peer.udp else peer.addr), port

    def datagram(self, data, addr):
        if data[:4] != b"PSNR" or len(data) < 13:
            return
        who, token = struct.unpack(">II", data[5:13])
        p = self.players.get(who)
        if not p or p.token != token:
            return
        if data[4] == 1 and len(data) >= 17:
            near = str(ipaddress.ip_address(data[13:17]))
            # Only an address inside a home: others in it send their race packets there.
            p.udp, p.local_ip = addr[:2], near if private(near) or near == p.addr else None
            self.udp.sendto(b"PSNR\x81" + ipaddress.ip_address(addr[0]).packed[-4:] + u16(addr[1]), addr)
        elif data[4] == 3 and self.relay and len(data) >= 17:
            to = self.players.get(int.from_bytes(data[13:17], "big"))
            # Only between people in one room, so this carries races and nothing else.
            if to and to.udp and p.room and to.room is p.room:
                self.udp.sendto(b"PSNR\x03" + u32(p.id) + data[17:], to.udp)

    # The title also opens a TCP stream to a player it meets (some kilobytes in
    # an evening; the race itself is datagrams). A router, and the firewall of
    # Windows, turn that away where a punched datagram gets through, so between
    # two PCs it always goes through here.

    def route(self, viewer, peer):
        same_pc = viewer.addr == peer.addr and (ipaddress.ip_address(peer.addr).is_loopback
                                                or viewer.local_ip and viewer.local_ip == peer.local_ip)
        viewer.send(ROUTE, u64(viewer.room.id if viewer.room else 0) + u32(peer.id)
                    + bytes([self.relay and not same_pc]))

    async def stream(self, kind, r, p, req, reader):
        """A connection of its own: one end of a relayed stream."""
        me = self.players.get(r.u32())
        if not me or me.token != r.u32():
            raise Refused(E_NO_HELLO)
        if not self.relay:
            raise Refused(E_NO_RELAY)
        if kind == STREAM_ACCEPT:
            to, taken, ended = self.offers.pop(r.u32(), (None, None, None))
            if to is not me or taken.done():
                raise Refused(E_NOT_FOUND)
            taken.set_result((me, p, req, reader))
            await ended.wait()
            return
        to, port = self.players.get(r.u32()), r.u16()
        # As with datagrams: only between people in one room.
        if not to or not me.room or to.room is not me.room:
            raise Refused(E_NOT_FOUND)
        if len(me.streams) >= MAX_STREAMS or len(to.streams) >= MAX_STREAMS:
            raise Refused(E_LIMIT)
        number, taken, ended = next(self.next_stream), asyncio.get_running_loop().create_future(), asyncio.Event()
        self.offers[number] = to, taken, ended
        to.send(STREAM_OFFER, u32(number) + u32(me.id) + u16(port))
        try:
            _, q, q_req, q_reader = await asyncio.wait_for(taken, 10)
        except asyncio.TimeoutError:
            raise Refused(E_NOT_FOUND) from None
        finally:
            self.offers.pop(number, None)
        ends = {p.w, q.w}
        for w in ends:      # a quiet stream stays open in the players' routers
            sock = w.get_extra_info("socket")
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            if hasattr(socket, "TCP_KEEPIDLE"):
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 60)
        me.streams |= ends
        to.streams |= ends
        try:
            p.send(STREAM_READY, b"", req)
            q.send(STREAM_READY, b"", q_req)
            await asyncio.gather(self.pump(reader, q.w), self.pump(q_reader, p.w))
        finally:
            me.streams -= ends
            to.streams -= ends
            p.w.close()
            q.w.close()
            ended.set()

    async def pump(self, source, sink):
        try:
            while data := await source.read(1 << 14):
                sink.write(data)
                await sink.drain()
            sink.write_eof()
        except (ConnectionError, OSError, RuntimeError):
            sink.close()

    # -- rooms

    def member_entry(self, viewer, room, m):
        ip, port = self.endpoint(viewer, m.player)
        return (u16(m.id) + u32(m.player.id) + name16(m.player.name) + ipaddress.ip_address(ip).packed[-4:]
                + u16(port) + bytes([m.id == room.owner]) + blob(m.data))

    def joined(self, room, me):
        body = (u64(room.id) + u16(me.id) + u16(room.owner) + bytes([room.slots]) + u32(room.flags)
                + blob(room.ext) + blob(room.internal) + bytes([len(room.members)]))
        return ROOM_JOINED, body + b"".join(self.member_entry(me.player, room, m) for m in room.members.values())

    def create(self, p, r):
        slots, flags = r.u8(), r.u32()
        ext, internal, mine = r.blob(MAX_SHARED), r.blob(MAX_SHARED), r.blob(MAX_OWN)
        if not 1 <= slots <= 64:
            raise Refused(E_BAD_REQUEST)
        if len(self.rooms) >= MAX_ROOMS:
            raise Refused(E_LIMIT)
        self.leave_room(p)
        room = Room(next(self.next_room), slots, flags, ext, internal, r.take(8) if r.left() >= 8 else None)
        me = room.add(p, mine)
        room.owner = me.id
        self.rooms[room.id] = p.room = room
        log(f"{p.name} opened room {room.id} for {slots}{' with a password' if room.password else ''}, "
            f"room number {room_number(room.id)}")
        return self.joined(room, me)

    def join(self, p, r):
        room = self.rooms.get(r.u64())
        mine = r.blob(MAX_OWN)
        if not room:
            raise Refused(E_NOT_FOUND)
        if p.room is room:
            raise Refused(E_BAD_REQUEST)
        if room.flags & FLAG_CLOSED or p.name.lower() in room.kicked:
            raise Refused(E_NOT_OWNER)
        if room.password and not hmac.compare_digest(room.password, r.take(8) if r.left() >= 8 else bytes(8)):
            p.slow.take(9)          # guessing gets slow
            raise Refused(E_BAD_PASSWORD)
        if len(room.members) >= room.slots:
            raise Refused(E_ROOM_FULL)
        self.leave_room(p)
        me = room.add(p, mine)
        p.room = room
        for m in room.members.values():
            if m is not me:
                self.route(p, m.player)
                self.route(m.player, p)
        room.push(MEMBER_JOINED, lambda viewer: self.member_entry(viewer, room, me), skip=p)
        log(f"{p.name} joined room {room.id} ({len(room.members)} of {room.slots})")
        return self.joined(room, me)

    def leave_room(self, p):
        room, p.room = p.room, None
        if not room:
            return
        for w in list(p.streams):
            w.close()
        m = room.of(p)
        del room.members[m.id]
        if not room.members:
            del self.rooms[room.id]
            log(f"room {room.id} closed")
            return
        if room.owner == m.id:
            room.owner = next(iter(room.members))      # the one who has been here longest
        room.push(MEMBER_LEFT, u16(m.id) + u16(room.owner))

    def in_room(self, p, r, owner=False):
        room = p.room
        if not room or room.id != r.u64():
            raise Refused(E_NOT_IN_ROOM)
        if owner and room.of(p).id != room.owner:
            raise Refused(E_NOT_OWNER)
        return room

    def leave(self, p, r):
        self.in_room(p, r)
        self.leave_room(p)
        return OK, b""

    def set_room_data(self, p, r):
        room = self.in_room(p, r, owner=True)
        which, data = r.u8(), r.blob(MAX_SHARED)
        if which == 0:
            room.ext = data
        elif which == 1:
            room.internal = data
        elif which == 2 and len(data) == 4:
            room.flags = int.from_bytes(data, "big")
        else:
            raise Refused(E_BAD_REQUEST)
        room.push(ROOM_DATA, bytes([which]) + blob(data), skip=p)
        return OK, b""

    def set_member_data(self, p, r):
        room = self.in_room(p, r)
        m, data = room.members.get(r.u16()), r.blob(MAX_OWN)
        if not m:
            raise Refused(E_NOT_FOUND)
        if m.player is not p and room.of(p).id != room.owner:
            raise Refused(E_NOT_OWNER)
        m.data = data
        room.push(MEMBER_DATA, u16(m.id) + blob(data))
        return OK, b""

    def say(self, p, group, r, kind, echo=False):
        """echo: the sender hears it too. The title shows its own chat only when it comes back."""
        to, words, me = r.u16(), r.blob(MAX_SAID), group.of(p)
        if to and to not in group.members:
            raise Refused(E_NOT_FOUND)
        if kind != ROOM_MSG:        # that one is the game's own
            p.speak()
        group.push(kind, u16(me.id) + u16(to) + blob(words), to=to, skip=None if to or echo else p)
        return OK, b""

    def message(self, p, r): return self.say(p, self.in_room(p, r), r, ROOM_MSG)
    def chat(self, p, r): return self.say(p, self.in_room(p, r), r, ROOM_CHAT_MSG, echo=True)

    def kick(self, p, r):
        room = self.in_room(p, r, owner=True)
        m = room.members.get(r.u16())
        if not m or m.player is p:
            raise Refused(E_NOT_FOUND)
        room.kicked.add(m.player.name.lower())
        m.player.send(KICKED, u64(room.id))
        self.leave_room(m.player)
        return OK, b""

    def grant(self, p, r):
        room = self.in_room(p, r, owner=True)
        now = r.u16()
        if now not in room.members:
            raise Refused(E_NOT_FOUND)
        was, room.owner = room.owner, now
        room.push(OWNER_CHANGED, u16(was) + u16(now))
        return OK, b""

    def search(self, p, r):
        start, most = r.u16(), r.u16()
        rooms = list(self.rooms.values())
        body, n = b"", 0
        for room in rooms[start:start + most]:
            e = (u64(room.id) + name16(room.members[room.owner].player.name) + bytes([len(room.members), room.slots])
                 + u32(room.flags) + blob(room.ext))
            if len(body) + len(e) > 60000:
                break
            body, n = body + e, n + 1
        return ROOM_LIST, u16(len(rooms)) + u16(n) + body

    # -- lobbies

    def lobby_list(self, p, r):
        return LOBBY_ENTRIES, bytes([len(self.lobbies)]) + b"".join(
            u64(l.id) + u16(len(l.members)) + u16(l.slots) for l in self.lobbies.values())

    def leave_group(self, p):
        lobby, p.lobby = p.lobby, None
        if lobby:
            m = lobby.of(p)
            del lobby.members[m.id]
            lobby.push(LOBBY_MEMBER_OUT, u16(m.id))

    def join_lobby(self, p, r):
        lobby, data = self.lobbies.get(r.u64()), r.blob(MAX_OWN)
        if not lobby:
            raise Refused(E_NOT_FOUND)
        self.leave_group(p)
        me = lobby.add(p, data)
        p.lobby = lobby
        entry = lambda m: u16(m.id) + name16(m.player.name) + blob(m.data)
        lobby.push(LOBBY_MEMBER_IN, entry(me), skip=p)
        return LOBBY_JOINED, (u64(lobby.id) + u16(me.id) + u16(lobby.slots) + u16(len(lobby.members))
                              + b"".join(entry(m) for m in lobby.members.values()))

    def in_lobby(self, p, r):
        if not p.lobby or p.lobby.id != r.u64():
            raise Refused(E_NOT_IN_ROOM)
        return p.lobby

    def leave_lobby(self, p, r):
        self.in_lobby(p, r)
        self.leave_group(p)
        return OK, b""

    def lobby_data(self, p, r):
        lobby = self.in_lobby(p, r)
        m = lobby.of(p)
        m.data = r.blob(MAX_OWN)
        lobby.push(LOBBY_MEMBER_DATA, u16(m.id) + blob(m.data))
        return OK, b""

    def lobby_chat(self, p, r): return self.say(p, self.in_lobby(p, r), r, LOBBY_CHAT_MSG)

    def set_user_info(self, p, r):
        p.info = r.blob(MAX_OWN)
        return OK, b""

    def send_to_user(self, p, r):
        """A short message from one player's game to another's: the host of a
        room sends its settings to whoever joins like this. With no name: to
        everybody who is not in a room with the sender (an invitation)."""
        name, words = text(r.take(16)).lower(), r.blob()
        to = next((q for q in self.players.values() if q.name.lower() == name), None)
        if len(words) > MAX_SMALL:
            raise Refused(E_BAD_REQUEST)
        if not name:
            p.speak(3)
            beside = {m.player for g in self.rooms.values() if any(m.player is p for m in g.members.values())
                      for m in g.members.values()} | {p}
            for q in self.players.values():
                if q not in beside:
                    q.send(USER_MSG, name16(p.name) + blob(words))
            return OK, b""
        if not to:
            raise Refused(E_NOT_FOUND)
        if not p.room or to.room is not p.room:     # in a room it is how the host's game sends its settings
            p.speak()
        to.send(USER_MSG, name16(p.name) + blob(words))
        return OK, b""

    # -- friends: a server is a circle of people who know its address, so all are

    @staticmethod
    def friend(name, on):
        """name | 0 offline, 1 on, 2 on and says what they do | that, as the title wrote it"""
        return name16(name) + bytes([(1 + bool(on.presence)) if on else 0]) + blob(on.presence if on else b"")

    def friends(self, p, r):
        p.watches = True
        on = {q.name.lower(): q for q in self.players.values()}
        names = [n for n in self.store.recent(100, p.name)]
        return FRIEND_LIST, bytes([len(names)]) + b"".join(self.friend(n, on.get(n.lower())) for n in names)

    def tell_friends(self, p, gone=False):
        for q in self.players.values():
            if q.watches and q is not p:
                q.send(FRIEND_CHANGED, self.friend(p.name, None if gone else p))

    def set_presence(self, p, r):
        said = r.blob()
        if len(said) > MAX_SMALL:
            raise Refused(E_BAD_REQUEST)
        if said != p.presence:
            p.presence = said
            self.tell_friends(p)
        return OK, b""

    def user_info(self, p, r):
        on = {q.name.lower(): q for q in self.players.values()}
        found = [on[n] for n in dict.fromkeys(text(r.take(16)).lower() for _ in range(r.u8())) if n in on]
        return USERS, bytes([len(found)]) + b"".join(
            name16(q.name) + u64(q.lobby.id if q.lobby else 0) + u64(q.room.id if q.room else 0) + blob(q.info)
            for q in found)

    # -- rankings

    def record(self, p, r):
        board, order, score = r.u32(), r.u8(), int.from_bytes(r.take(8), "big", signed=True)
        return SCORE_RECORDED, u32(self.store.record(board, order == 1, p.name, score, r.blob()[:64]))

    @staticmethod
    def rank_entry(rank, name, score, comment, at):
        return u32(rank) + name16(name) + struct.pack(">q", score) + blob(comment) + u64(at)

    def ranking(self, p, r):
        rows = self.store.ranking(r.u32())
        start, n = max(r.u32(), 1), min(r.u16(), 100)
        part = rows[start - 1:start - 1 + n]
        return RANKING, u32(len(rows)) + u16(len(part)) + b"".join(self.rank_entry(*e) for e in part)

    def ranking_by_id(self, p, r):
        rows = self.store.ranking(r.u32())
        by = {e[1].lower(): e for e in rows}
        names = [text(r.take(16)) for _ in range(min(r.u16(), 100))]
        return RANKING, u32(len(rows)) + u16(len(names)) + b"".join(
            self.rank_entry(*by.get(n.lower(), (0, "", 0, b"", 0))) for n in names)


class Datagrams(asyncio.DatagramProtocol):
    def __init__(self, rooms): self.rooms = rooms
    def connection_made(self, t): self.rooms.udp = t
    def datagram_received(self, data, addr): self.rooms.datagram(data, addr)
    def error_received(self, exc): pass


# --------------------------------------------------------------------------- web

class Request:
    def __init__(self, method, target, headers, body):
        u = urlsplit(target)
        self.method, self.path, self.query = method, unquote(u.path), parse_qs(u.query)
        self.headers, self.body = headers, body
        self.command, self.params = None, {}
        self.player = None
        self.addr = ""
        self.cookies = []       # to set


class Web:
    def __init__(self, store, rooms):
        self.store, self.rooms = store, rooms
        self.trace = False      # log what each request and reply says (never tickets)
        self.sessions = {}      # cookie -> (name, number, expires)
        self.unknown = os.path.join(store.folder, "unknown_requests.log")
        self.services = Services(store, self.room_of, self.seat_of)
        self.busy, self.rates = {}, {}      # address -> requests under way, and how many it may still make

    def room_of(self, number):
        room = self.rooms.rooms.get(number)
        return (len(room.members), room.slots) if room else None

    def seat_of(self, number, name):
        """What a player is in a room: "owner", "member" or None."""
        room = self.rooms.rooms.get(number)
        m = room and next((m for m in room.members.values() if m.player.name.lower() == name.lower()), None)
        return m and ("owner" if m.id == room.owner else "member")

    def let_in(self, addr):
        if len(self.rates) > 1000:
            self.rates = {k: v for k, v in self.rates.items() if not v.idle()}
        return self.rates.setdefault(addr, Bucket(600, 40)).take() and self.busy.get(addr, 0) < MAX_WEB_PER_ADDRESS

    async def serve(self, reader, writer):
        addr = home((writer.get_extra_info("peername") or ("0.0.0.0",))[0])
        if not self.let_in(addr):
            writer.close()
            return
        self.busy[addr] = self.busy.get(addr, 0) + 1
        try:
            await self.one(reader, writer, addr)
        finally:
            self.busy[addr] -= 1
            if not self.busy[addr]:
                del self.busy[addr]

    async def one(self, reader, writer, addr):
        try:
            q, status, body, kind = None, 400, b"", "text/xml"
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 15)
            lines = head.decode("latin-1").split("\r\n")
            method, target, _ = lines[0].split(" ", 2)
            headers = {k.strip().lower(): v.strip() for k, _, v in (l.partition(":") for l in lines[1:] if l)}
            if "100-continue" in headers.get("expect", "").lower():
                writer.write(b"HTTP/1.1 100 Continue\r\n\r\n")
            data = await asyncio.wait_for(self.read_body(reader, headers), 60)
            if data is None:
                status = 413
            else:
                q = Request(method, target, headers, data)
                q.addr = addr
                status, body, kind = self.answer(q)
            log(f"web {status} {method} {target if self.trace else urlsplit(target).path} {q and q.command or ''}")
            said = headers.get("x-gt-log", "")
            if said.startswith("ADHOC"):        # the game's own report of an error in one of its menus
                log(f"  a game menu failed: {said[:600]}")
            if self.trace and q:
                sent = b"(ticket)" if b"SLPT" in data else data[:4000]
                log("  headers " + " | ".join(f"{k}: {v}" for k, v in headers.items() if k != "cookie"))
                log(f"  sent    {sent.decode('utf-8', 'backslashreplace')}")
                log(f"  replied {body[:4000].decode('utf-8', 'backslashreplace')}")
            extra = "".join(f"Set-Cookie: {c}\r\n" for c in (q.cookies if q else ()))
            writer.write(f"HTTP/1.1 {status} {'OK' if status == 200 else 'Error'}\r\nContent-Type: {kind}\r\n"
                         f"Content-Length: {len(body)}\r\n{extra}Connection: close\r\n\r\n".encode("latin-1")
                         + (b"" if method == "HEAD" else body))
            await asyncio.wait_for(writer.drain(), 60)
        except (asyncio.IncompleteReadError, asyncio.TimeoutError, asyncio.LimitOverrunError,
                ConnectionError, OSError, ValueError):
            pass
        finally:
            writer.close()

    @staticmethod
    async def read_body(reader, headers):
        if "chunked" not in headers.get("transfer-encoding", ""):
            n = int(headers.get("content-length") or 0)
            return None if not 0 <= n <= MAX_BODY else await reader.readexactly(n)
        data = b""
        while True:
            n = int((await reader.readline()).split(b";")[0], 16)
            if n < 0 or len(data) + n > MAX_BODY:
                return None
            data += await reader.readexactly(n)
            await reader.readline()
            if not n:
                return data

    def answer(self, q):
        path = re.sub(r"/{2,}", "/", q.path)
        try:
            cookie = SimpleCookie(q.headers.get("cookie", "")).get("slipstream")
        except CookieError:
            cookie = None
        s = cookie and self.sessions.get(cookie.value)
        if s and s[2] > time.time():
            q.player = s[0]

        if re.fullmatch(r"/(data2/)?init/.*serverlist[^/]*\.xml", path):
            return self.xml(self.server_list(q))
        if path.endswith("/regionlist.xml"):
            return self.xml(grim(*(element("region", key=k, value=v) for k, v in (("us", "America"),))))
        if path.startswith("/ap/ticket/login/"):
            return self.login(q)
        if path.startswith("/log/"):        # the console's display and network type; not kept
            return 200, b"", "text/plain"
        if path.startswith("/ap/ticket/logout/"):
            if cookie:
                self.sessions.pop(cookie.value, None)
            return self.xml(result())
        if path == "/ap/misc/extend/" and q.player is not None:
            # Asked before every Online screen. 0 would mean "sign in again".
            self.sessions[cookie.value] = (s[0], s[1], time.time() + SESSION_S)
            return self.xml(result(1))
        if path.startswith("/ap/"):
            return self.service(q, path)
        try:
            page = self.services.page(q, path)
        except Denied as e:
            return e.status, b"", "text/plain"
        if page is not None:
            return self.xml(page)
        self.note(q)
        return 404, b"", "text/plain"

    @staticmethod
    def xml(body):
        return 200, body, "text/xml"

    def server_list(self, q):
        """Servers by name, each with an address and options. The game sends
        everything to "grim_http" and reads options of that, "gt5" and "gt5p".
        What this server does not offer is switched off here, so the game's
        menus do not ask for it."""
        # The address the player reached us at is the one that works for them.
        at = urlsplit("//" + (q.headers.get("host") or "127.0.0.1"))
        host, port = at.hostname or "127.0.0.1", at.port or 80
        address = element("host", host) + element("port", port)
        if re.fullmatch(r"\d+(\.\d+){3}", host):
            address += element("ipaddress", host)
        address += element("url", f"http://{host}:{port}")
        options = "".join(element("option", key=k, value=v) for k, v in {
            "maintenance": 0, "online.eula.enable": 0, "online.log.enable": 0,
            "online.serverlist2.enable": 0, "online.extendsession.interval": 600,
            "online.museum.enable": 0, "online.gtnews.enable": 0, "online.gttv.enable": 0,
            "online.timetrial.enable": 0}.items())
        return ('<?xml version="1.0" encoding="UTF-8"?>\n<servers>' + "".join(
            f"<server>{element('name', n)}{address}{options}</server>" for n in ("grim_http", "gt5", "gt5p")) + "</servers>").encode()

    def login(self, q):
        at = q.body.find(b"SLPT")
        t = q.body[at:at + 88]
        if at < 0 or len(t) != 88 or t[4:8] != u32(1):
            self.note(q)
            return 403, b"", "text/plain"
        name = text(t[8:24])
        try:
            number = self.store.claim(name, t[56:88], q.addr) if NAME.match(name) else None
        except Refused:
            log(f"refused {name}: too many new names from {q.addr} today")
            return 403, b"", "text/plain"
        if number is None:
            log(f"refused {name!r}: the name is another player's")
            return 403, b"", "text/plain"
        now = time.time()
        self.sessions = {k: v for k, v in self.sessions.items() if v[2] > now and v[1] != number}
        token = secrets.token_hex(16)
        self.sessions[token] = (name, number, now + SESSION_S)
        q.cookies.append(f"slipstream={token}; Path=/")
        log(f"{name} signed in (player {number})")
        return self.xml(grim(element("result", 0), element("user_id", name), element("nickname", name),
                             element("user_no", number)))

    def service(self, q, path):
        if q.player is None and path != "/ap/locale/":      # asked before signing in
            return 403, b"", "text/plain"
        try:
            root = parse(q.body)
        except (ElementTree.ParseError, ValueError, LookupError):
            root = None
        if root is not None:
            q.command = root.findtext("command")
            q.params = {e.get("key"): e.text or "" for e in root.iter("param") if e.get("key")}
        handler = self.services.commands.get(q.command)
        if handler:
            try:
                return self.xml(handler(q))
            except Denied as e:
                return e.status, b"", "text/plain"
        self.note(q)
        return self.xml(result())

    def note(self, q):
        """Write down a request nothing answers. Never the sign-in ticket: it holds the key."""
        body = q.body[:4000]
        if b"SLPT" in body:
            body = b"(ticket)"
        if os.path.exists(self.unknown) and os.path.getsize(self.unknown) > 8 << 20:
            return
        with open(self.unknown, "a", encoding="utf-8") as f:
            f.write(f"{stamp()} {clean(q.method)} {clean(q.path)} {clean(q.command or '')}\n"
                    f"{clean(body.decode('utf-8', 'backslashreplace'), keep=chr(10) + chr(9))}\n\n")


# --------------------------------------------------------------------------- main

def on_fault(loop, about):
    """A connection that breaks off while it closes is nothing to report."""
    if not isinstance(about.get("exception"), ConnectionError):
        loop.default_exception_handler(about)


async def start(host="0.0.0.0", port=ROOM_PORT, web_port=WEB_PORT, data="server_data", relay=True, public_address=None, trace=False):
    """Start everything; returns (rooms server, web server, Rooms). Port 0 picks a free one."""
    asyncio.get_running_loop().set_exception_handler(on_fault)
    store = Store(data)
    rooms = Rooms(store, relay, public_address)
    web = rooms.web = Web(store, rooms)
    web.trace = trace
    tcp = await asyncio.start_server(rooms.serve, host, port)
    port = tcp.sockets[0].getsockname()[1]
    await asyncio.get_running_loop().create_datagram_endpoint(lambda: Datagrams(rooms), (host, port))
    http = await asyncio.start_server(web.serve, host, web_port, limit=64 << 10)
    log(f"rooms on {host}:{port} (TCP and UDP), web on {host}:{http.sockets[0].getsockname()[1]} (TCP), "
        f"relay {'on' if relay else 'off'}")
    return tcp, http, rooms


def main():
    ap = argparse.ArgumentParser(description="Slipstream's own online server")
    ap.add_argument("--host", default="0.0.0.0", help="address to listen on (127.0.0.1: this PC only)")
    ap.add_argument("--port", type=int, default=ROOM_PORT)
    ap.add_argument("--web-port", type=int, default=WEB_PORT)
    ap.add_argument("--data", default="server_data", help="folder for names, profiles and rankings")
    ap.add_argument("--public-address", help="this server's IP address as the internet sees it, "
                                             "when players also play on the server's own network")
    ap.add_argument("--no-relay", action="store_true", help="never pass race traffic through this server")
    ap.add_argument("--trace", action="store_true", help="log what every web request and reply says")
    ap.add_argument("--forget", metavar="NAME", help="free a player name, then exit")
    a = ap.parse_args()
    if a.forget:
        print("forgotten" if Store(a.data).forget(a.forget) else "no such name")
        return 0
    if a.public_address:
        a.public_address = str(ipaddress.IPv4Address(a.public_address))

    async def run():
        tcp, http, _ = await start(a.host, a.port, a.web_port, a.data, not a.no_relay, a.public_address, a.trace)
        await asyncio.gather(tcp.serve_forever(), http.serve_forever())
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
    except OSError as e:
        print(f"can't start: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
