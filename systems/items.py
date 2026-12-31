"""Things the shop sells besides guns and ammo. Prices live here."""

from dataclasses import dataclass

import config
from entities.player import Player
from systems.barricades import Barricade


@dataclass(frozen=True)
class Item:
    key: str
    name: str
    note: str
    costs: tuple[int, ...]  # one per level for upgrades
    upgrade: bool = False


ITEMS = (
    Item("medkit", "Med kit", "Restores 50 health", (200,)),
    Item("fullkit", "Full med kit", "Health back to full", (450,)),
    Item("armor", "Armor vest", "Full armor, soaks 70% of damage", (500,)),
    Item("speed", "Speed boost", "Move 12% faster", (600, 1000, 1600), True),
    Item("health", "Toughness", "+25 max health", (500, 900, 1400, 2000), True),
    Item("reload", "Quick hands", "Reload 15% faster", (600, 1000, 1500), True),
    Item("repair", "Tool belt", "Repair 35% faster", (300, 600, 900), True),
    Item("pouch", "Gear bag", "Carry 2 more grenades and mines and 5 more barbed wire. Barricades stop at 3 stars.",
         (500, 900, 1400, 2000, 2800), True),
    Item("scope", "Scope", "See 7% farther per star. Stacks with the sniper rifle.", (400, 800, 1300, 1900, 2600), True),
    Item("accuracy", "Stabiliser", "10% tighter spread per star, every gun", (400, 700, 1100, 1600, 2200), True),
    Item("magazine", "Drum mag", "Bigger magazines for every gun, by a different amount each", (500, 900, 1400, 2000, 2800), True),
    Item("fixall", "Repair all", "Every barricade on the map back to full", (500,)),
)
BY_KEY = {item.key: item for item in ITEMS}


def price(item: Item, player: Player, barricades: list[Barricade] = ()) -> int | None:
    """None when there is nothing to buy: maxed out, or already full."""
    if item.upgrade:
        level = player.levels.get(item.key, 0)
        return item.costs[level] if level < len(item.costs) else None
    if item.key in ("medkit", "fullkit") and player.hp >= player.max_hp:
        return None
    if item.key == "armor" and player.armor >= player.max_armor:
        return None
    if item.key == "fixall" and all(b.hp >= b.max_hp for b in barricades):
        return None
    return item.costs[0]


def apply(item: Item, player: Player, barricades: list[Barricade] = ()) -> None:
    if item.upgrade:
        player.levels[item.key] = player.levels.get(item.key, 0) + 1
    if item.key == "medkit":
        player.hp = min(player.max_hp, player.hp + 50)
    elif item.key == "fullkit":
        player.hp = player.max_hp
    elif item.key == "armor":
        player.armor = player.max_armor
    elif item.key == "fixall":
        for barricade in barricades:
            barricade.hp = barricade.max_hp
    elif item.key == "health":
        player.hp += 25
    elif item.key in ("accuracy", "magazine"):
        player.equip()
