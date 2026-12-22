"""The player is always in the middle of the window; the world is drawn ZOOM times larger.

A scope widens the view: the world is then drawn on a canvas `view` times the window size
and shrunk onto the screen. to_screen is a canvas position (what world drawing uses);
on_screen is where that lands in the window (what the HUD uses).
"""

from pygame import Vector2

import config

HALF = Vector2(config.WIDTH, config.HEIGHT) / 2


def canvas_size(view: float) -> tuple[int, int]:
    return round(config.WIDTH * view), round(config.HEIGHT * view)


class Camera:
    def __init__(self, target: Vector2, shake: Vector2 = Vector2(), view: float = 1.0) -> None:
        self.target = Vector2(target)
        self.shake = shake
        self.view = view
        self.half = Vector2(canvas_size(view)) / 2

    def to_screen(self, world_pos: Vector2) -> Vector2:
        return (world_pos - self.target) * config.ZOOM + self.half + self.shake

    def on_screen(self, world_pos: Vector2) -> Vector2:
        return self.to_screen(world_pos) / self.view

    def to_world(self, screen_pos: Vector2) -> Vector2:
        return (screen_pos * self.view - self.half) / config.ZOOM + self.target

    def sees(self, world_pos: Vector2, margin: float = 80.0) -> bool:
        x, y = self.to_screen(world_pos)
        return -margin <= x <= self.half.x * 2 + margin and -margin <= y <= self.half.y * 2 + margin
