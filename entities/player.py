from pygame import Vector2

import config
from systems.weapons import WEAPONS, Gun


class Player:
    def __init__(self, pos: Vector2) -> None:
        self.pos = Vector2(pos)
        self.angle = 0.0  # radians, 0 = east
        self.hp = config.PLAYER_HP
        self.guns = [Gun(WEAPONS[0])]
        self.index = 0
        self.walk_time = 0.0
        self.since_hurt = 99.0
        self.flash = 0.0  # muzzle flash seconds left

    @property
    def gun(self) -> Gun:
        return self.guns[self.index]

    def owned(self, name: str) -> Gun | None:
        return next((g for g in self.guns if g.spec.name == name), None)

    def switch(self, step: int) -> bool:
        if len(self.guns) < 2:
            return False
        self.gun.cancel_reload()
        self.index = (self.index + step) % len(self.guns)
        return True

    def hurt(self, amount: float) -> None:
        self.hp = max(0.0, self.hp - amount)
        self.since_hurt = 0.0
