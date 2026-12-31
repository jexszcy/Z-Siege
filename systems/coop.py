"""Co-op. The room's creator is the server: it keeps time, gathers everyone's keys and sends them
back to all as numbered "turns". Every machine runs the same World from the same seed, so only
key presses travel. A checksum in the turns catches machines that have drifted apart.
"""

import hmac
import math
import re
import secrets
import socket
import threading
import time

from pygame import Vector2

import config
import version
from systems import companions, items, net, throwables
from systems.characters import BY_NAME
from systems.profile import clean_name
from systems.quests import MODES
from systems.weapons import WEAPONS
from systems.world import Controls, World

PORT = 47624
MAX_PLAYERS = 4
TICK = 1 / 60  # one turn, one simulation step: as smooth as playing alone
CHECK_EVERY = 60  # turns between checksums
SILENCE = 20.0  # seconds without a word before a link is given up
COUNTDOWN = 3.0  # seconds between everyone being ready and the map
ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # nothing that reads as something else
UNREACHABLE = "Could not reach the room. Check the code, and that the host still has it open."


def new_secret() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(6))


def join_code(node: str, secret: str) -> str:
    return f"{node}-{secret}".upper()


def parse_code(text: str) -> tuple[str, str] | None:
    """(the host's ZeroTier node, the room's secret)."""
    match = re.fullmatch(rf"\s*([0-9A-F]{{10}})\s*-?\s*([{ALPHABET}]{{6}})\s*", text.upper())
    return (match[1].lower(), match[2]) if match else None


# -- what may cross the wire ---------------------------------------------------

def _number(value, limit: float) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("not a number")
    return max(-limit, min(limit, value))


def _point(value) -> list:
    x, y = value
    return [_number(x, 1e5), _number(y, 1e5)]


def _gun(value) -> int:
    if type(value) is not int or not 0 <= value < len(WEAPONS):
        raise ValueError("no such gun")
    return value


def _slot(value) -> int:
    if type(value) is not int or not 0 <= value < companions.MOST:
        raise ValueError("no such companion")
    return value


def _key(table: dict):
    def check(value) -> str:
        if value not in table:
            raise ValueError("no such thing")
        return value
    return check


ARGUMENTS = {  # one check per argument of each World action
    "reload": (), "pick_up": (), "cycle_throwable": (), "skip_break": (), "vanish": (),
    "switch": (lambda value: int(_number(value, 20)),),
    "buy_gun": (_gun,), "buy_ammo": (_gun,), "upgrade_gun": (_gun,),
    "buy_item": (_key(items.BY_KEY),), "buy_throwable": (_key(throwables.BY_KEY),),
    "upgrade_gear": (_key(throwables.UPGRADES),), "throw": (_point,), "hand_over": (_gun, _slot),
}


def idle() -> dict:
    """The keys of someone touching nothing."""
    return {"move": [0, 0], "aim": [0, 0], "fire": False, "held": False, "repair": False, "acts": []}


def clean(data: dict) -> dict:
    """One player's keys, checked. Raises on anything a real game would not send."""
    acts = []
    if len(data["acts"]) > 16:
        raise ValueError("too many actions")
    for name, *args in data["acts"]:
        checks = ARGUMENTS[name]
        if len(args) != len(checks):
            raise ValueError("wrong arguments")
        acts.append([name, *(check(arg) for check, arg in zip(checks, args))])
    x, y = data["move"]
    return {"move": [_number(x, 1), _number(y, 1)], "aim": _point(data["aim"]), "fire": bool(data["fire"]),
            "held": bool(data["held"]), "repair": bool(data["repair"]), "acts": acts}


BAD = (KeyError, TypeError, ValueError)


