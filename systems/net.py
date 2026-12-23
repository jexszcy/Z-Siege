"""Small JSON messages, one per line, over a socket that never blocks the game.

The other end is a stranger's machine: anything oversized or malformed closes the link.
"""

import json
import socket

MAX_LINE = 16_384
MAX_BACKLOG = 4_000_000


class Link:
    def __init__(self, sock: socket.socket) -> None:
        sock.setblocking(False)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.sock = sock
        self.closed = False
        self._in = bytearray()
        self._out = bytearray()

    def send(self, message: dict) -> None:
        self._out += json.dumps(message, separators=(",", ":")).encode() + b"\n"
        self.flush()
        if len(self._out) > MAX_BACKLOG:  # it stopped listening long ago
            self.close()

    def flush(self) -> None:
        if self.closed or not self._out:
            return
        try:
            del self._out[:self.sock.send(self._out)]
        except BlockingIOError:
            pass
        except OSError:
            self.close()

    def receive(self) -> list[dict]:
        self.flush()
        while not self.closed:
            try:
                data = self.sock.recv(65_536)
            except BlockingIOError:
                break
            except OSError:
                data = b""
            if not data:
                self.close()
            self._in += data
            if len(self._in) > MAX_BACKLOG:
                self.close()
        *lines, rest = self._in.split(b"\n")
        self._in = bytearray(rest)
        messages = []
        for line in lines:
            try:
                message = json.loads(line) if len(line) <= MAX_LINE else None
            except (ValueError, RecursionError):
                message = None
            if not isinstance(message, dict):
                self.close()
                break
            messages.append(message)
        if len(self._in) > MAX_LINE:
            self.close()
        return messages

    def close(self) -> None:
        self.closed = True
        try:
            self.sock.close()
        except OSError:
            pass
