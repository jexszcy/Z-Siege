"""Survivors who turn up when a boss falls and fight beside you. The dead take no notice of them."""

from pygame import Vector2

from entities.player import Player
from systems.characters import Character
from systems.weapons import WEAPONS, Gun

MOST = 3
SIGHT = 420.0  # px they shoot from
NEAR, FAR = 55.0, 135.0  # px they stand from the one they follow, any side
APART = 55.0  # px between two companions' spots
STAY = (2.0, 5.0)  # seconds before one picks another spot
LOST = 420.0  # farther behind than this and they catch up at once


class Companion:
    def __init__(self, character: Character, owner: Player, pos: Vector2) -> None:
        self.character, self.owner = character, owner
        self.pos = Vector2(pos)
        self.angle = 0.0
        self.flash = 0.0
        self.walk_time = 0.0
        self.offset = Vector2()  # where they stand, from the one they follow
        self.stay = 0.0  # seconds left there
        self.sidearm = Gun(WEAPONS[0])
        self.lent: Gun | None = None  # one of the owner's guns

    @property
    def gun(self) -> Gun:
        """The lent one while it has anything to fire, else their own pistol."""
        lent = self.lent
        return lent if lent and (lent.rounds or lent.reserve != 0) else self.sidearm
