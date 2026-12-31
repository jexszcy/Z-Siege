"""Co-op: set up ZeroTier, create or join a room, look for public ones, wait in the lobby."""

import math
import threading
import time
from collections.abc import Callable

import pygame

import config
from engine import audio
from engine.scene_manager import Scene
from systems import coop, rooms, zerotier
from systems.characters import ROSTER
from systems.profile import NAME_LENGTH, Profile, clean_name
from systems.quests import MODE_ORDER, MODES
from systems.tasks import LIMIT, Task
from ui import loader, lobby
from ui.coop_scene import CoopPlayScene
from ui.widgets import ALERT, AMBER, BONE, DIM, EDGE, INK, RAISED, button, draw_text, plate, wrap

MIDDLE = config.WIDTH // 2
FIRST = pygame.Rect(MIDDLE - 200, 420, 400, 56)
SECOND = pygame.Rect(MIDDLE - 200, 490, 400, 56)
BACK = pygame.Rect(MIDDLE - 200, 640, 400, 46)
PUBLIC = pygame.Rect(MIDDLE - 200, 350, 400, 56)
REFRESH = pygame.Rect(MIDDLE - 200, 570, 400, 46)
ROWS = 6  # public rooms on screen at once
GAVE_UP = "Gave up after a minute. Check your internet connection and try again."


def open_room(character: str, name: str, cancel: threading.Event) -> tuple:
    node = zerotier.join(cancel=cancel)
    secret = coop.new_secret()
    deadline = time.monotonic() + 15  # the new address takes a moment to be usable
    while True:
        try:
            return (coop.Host(zerotier.host_address(node), secret, character, name=name),
                    coop.join_code(node, secret))
        except OSError:
            if time.monotonic() > deadline or cancel.wait(0.5):
                raise


def enter_room(node: str, secret: str, character: str, name: str, cancel: threading.Event) -> coop.Client:
    zerotier.join(cancel=cancel)
    return coop.Client(zerotier.host_address(node), secret, character, name=name)


