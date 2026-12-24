"""Things to throw or set down. Damage grows with the wave, like the zombies' health."""

from dataclasses import dataclass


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


THROWABLES = (
    Throwable("frag", "Frag grenade", 150, "Explodes 3 seconds after you throw it.", 350, 120, fuse=3.0,
              short="Frag"),
    Throwable("cluster", "Cluster grenade", 400, "Explodes, then scatters six bomblets that explode too.",
              260, 110, fuse=3.5, short="Cluster"),
    Throwable("mine", "Land mine", 250, "Set at your feet. Goes off when a zombie walks on it. Flyers pass over.",
              450, 105, short="Mine"),
    Throwable("molotov", "Molotov cocktail", 300, "Shatters into a fire that burns for 10 seconds.", 70, 85, short="Molotov"),
    Throwable("wire", "Barbed wire", 350, "Laid at your feet. Zombies bleed while crossing it. X picks it up.", 40, 42,
              short="Wire"),
    Throwable("barricade", "Barricade", 200, "Nailed up ahead of you, toward the mouse. E repairs it, X takes it back.",
              0, 0, short="Barricade"),
)
BY_KEY = {t.key: t for t in THROWABLES}

CARRY_MAX = 5  # of each, before the pouch; wire and barricades already set out count
CARRY_STEP = 2  # more of each per pouch level
THROW_RANGE = 340.0  # px
FLIGHT = 0.6  # seconds in the air
ARM_TIME = 1.0  # a mine is safe this long after it is set
TRIGGER = 14.0  # px past a zombie's body that sets a mine off
BOMBLETS = 6
BOMBLET_DAMAGE = 0.6  # of the cluster's own
BOMBLET_RADIUS = 80.0
BOMBLET_SPREAD = 115.0
FIRE_TIME = 10.0


def capacity(player) -> int:
    return CARRY_MAX + CARRY_STEP * player.levels.get("pouch", 0)
