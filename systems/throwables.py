"""Things to throw or set down. Damage grows with the wave, like the zombies' health, and with stars."""

from dataclasses import dataclass

import config


@dataclass(frozen=True)
class Throwable:
    key: str  # also the icon name
    name: str
    price: int
    note: str
    damage: float  # at wave 1; for the molotov and the wire it is per second
    radius: float
    fuse: float = 0.0  # seconds from the throw; 0 = on landing
    short: str = ""  # what fits on its shop card
    pack: int = 1  # how many one purchase brings


THROWABLES = (
    Throwable("frag", "Frag grenade", 150, "Explodes 3 seconds after you throw it.", 350, 120, fuse=3.0,
              short="Frag"),
    Throwable("cluster", "Cluster grenade", 400, "Explodes, then scatters six bomblets. One grenade takes a quarter of a boss at most.",
              260, 110, fuse=3.5, short="Cluster"),
    Throwable("mine", "Land mine", 250, "Set at your feet. Goes off when a zombie walks on it. Flyers pass over.",
              450, 105, short="Mine"),
    Throwable("molotov", "Molotov cocktail", 300, "Shatters into a fire that burns for 10 seconds.", 70, 85, short="Molotov"),
    Throwable("wire", "Barbed wire", 350, "Sold in pairs. Laid at your feet. Zombies bleed while crossing it. Q picks it up.",
              40, 42, short="Wire", pack=2),
    Throwable("barricade", "Barricade", 200, "Nailed up ahead of you, toward the mouse. E repairs it, Q takes it back.",
              0, 0, short="Barricade"),
)
BY_KEY = {t.key: t for t in THROWABLES}

# What each next star costs, from one star up. The last one buys the five-star trick.
UPGRADES = {
    "frag": (300, 600, 900, 2000),
    "cluster": (800, 1600, 2400, 6000),
    "mine": (500, 1000, 1500, 5000),
    "molotov": (600, 1200, 1800, 3500),
    "wire": (500, 1000, 1500, 3000),
    "barricade": (400, 800, 1200, 2500),
}
TIER_PRICES = (1.0, 1.5, 2.0, 3.0, 4.0)  # the second set of damage stars, in fifth-star prices
WIRE_SLOW_PRICES = (800, 1200, 1800, 2600, 4000)  # wire's second set of five stars, once its damage is full
UPGRADE_NOTES = {
    "frag": "Each star: 25% more damage, 10% wider blast.",
    "cluster": "Each star: 25% more damage, 10% wider blast. 5 stars: every bomblet bursts into more bomblets.",
    "mine": "Each star: 25% more damage, 10% wider blast. 5 stars: a new one is back in 25 s. Q picks it up.",
    "molotov": "Each star: 25% more damage, 10% wider fire. 5 stars: the fire slows them.",
    "wire": "Wears out. Stars: 50% damage, then slow 10%. Each star also makes it last longer.",
    "barricade": "Each star: 50% stronger.",
}

CARRY_MAX = 5  # of each, before the gear bag; wire and barricades already set out count
CARRY_STEP = 2  # more of each per gear bag level
WIRE_CARRY_STEP = 5  # barbed wire gets more
BARRICADE_BAG_LEVELS = 3  # and barricades stop growing here
WIRE_DAMAGE_STEP = 0.5
WIRE_SLOW_STEP = 0.1
WIRE_LIFE = 40.0  # zombie-seconds a roll takes before it is worn through
WIRE_LIFE_STEP = 20.0  # more per star, damage or slow
SLOW = 0.5  # the pace left to a zombie in a five-star fire
THROW_RANGE = 340.0  # px
FLIGHT = 0.6  # seconds in the air
ARM_TIME = 1.0  # a mine is safe this long after it is set
REARM = 25.0  # seconds before a five-star one is back where it went off
TRIGGER = 14.0  # px past a zombie's body that sets a mine off
MINE_REACH = 44.0  # px to pick a five-star mine back up
BOMBLETS = 6
SUB_BOMBLETS = 3  # from each bomblet of a five-star cluster
SUB_SPREAD = 65.0
BOMBLET_DAMAGE = 0.6  # of the cluster's own
BOMBLET_RADIUS = 80.0
BOMBLET_SPREAD = 115.0
BOSS_CAP = 0.25  # most of a boss's health one cluster grenade takes, however many bomblets land on it
FIRE_TIME = 10.0


def stars(player, key: str) -> int:
    return 1 + player.levels.get(key, 0)


def maxed(player, key: str) -> bool:
    return stars(player, key) >= config.MAX_STARS


def strength(player, key: str) -> float:
    """Damage multiplier from stars."""
    step = WIRE_DAMAGE_STEP if key == "wire" else config.STAR_DAMAGE
    level = stars(player, key)
    first = 1 + step * (min(level, config.MAX_STARS) - 1)
    return first * (1 + config.TIER_STEP * max(0, level - config.MAX_STARS)) * player.boosts.get(key, 1.0)


def width(player, key: str) -> float:
    """Blast or fire radius multiplier from stars."""
    return 1 + config.RADIUS_STEP * (min(stars(player, key), config.MAX_STARS) - 1)


def slowing(player, key: str) -> bool:
    """Is the wire on its slow stars? They come between its two sets of damage stars."""
    return key == "wire" and maxed(player, key) and player.levels.get("wire_slow", 0) < config.MAX_STARS


def wire_life(player) -> float:
    stars_bought = player.levels.get("wire", 0) + player.levels.get("wire_slow", 0)
    return (WIRE_LIFE + WIRE_LIFE_STEP * stars_bought) * player.boosts.get("wire_life", 1.0)


def upgrade_price(player, key: str) -> int | None:
    level = player.levels.get(key, 0)
    if level < len(UPGRADES[key]):
        return UPGRADES[key][level]
    if slowing(player, key):
        return WIRE_SLOW_PRICES[player.levels.get("wire_slow", 0)]
    if key != "barricade" and level < config.TOP_STARS - 1:  # planks do no damage
        return int(UPGRADES[key][-1] * TIER_PRICES[level - len(UPGRADES[key])])
    return None


def upgrade(player, key: str) -> None:
    name = "wire_slow" if slowing(player, key) else key
    player.levels[name] = player.levels.get(name, 0) + 1


def capacity(player, key: str) -> int:
    bag = player.levels.get("pouch", 0)
    if key == "barricade":
        return CARRY_MAX + CARRY_STEP * min(bag, BARRICADE_BAG_LEVELS)
    return CARRY_MAX + (WIRE_CARRY_STEP if key == "wire" else CARRY_STEP) * bag
