"""Playing together. The same screen as alone, but the world only moves when the host's turns say so,
and nothing can be paused."""

import time
from collections.abc import Callable

import pygame

import config
from engine.scene_manager import Scene
from maps.generator import GameMap
from systems import coop, zerotier
from systems.world import World, heading
from ui import overlays
from ui.camera import Camera
from ui.game_scene import PlayScene
from ui.widgets import ALERT, AMBER, BONE, button, draw_bar, draw_text, plate, shade

MIDDLE = config.WIDTH // 2
LEAVE = pygame.Rect(MIDDLE - 160, 400, 320, 56)


class CoopPlayScene(PlayScene):
    def __init__(self, back: Callable[[], Scene], session: "coop.Host | coop.Client", start: dict,
                 backlog: list = ()) -> None:
        theme = start["theme"]
        world = World(GameMap(theme, seed=start["seed"]), seed=start["seed"], team=tuple(start["characters"]))
        world.local = start["you"]
        world.player = world.players[world.local]
        super().__init__(back, theme, world)
        self.session = session
        self.hosting = isinstance(session, coop.Host)
        self.backlog = list(backlog)  # turns that came in with the start message
        self.acts: list = []
        self.clock = 0.0
        self.turns = 0
        self.lost = ""  # why the game cannot go on
        self.heard = time.monotonic()

    def act(self, name: str, *args) -> None:
        self.acts.append([name, *args])  # it happens when it comes back in a turn

    def close(self) -> None:
        self.session.close()
        zerotier.leave()  # not on a thread: the window may be closing

    def _to_title(self) -> None:
        self.close()
        super()._to_title()

    def _quit(self) -> None:
        if self.quit_armed:
            self._to_title()
        self.quit_armed = True

    def _restart(self) -> None:
        self._to_title()  # a new run starts in a new lobby

    def handle(self, event: pygame.event.Event) -> None:
        if not self.lost:
            super().handle(event)
        elif (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE) or (
                event.type == pygame.MOUSEBUTTONDOWN and LEAVE.collidepoint(event.pos)):
            self._to_title()

    # -- the turns -------------------------------------------------------

    def _keys(self) -> dict:
        me = self.world.player
        if self._playing and me.hp > 0:
            wanted = self._controls()
            keys = {"move": [wanted.move.x, wanted.move.y], "aim": [wanted.aim.x, wanted.aim.y],
                    "fire": wanted.fire_pressed, "held": wanted.fire_held, "repair": bool(wanted.repair)}
        else:  # in a menu: stand still, keep facing the same way
            ahead = me.pos + heading(me.angle) * 100
            keys = coop.idle() | {"aim": [ahead.x, ahead.y]}
        return keys | {"acts": self.acts[:16]}

    def _sent(self) -> None:
        self.acts, self.fire_pressed = self.acts[16:], False

    def update(self, dt: float) -> None:
        if not self.lost:
            self.clock = min(self.clock + dt, coop.TICK * 4)
            self._host_turns() if self.hosting else self._guest_turns()
        self._after(dt)

    def _host_turns(self) -> None:
        while self.clock >= coop.TICK:
            self.clock -= coop.TICK
            check = self.world.checksum() if self.turns % coop.CHECK_EVERY == 0 else None
            coop.apply(self.world, self.session.turn(self._keys(), check))
            self.turns += 1
            self._sent()

    def _guest_turns(self) -> None:
        if self.clock >= coop.TICK:
            self.clock %= coop.TICK
            self.session.send(self._keys() | {"type": "input"})
            self._sent()
        messages, self.backlog = self.backlog + self.session.poll(), []
        for message in messages:
            if message.get("type") != "turn" or self.lost:
                continue
            try:
                inputs = [None if keys is None else coop.clean(keys) for keys in message["inputs"]]
                if len(inputs) != len(self.world.players):
                    raise ValueError("wrong team size")
            except coop.BAD:
                self.lost = "The host sent something this game does not understand"
                return
            if "check" in message and message["check"] != self.world.checksum():
                self.lost = "Your game fell out of step with the host's"
                return
            coop.apply(self.world, inputs)
            self.heard = time.monotonic()
        if self.session.error:
            self.lost = self.session.error
        elif time.monotonic() - self.heard > coop.SILENCE:
            self.lost = "Lost the connection to the host"

    # -- drawing ---------------------------------------------------------

    def draw(self, screen: pygame.Surface) -> None:
        super().draw(screen)
        world = self.world
        camera = Camera(self._eye().pos, view=self.view)
        if not (self.shop_open or world.over):
            for number, mate in enumerate(world.players):
                if mate is world.player or mate.hp <= 0:
                    continue
                head = camera.on_screen(mate.pos) - (0, 58)
                draw_text(screen, f"P{number + 1}", 22, head, BONE)
                draw_bar(screen, (head.x - 24, head.y + 12, 48, 5), mate.hp / mate.max_hp, ALERT)
            if world.player.hp <= 0:
                draw_text(screen, "You are down. You get up when the wave is cleared.", 30, (MIDDLE, 180), AMBER)
        if self.lost:
            pygame.mouse.set_visible(True)
            shade(screen, 210)
            plate(screen, pygame.Rect(MIDDLE - 330, 250, 660, 240), cut=18)
            draw_text(screen, self.lost, 30, (MIDDLE, 320), ALERT)
            button(screen, LEAVE, "Leave  (Esc)", "primary", pygame.mouse.get_pos())

    def _death(self, screen: pygame.Surface) -> None:
        overlays.draw_death(screen, self.mouse, self.world.wave, self.world.kills, config.THEMES[self.theme],
                            self.world.tags, self.profile.tags, again="Leave the room  (Enter)")

    def _pause_screen(self, screen: pygame.Surface) -> None:
        overlays.draw_pause(screen, self.mouse, self.quit_armed, title="MENU (no pause)")
