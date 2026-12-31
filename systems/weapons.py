"""Guns. Rounds in the gun include the chambered one, so a tactical reload gives mag + 1."""

import math
import random
from dataclasses import dataclass

import config


@dataclass(frozen=True)
class WeaponSpec:
    name: str
    price: int
    auto: bool
    interval: float  # seconds between shots
    mag: int
    reload_tactical: float  # round still chambered (per shell for tube magazines)
    reload_empty: float  # slide or bolt must be released too
    damage: float  # per pellet
    pellets: int
    speed: float  # bullet px/s
    spread: float  # degrees each side, standing and settled
    bloom: float  # spread added by each shot (recoil)
    max_bloom: float
    recovery: float  # degrees of bloom recovered per second
    move_spread: float
    effective_range: float  # px of full damage, then falls toward half
    penetration: int  # extra zombies a bullet passes through
    knockback: float  # px pushed per pellet
    recoil_push: float  # px the shooter is pushed back
    reserve: int | None  # None = unlimited
    ammo_price: int  # refill the reserve
    per_shell: bool = False
    chamber: bool = True  # can hold one more than a magazine
    reach: float = 1500.0  # px a projectile flies before it is gone
    style: str = "bullet"  # "bullet", "flame" or "rocket"
    burn: float = 0.0  # damage per second to anything set alight
    blast: float = 0.0  # explosion radius
    aim_line: bool = False
    barrel: float = 0.0  # px off centre; two guns take turns, left then right
    key: str = ""
    mag_step: int = 0  # rounds each magazine star adds


# Order is the pose order in art/raw/chars_*.jpg and the player sheet rows. key names the icon and sound files.
WEAPONS = (
    WeaponSpec("SIG P226", 0, False, 0.15, 15, 1.5, 2.1, 26, 1, 1400,
               1.0, 2.5, 9, 14, 3.0, 300, 0, 6, 1.0, None, 0, key="pistol", mag_step=2),
    WeaponSpec("Dual Berettas", 500, True, 0.09, 30, 2.6, 3.2, 23, 1, 1400,
               2.6, 1.0, 9, 15, 2.0, 300, 0, 5, 0.8, 150, 120, chamber=False, barrel=14, key="duals", mag_step=4),
    WeaponSpec("Desert Eagle", 900, False, 0.32, 7, 1.7, 2.3, 85, 1, 1700,
               1.0, 4.5, 11, 13, 3.0, 420, 1, 14, 3.0, 49, 140, key="deagle", mag_step=1),
    WeaponSpec("Colt Python", 1500, False, 0.45, 6, 2.6, 2.6, 140, 1, 1900,
               0.6, 4.0, 10, 12, 3.0, 520, 2, 18, 4.0, 36, 180, chamber=False, key="magnum", mag_step=1),
    WeaponSpec("MP5K", 600, True, 0.075, 30, 2.1, 2.6, 18, 1, 1400,
               2.0, 1.3, 11, 16, 2.5, 260, 0, 4, 0.6, 180, 150, key="smg", mag_step=10),
    WeaponSpec("Remington 870", 1100, False, 0.75, 6, 0.5, 0.9, 28, 8, 1200,
               7.0, 2.0, 4, 8, 2.0, 180, 0, 5, 5.0, 36, 200, True, key="shotgun", mag_step=1),
    WeaponSpec("Saiga-12", 2800, True, 0.28, 12, 2.8, 3.4, 24, 7, 1200,
               8.0, 1.2, 5, 8, 2.0, 170, 0, 4, 3.5, 60, 300, key="jack_shotgun", mag_step=2),
    WeaponSpec("AK-47", 2400, True, 0.1, 30, 2.3, 2.9, 40, 1, 2000,
               0.8, 1.8, 10, 13, 5.0, 520, 1, 9, 1.5, 150, 350, key="rifle", mag_step=9),
    WeaponSpec("Remington 700", 3200, False, 1.4, 5, 3.0, 3.6, 260, 1, 2600,
               0.1, 6.0, 8, 6, 9.0, 1400, 99, 22, 6.0, 30, 400, aim_line=True, key="sniper", mag_step=1),
    WeaponSpec("M2 Flamethrower", 3500, True, 0.05, 100, 3.0, 3.5, 24, 1, 430,
               9.0, 0.0, 0, 1, 2.0, 200, 99, 0, 0.0, 200, 200,
               chamber=False, reach=280, style="flame", burn=120, key="flamethrower", mag_step=25),
    WeaponSpec("RPG-7", 5000, False, 1.0, 1, 2.6, 2.6, 420, 1, 700,
               0.5, 0.0, 0, 1, 2.0, 5000, 0, 0, 9.0, 8, 450,
               chamber=False, reach=900, style="rocket", blast=130, key="rpg"),
    WeaponSpec("M249 SAW", 4200, True, 0.08, 100, 4.6, 5.4, 34, 1, 1900,
               2.4, 0.6, 9, 11, 5.5, 480, 1, 7, 1.6, 200, 500, chamber=False, key="lmg", mag_step=50),
)
BY_KEY = {spec.key: spec for spec in WEAPONS}

