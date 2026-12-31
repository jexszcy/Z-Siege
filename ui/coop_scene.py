"""Playing together. The same screen as alone, but the world only moves when the host's turns say so,
and nothing can be paused."""

import time
from collections import deque
from collections.abc import Callable

import pygame

import config
from engine import audio
from engine.scene_manager import Scene
from maps.generator import GameMap
from systems import coop, quests, zerotier
from systems.world import World, heading
from ui import cinematics, loader, overlays
from ui.camera import Camera
from ui.game_scene import PlayScene
from ui.widgets import ALERT, AMBER, BONE, button, draw_bar, draw_text, plate, shade

MIDDLE = config.WIDTH // 2
LEAVE = pygame.Rect(MIDDLE - 160, 400, 320, 56)
BUFFER = 4  # turns a guest holds back, so an uneven connection does not show as uneven movement
STALL = 0.75  # seconds without a turn before the guest is told the game is waiting


class CoopPlayScene(PlayScene):
    def __init__(self, back: Callable[[], Scene], session: "coop.Host | coop.Client", start: dict,
                 backlog: list = ()) -> None:
        theme, mode = start["theme"], start["mode"]
        quest, difficulty = quests.split(mode)
        game_map = GameMap(theme, seed=start["seed"], level=difficulty if quest else None)
        world = World(game_map, seed=start["seed"], team=tuple(start["characters"]),
                      difficulty=0 if quest else difficulty)
        world.local = start["you"]
        world.player = world.players[world.local]
        super().__init__(back, theme, world)
        world.hold = config.BRIEFING  # nobody can pause, so everyone gets the same moment to read
        self.session = session
        self.hosting = isinstance(session, coop.Host)
        self.names = start["names"]
        self.backlog = list(backlog)  # messages that came in with the start
        self.queue: deque = deque()  # a guest's turns still to be played
        self.acts: list = []
        self.clock = 0.0
        self.turns = 0
        self.lost = ""  # why the game cannot go on
        self.heard = time.monotonic()

    def act(self, name: str, *args) -> None:
        self.acts.append([name, *args])  # it happens when it comes back in a turn

    def close(self) -> None:
        self.session.close()
        zerotier.leave()

    def _to_title(self) -> None:
        audio.play("ui_back")
        self._abandon()
        self.session.close()
        self.next = loader.Leaving(self.back)

    def _restart(self) -> None:
        self._to_title()  # a new run starts in a new lobby

    def _can_buy_back(self) -> bool:
        return False  # solo only: here the fallen get up as they always have

    @property
    def waiting(self) -> bool:
        return not (self.hosting or self.lost or self.world.over) and time.monotonic() - self.heard > STALL

    def handle(self, event: pygame.event.Event) -> None:
        if self.lost:
            if (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE) or (
                    event.type == pygame.MOUSEBUTTONDOWN and LEAVE.collidepoint(event.pos)):
                self._to_title()
        elif not (self.waiting or self.world.hold > 0):
            super().handle(event)

    # -- the turns -------------------------------------------------------

    def _keys(self) -> dict:
        me = self.world.player
        if self._playing and me.hp > 0 and not self.waiting:
            wanted = self._controls()
            keys = {"move": [wanted.move.x, wanted.move.y], "aim": [wanted.aim.x, wanted.aim.y],
                    "fire": wanted.fire_pressed, "held": wanted.fire_held, "repair": bool(wanted.repair)}
        else:  # in a menu: stand still, keep facing the same way
            ahead = me.pos + heading(me.angle) * 100
            keys = coop.idle() | {"aim": [ahead.x, ahead.y]}
        return keys | {"acts": self.acts[:16]}

    def _sent(self) -> None:
        self.acts, self.fire_pressed = self.acts[16:], False

    def _ticks(self, dt: float) -> int:
        """How many turns this frame is worth. Half a turn of slack, or a frame a hair short of
        1/60 s would play none and the next one two."""
        self.clock = min(self.clock + dt, coop.TICK * 4)
        ticks = 0
        while self.clock >= coop.TICK / 2:
            self.clock -= coop.TICK
            ticks += 1
        return ticks

    def update(self, dt: float) -> None:
        if not self.lost:
            ticks = self._ticks(dt)
            self._host_turns(ticks) if self.hosting else self._guest_turns(ticks)
        self._after(dt)

    def _host_turns(self, ticks: int) -> None:
        for _ in range(ticks):
            check = self.world.checksum() if self.turns % coop.CHECK_EVERY == 0 else None
            coop.apply(self.world, self.session.turn(self._keys(), check))
            self.turns += 1
            self._sent()

    def _guest_turns(self, ticks: int) -> None:
        if ticks:
            self.session.send(self._keys() | {"type": "input"})
            self._sent()
        messages, self.backlog = self.backlog + self.session.poll(), []
        for message in messages:
            if message.get("type") != "turn":
                continue
            try:
                inputs = [None if keys is None else coop.clean(keys) for keys in message["inputs"]]
                if len(inputs) != len(self.world.players):
                    raise ValueError("wrong team size")
            except coop.BAD:
                self._lose("The host sent something this game does not understand")
                return
            self.queue.append((message.get("check"), inputs))
            self.heard = time.monotonic()

        if len(self.queue) > ticks + BUFFER:  # fallen behind: catch up over a few frames
            ticks += min(3, len(self.queue) - ticks - BUFFER)
        for _ in range(min(ticks, len(self.queue))):
            check, inputs = self.queue.popleft()
            if check is not None and check != self.world.checksum():
                self._lose("Your game fell out of step with the host's")
                return
            coop.apply(self.world, inputs)

        if self.queue:
            return
        if self.session.error:
            self._lose(self.session.error)
        elif time.monotonic() - self.heard > coop.SILENCE:
            self._lose("Lost the connection to the host")

    def _lose(self, why: str) -> None:
        audio.play("deny")
        self.lost = why
        self.session.close()

    # -- drawing ---------------------------------------------------------

    def draw(self, screen: pygame.Surface) -> None:
        super().draw(screen)
        world = self.world
        camera = Camera(self._eye().pos, view=self.view)
        if not (self.shop_open or world.over or world.hold > 0):
            for number, mate in enumerate(world.players):
                if mate is world.player or mate.hp <= 0:
                    continue
                head = camera.on_screen(mate.pos) - (0, 58)
                draw_text(screen, self.names[number], 22, head, BONE)
                draw_bar(screen, (head.x - 24, head.y + 12, 48, 5), mate.hp / mate.max_hp, ALERT)
            if world.player.hp <= 0:
                back = "in a few seconds, next to a team mate" if world.quest else "when the wave is cleared"
                draw_text(screen, f"You are down. You get up {back}.", 30, (MIDDLE, 180), AMBER)
        if self.lost:
            pygame.mouse.set_visible(True)
            shade(screen, 210)
            plate(screen, pygame.Rect(MIDDLE - 330, 250, 660, 240), cut=18)
            draw_text(screen, self.lost, 30, (MIDDLE, 320), ALERT)
            button(screen, LEAVE, "Leave  (Esc)", "primary", pygame.mouse.get_pos())
        elif self.waiting:
            shade(screen, 150)
            loader.draw_loader(screen, "Waiting for the host...")

    def _death(self, screen: pygame.Surface) -> None:
        cinematics.draw_result(screen, self.mouse, self.world, config.THEMES[self.theme], self.profile.tags,
                               self.best, again="Leave the room  (Enter)")

    def _pause_screen(self, screen: pygame.Surface) -> None:
        overlays.draw_pause(screen, self.mouse, self.quit_armed, title="MENU (no pause)")
