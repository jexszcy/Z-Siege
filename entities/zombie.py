from dataclasses import dataclass
from itertools import count

from pygame import Vector2


@dataclass(frozen=True)
class ZombieKind:
    name: str
    hp: float
    speed: float  # px/s on the ground
    damage: float  # per hit, to player or barricades
    interval: float  # seconds between hits
    radius: float
    reward: int
    first_wave: int
    weight: int  # spawn share; 0 = never spawns by itself
    knockback_taken: float = 1.0
    blast_radius: float = 0.0
    blast_damage: float = 0.0
    fly_speed: float = 0.0  # > 0: arrives in the air, over everything
    splits_into: str = ""  # two of these appear when it dies
    summons: str = ""
    shoot_range: float = 0.0  # > 0: throws bolts from this far
    charges: bool = False
    drop: float = 0.08  # chance to leave ammo or a med kit


KINDS = {
    k.name: k
    for k in (
        ZombieKind("walker", 60, 70, 10, 1.0, 16, 20, 1, 10),
        ZombieKind("runner", 40, 135, 6, 0.6, 15, 30, 3, 4),
        ZombieKind("brute", 450, 30, 35, 1.8, 22, 90, 5, 1, knockback_taken=0.15, drop=0.5),
        ZombieKind("flyer", 45, 75, 8, 0.8, 15, 35, 6, 3, fly_speed=150, drop=0.12),
        ZombieKind("bloater", 120, 42, 8, 1.2, 21, 45, 7, 2, blast_radius=95, blast_damage=35, knockback_taken=0.5,
                   drop=0.12),
        # One splitter is fifteen bodies: 1, then 2, then 4, then 8.
        ZombieKind("splitter", 110, 55, 12, 1.0, 21, 30, 8, 2, knockback_taken=0.5, splits_into="splitter2"),
        ZombieKind("tanker", 380, 50, 30, 1.5, 23, 100, 10, 1, knockback_taken=0.1, charges=True, drop=0.5),
        ZombieKind("summoner", 170, 48, 5, 2.2, 18, 80, 12, 1, knockback_taken=0.6, summons="skeleton",
                   shoot_range=300, drop=0.4),
        ZombieKind("splitter2", 60, 70, 8, 0.9, 18, 15, 1, 0, splits_into="splitter3", drop=0.05),
        ZombieKind("splitter3", 32, 85, 6, 0.8, 15, 8, 1, 0, splits_into="splitter4", drop=0.03),
        ZombieKind("splitter4", 18, 100, 4, 0.7, 12, 5, 1, 0, drop=0.03),
        # A summoner makes new ones for as long as it lives, so they pay little and rarely drop anything.
        ZombieKind("skeleton", 35, 80, 6, 0.9, 14, 4, 1, 0, drop=0.02),
    )
}

_next_uid = count(1).__next__


class Zombie:
    def __init__(self, kind: ZombieKind, pos: Vector2, hp_scale: float = 1.0, reward: int = 0,
                 speed_scale: float = 1.0, damage_scale: float = 1.0) -> None:
        self.uid = _next_uid()  # id() is reused once a zombie is freed
        self.kind = kind
        self.pos = Vector2(pos)
        self.hp = self.max_hp = kind.hp * hp_scale
        self.reward = reward
        self.drop = kind.drop
        self.speed_scale = speed_scale
        self.speed = min(kind.speed * speed_scale, 200.0)  # late runners need the speed boost, or a bullet
        self.damage = kind.damage * damage_scale
        self.angle = 0.0
        self.anim = 0.0
        self.attacking = False
        self.swing = 0.0  # 0..1 through the current attack, for the animation
        self.bite = 0.0  # seconds until it can hit the player; 0 = the moment it touches
        self.cooldown = kind.interval / 2  # wind-up before the first hit on planks
        self.dead = False
        self.last_spot = Vector2(pos)  # where it was a second ago, to notice a crowd jam
        self.spot_timer = 1.0
        self.squeeze = 0.0  # seconds it may slip past the others
        self.flank = 0.0  # -1..1: which side it comes in from
        self.lunge = 0.0  # seconds left of crouch, then dash
        self.lunge_wait = 1.0
        self.lunge_dir = Vector2(1, 0)
        self.burn = 0.0  # seconds still on fire
        self.burn_dps = 0.0
        self.airborne = kind.fly_speed > 0
        self.summon_in = 10.0
        self.cast = 0.0  # seconds left of the summoning gesture
        self.rising = 0.0  # seconds left of climbing out of the ground
        self.minions: list["Zombie"] = []
        self.charge = "ready"  # ready, windup, charging, recover
        self.charge_timer = 0.0
        self.charge_dir = Vector2(1, 0)
        self.charge_left = 0.0
        self.charge_hit = False
        self.girth = min(kind.radius, 23)  # what walls see: a huge boss must still fit through an opening
        self.boss = None  # systems.bosses.Boss
        self.introduced = False  # its banner has been shown
        self.raged = False
        self.mad = False  # came on a rage wave
        self.roam = 0.0  # seconds until a wanderer turns again
        self.haste = 1.0  # > 1 once a boss is enraged
        self.timers: dict[str, float] = {}  # seconds until each boss trick is ready
        self.slam = 0.0  # seconds left of a slam's warning
        self.since_hit = 0.0
        self.landing_slam = False  # a leaping boss comes down hard
        self.dealt = 0.0  # damage not yet shown as a number
        self.dealt_crit = False
        self.dealt_wait = 0.0  # seconds until the next number
        self.slow = 0.0  # seconds still slowed
        self.slow_by = 1.0  # the share of its pace it keeps meanwhile

    def slow_down(self, keep: float, seconds: float) -> None:
        """The strongest slow wins. A boss feels half of it."""
        if self.boss:
            keep = 1 - (1 - keep) / 2
        self.slow_by = min(keep, self.slow_by if self.slow > 0 else 1.0)
        self.slow = max(self.slow, seconds)

    @property
    def pace(self) -> float:
        return self.slow_by if self.slow > 0 else 1.0
