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
    full: tuple[str, ...] = ()  # guns and throwables filled right up every wave
    armor: float = 0.0  # > 0: max armor, and the run starts wearing it
    boosts: tuple[tuple[str, float], ...] = ()  # times: damage by gun or throwable key, "hp", "regen", "wire_life"
    restores: bool = False  # full health and armor every wave
    repairs: bool = False  # every barricade whole again every wave
    vanish: bool = False  # V: unseen, and every shot a double critical


TRAITS = {
    "plate": Trait("260 armor from the start", 900, armor=config.ARMOR_POINTS * 2.6),
    "tough": Trait("260 health", 900, levels=(("health", 4),), boosts=(("hp", 1.3),)),
    "medic": Trait("Full health and armor every wave, heals 4x faster", 0, restores=True, boosts=(("regen", 4.0),)),
    "drum": Trait("Desert Eagle, max drum mag", 0, levels=(("magazine", 5),), gun="deagle"),
    "scope": Trait("Scope maxed", 750, levels=(("scope", 5),)),
    "steady": Trait("Stabiliser maxed", 675, levels=(("accuracy", 5),)),
    "quick": Trait("Quick hands maxed", 600, levels=(("reload", 3),)),
    "fleet": Trait("Speed boost maxed", 750, levels=(("speed", 3),)),
    "python": Trait("Starts with a Colt Python", 600, gun="magnum"),
    "rifleman": Trait("Starts with a Remington 700", 1200, gun="sniper"),
    "arsenal": Trait("RPG and full frags, clusters, mines every wave", 3750, gun="rpg",
                     full=("rpg", "frag", "cluster", "mine")),
    "blaster": Trait("Explosives hit 30% harder", 1500,
                     boosts=(("rpg", 1.3), ("frag", 1.3), ("cluster", 1.3), ("mine", 1.3))),
    "vanish": Trait("V: unseen for 5 s every 30 s. Every shot crits, double damage", 0, vanish=True),
    "handyman": Trait("Tool belt maxed. All barricades repaired every wave", 0, levels=(("repair", 3),), repairs=True),
    "barbed": Trait("Barbed wire 30% stronger and longer lasting", 0, boosts=(("wire", 1.3), ("wire_life", 1.3))),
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
    Character("gunslinger", "Gunslinger", ("python", "quick", "handyman", "barbed")),
    Character("juggernaut", "Juggernaut", ("plate", "tough", "medic", "drum")),
    Character("marksman", "Marksman", ("rifleman", "scope", "vanish")),
    Character("demolitionist", "Demolitionist", ("arsenal", "blaster", "fleet")),
)
BY_NAME = {c.key: c for c in ROSTER}


def equip(character: Character, player: Player) -> None:
    for trait in (TRAITS[t] for t in character.traits):
        player.levels.update(trait.levels)
        player.boosts.update(trait.boosts)
        player.vanisher |= trait.vanish
        if trait.gun:
            player.guns.append(Gun(BY_KEY[trait.gun]))
            player.index = len(player.guns) - 1
        if trait.armor:
            player.max_armor = player.armor = trait.armor
    player.hp = player.max_hp
    player.equip()
    for gun in player.guns:
        gun.rounds = gun.mag  # a drum mag is full from the start
    restock(character, player)


def room(character: Character, key: str) -> int:
    """How many of a gun or throwable bought at home this survivor has a use for."""
    if key in BY_KEY:
        return 0 if any(TRAITS[t].gun == key for t in character.traits) else 1
    return 0 if any(key in TRAITS[t].full for t in character.traits) else throwables.CARRY_MAX


def supply(character: Character, player: Player, loadout: dict[str, int]) -> None:
    """The gear bought at home for this run, on top of what the survivor brings. Call after equip."""
    for key, spec in BY_KEY.items():  # in shop order, so the number keys are the same every time
        if key in loadout and not player.owned(spec.name):
            player.guns.append(Gun(spec))
    for key in throwables.BY_KEY:
        if key in loadout:
            player.throwables[key] = loadout[key]
            if not player.throwables.get(player.throw_kind):
                player.throw_kind = key
    player.index = max(range(len(player.guns)), key=lambda i: player.guns[i].spec.price)  # the best one in hand
    player.equip()
    for gun in player.guns:
        gun.rounds = gun.mag


def restock(character: Character, player: Player, barricades: list = (), lent: list = ()) -> None:
    """Called as a run starts and as each wave does, or each tenth of a quest's job. lent: their guns
    in a companion's hands."""
    for trait in (TRAITS[t] for t in character.traits):
        for key in trait.full:
            if key in throwables.BY_KEY:
                player.throwables[key] = max(player.throwables.get(key, 0), throwables.capacity(player, key))
                continue
            for gun in (*player.guns, *lent):
                if gun.spec.key == key:
                    gun.reserve = max(gun.reserve, gun.spec.reserve)
        if trait.restores and player.hp > 0:
            player.hp, player.armor = player.max_hp, player.max_armor
        if trait.repairs:
            for barricade in barricades:
                barricade.hp = barricade.max_hp
