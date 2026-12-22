import random
from collections.abc import Callable

import pygame
from pygame import Vector2

import config
from engine import audio
from engine.scene_manager import Scene
from maps.generator import GameMap
from systems.world import Controls, World
from ui import shop
from ui.camera import Camera
from ui.hud import draw_alarms, draw_crosshair, draw_hud
from ui.minimap import MiniMap
from ui.widgets import GOLD, RED, draw_text, shade
from ui.world_view import draw_prompt, draw_world, preload

SHAKE = {"Pistol": 3.0, "SMG": 2.0, "Shotgun": 7.0, "Sniper rifle": 8.0, "Assault rifle": 3.0, "explode": 8.0, "hurt": 4.0}


class PlayScene(Scene):
    def __init__(self, back: Callable[[], Scene], theme: str) -> None:
        self.back, self.theme = back, theme
        self.world = World(GameMap(theme))
        preload(theme)
        self.minimap = MiniMap(self.world)
        self.mouse = Vector2(pygame.mouse.get_pos())
        self.fire_pressed = False
        self.fire_held = False
        self.shop_open = False
        self.paused = False
        self.shake = 0.0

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

    def _key(self, key: int) -> None:
        if self.world.over:
            if key == pygame.K_RETURN:
                self.next = PlayScene(self.back, self.theme)
            elif key == pygame.K_ESCAPE:
                self.next = self.back()
        elif key == pygame.K_b and not self.paused:
            self.shop_open = not self.shop_open
            self.fire_held = False
        elif key == pygame.K_ESCAPE:
            if self.shop_open:
                self.shop_open = False
            else:
                self.paused = not self.paused
                self.fire_held = False
        elif key == pygame.K_q and self.paused:
            self.next = self.back()
        elif key == pygame.K_SPACE and self._playing:
            self.world.skip_break()

    def _click(self, event: pygame.event.Event) -> None:
        self.mouse.update(event.pos)
        if self.shop_open:
            if event.button == 1:
                shop.click(self.world, event.pos)
        elif self._playing:
            if event.button == 1:
                self.fire_pressed = self.fire_held = True
            elif event.button == 3:
                self.world.reload()

    def update(self, dt: float) -> None:
        if self._playing:
            keys = pygame.key.get_pressed()
            self.world.update(dt, Controls(
                move=Vector2(keys[pygame.K_d] - keys[pygame.K_a], keys[pygame.K_s] - keys[pygame.K_w]),
                aim=Camera(self.world.player.pos).to_world(self.mouse),
                fire_pressed=self.fire_pressed,
                fire_held=self.fire_held,
                repair=keys[pygame.K_e],
            ))
            self.shake *= max(0.0, 1 - 12 * dt)
        self.fire_pressed = False
        for name in set(self.world.events):
            audio.play(name)
            self.shake = max(self.shake, SHAKE.get(name, 0.0))
        self.world.events.clear()

    def draw(self, screen: pygame.Surface) -> None:
        pygame.mouse.set_visible(not self._playing)
        jitter = Vector2(random.uniform(-1, 1), random.uniform(-1, 1)) * self.shake
        camera = Camera(self.world.player.pos, jitter)
        draw_world(screen, self.world, camera)
        if self.world.player.since_hurt < 0.3:
            shade(screen, int(90 * (1 - self.world.player.since_hurt / 0.3)), (160, 0, 0))
        draw_prompt(screen, self.world, camera)
        draw_alarms(screen, self.world, camera)
        draw_hud(screen, self.world)
        self.minimap.draw(screen, self.world)

        middle = config.WIDTH // 2
        if self.world.over:
            shade(screen, 170)
            draw_text(screen, "YOU DIED", 130, (middle, 260), RED)
            draw_text(screen, f"Wave {self.world.wave}    {self.world.kills} kills", 48, (middle, 370), GOLD)
            draw_text(screen, "Enter: play again    Esc: title", 36, (middle, 450))
        elif self.shop_open:
            shop.draw_shop(screen, self.world)
        elif self.paused:
            shade(screen, 150)
            draw_text(screen, "PAUSED", 100, (middle, 300))
            draw_text(screen, "Esc: resume    Q: quit to title", 36, (middle, 400))
        else:
            draw_crosshair(screen, self.world, self.mouse, camera)
