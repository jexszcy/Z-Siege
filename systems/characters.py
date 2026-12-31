"""The survivors. Each is a bundle of traits, and costs what its traits are worth."""

from dataclasses import dataclass

import config
from entities.player import Player
from systems import throwables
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


def kit(character: Character, key: str) -> int:
    """That throwable, as many as each wave tops them up to."""
    return sum(dict(TRAITS[t].kit).get(key, 0) for t in character.traits)


def room(character: Character, key: str) -> int:
    """How many of a gun or throwable bought at home this survivor has a use for."""
    if key in BY_KEY:
        return 0 if any(TRAITS[t].gun == key for t in character.traits) else 1
    return throwables.CARRY_MAX - kit(character, key)


def supply(character: Character, player: Player, loadout: dict[str, int]) -> None:
    """The gear bought at home for this run, on top of what the survivor brings. Call after equip."""
    for key, spec in BY_KEY.items():  # in shop order, so the number keys are the same every time
        if key in loadout and not player.owned(spec.name):
            player.guns.append(Gun(spec))
    for key in throwables.BY_KEY:
        if key in loadout:
            player.throwables[key] = kit(character, key) + loadout[key]
            if not player.throwables.get(player.throw_kind):
                player.throw_kind = key
    player.index = max(range(len(player.guns)), key=lambda i: player.guns[i].spec.price)  # the best one in hand
    player.equip()


def restock(character: Character, player: Player) -> None:
    """Called as each wave starts."""
    for trait in (TRAITS[t] for t in character.traits):
        for key, count in trait.kit:
            player.throwables[key] = max(player.throwables.get(key, 0), count)