# What each gun gains at five stars, as the shop words it.
PERKS = {
    "pistol": "The last round of every magazine goes off like a grenade.",
    "duals": "Absurd fire rate.",
    "deagle": "Hits as hard as a 2-star Remington 700.",
    "magnum": "Every shot is a shotgun blast.",
    "smg": "A 100-round magazine before drum mags.",
    "shotgun": "Fires twice, and the second shell is free.",
    "jack_shotgun": "Fires twice for one shell and throws the dead back.",
    "rifle": "Absurd fire rate, and rounds go through everything.",
    "lmg": "Absurd fire rate and never reloads.",
    "sniper": "Ricochets into 10 more zombies and sees even farther.",
    "flamethrower": "Slows the dead and leaves the ground burning.",
    "rpg": "Every rocket also scatters six bomblets.",
}
RAPID = 0.035  # seconds between shots of the five-star guns that never seem to stop
RAPID_GUNS = ("duals", "rifle", "lmg")
TWICE = ("shotgun", "jack_shotgun")
ECHO = 0.12  # seconds from a five-star shotgun's shot to its free second one
# (chance, times the damage) for the guns that fire one round at a time without a blast: they have no crowd to hit
CRITS = {"pistol": (0.15, 2.0), "deagle": (0.2, 2.5), "magnum": (0.25, 3.0), "sniper": (0.35, 3.0)}
PERK_PRICE = 10  # the last star costs this many first steps: it buys the trick
TIER_PRICES = (12, 15, 18, 22, 28)  # the second set of stars, in first steps
RPG_TIER_PRICES = (40_000, 60_000, 90_000, 130_000, 180_000)
RPG_TIER_STEP = 0.5  # the rocket's damage comes from the second set alone


