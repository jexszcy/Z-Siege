import pygame
from pygame import Vector2

import config

Cell = tuple[int, int]


class Barricade:
    """Planks nailed across an opening. Damage and repairs are kept as hp."""

    def __init__(self, cells: list[Cell]) -> None:
        self.cells = cells
        tile = config.TILE_SIZE
        rects = [pygame.Rect(x * tile, y * tile, tile, tile) for x, y in cells]
        self.rect = rects[0].unionall(rects[1:])
        self.hp = config.BARRICADE_HP
        self.alarm = 0.0  # seconds since the last hit still counts as under attack
        self.owner = None  # the player who bought it; the map's own have none and cannot be taken

    @property
    def max_hp(self) -> float:
        """A bought one is as strong as its owner's barricade stars."""
        level = self.owner.levels.get("barricade", 0) if self.owner else 0
        return config.BARRICADE_HP * (1 + config.BARRICADE_STEP * level)

    @property
    def intact(self) -> bool:
        return self.hp > 0

    def damage(self, amount: float) -> None:
        self.hp = max(0.0, self.hp - amount)
        self.alarm = config.ALARM_TIME

    def repair(self, dt: float) -> None:
        rate = config.REPAIR_RATE * self.max_hp / config.BARRICADE_HP  # a stronger one takes no longer
        self.hp = min(self.max_hp, self.hp + rate * dt)

    def distance_to(self, pos: Vector2) -> float:
        x = min(max(pos.x, self.rect.left), self.rect.right)
        y = min(max(pos.y, self.rect.top), self.rect.bottom)
        return pos.distance_to((x, y))