class CoopScene(Scene):
    def __init__(self, back: Callable[[], Scene]) -> None:
        self.back = back
        self.profile = Profile.load()
        self.host: coop.Host | None = None
        self.client: coop.Client | None = None
        self.listing: rooms.Listing | None = None  # our room on the public list
        self.found: list[dict] = []  # public rooms, as last looked up
        self.top = 0  # the first of them on screen
        self.code = ""  # the room's, or what is being typed
        self.lobby: dict | None = None  # what the host last told us
        self.counting: float | None = None  # a guest's copy of the countdown: when it ends
        self.draft = ""  # the name being typed
        self.before = "menu"  # where naming returns to
        self.note = ""
        self.task: Task | None = None
        self.then: Callable = lambda value: None
        self.deadline: float | None = None  # when the wait on screen is given up
        self.progress: float | None = None
        self.joined = False  # on the ZeroTier network, so there is something to leave
        self.state = ""
        self.ticked: int | None = None  # the countdown second last heard
        self._do("Looking for ZeroTier...", lambda cancel: zerotier.ready(),
                 lambda found: self._go("menu" if found else "setup"))

    @property
    def typing(self) -> bool:
        return self.state in ("code", "name")

    @property
    def busy(self) -> bool:
        """Waiting on the network: a loader is shown and nothing can be pressed."""
        return self.state == "working" or bool(self.state == "lobby" and self.client and not self.lobby)

    def _go(self, state: str, note: str = "") -> None:
        self.state, self.note = state, note

    def _do(self, note: str, job: Callable, then: Callable, discard: Callable = lambda value: None,
            limit: float | None = LIMIT) -> None:
        self._go("working", note)
        self.then, self.progress = then, None
        self.task = Task(job, discard, limit)
        self.deadline = self.task.deadline

    def _drop(self) -> None:
        self._unlist()
        for session in (self.host, self.client):
            if session:
                session.close()
        self.host = self.client = self.lobby = self.counting = None

    def _leave(self, then: Callable[[], Scene]) -> None:
        audio.play("ui_back")
        self._drop()
        self.next = loader.Leaving(then) if self.joined else then()

    def _give_up(self) -> None:
        if self.task:
            self.task.stop()
            self.task = None
        self._drop()
        if self.joined:
            threading.Thread(target=zerotier.leave).start()  # nobody waits for this one
        title = self.back()
        title.notice = GAVE_UP
        audio.play("deny")
        self.next = title

    def close(self) -> None:
        if self.task:
            self.task.stop()
        self._unlist(patience=2.0)
        self._drop()
        if self.joined:
            zerotier.leave()

    # -- the public list -------------------------------------------------

    def _browse(self) -> None:
        def show(found: list) -> None:
            self.found, self.top = found, 0
            self._go("rooms")

        audio.play("ui_click")
        self._do("Looking for public rooms...", rooms.browse, show)

    def _pick(self, row: int) -> None:
        if self.top + row < len(self.found):
            self.code = self.found[self.top + row]["code"]
            self._join()

    def _scroll(self, step: int) -> None:
        self.top = max(0, min(self.top + step, len(self.found) - ROWS))

    def _listed(self) -> dict:
        return {"code": self.code, "name": self.host.names[0], "theme": self.host.theme,
                "mode": self.host.mode, "players": len(self.host.characters)}

    def _toggle_public(self) -> None:
        audio.play("ui_click")
        if self.listing:
            self._unlist()
        elif self.host:
            self.listing = rooms.Listing(self._listed())

    def _unlist(self, patience: float = 0.0) -> None:
        if self.listing:
            self.listing.close(patience)
            self.listing = None

    # -- choices ---------------------------------------------------------

    def _install(self) -> None:
        audio.play("ui_click")
        if zerotier.installed():
            self._set_up(None)
            return

        def progress(fraction: float) -> None:
            self.progress = fraction

        self._do("Downloading ZeroTier...", lambda cancel: zerotier.download(cancel, progress), self._set_up)

    def _set_up(self, installer) -> None:
        # no time limit: it is all on this PC, and stopping an installer halfway would break it
        self._do("Installing ZeroTier. Say Yes when Windows asks.", lambda cancel: zerotier.run_setup(installer),
                 lambda _: self._go("menu"), limit=None)

    def _create(self) -> None:
        def opened(room: tuple) -> None:
            self.host, self.code = room
            self._go("lobby")

        audio.play("ui_click")
        character, name, self.joined = self.profile.chosen, self.profile.name, True
        self._do("Opening your room...", lambda cancel: open_room(character, name, cancel), opened,
                 discard=lambda room: room[0].close())

    def _join(self) -> None:
        parsed = coop.parse_code(self.code)
        audio.play("ui_click" if parsed else "deny")
        if not parsed:
            self.note = "A code looks like 1a2b3c4d5e-K7QF2M"
            return

        def connected(client: coop.Client) -> None:
            deadline = self.deadline  # the minute covers hearing from the room too
            self.client = client
            self._go("lobby")
            self.deadline = deadline

        character, name, self.joined = self.profile.chosen, self.profile.name, True
        self._do("Connecting...", lambda cancel: enter_room(*parsed, character, name, cancel), connected,
                 discard=lambda client: client.close())

    def _survivor(self, step: int) -> None:
        audio.play("ui_move")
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
            audio.play("ui_move")
            themes = list(config.THEMES)
            self.host.theme = themes[(themes.index(self.host.theme) + step) % len(themes)]
            self.host.announce()

    def _mode(self) -> None:
        if self.host:
            audio.play("ui_move")
            self.host.mode = MODE_ORDER[(MODE_ORDER.index(self.host.mode) + 1) % len(MODE_ORDER)]
            self.host.announce()

    def _rename(self) -> None:
        audio.play("ui_click")
        self.before, self.draft = self.state, self.profile.name
        self._go("name")

    def _named(self) -> None:
        audio.play("ui_click")
        if clean_name(self.draft):
            self.profile.rename(self.draft)
            if self.host:
                self.host.names[0] = self.profile.name
                self.host.announce()
            elif self.client:
                self.client.send({"type": "name", "name": self.profile.name})
        self._go(self.before)

    def _toggle_ready(self) -> None:
        if self.client and self.lobby:
            audio.play("ui_click")
            ready = not self.lobby["ready"][self.lobby["you"]]
            self.lobby["ready"][self.lobby["you"]] = ready  # shown at once; the host confirms
            self.client.send({"type": "ready", "ready": ready})
            if not ready:
                self.counting = None

    def _start(self) -> None:
        if self.host and not self.host.begin_countdown():
            audio.play("deny")
            self.note = "Not everyone is ready"

    @property
    def countdown(self) -> int | None:
        """Seconds left to show, while a countdown is running."""
        ends = self.host.starts_at if self.host else self.counting
        return None if ends is None else math.ceil(ends - time.monotonic())

    # -- input -----------------------------------------------------------

    def handle(self, event: pygame.event.Event) -> None:
        if self.busy:
            return
        if self.countdown is not None:  # only calling it off works now
            if event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_r):
                if self.host:
                    self.host.cancel()
                else:
                    self._toggle_ready()
            return
        if event.type == pygame.KEYDOWN:
            self._key(event)
        elif event.type == pygame.MOUSEWHEEL and self.state == "rooms":
            self._scroll(-event.y)
        elif event.type == pygame.TEXTINPUT and self.state == "code":
            self.code = (self.code + event.text.upper().strip())[:20]
        elif event.type == pygame.TEXTINPUT and self.state == "name":
            self.draft = (self.draft + event.text)[:NAME_LENGTH]
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self._click(event.pos)

    def _key(self, event: pygame.event.Event) -> None:
        key, state = event.key, self.state
        enter = key in (pygame.K_RETURN, pygame.K_KP_ENTER)
        if state == "name":
            if enter:
                self._named()
            elif key == pygame.K_ESCAPE:
                audio.play("ui_back")
                self._go(self.before)
            elif key == pygame.K_BACKSPACE:
                self.draft = self.draft[:-1]
        elif key == pygame.K_ESCAPE:
            if state in ("code", "rooms"):
                audio.play("ui_back")
                self._go("menu")
            elif state == "error" and self.joined:
                back = self.back
                self._leave(lambda: CoopScene(back))
            elif state == "error":
                audio.play("ui_back")
                self._go("menu")
            else:
                self._leave(self.back)
        elif state == "setup" and enter:
            self._install()
        elif state == "menu" and key == pygame.K_n:
            self._rename()
        elif state == "menu" and key == pygame.K_p:
            self._browse()
        elif state == "rooms":
            if key == pygame.K_r:
                self._browse()
            elif key in (pygame.K_UP, pygame.K_DOWN):
                self._scroll(-1 if key == pygame.K_UP else 1)
            elif pygame.K_1 <= key < pygame.K_1 + ROWS:
                self._pick(key - pygame.K_1)
        elif state == "code":
            if enter:
                self._join()
            elif key == pygame.K_BACKSPACE:
                self.code = self.code[:-1]
            elif key == pygame.K_v and event.mod & pygame.KMOD_CTRL:
                self.code = pygame.scrap.get_text().strip().upper()[:20]
        elif state == "lobby":
            if enter:
                self._start() if self.host else self._toggle_ready()
            elif key == pygame.K_r:
                self._toggle_ready()
            elif key == pygame.K_n:
                self._rename()
            elif key == pygame.K_q:
                self._mode()
            elif key in (pygame.K_LEFT, pygame.K_RIGHT):
                self._survivor(-1 if key == pygame.K_LEFT else 1)
            elif key in (pygame.K_UP, pygame.K_DOWN):
                self._map(-1 if key == pygame.K_UP else 1)
            elif key == pygame.K_p and self.host:
                self._toggle_public()
            elif key == pygame.K_c and self.host:
                pygame.scrap.put_text(self.code)
                audio.play("ui_click")
                self.note = "Code copied"

    def _click(self, pos: tuple) -> None:
        if BACK.collidepoint(pos) and self.state != "name":
            self._leave(self.back)
        elif self.state == "setup" and FIRST.collidepoint(pos):
            self._install()
        elif self.state == "menu" and PUBLIC.collidepoint(pos):
            self._browse()
        elif self.state == "rooms" and REFRESH.collidepoint(pos):
            self._browse()
        elif self.state == "rooms":
            for row in range(ROWS):
                if self._row(row).collidepoint(pos):
                    self._pick(row)
                    break
        elif self.state == "menu" and FIRST.collidepoint(pos):
            self._create()
        elif self.state == "menu" and SECOND.collidepoint(pos):
            audio.play("ui_click")
            self.code = ""
            self._go("code")
        elif self.state == "menu" and lobby.RENAME.collidepoint(pos):
            self._rename()
        elif self.state == "name" and SECOND.collidepoint(pos):
            self._named()
        elif self.state == "code" and SECOND.collidepoint(pos):
            self._join()
        elif self.state == "lobby":
            if lobby.ME_PREV.collidepoint(pos) or lobby.ME_NEXT.collidepoint(pos):
                self._survivor(-1 if lobby.ME_PREV.collidepoint(pos) else 1)
            elif lobby.MAP_PREV.collidepoint(pos) or lobby.MAP_NEXT.collidepoint(pos):
                self._map(-1 if lobby.MAP_PREV.collidepoint(pos) else 1)
            elif lobby.MODE.collidepoint(pos):
                self._mode()
            elif lobby.RENAME.collidepoint(pos):
                self._rename()
            elif self.host and lobby.PUBLIC.collidepoint(pos):
                self._toggle_public()
            elif lobby.GO.collidepoint(pos):
                self._start() if self.host else self._toggle_ready()

    # -- the lobby -------------------------------------------------------

    def update(self, dt: float) -> None:
        if self.busy and self.deadline is not None and time.monotonic() > self.deadline:
            self._give_up()
            return
        if self.countdown != self.ticked:  # one beep a second on the way down
            self.ticked = self.countdown
            if self.ticked and self.ticked > 0:  # a guest's clock can run below zero
                audio.play("tick")
        if self.task and self.task.done:
            task, self.task = self.task, None
            if task.error:
                audio.play("deny")
                self._go("error", task.error)
            else:
                self.then(task.value)
        if self.host:
            self.host.poll()
            if self.host.counted_down:
                loader.flash("Building the map...")
                self._unlist()  # nobody joins a fight already under way
                host, self.host = self.host, None
                self.next = CoopPlayScene(self.back, host, host.start())
            elif self.listing:
                self.listing.room = self._listed()
        elif self.client:
            self._hear()

    def _hear(self) -> None:
        messages = self.client.poll()
        for i, message in enumerate(messages):
            try:
                if message.get("type") == "lobby":
                    self.lobby = coop.room(message)
                elif message.get("type") == "countdown":
                    self.counting = time.monotonic() + coop.COUNTDOWN
                elif message.get("type") == "cancel":
                    self.counting = None
                elif message.get("type") == "start":
                    start = coop.room(message)
                    loader.flash("Building the map...")
                    client, self.client = self.client, None
                    self.next = CoopPlayScene(self.back, client, start, messages[i + 1:])
                    return
            except coop.BAD:
                self.client.error = "The host sent something this game does not understand"
        if self.client.error:
            error = self.client.error
            self._drop()
            audio.play("deny")
            self._go("error", error)

    # -- drawing ---------------------------------------------------------

    def draw(self, screen: pygame.Surface) -> None:
        pygame.mouse.set_visible(True)
        mouse = pygame.mouse.get_pos()
        screen.fill(INK)
        draw_text(screen, "CO-OP", 48, (MIDDLE, 40), BONE, face="title")
        if self.busy:
            loader.draw_loader(screen, self.note if self.state == "working" else "Looking for the room...",
                               self.progress)
            return
        getattr(self, f"_draw_{self.state}")(screen, mouse)
        if self.state != "name":
            button(screen, BACK, "Back to title", "plain", mouse)
        if self.countdown is not None:
            lobby.draw_countdown(screen, self.countdown, bool(self.host))

    def _text(self, screen: pygame.Surface, message: str, y: int, color: tuple = BONE) -> None:
        for i, line in enumerate(wrap(message, 760, 30)):
            draw_text(screen, line, 30, (MIDDLE, y + i * 34), color)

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
        button(screen, PUBLIC, "Public rooms  (P)", "plain", mouse)
        button(screen, lobby.RENAME, f"Your name: {self.profile.name}   (N to change)", "plain", mouse)

    def _row(self, row: int) -> pygame.Rect:
        return pygame.Rect(MIDDLE - 420, 110 + row * 74, 840, 66)

    def _draw_rooms(self, screen: pygame.Surface, mouse: tuple) -> None:
        if not self.found:
            self._text(screen, "No public rooms right now. Create a room and switch Public on.", 280, DIM)
        for row, room in enumerate(self.found[self.top:self.top + ROWS]):
            rect = self._row(row)
            plate(screen, rect, RAISED, AMBER if rect.collidepoint(mouse) else EDGE)
            draw_text(screen, f"{row + 1}.  {room['name']}", 30, (rect.x + 20, rect.centery), BONE, "midleft")
            draw_text(screen, f"{config.THEMES[room['theme']]}, {MODES[room['mode']]}", 24,
                      (rect.centerx + 60, rect.centery), DIM)
            draw_text(screen, f"{room['players']}/{coop.MAX_PLAYERS}", 30, (rect.right - 20, rect.centery),
                      AMBER, "midright")
        if len(self.found) > ROWS:
            draw_text(screen, "Scroll for more", 20, (MIDDLE, 556), DIM)
        button(screen, REFRESH, "Refresh  (R)", "primary", mouse)

    def _draw_name(self, screen: pygame.Surface, mouse: tuple) -> None:
        self._text(screen, "Type the name your friends will see", 240, DIM)
        plate(screen, pygame.Rect(MIDDLE - 260, 320, 520, 70))
        draw_text(screen, self.draft + "_", 46, (MIDDLE, 355), AMBER, face="title")
        button(screen, SECOND, "Save  (Enter)", "primary", mouse)

    def _draw_code(self, screen: pygame.Surface, mouse: tuple) -> None:
        self._text(screen, "Type the room code, or paste it with Ctrl+V", 240, DIM)
        plate(screen, pygame.Rect(MIDDLE - 260, 320, 520, 70))
        draw_text(screen, self.code or "_", 46, (MIDDLE, 355), AMBER, face="title")
        if self.note:
            draw_text(screen, self.note, 24, (MIDDLE, 440), ALERT)
        button(screen, SECOND, "Join  (Enter)", "primary", mouse)

    def _draw_lobby(self, screen: pygame.Surface, mouse: tuple) -> None:
        room = self.lobby if not self.host else {
            "theme": self.host.theme, "mode": self.host.mode, "characters": self.host.characters,
            "names": self.host.names,
            "ready": self.host.ready, "you": 0}
        lobby.draw_lobby(screen, mouse, room, self.code, bool(self.host), self.note)
        if self.host:
            lobby.draw_public(screen, mouse, self.listing)
