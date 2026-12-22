from dataclasses import dataclass

from pygame import Vector2


@dataclass(frozen=True)
class ZombieKind:
    name: str
    hp: float
    speed: float  # px/s
    damage: float  # per hit, to player or barricades
    interval: float  # seconds between hits
    radius: float
    reward: int
    first_wave: int
    weight: int  # spawn share
    knockback_taken: float = 1.0
    blast_radius: float = 0.0
    blast_damage: float = 0.0


KINDS = {
    k.name: k
    for k in (
        ZombieKind("walker", 60, 52, 10, 1.0, 16, 20, 1, 10),
        ZombieKind("runner", 40, 135, 5, 0.6, 15, 30, 3, 4),
        ZombieKind("brute", 450, 28, 35, 1.8, 22, 90, 5, 1, knockback_taken=0.15),
        ZombieKind("bloater", 120, 42, 8, 1.2, 21, 45, 7, 2, blast_radius=95, blast_damage=35, knockback_taken=0.5),
    )
}


class Zombie:
    def __init__(self, kind: ZombieKind, pos: Vector2, hp_scale: float = 1.0, reward: int = 0) -> None:
        self.kind = kind
        self.pos = Vector2(pos)
        self.hp = self.max_hp = kind.hp * hp_scale
        self.reward = reward or kind.reward
        self.angle = 0.0
        self.anim = 0.0
        self.attacking = False
        self.cooldown = kind.interval / 2  # wind-up before the first hit
        self.dead = False
        self.burn = 0.0  # seconds still on fire
        self.burn_dps = 0.0
