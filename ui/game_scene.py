import random
from collections.abc import Callable

import pygame
from pygame import Vector2

import config
from engine import asset_manager as assets, audio
from engine.scene_manager import Scene
from maps.generator import GameMap
from systems import bosses
from systems.profile import Profile
from systems.world import Controls, World
from ui import loader, overlays
from ui.camera import Camera, canvas_size
from ui.hud import draw_alarms, draw_crosshair, draw_hud, draw_objective
from ui.minimap import MiniMap
from ui.quest_view import preload as preload_quest
from ui.shop import ShopView
from ui.widgets import shade
from ui.world_view import draw_prompt, draw_world, preload, zombie_art

SHAKE = {"pistol": 3.0, "duals": 2.5, "deagle": 5.0, "magnum": 7.0, "smg": 2.0, "shotgun": 7.0, "sniper": 8.0,
         "rifle": 3.0, "explode": 8.0, "slam": 10.0, "roar": 6.0, "hurt": 4.0}


class PlayScene(Scene):
    def __init__(self, back: Callable[[], Scene], theme: str, world: World | None = None,
                 level: int | None = None) -> None:
        self.back, self.theme, self.level = back, theme, level
        self.profile = Profile.load()
        self.world = world or World(GameMap(theme, level=level), character=self.profile.chosen)
        self.banked = 0  # this run's tags already saved
        for player in self.world.players:
            preload(theme, player.character.key)
        preload_quest(self.world)
        if self.world.quest and theme == "warehouse":
            for boss in bosses.BOSSES:
                assets.sheet(*zombie_art(theme, boss.kind.name))
        self.minimap = MiniMap(self.world)
        self.mouse = Vector2(pygame.mouse.get_pos())
        self.fire_pressed = False
        self.fire_held = False
        self.shop_open = False
        self.shop = ShopView(self.world, self.act)
        self.quit_armed = False
        self.paused = False
        self.shake = 0.0
        self.view = self.world.player.view  # eases toward what the scope and gun allow
        self.canvas = pygame.Surface(canvas_size(config.VIEW_MAX)).convert()
        first = self.canvas.subsurface((0, 0, *canvas_size(self.view)))  # paint the ground around the start now,
        corner = -Camera(self.world.player.pos, view=self.view).to_screen(Vector2())  # not on the first frame
        self.world.map.draw(first, (round(corner.x), round(corner.y)))

    def handle(self, event: pygame.event.Event) -> None:
        if event.type == pygame.MOUSEMOTION:
            self.mouse.update(event.pos)
        elif event.type == pygame.KEYDOWN:
            self._key(event.key)
        elif event.type == pygame.MOUSEBUTTONDOWN:
            self._click(event)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.fire_held = False
        elif event.type == pygame.MOUSEWHEEL and self._playing and event.y:
            self.act("switch", -1 if event.y > 0 else 1)
        elif event.type == pygame.WINDOWFOCUSLOST and self._playing:
            self.paused, self.fire_held = True, False

    @property
    def _playing(self) -> bool:
        return not (self.paused or self.shop_open or self.world.over)

    def act(self, name: str, *args) -> None:
        self.world.act(self.world.local, name, *args)

    def _eye(self):
        """Who the camera follows: you, or a teammate still standing once you are down."""
        standing = self.world.standing()
        return self.world.player if self.world.player.hp > 0 or not standing else standing[0]

    def _resume(self) -> None:
        self.paused = self.quit_armed = False

    def _quit(self) -> None:
        """Two presses, so a run is never lost by accident."""
        if self.quit_armed:
            self.next = self.back()
        self.quit_armed = True

    def _to_title(self) -> None:
        self.next = self.back()

    def _restart(self) -> None:
        loader.flash("Building the map...")
        self.next = PlayScene(self.back, self.theme, level=self.level)

    def _key(self, key: int) -> None:
        if self.world.over:
            if key == pygame.K_RETURN:
                self._restart()
            elif key == pygame.K_ESCAPE:
                self._to_title()
        elif key == pygame.K_b and not self.paused:
            self.shop_open = not self.shop_open
            self.fire_held = False
        elif key == pygame.K_ESCAPE:
            if self.shop_open:
                self.shop_open = False
            elif self.paused:
                self._resume()
            else:
                self.paused, self.fire_held = True, False
        elif self.shop_open:
            self.shop.key(key, pygame.time.get_ticks())
        elif self.paused:
            if key == pygame.K_q:
                self._quit()
        elif key == pygame.K_SPACE:
            self.act("skip_break")
        elif key == pygame.K_g:
            aim = Camera(self._eye().pos, view=self.view).to_world(self.mouse)
            self.act("throw", [aim.x, aim.y])
        elif key == pygame.K_f:
            self.act("cycle_throwable")
        elif key == pygame.K_x:
            self.act("pick_up")
        else:
            slot = 9 if key == pygame.K_0 else key - pygame.K_1
            if 0 <= slot < len(self.world.player.guns):
                self.act("switch", slot - self.world.player.index)

    def _click(self, event: pygame.event.Event) -> None:
        self.mouse.update(event.pos)
        left = event.button == 1
        if self.world.over:
            if left and overlays.AGAIN.collidepoint(event.pos):
                self._restart()
            elif left and overlays.TITLE.collidepoint(event.pos):
                self._to_title()
        elif self.shop_open:
            if left:
                self.shop_open = self.shop.click(event.pos, pygame.time.get_ticks())
        elif self.paused:
            if left and overlays.RESUME.collidepoint(event.pos):
                self._resume()
            elif left and overlays.QUIT.collidepoint(event.pos):
                self._quit()
        elif left:
            self.fire_pressed = self.fire_held = True
        elif event.button == 3:
            self.act("reload")

    def _controls(self) -> Controls:
        keys = pygame.key.get_pressed()
        return Controls(
            move=Vector2(keys[pygame.K_d] - keys[pygame.K_a], keys[pygame.K_s] - keys[pygame.K_w]),
            aim=Camera(self._eye().pos, view=self.view).to_world(self.mouse),
            fire_pressed=self.fire_pressed,
            fire_held=self.fire_held,
            repair=keys[pygame.K_e],
        )

    def update(self, dt: float) -> None:
        if self._playing:
            self.world.update(dt, self._controls())
        self.fire_pressed = False
        self._after(dt)

    def _after(self, dt: float) -> None:
        """What follows the simulation: saving, the camera, the noise."""
        if self._playing:
            self.shake *= max(0.0, 1 - 12 * dt)
        if not (self.world.in_wave or self.world.quest) and (boss := bosses.for_wave(self.world.wave + 1)):
            # its sheet is big: read it during the break, not as it walks on
            assets.sheet(*zombie_art(self.theme, boss.kind.name))
        if self.world.tags > self.banked:  # saved as each wave clears, so closing the window loses nothing
            self.profile.bank(self.world.tags - self.banked)
            self.banked = self.world.tags
        self.view += (self.world.player.view - self.view) * min(1.0, 8 * dt)
        if abs(self.view - self.world.player.view) < 0.005:
            self.view = self.world.player.view
        for name in set(self.world.events):
            audio.play(name)
            self.shake = max(self.shake, SHAKE.get(name, 0.0))
        self.world.events.clear()

    def draw(self, screen: pygame.Surface) -> None:
        pygame.mouse.set_visible(not self._playing)
        jitter = Vector2(random.uniform(-1, 1), random.uniform(-1, 1)) * self.shake
        camera = Camera(self._eye().pos, jitter, self.view)
        if self.view == 1.0:
            draw_world(screen, self.world, camera)
        else:  # draw wider than the window, then shrink it to fit
            canvas = self.canvas.subsurface((0, 0, *canvas_size(self.view)))
            draw_world(canvas, self.world, camera)
            # ponytail: the rough, cheap shrink in a big crowd; smoothing costs 5 ms a frame
            shrink = pygame.transform.scale if len(self.world.zombies) > 45 else pygame.transform.smoothscale
            shrink(canvas, screen.get_size(), screen)
        if self.world.player.since_hurt < 0.3:
            shade(screen, int(90 * (1 - self.world.player.since_hurt / 0.3)), (160, 0, 0))
        if not self.shop_open:  # the shop has its own header; the HUD would show through it
            draw_prompt(screen, self.world, camera)
            draw_alarms(screen, self.world, camera)
            draw_objective(screen, self.world, camera)
            draw_hud(screen, self.world)
            self.minimap.draw(screen, self.world)

        if self.world.over:
            self._death(screen)
        elif self.shop_open:
            self.shop.draw(screen, self.mouse, pygame.time.get_ticks())
        elif self.paused:
            self._pause_screen(screen)
        else:
            draw_crosshair(screen, self.world, self.mouse, camera)

    def _death(self, screen: pygame.Surface) -> None:
        overlays.draw_death(screen, self.mouse, self.world, config.THEMES[self.theme], self.profile.tags)

    def _pause_screen(self, screen: pygame.Surface) -> None:
        overlays.draw_pause(screen, self.mouse, self.quit_armed)
