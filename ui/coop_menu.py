"""Co-op: set up ZeroTier, create or join a room, wait in the lobby."""

import threading
import time
from collections.abc import Callable

import pygame

import config
from engine.scene_manager import Scene
from systems import coop, zerotier
from systems.characters import BY_NAME, ROSTER
from systems.profile import Profile
from ui.coop_scene import CoopPlayScene
from ui.widgets import ALERT, AMBER, BONE, DIM, INK, button, draw_text, plate, wrap

MIDDLE = config.WIDTH // 2
FIRST = pygame.Rect(MIDDLE - 200, 420, 400, 56)
SECOND = pygame.Rect(MIDDLE - 200, 490, 400, 56)
BACK = pygame.Rect(MIDDLE - 200, 640, 400, 46)
MAP_ROW = pygame.Rect(MIDDLE - 200, 462, 400, 40)
SURVIVOR_ROW = pygame.Rect(MIDDLE - 200, 508, 400, 40)
START = pygame.Rect(MIDDLE - 200, 566, 400, 56)


class Task:
    """Something slow, off the game's thread."""

    def __init__(self, job: Callable, then: Callable) -> None:
        self.then, self.done, self.value, self.error = then, False, None, ""
        threading.Thread(target=self._run, args=(job,), daemon=True).start()

    def _run(self, job: Callable) -> None:
        try:
            self.value = job()
        except OSError as error:
            self.error = str(error)
        self.done = True


def open_room(character: str) -> tuple:
    node = zerotier.join()
    secret = coop.new_secret()
    deadline = time.monotonic() + 15  # the new address takes a moment to be usable
    while True:
        try:
            return coop.Host(zerotier.host_address(node), secret, character), coop.join_code(node, secret)
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.5)


def enter_room(node: str, secret: str, character: str) -> coop.Client:
    zerotier.join()
    return coop.Client(zerotier.host_address(node), secret, character)


