import random
from collections.abc import Callable

import pygame
from pygame import Vector2

import config
from engine import audio
from engine.scene_manager import Scene
from maps.generator import GameMap
from systems.profile import Profile
from systems.world import Controls, World
from ui import overlays
from ui.camera import Camera, canvas_size
from ui.hud import draw_alarms, draw_crosshair, draw_hud
from ui.minimap import MiniMap
from ui.shop import ShopView
from ui.widgets import shade
from ui.world_view import draw_prompt, draw_world, preload

SHAKE = {"pistol": 3.0, "duals": 2.5, "deagle": 5.0, "magnum": 7.0, "smg": 2.0, "shotgun": 7.0, "sniper": 8.0,
         "rifle": 3.0, "explode": 8.0, "slam": 10.0, "roar": 6.0, "hurt": 4.0}


class PlayScene(Scene):
    def __init__(self, back: Callable[[], Scene], theme: str) -> None:
        self.back, self.theme = back, theme
        self.profile = Profile.load()
        self.world = World(GameMap(theme), character=self.profile.chosen)
        self.banked = 0  # this run's tags already saved
        preload(theme, self.world.character.key)
        self.minimap = MiniMap(self.world)
        self.mouse = Vector2(pygame.mouse.get_pos())
        self.fire_pressed = False
        self.fire_held = False
        self.shop_open = False
        self.shop = ShopView(self.world)
        self.quit_armed = False
        self.paused = False
        self.shake = 0.0
        self.view = self.world.player.view  # eases toward what the scope and gun allow
        self.canvas = pygame.Surface(canvas_size(config.VIEW_MAX)).convert()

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
            self.world.switch(-1 if event.y > 0 else 1)
        elif event.type == pygame.WINDOWFOCUSLOST and self._playing:
            self.paused, self.fire_held = True, False

    @property
    def _playing(self) -> bool:
        return not (self.paused or self.shop_open or self.world.over)

    def _resume(self) -> None:
        self.paused = self.quit_armed = False

    def _quit(self) -> None:
        """Two presses, so a run is never lost by accident."""
        if self.quit_armed:
            self.next = self.back()
        self.quit_armed = True

    def _restart(self) -> None:
        self.next = PlayScene(self.back, self.theme)

    def _key(self, key: int) -> None:
        if self.world.over:
            if key == pygame.K_RETURN:
                self._restart()
            elif key == pygame.K_ESCAPE:
                self.next = self.back()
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
            self.world.skip_break()
        elif key == pygame.K_g:
            self.world.throw(Camera(self.world.player.pos, view=self.view).to_world(self.mouse))
        elif key == pygame.K_f:
            self.world.cycle_throwable()
        elif key == pygame.K_x:
            self.world.pick_up()
        else:
            slot = 9 if key == pygame.K_0 else key - pygame.K_1
            if 0 <= slot < len(self.world.player.guns):
                self.world.switch(slot - self.world.player.index)

    def _click(self, event: pygame.event.Event) -> None:
        self.mouse.update(event.pos)
        left = event.button == 1
        if self.world.over:
            if left and overlays.AGAIN.collidepoint(event.pos):
                self._restart()
            elif left and overlays.TITLE.collidepoint(event.pos):
                self.next = self.back()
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
            self.world.reload()

    def update(self, dt: float) -> None:
        if self._playing:
            keys = pygame.key.get_pressed()
            self.world.update(dt, Controls(
                move=Vector2(keys[pygame.K_d] - keys[pygame.K_a], keys[pygame.K_s] - keys[pygame.K_w]),
                aim=Camera(self.world.player.pos, view=self.view).to_world(self.mouse),
                fire_pressed=self.fire_pressed,
                fire_held=self.fire_held,
                repair=keys[pygame.K_e],
            ))
            self.shake *= max(0.0, 1 - 12 * dt)
        if self.world.tags > self.banked:  # saved as each wave clears, so closing the window loses nothing
            self.profile.bank(self.world.tags - self.banked)
            self.banked = self.world.tags
        self.fire_pressed = False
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
        camera = Camera(self.world.player.pos, jitter, self.view)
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
            draw_hud(screen, self.world)
            self.minimap.draw(screen, self.world)

        if self.world.over:
            overlays.draw_death(screen, self.mouse, self.world.wave, self.world.kills, config.THEMES[self.theme],
                                self.world.tags, self.profile.tags)
        elif self.shop_open:
            self.shop.draw(screen, self.mouse, pygame.time.get_ticks())
        elif self.paused:
            overlays.draw_pause(screen, self.mouse, self.quit_armed)
        else:
            draw_crosshair(screen, self.world, self.mouse, camera)