def room(message: dict) -> dict:
    """The lobby or start message from a host, checked."""
    theme, characters, you = message["theme"], list(message["characters"]), message["you"]
    names, ready = list(message["names"]), list(message.get("ready", ()))
    if theme not in config.THEMES or not 0 < len(characters) <= MAX_PLAYERS or type(you) is not int \
            or not 0 <= you < len(characters) or any(c not in BY_NAME for c in characters) \
            or len(names) != len(characters):
        raise ValueError("bad room")
    mode = message["mode"]
    if type(mode) is not int or not 0 <= mode < len(MODES):
        raise ValueError("bad mode")
    checked = {"theme": theme, "mode": mode, "characters": characters, "you": you,
               "names": [clean_name(n) or f"Player {i + 1}" for i, n in enumerate(names)]}
    if message["type"] == "start":
        checked["seed"] = int(_number(message["seed"], 2 ** 32))
    else:
        checked["ready"] = [bool(r) for r in ready] + [False] * (len(characters) - len(ready))
    return checked


def apply(world: World, inputs: list) -> None:
    """One turn. Must do exactly the same on every machine."""
    for who, keys in enumerate(inputs):
        if keys is None:
            if not world.players[who].gone:
                world.leave(who)
            continue
        for name, *args in keys["acts"]:
            world.act(who, name, *args)
    keys = [k or idle() for k in inputs]
    world.update(TICK, *(Controls(Vector2(k["move"]), Vector2(k["aim"]), k["fire"], k["held"], k["repair"])
                         for k in keys))


# -- the two ends ---------------------------------------------------------------

class Host:
    def __init__(self, address: str, secret: str, character: str, port: int = PORT, name: str = "Player") -> None:
        """Listens on one address only: in play, the ZeroTier one. Raises OSError."""
        self.server = socket.create_server((address, port), family=socket.AF_INET6 if ":" in address
                                           else socket.AF_INET, backlog=8)
        self.server.setblocking(False)
        self.secret = secret
        self.theme = next(iter(config.THEMES))
        self.characters = [character]
        self.names = [name]
        self.mode = 0  # systems.quests.MODES: survival, or a quest's difficulty
        self.ready = [False]  # the host's "ready" is pressing Start
        self.starts_at: float | None = None  # when the countdown ends
        self.guests: list[net.Link | None] = []  # player 1 onwards
        self.pending: list[tuple[net.Link, float]] = []  # connected, not yet said hello
        self.started = False
        self._kept: list[dict] = []
        self._heard: list[float] = []

    @property
    def port(self) -> int:
        return self.server.getsockname()[1]

    def _accept(self) -> None:
        try:
            sock, _ = self.server.accept()
        except OSError:
            return
        if len(self.pending) < 8:
            self.pending.append((net.Link(sock), time.monotonic()))
        else:
            sock.close()

    def _greet(self, link: net.Link, hello: dict) -> None:
        why = ""
        secret = str(hello.get("secret")).encode()
        if hello.get("type") != "hello" or not hmac.compare_digest(secret, self.secret.encode()):
            why = "Wrong code"
        elif hello.get("version") != version.VERSION:
            why = f"The host has version {version.VERSION}. Update to play together."
        elif len(self.characters) >= MAX_PLAYERS:
            why = "The room is full"
        elif str(hello.get("character")) not in BY_NAME:
            why = "Unknown survivor"
        if why:
            link.send({"type": "no", "why": why})
            link.close()
            return
        self.guests.append(link)
        self.characters.append(hello["character"])
        self.names.append(clean_name(hello.get("name", "")) or f"Player {len(self.characters)}")
        self.ready.append(False)
        self.cancel()  # the newcomer has not said they are ready
        self.announce()

    def announce(self) -> None:
        for number, link in enumerate(self.guests, start=1):
            link.send(self._room("lobby") | {"ready": self.ready, "you": number})

    def _room(self, kind: str) -> dict:
        return {"type": kind, "theme": self.theme, "mode": self.mode, "characters": self.characters,
                "names": self.names}

    @property
    def all_ready(self) -> bool:
        return all(self.ready[1:])

    def begin_countdown(self) -> bool:
        """Start was pressed. Refused while anyone is not ready."""
        if not self.all_ready or self.starts_at is not None:
            return False
        self.starts_at = time.monotonic() + COUNTDOWN
        for link in self.guests:
            link.send({"type": "countdown"})
        return True

    def cancel(self) -> None:
        if self.starts_at is not None:
            self.starts_at = None
            for link in self.guests:
                if not link.closed:
                    link.send({"type": "cancel"})

    @property
    def counted_down(self) -> bool:
        return self.starts_at is not None and time.monotonic() >= self.starts_at

    def poll(self) -> None:
        """Run the lobby: newcomers, leavers, changes of survivor."""
        self._accept()
        for entry in list(self.pending):
            link, since = entry
            messages = link.receive()
            if messages:
                self.pending.remove(entry)
                self._greet(link, messages[0])
            elif link.closed or time.monotonic() - since > 10:
                self.pending.remove(entry)
                link.close()
        changed = False
        for i in reversed(range(len(self.guests))):
            link = self.guests[i]
            for message in link.receive():
                kind = message.get("type")
                if kind == "character" and str(message.get("character")) in BY_NAME:
                    self.characters[i + 1], changed = message["character"], True
                elif kind == "name" and clean_name(message.get("name", "")):
                    self.names[i + 1], changed = clean_name(message["name"]), True
                elif kind == "ready":
                    self.ready[i + 1], changed = bool(message.get("ready")), True
                    if not self.ready[i + 1]:
                        self.cancel()
            if link.closed:
                del self.guests[i], self.characters[i + 1], self.names[i + 1], self.ready[i + 1]
                self.cancel()
                changed = True
        if changed:
            self.announce()

    def start(self) -> dict:
        self.started = True
        self.server.close()  # nobody joins a fight already under way
        for link, _ in self.pending:
            link.close()
        start = self._room("start") | {"seed": secrets.randbits(32)}
        for number, link in enumerate(self.guests, start=1):
            link.send(start | {"you": number})
        self._kept = [idle() for _ in self.guests]
        self._heard = [time.monotonic()] * len(self.guests)
        return start | {"you": 0}

    def turn(self, mine: dict, check: int | None = None) -> list:
        """Gather what everyone is doing and tell everyone. Never waits for a slow guest."""
        inputs = [mine]
        for i, link in enumerate(self.guests):
            if link is None:
                inputs.append(None)
                continue
            keys = self._kept[i]  # what they were holding last time
            for message in link.receive():
                if message.get("type") != "input":
                    continue
                try:
                    new = clean(message)
                except BAD:
                    link.close()
                    break
                keys = new | {"fire": keys["fire"] or new["fire"], "acts": (keys["acts"] + new["acts"])[:16]}
                self._heard[i] = time.monotonic()
            if link.closed or time.monotonic() - self._heard[i] > SILENCE:
                link.close()
                self.guests[i] = None
                inputs.append(None)
                continue
            self._kept[i] = keys | {"fire": False, "acts": []}
            inputs.append(keys)
        message = {"type": "turn", "inputs": inputs}
        if check is not None:
            message["check"] = check
        for link in self.guests:
            if link:
                link.send(message)
        return inputs

    def close(self) -> None:
        self.server.close()
        for link in [*self.guests, *(link for link, _ in self.pending)]:
            if link:
                link.close()


