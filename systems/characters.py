"""The survivors. Each is a bundle of traits, and costs what its traits are worth."""

from dataclasses import dataclass

import config
from entities.player import Player
from systems.weapons import BY_KEY, Gun


@dataclass(frozen=True)
class Trait:
    note: str
    cost: int  # dog tags
    levels: tuple[tuple[str, int], ...] = ()  # shop upgrades owned from the start
    gun: str = ""  # carried from the start
    kit: tuple[tuple[str, int], ...] = ()  # throwables topped up to this every wave
    armor: float = 0.0  # > 0: max armor, and the run starts wearing it


TRAITS = {
    "plate": Trait("Max armor 200, worn from the start", 900, armor=config.ARMOR_POINTS * 2),
    "tough": Trait("Toughness maxed: 200 health", 900, levels=(("health", 4),)),
    "scope": Trait("Scope maxed", 750, levels=(("scope", 5),)),
    "steady": Trait("Stabiliser maxed", 675, levels=(("accuracy", 5),)),
    "quick": Trait("Quick hands maxed", 600, levels=(("reload", 3),)),
    "fleet": Trait("Speed boost maxed", 750, levels=(("speed", 3),)),
    "python": Trait("Starts with a Colt Python", 600, gun="magnum"),
    "rifleman": Trait("Starts with a Remington 700", 1200, gun="sniper"),
    "bombs": Trait("2 frags, 1 cluster, 2 mines each wave", 1350, kit=(("frag", 2), ("cluster", 1), ("mine", 2))),
}


@dataclass(frozen=True)
class Character:
    key: str  # also the sprite sheet name
    name: str
    traits: tuple[str, ...] = ()

    @property
    def price(self) -> int:
        return sum(TRAITS[t].cost for t in self.traits)


ROSTER = (
    Character("survivor", "Survivor"),
    Character("gunslinger", "Gunslinger", ("python", "quick")),
    Character("juggernaut", "Juggernaut", ("plate", "tough")),
    Character("marksman", "Marksman", ("rifleman", "scope")),
    Character("demolitionist", "Demolitionist", ("bombs", "fleet")),
)
BY_NAME = {c.key: c for c in ROSTER}


def equip(character: Character, player: Player) -> None:
    for trait in (TRAITS[t] for t in character.traits):
        player.levels.update(trait.levels)
        if trait.gun:
            player.guns.append(Gun(BY_KEY[trait.gun]))
            player.index = len(player.guns) - 1
        if trait.armor:
            player.max_armor = player.armor = trait.armor
    player.hp = player.max_hp
    player.equip()


def restock(character: Character, player: Player) -> None:
    """Called as each wave starts."""
    for trait in (TRAITS[t] for t in character.traits):
        for key, count in trait.kit:
            player.throwables[key] = max(player.throwables.get(key, 0), count)
