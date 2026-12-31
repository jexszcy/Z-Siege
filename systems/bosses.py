"""A boss closes every tenth wave: the zombies in the order you met them, grown enormous.

Every boss calls a horde of its own kind and flies into a rage when badly hurt; on top of that
each has its own tricks. The tricks themselves are in systems/world.py (World._boss).
"""

from dataclasses import dataclass, replace

from entities.zombie import KINDS, ZombieKind

EVERY = 10  # waves

# survival's difficulties: (health, speed, damage)
SURVIVAL = ((1.0, 1.0, 1.0), (1.2, 1.12, 1.25), (1.45, 1.22, 1.5))
BOOST = (1.0, 1.3, 1.5)  # all three again, by difficulty, in survival and quests alike
BOOST_SPEED = 185.0  # px/s the boost never pushes a boss past: a survivor does 170

RAGE_AT = 0.35  # share of health left
RAGE_SPEED = 1.6
RAGE_DAMAGE = 1.5
RAGE_HASTE = 1.8  # every timer runs this much faster
TOP_SPEED = 230.0  # even enraged, a sidestep still works

HORDE_EVERY = 11.0
HORDE_ROUNDS = 2  # no more than this many summons' worth alive at once

# seconds between uses of each trick
COOLDOWN = {"slam": 6.0, "volley": 7.0, "fan": 3.5, "leap": 9.0, "pool": 5.0, "blink": 6.0}
SLAM_WINDUP = 0.9  # the warning circle; time to get out
SLAM_RADIUS = 150.0
REGEN = 0.015  # share of full health per second, once left alone for REGEN_AFTER
REGEN_AFTER = 3.0
POOL_RADIUS = 70.0
POOL_TIME = 7.0
BLINK_FROM = 130.0  # teleports away when you get this close


@dataclass(frozen=True)
class Boss:
    title: str
    base: str  # the kind it grew from, and the kind it calls
    kind: ZombieKind
    horde: int  # how many each call brings
    abilities: tuple[str, ...]


def _boss(title: str, base: str, horde: int, abilities: tuple, **stats) -> Boss:
    kind = replace(KINDS[base], name=f"boss_{base}", hp=4500, reward=1500, weight=0, knockback_taken=0.0,
                   drop=1.0, summons="", **stats)
    return Boss(title, base, kind, horde, abilities)


# in the order the zombies first appear; after the last it starts over, tougher with the wave
BOSSES = (
    _boss("Patient Zero", "walker", 8, ("slam", "regen"), speed=62, damage=24, interval=1.1, radius=34),
    _boss("The Sprinter", "runner", 6, ("slam",), speed=105, damage=20, interval=0.8, radius=30, charges=True),
    _boss("Goliath", "brute", 2, ("slam", "volley"), speed=42, damage=35, interval=1.6, radius=42),
    _boss("Nightwing", "flyer", 4, ("leap", "fan"), speed=80, damage=22, interval=0.9, radius=34),
    _boss("The Plague", "bloater", 3, ("pool", "volley"), speed=52, damage=24, interval=1.2, radius=40,
          blast_radius=170, blast_damage=45),
    _boss("The Hydra", "splitter", 2, ("regen", "pool"), speed=60, damage=26, interval=1.0, radius=38),
    _boss("The Warlord", "tanker", 2, ("slam", "fan"), speed=55, damage=32, interval=1.4, radius=42),
    _boss("The Lich", "summoner", 2, ("fan", "blink"), speed=55, damage=18, interval=1.4, radius=32),
)
BY_KIND = {boss.kind.name: boss for boss in BOSSES}


def for_wave(wave: int) -> Boss | None:
    if wave % EVERY:
        return None
    return BOSSES[(wave // EVERY - 1) % len(BOSSES)]
