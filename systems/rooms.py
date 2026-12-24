"""The public list of rooms, kept on a free public MQTT broker so that nothing of ours has to run.

A host leaves one retained message under TOPIC and asks the broker to clear it should the host
vanish. Anyone can write to a public broker, so every listing is checked before it is shown.
"""

import json
import secrets
import socket
import ssl
import threading
import time

import config
import version
from systems import coop
from systems.profile import clean_name
from systems.quests import MODES

BROKER = "broker.hivemq.com"
PORT = 8883  # TLS
TOPIC = "z-siege/rooms/v1/"  # the game's name, so that other people's posts are not even fetched
TIMEOUT = 8.0  # seconds for any one exchange with the broker
KEEPALIVE = 30  # seconds; a host silent for half as long again is taken off the list
LISTEN = 2.0  # seconds to wait for the list: the broker sends what it holds at once
RETRY = 10.0
LARGEST = 512  # bytes in a listing
SHOWN = 50
DOWN = "The public room list cannot be reached. Check your internet connection, or join with a room code."


# -- the little of MQTT 3.1.1 that is needed ------------------------------------

def _packet(kind: int, body: bytes = b"") -> bytes:
    size, left = bytearray(), len(body)
    while True:
        left, low = divmod(left, 128)
        size.append(low | (128 if left else 0))
        if not left:
            return bytes((kind,)) + bytes(size) + body


def _text(value: str) -> bytes:
    data = value.encode()
    return len(data).to_bytes(2, "big") + data


def _exactly(sock: socket.socket, count: int) -> bytes:
    data = bytearray()
    while len(data) < count:
        chunk = sock.recv(min(count - len(data), 65_536))
        if not chunk:
            raise OSError("the broker hung up")
        data += chunk
    return bytes(data)


def _read(sock: socket.socket) -> tuple[int, bytes]:
    """The next packet. One too large to be ours is read away and comes back empty."""
    kind = _exactly(sock, 1)[0]
    size = 0
    for shift in range(0, 28, 7):
        byte = _exactly(sock, 1)[0]
        size |= (byte & 127) << shift
        if byte < 128:
            break
    if size <= 4 * LARGEST:
        return kind, _exactly(sock, size)
    if size > 1_000_000:
        raise OSError("the broker sent far too much")
    _exactly(sock, size)
    return kind, b""


def _connect(will: str = "") -> socket.socket:
    """A session with the broker. will: the topic it clears if we drop without a goodbye."""
    raw = socket.create_connection((BROKER, PORT), timeout=TIMEOUT)
    try:
        sock = ssl.create_default_context().wrap_socket(raw, server_hostname=BROKER)
    except OSError:
        raw.close()
        raise
    flags = 0x26 if will else 0x02  # clean session, and a retained will
    body = _text("MQTT") + bytes((4, flags)) + KEEPALIVE.to_bytes(2, "big") + _text("zs-" + secrets.token_hex(8))
    if will:
        body += _text(will) + _text("")
    try:
        sock.sendall(_packet(0x10, body))
        if _read(sock) != (0x20, b"\x00\x00"):
            raise OSError("the broker refused us")
    except OSError:
        sock.close()
        raise
    return sock


def _publish(topic: str, payload: bytes) -> bytes:
    return _packet(0x31, _text(topic) + payload)  # retained: whoever looks later still gets it


# -- the list --------------------------------------------------------------------

def read_listing(payload: bytes) -> dict | None:
    """One listing, or nothing if it is not a room this game could join."""
    if not 0 < len(payload) <= LARGEST:
        return None
    try:
        data = json.loads(payload)
        theme, mode, players = data["theme"], data["mode"], data["players"]
        if data["game"] != config.TITLE or data["version"] != version.VERSION or theme not in config.THEMES \
                or type(mode) is not int or not 0 <= mode < len(MODES) \
                or type(players) is not int or not 0 < players < coop.MAX_PLAYERS \
                or not coop.parse_code(data["code"]):
            return None
        return {"code": data["code"].strip().upper(), "name": clean_name(data["name"]) or "Player",
                "theme": theme, "mode": mode, "players": players}
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
        return None


def browse(cancel: threading.Event) -> list[dict]:
    """The rooms open now. Raises OSError, with words for the player, when the list cannot be had."""
    rooms: dict[bytes, dict] = {}
    try:
        with _connect() as sock:
            sock.sendall(_packet(0x82, b"\x00\x01" + _text(TOPIC + "+") + b"\x00"))
            kind, body = _read(sock)
            if kind != 0x90 or body[2:] != b"\x00":
                raise OSError("the broker would not give the list")
            end = time.monotonic() + LISTEN
            while not cancel.is_set() and (left := end - time.monotonic()) > 0 and len(rooms) < SHOWN:
                sock.settimeout(left)
                try:
                    kind, body = _read(sock)
                except TimeoutError:
                    break
                if kind >> 4 == 3 and len(body) > 2:
                    split = 2 + int.from_bytes(body[:2], "big")
                    if found := read_listing(body[split:]):
                        rooms[body[2:split]] = found
    except (OSError, IndexError) as error:
        raise OSError(DOWN) from error
    return sorted(rooms.values(), key=lambda room: (-room["players"], room["name"], room["code"]))


class Listing:
    """Keeps one room on the list for as long as it is open, from a thread of its own."""

    def __init__(self, room: dict) -> None:
        self.room = room  # code, name, theme, mode, players; replaced whole by the game's thread
        self.online: bool | None = None  # None until the first try has ended
        self._topic = TOPIC + secrets.token_hex(8)
        self._closed = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _confirm(self, sock: socket.socket) -> None:
        """Ask for an answer, so that a broker that has gone quiet is noticed."""
        sock.sendall(_packet(0xC0))
        if _read(sock)[0] != 0xD0:
            raise OSError("no answer from the broker")

    def _run(self) -> None:
        while not self._closed.is_set():
            try:
                with _connect(self._topic) as sock:
                    sent, asked = None, 0.0
                    while not self._closed.is_set():
                        room = self.room
                        if room != sent:
                            listing = {"game": config.TITLE, "version": version.VERSION} | room
                            sock.sendall(_publish(self._topic, json.dumps(listing).encode()))
                        if room != sent or time.monotonic() - asked > KEEPALIVE / 2:
                            self._confirm(sock)
                            sent, asked, self.online = room, time.monotonic(), True
                        self._closed.wait(0.5)
                    sock.sendall(_publish(self._topic, b""))  # an empty retained message removes it
                    sock.sendall(_packet(0xE0))
            except OSError:
                self.online = False
                self._closed.wait(RETRY)

    def close(self, patience: float = 0.0) -> None:
        """Take the room off the list. The window closing waits a moment for it."""
        self._closed.set()
        if patience:
            self._thread.join(patience)
