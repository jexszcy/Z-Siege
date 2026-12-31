import math
import random

from pygame import Vector2

from systems.weapons import WeaponSpec


class Bullet:
    def __init__(self, pos: Vector2, angle: float, spec: WeaponSpec, scale: float = 1.0) -> None:
        self.scale = scale  # from the gun's stars
        self.pos = Vector2(pos)
        self.velocity = Vector2(math.cos(angle), math.sin(angle)) * spec.speed
        self.spec = spec
        self.travelled = 0.0
        self.pierce = spec.penetration
        self.knockback = spec.knockback
        self.blast = spec.blast  # explosion radius, 0 = none
        self.reach = spec.reach
        self.crit = False
        self.perk = ""  # the five-star trick this round carries: "grenade", "cluster", "ricochet", "slow", "embers"
        self.owner = None
        self.hit: set[int] = set()

    @property
    def damage(self) -> float:
        """Full inside effective range, falling to half at twice that."""
        excess = max(0.0, self.travelled / self.spec.effective_range - 1.0)
        return self.spec.damage * self.scale * max(0.5, 1.0 - 0.5 * excess)


class Casing:
    """Ejected brass: flies out to the right of the gun, spins, skids to a stop."""

    def __init__(self, pos: Vector2, aim: float) -> None:
        side = aim + math.pi / 2 + random.uniform(-0.4, 0.4)
        self.pos = Vector2(pos)
        self.velocity = Vector2(math.cos(side), math.sin(side)) * random.uniform(90, 160)
        self.angle = random.uniform(0, 360)
        self.spin = random.uniform(400, 900)
        self.life = 6.0

    def update(self, dt: float) -> None:
        friction = math.exp(-6 * dt)
        self.pos += self.velocity * dt
        self.velocity *= friction
        self.angle += self.spin * dt
        self.spin *= friction
        self.life -= dt


class Effect:
    """Short-lived visual: "corpse", "blood" or "blast"."""

    def __init__(self, kind: str, pos: Vector2, life: float, angle: float = 0.0, data: str = "",
                 size: float = 0.0) -> None:
        self.kind, self.pos, self.angle, self.data = kind, Vector2(pos), angle, data
        self.size = size  # a blast's radius or a tracer's length
        self.life = life
        self.age = 0.0


class Bolt:
    """A summoner's slow glowing shot. Walls stop it; it can be side-stepped."""

    def __init__(self, pos: Vector2, velocity: Vector2, damage: float) -> None:
        self.pos, self.velocity, self.damage = Vector2(pos), Vector2(velocity), damage
        self.life = 4.0


class Thrown:
    """A grenade, bottle or mine: flies from start to target, then waits out its fuse."""

    def __init__(self, kind: str, start: Vector2, target: Vector2, fuse: float, flight: float) -> None:
        self.kind = kind  # a throwable key, or "bomblet"
        self.start, self.target = Vector2(start), Vector2(target)
        self.pos = Vector2(start)
        self.fuse, self.flight = fuse, flight
        self.age = 0.0
        self.owner = None  # whose stars it carries
        self.splits = 0  # bomblets this bomblet bursts into
        self.budget: dict | None = None  # boss uid -> what this grenade may still take, shared with its bomblets
        self.damage: float | None = None  # a rocket's bomblet brings its own, not the thrown grenade's
        self.wear = 0.0  # zombie-seconds a roll of wire has taken


class Pool:
    """A patch of ground that hurts: "fire" and "embers" burn zombies, "toxic" burns the player."""

    def __init__(self, kind: str, pos: Vector2, radius: float, life: float, damage: float,
                 delay: float = 0.0) -> None:
        self.kind, self.pos, self.radius = kind, Vector2(pos), radius
        self.life, self.damage = life, damage  # damage per second
        self.delay = delay  # warning time before it bites
        self.tick = 0.0
        self.slow = 0.0  # > 0: the pace left to a zombie standing in it


class Pickup:
    """Supplies a zombie left behind: kind "ammo" or "med"."""

    def __init__(self, kind: str, pos: Vector2) -> None:
        self.kind, self.pos = kind, Vector2(pos)
        self.life = 25.0