class Gun:
    def __init__(self, spec: WeaponSpec) -> None:
        self.spec = spec
        self.rounds = spec.mag
        self.reserve = spec.reserve
        self.cooldown = 0.0
        self.bloom = 0.0
        self.reload_left = 0.0
        self.reload_total = 0.0
        self.stars = 1
        self.mag_level = 0  # shop equipment
        self.spread_scale = 1.0
        self.echo = 0.0  # seconds until the free second shot

    @property
    def maxed(self) -> bool:
        return self.stars >= config.MAX_STARS

    def has(self, key: str) -> bool:
        """Is this that gun with its five-star trick?"""
        return self.maxed and self.spec.key == key

    @property
    def shot(self) -> WeaponSpec:
        """What leaves the barrel."""
        return BY_KEY["shotgun"] if self.has("magnum") else self.spec

    @property
    def interval(self) -> float:
        return RAPID if self.maxed and self.spec.key in RAPID_GUNS else self.spec.interval

    @property
    def beltfed(self) -> bool:
        """All the ammo is in the gun: nothing to reload."""
        return self.has("lmg")

    @property
    def mag(self) -> int:
        base = BY_KEY["lmg"].mag if self.has("smg") else self.spec.mag
        return base + self.spec.mag_step * self.mag_level

    @property
    def damage_scale(self) -> float:
        extra = max(0, self.stars - config.MAX_STARS)  # stars of the second set
        if self.spec.key == "rpg":  # its first set only widens the blast
            return 1.0 + RPG_TIER_STEP * extra
        if self.has("deagle"):
            first = BY_KEY["sniper"].damage * (1 + config.STAR_DAMAGE) / self.spec.damage
        else:
            first = 1.0 + config.STAR_DAMAGE * (min(self.stars, config.MAX_STARS) - 1)
        return first * (1 + config.TIER_STEP * extra)

    @property
    def upgrade_price(self) -> int | None:
        if self.stars >= config.TOP_STARS:
            return None
        step = max(300, self.spec.price * 2 // 5)
        if self.maxed:
            tier = self.stars - config.MAX_STARS
            return RPG_TIER_PRICES[tier] if self.spec.key == "rpg" else step * TIER_PRICES[tier]
        return step * (PERK_PRICE if self.stars == config.MAX_STARS - 1 else self.stars)

    @property
    def reloading(self) -> bool:
        return self.reload_left > 0

    def _capacity(self) -> int:
        return self.mag + (1 if self.rounds and self.spec.chamber else 0)

    def side(self) -> float:
        """Px off centre of the barrel that fired the last round: two guns take turns."""
        return self.spec.barrel if self.rounds % 2 else -self.spec.barrel

    def start_reload(self) -> bool:
        if self.reloading or self.reserve == 0 or self.rounds >= self._capacity():
            return False
        empty = self.rounds == 0
        self.reload_total = self.spec.reload_empty if empty else self.spec.reload_tactical
        self.reload_left = self.reload_total
        return True

    def cancel_reload(self) -> None:
        self.reload_left = 0.0

    def _load(self) -> None:
        wanted = 1 if self.spec.per_shell else self._capacity() - self.rounds
        if self.reserve is not None:
            wanted = min(wanted, self.reserve)
            self.reserve -= wanted
        self.rounds += wanted

    def update(self, dt: float, reload_rate: float = 1.0) -> bool:
        """Advance timers. True when a magazine or shell went in."""
        # Keep the remainder so full-auto holds its true rate at any frame rate.
        self.cooldown = max(self.cooldown - dt, -dt)
        self.bloom = max(0.0, self.bloom - self.spec.recovery * dt)
        if self.beltfed and self.reserve:  # whatever is bought or picked up goes straight into the belt
            self.rounds, self.reserve, self.reload_left = self.rounds + self.reserve, 0, 0.0
        if not self.reloading:
            return False
        self.reload_left -= dt * reload_rate
        if self.reload_left > 0:
            return False
        self.reload_left = 0.0
        self._load()
        if self.spec.per_shell:
            self.start_reload()
        return True

    def fire(self, pressed: bool, held: bool, moving: bool, rng=random) -> list[float] | None:
        """Pellet angle offsets in radians if a shot leaves the barrel, else None."""
        if not (pressed or (held and self.spec.auto)) or self.cooldown > 0 or not self.rounds:
            return None
        if self.reloading:
            if not self.spec.per_shell:
                return None
            self.cancel_reload()  # shells can be interrupted by firing
        offsets = self._spray(moving, rng)
        self.rounds -= 1
        self.cooldown = max(self.cooldown, -self.interval) + self.interval
        self.bloom = min(self.spec.max_bloom, self.bloom + self.spec.bloom)
        if self.maxed and self.spec.key in TWICE:
            self.echo = ECHO
        return offsets

    def _spray(self, moving: bool, rng) -> list[float]:
        shot = self.shot
        spread = (shot.spread + self.bloom + (shot.move_spread if moving else 0.0)) * self.spread_scale
        return [math.radians(rng.uniform(-spread, spread)) for _ in range(shot.pellets)]

    def free_shot(self, dt: float, moving: bool, rng=random) -> list[float] | None:
        """The second shot a five-star shotgun fires by itself; it costs no shell."""
        if self.echo <= 0:
            return None
        self.echo -= dt
        return None if self.echo > 0 else self._spray(moving, rng)

    def add_ammo(self) -> None:
        """One ammo pack. Carry as many as you can pay for."""
        self.reserve += self.spec.reserve
