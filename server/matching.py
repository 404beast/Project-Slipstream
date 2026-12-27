"""Quick Match: brings players who want the same race into one room.

What the game does (its script ModuleOnlineEvent.ad): it says enterGame, then
asks joinGame every five seconds and goes by the state in the answer:
    matching   keep waiting; remaining_time (seconds) is shown to the player
    create     open a room, then tell its number with createGame
    join       go to room_id
    anything else ends in "Matching failed."
The room itself is an ordinary one on the room server. Its owner says with
setJoinable whether more may come, and everybody says leaveGame at the end.
How long to wait for more players is this server's choice.
"""
import time

WAIT_S = 30         # from the second player on, for more to come
SILENT_S = 20       # a player who has not asked for this long has left
OPENING_S = 60      # the chosen player's time to open the room
MOST = 16


class Entry:
    def __init__(self, name, number, blob, most, now):
        self.name, self.number, self.blob, self.most, self.asked = name, number, blob, most, now


class Game:
    """One race on offer: who waits for it, and its open rooms."""
    def __init__(self):
        self.waiting = {}       # name -> Entry, first come first
        self.until = None       # when the wait is over; None with nobody to race
        self.host = None        # (name, time) asked to open a room
        self.rooms = {}         # room number -> [owner, joinable, names sent there]


class Matching:
    def __init__(self, room_of, clock=time.monotonic):
        """room_of(number): (players in it, its size), or None when it is gone."""
        self.room_of, self.clock, self.games = room_of, clock, {}

    def game(self, event):
        return self.games.setdefault(event, Game())

    def forget_idle(self):
        for event, g in list(self.games.items()):
            self.tidy(g)
            if not g.waiting and not g.rooms:
                del self.games[event]

    def tidy(self, g):
        now = self.clock()
        for e in list(g.waiting.values()):
            if now - e.asked > (OPENING_S if g.host and g.host[0] == e.name else SILENT_S):
                del g.waiting[e.name]
        if g.host and (g.host[0] not in g.waiting or now - g.host[1] > OPENING_S):
            g.waiting.pop(g.host[0], None)
            g.host = None
        for n in [n for n in g.rooms if not self.room_of(n)]:
            del g.rooms[n]
        if len(g.waiting) < 2 and not g.host:
            g.until = None
        elif g.until is None:
            g.until = now + WAIT_S

    def enter(self, event, name, number, blob="", most=MOST):
        g = self.game(event)
        self.leave(event, name)
        g.waiting[name] = Entry(name, number, blob, min(max(most, 2), MOST) if most else MOST, self.clock())
        self.tidy(g)

    def ask(self, event, name):
        """(state, room number or None, seconds left, those waiting)"""
        g = self.game(event)
        e = g.waiting.get(name)
        if e:
            e.asked = self.clock()
        self.tidy(g)
        if not e:
            return "nohost", None, 0, []
        for n, room in g.rooms.items():
            inside, size = self.room_of(n)
            if room[1] and max(inside, len(room[2]) + 1) < min(size, e.most):
                room[2].add(name)
                del g.waiting[name]
                return "join", n, 0, []
        everybody = list(g.waiting.values())
        if g.host:
            return "create" if g.host[0] == name else "matching", None, 0, everybody
        left = WAIT_S if g.until is None else max(0, round(g.until - self.clock()))
        if len(everybody) >= 2 and (left == 0 or len(everybody) >= min(x.most for x in everybody)):
            g.host = (everybody[0].name, self.clock())
            return "create" if everybody[0].name == name else "matching", None, 0, everybody
        return "matching", None, left, everybody

    def created(self, event, name, number):
        """A player's room is open. False when it can't be."""
        g = self.game(event)
        if not self.room_of(number):
            return False
        g.rooms[number] = [name, True, set()]
        g.waiting.pop(name, None)
        if g.host and g.host[0] == name:
            g.host = None
        return True

    def joinable(self, event, name, number, yes):
        room = self.game(event).rooms.get(number)
        if room:
            room[1] = yes
            if yes:
                room[2].clear()     # who is inside is counted by the room itself
        return bool(room)

    def leave(self, event, name):
        g = self.game(event)
        g.waiting.pop(name, None)
        if g.host and g.host[0] == name:
            g.host = None

    def busy(self, event):
        g = self.game(event)
        self.tidy(g)
        return len(g.rooms), len(g.waiting) + sum(self.room_of(n)[0] for n in g.rooms)