class CoopScene(Scene):
    def __init__(self, back: Callable[[], Scene]) -> None:
        self.back = back
        self.profile = Profile.load()
        self.host: coop.Host | None = None
        self.client: coop.Client | None = None
        self.code = ""  # the room's, or what is being typed
        self.lobby: dict | None = None  # what the host last told us
        self.note = ""
        self.task: Task | None = None
        self.state = ""
        self._do("Looking for ZeroTier...", zerotier.ready,
                 lambda found: self._go("menu" if found else "setup"))

    @property
    def typing(self) -> bool:
        return self.state == "code"

    def _go(self, state: str, note: str = "") -> None:
        self.state, self.note = state, note

    def _do(self, note: str, job: Callable, then: Callable) -> None:
        self._go("working", note)
        self.task = Task(job, then)

    def _leave(self) -> None:
        self.close()
        self.next = self.back()

    def close(self) -> None:
        for session in (self.host, self.client):
            if session:
                session.close()
                zerotier.leave()
        self.host = self.client = None

    # -- choices ---------------------------------------------------------

    def _install(self) -> None:
        self._do("Setting up ZeroTier. Say Yes when Windows asks. This can take a few minutes.",
                 zerotier.run_setup, lambda _: self._go("menu"))

    def _create(self) -> None:
        def opened(result: tuple) -> None:
            self.host, self.code = result
            self._go("lobby")

        character = self.profile.chosen
        self._do("Opening your room...", lambda: open_room(character), opened)

    def _join(self) -> None:
        parsed = coop.parse_code(self.code)
        if not parsed:
            self.note = "A code looks like 1a2b3c4d5e-K7QF2M"
            return

        def connected(client: coop.Client) -> None:
            self.client = client
            self._go("lobby")

        character = self.profile.chosen
        self._do("Connecting...", lambda: enter_room(*parsed, character), connected)

    def _survivor(self, step: int) -> None:
        owned = [c for c in ROSTER if c.key in self.profile.owned]
        now = next(i for i, c in enumerate(owned) if c.key == self.profile.chosen)
        self.profile.pick(owned[(now + step) % len(owned)])
        if self.host:
            self.host.characters[0] = self.profile.chosen
            self.host.announce()
        elif self.client:
            self.client.send({"type": "character", "character": self.profile.chosen})

    def _map(self, step: int) -> None:
        if self.host:
            themes = list(config.THEMES)
            self.host.theme = themes[(themes.index(self.host.theme) + step) % len(themes)]
            self.host.announce()

    def _start(self) -> None:
        if self.host:
            host, self.host = self.host, None
            self.next = CoopPlayScene(self.back, host, host.start())

    # -- input -----------------------------------------------------------

    def handle(self, event: pygame.event.Event) -> None:
        if self.state == "working":
            return
        if event.type == pygame.KEYDOWN:
            self._key(event)
        elif event.type == pygame.TEXTINPUT and self.state == "code":
            self.code = (self.code + event.text.upper().strip())[:20]
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self._click(event.pos)

    def _key(self, event: pygame.event.Event) -> None:
        key, state = event.key, self.state
        enter = key in (pygame.K_RETURN, pygame.K_KP_ENTER)
        if key == pygame.K_ESCAPE:
            if state in ("code", "error"):
                self.close()
                self._go("menu")
            else:
                self._leave()
        elif state == "setup" and enter:
            self._install()
        elif state == "code":
            if enter:
                self._join()
            elif key == pygame.K_BACKSPACE:
                self.code = self.code[:-1]
            elif key == pygame.K_v and event.mod & pygame.KMOD_CTRL:
                self.code = pygame.scrap.get_text().strip().upper()[:20]
        elif state == "lobby":
            if enter:
                self._start()
            elif key in (pygame.K_LEFT, pygame.K_RIGHT):
                self._survivor(-1 if key == pygame.K_LEFT else 1)
            elif key in (pygame.K_UP, pygame.K_DOWN):
                self._map(-1 if key == pygame.K_UP else 1)
            elif key == pygame.K_c and self.host:
                pygame.scrap.put_text(self.code)
                self.note = "Code copied"

    def _click(self, pos: tuple) -> None:
        if BACK.collidepoint(pos):
            self._leave()
        elif self.state == "setup" and FIRST.collidepoint(pos):
            self._install()
        elif self.state == "menu" and FIRST.collidepoint(pos):
            self._create()
        elif self.state == "menu" and SECOND.collidepoint(pos):
            self.code = ""
            self._go("code")
        elif self.state == "code" and SECOND.collidepoint(pos):
            self._join()
        elif self.state == "lobby":
            if MAP_ROW.collidepoint(pos):
                self._map(1)
            elif SURVIVOR_ROW.collidepoint(pos):
                self._survivor(1)
            elif START.collidepoint(pos):
                self._start()

    # -- the lobby -------------------------------------------------------

    def update(self, dt: float) -> None:
        if self.task and self.task.done:
            task, self.task = self.task, None
            if task.error:
                self._go("error", task.error)
            else:
                task.then(task.value)
        if self.host:
            self.host.poll()
        elif self.client:
            self._hear()

    def _hear(self) -> None:
        messages = self.client.poll()
        for i, message in enumerate(messages):
            try:
                if message.get("type") == "lobby":
                    self.lobby = coop.room(message)
                elif message.get("type") == "start":
                    client, self.client = self.client, None
                    self.next = CoopPlayScene(self.back, client, coop.room(message), messages[i + 1:])
                    return
            except coop.BAD:
                self.client.error = "The host sent something this game does not understand"
        if self.client.error:
            error = self.client.error
            self.close()
            self._go("error", error)

    # -- drawing ---------------------------------------------------------

    def draw(self, screen: pygame.Surface) -> None:
        pygame.mouse.set_visible(True)
        mouse = pygame.mouse.get_pos()
        screen.fill(INK)
        draw_text(screen, "CO-OP", 80, (MIDDLE, 80), BONE, face="title")
        getattr(self, f"_draw_{self.state}")(screen, mouse)
        if self.state != "working":
            button(screen, BACK, "Back to title", "plain", mouse)

    def _text(self, screen: pygame.Surface, message: str, y: int, color: tuple = BONE) -> None:
        for i, line in enumerate(wrap(message, 760, 30)):
            draw_text(screen, line, 30, (MIDDLE, y + i * 34), color)

    def _draw_working(self, screen: pygame.Surface, mouse: tuple) -> None:
        self._text(screen, self.note, 320)

    def _draw_error(self, screen: pygame.Surface, mouse: tuple) -> None:
        self._text(screen, self.note, 300, ALERT)
        draw_text(screen, "Esc: try again", 24, (MIDDLE, 420), DIM)

    def _draw_setup(self, screen: pygame.Surface, mouse: tuple) -> None:
        self._text(screen, "Online co-op uses ZeroTier, a free networking tool, so friends can reach your PC.", 210)
        self._text(screen, "The game downloads it from zerotier.com, installs it and lets it through the firewall "
                           "for this game. Windows will ask for your permission once.", 290, DIM)
        button(screen, FIRST, "Install and set up  (Enter)", "primary", mouse)

    def _draw_menu(self, screen: pygame.Surface, mouse: tuple) -> None:
        self._text(screen, "Your PC hosts the room you create. Friends join with its code.", 260, DIM)
        button(screen, FIRST, "Create a room", "primary", mouse)
        button(screen, SECOND, "Join with a code", "plain", mouse)

    def _draw_code(self, screen: pygame.Surface, mouse: tuple) -> None:
        self._text(screen, "Type the room code, or paste it with Ctrl+V", 240, DIM)
        plate(screen, pygame.Rect(MIDDLE - 260, 320, 520, 70))
        draw_text(screen, self.code or "_", 46, (MIDDLE, 355), AMBER, face="title")
        if self.note:
            draw_text(screen, self.note, 24, (MIDDLE, 440), ALERT)
        button(screen, SECOND, "Join  (Enter)", "primary", mouse)

    def _draw_lobby(self, screen: pygame.Surface, mouse: tuple) -> None:
        if self.host:
            theme, characters, you = self.host.theme, self.host.characters, 0
            draw_text(screen, "Room code  (C copies it)", 24, (MIDDLE, 150), DIM)
            draw_text(screen, self.code, 52, (MIDDLE, 196), AMBER, face="title")
        elif self.lobby:
            theme, characters, you = self.lobby["theme"], self.lobby["characters"], self.lobby["you"]
            draw_text(screen, "Waiting for the host to start", 30, (MIDDLE, 180), AMBER)
        else:
            self._text(screen, "Looking for the room...", 320)
            return
        plate(screen, pygame.Rect(MIDDLE - 260, 244, 520, 200))
        for i in range(coop.MAX_PLAYERS):
            here = i < len(characters)
            who = f"Player {i + 1}{' (you)' if i == you else ''}: {BY_NAME[characters[i]].name}" if here else "Empty"
            draw_text(screen, who, 30, (MIDDLE, 276 + i * 44), BONE if here else DIM)
        button(screen, MAP_ROW, f"Map: {config.THEMES[theme]}" + ("  (Up/Down)" if self.host else ""),
               "plain" if self.host else "off", mouse)
        button(screen, SURVIVOR_ROW, f"You: {BY_NAME[self.profile.chosen].name}  (Left/Right)", "plain", mouse)
        if self.host:
            button(screen, START, "Start  (Enter)", "primary", mouse)
            if self.note:
                draw_text(screen, self.note, 22, (MIDDLE, 228), DIM)