class Client:
    def __init__(self, address: str, secret: str, character: str, port: int = PORT, patience: float = 45.0,
                 name: str = "Player") -> None:
        self.link: net.Link | None = None
        self.error = ""
        self.closed = False
        hello = {"type": "hello", "secret": secret, "version": version.VERSION, "character": character, "name": name}
        threading.Thread(target=self._connect, args=(address, port, hello, patience), daemon=True).start()

    def _connect(self, address: str, port: int, hello: dict, patience: float) -> None:
        deadline = time.monotonic() + patience  # ZeroTier can take a while to find the way
        while not self.closed:
            try:
                sock = socket.create_connection((address, port), timeout=8)
                break
            except OSError:
                if time.monotonic() > deadline:
                    self.error = UNREACHABLE
                    return
                time.sleep(1)
        else:
            return
        link = net.Link(sock)
        link.send(hello)
        self.link = link
        if self.closed:
            link.close()

    def poll(self) -> list[dict]:
        if not self.link:
            return []
        messages = self.link.receive()
        for message in messages:
            if message.get("type") == "no":
                self.error = str(message.get("why"))[:120]
        if self.link.closed and not self.error:
            self.error = "The host closed the room"
        return messages

    def send(self, message: dict) -> None:
        if self.link:
            self.link.send(message)

    def close(self) -> None:
        self.closed = True
        if self.link:
            self.link.close()
