"""The player is always in the middle of the window; the world is drawn ZOOM times larger."""

from pygame import Vector2

import config

HALF = Vector2(config.WIDTH, config.HEIGHT) / 2


class Camera:
    def __init__(self, target: Vector2, shake: Vector2 = Vector2()) -> None:
        self.target = Vector2(target)
        self.shake = shake

    def to_screen(self, world_pos: Vector2) -> Vector2:
        return (world_pos - self.target) * config.ZOOM + HALF + self.shake

    def to_world(self, screen_pos: Vector2) -> Vector2:
        return (screen_pos - HALF) / config.ZOOM + self.target

    def sees(self, world_pos: Vector2, margin: float = 80.0) -> bool:
        x, y = self.to_screen(world_pos)
        return -margin <= x <= config.WIDTH + margin and -margin <= y <= config.HEIGHT + margin
