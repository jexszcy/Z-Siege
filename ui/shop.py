"""The shop: picture cards on the left, the selected item in detail on the right.

Click selects, double-click buys. Arrow keys and Enter do the same from the keyboard.
"""

from dataclasses import dataclass

import pygame

import config
from engine import asset_manager as assets
from systems import items
from systems.weapons import WEAPONS, WeaponSpec
from systems.world import World
from ui.widgets import (ALERT, AMBER, ARMOR, BLOOD, BONE, DIM, EDGE, INK, PANEL, RAISED, SICK, button,
                        draw_bar, draw_stars, draw_text, plate, shade)

DOUBLE_CLICK_MS = 400
STARRED = ("scope", "accuracy", "magazine")  # equipment rated in stars, like the guns
GUN_ICONS = dict(zip((w.name for w in WEAPONS),
                     ("pistol", "smg", "shotgun", "jack_shotgun", "rifle", "sniper", "flamethrower", "rpg")))
GUN_NOTES = {
    "Pistol": "Reliable sidearm. Never runs out of ammo.",
    "SMG": "Sprays fast. Best against runners.",
    "Shotgun": "Eight pellets. Brutal up close, weak far away.",
    "Assault rifle": "Hard-hitting automatic that passes through one body.",
    "Sniper rifle": "Laser guide. The round goes through every zombie in line.",
    "Jack Shotgun": "Automatic shotgun. Hold the trigger and clear a doorway.",
    "Flamethrower": "Short range. Sets a whole crowd on fire.",
    "RPG": "One rocket, one explosion. Wipes out groups.",
}


def damage_shown(spec: WeaponSpec) -> float:
    """Per trigger pull; per second for the flamethrower, whose single puff means little."""
    if spec.style == "flame":
        return spec.damage / spec.interval + spec.burn
    return spec.damage * spec.pellets


MAX_DAMAGE = max(map(damage_shown, WEAPONS)) * (1 + config.STAR_DAMAGE * (config.MAX_STARS - 1))
MAX_RPM = max(60 / w.interval for w in WEAPONS if w.style != "flame")

PANEL_RECT = pygame.Rect(900, 96, 356, 600)
BUY_RECT = pygame.Rect(PANEL_RECT.x + 16, PANEL_RECT.bottom - 92, PANEL_RECT.width - 32, 56)
CLOSE_RECT = pygame.Rect(1096, 28, 160, 44)


@dataclass(frozen=True)
class Offer:
    kind: str  # "gun", "ammo" or "item"
    index: int

    @property
    def rect(self) -> pygame.Rect:
        if self.kind == "item":
            return pygame.Rect(24 + self.index % 5 * 174, 524 + self.index // 5 * 92, 168, 88)
        x, y = 24 + self.index % 4 * 218, 110 + self.index // 4 * 200
        if self.kind == "ammo":
            return pygame.Rect(x, y + 150, 208, 40)
        return pygame.Rect(x, y, 208, 146)


OFFERS = (
    [Offer("gun", i) for i in range(len(WEAPONS))]
    + [Offer("ammo", i) for i, w in enumerate(WEAPONS) if w.reserve is not None]
    + [Offer("item", i) for i in range(len(items.ITEMS))]
)


@dataclass(frozen=True)
class Quote:
    verb: str
    price: int | None
    blocked: str | None  # why it cannot be bought right now


def quote(world: World, offer: Offer) -> Quote:
    money = world.money
    if offer.kind == "item":
        item = items.ITEMS[offer.index]
        price = items.price(item, world.player)
        if price is None:
            if item.upgrade:
                return Quote("Maxed", None, "Fully upgraded")
            return Quote("Full", None, "Armor is already full" if item.key == "armor" else "Health is already full")
        verb = "Upgrade" if item.upgrade else "Buy"
    else:
        spec = WEAPONS[offer.index]
        gun = world.player.owned(spec.name)
        if offer.kind == "ammo":
            price, verb = spec.ammo_price, f"Buy {spec.reserve} rounds"
            if not gun:
                return Quote(verb, price, "Buy the gun first")
        elif not gun:
            price, verb = spec.price, "Buy"
        else:
            price, verb = gun.upgrade_price, f"Upgrade to {gun.stars + 1} stars"
            if price is None:
                return Quote("Maxed", None, "Already at 5 stars")
    return Quote(verb, price, f"Need ${price - money} more" if money < price else None)


def _wrap(message: str, width: int, size: int) -> list[str]:
    lines, line = [], ""
    for word in message.split():
        candidate = f"{line} {word}".strip()
        if assets.font(size).size(candidate)[0] > width and line:
            lines.append(line)
            line = word
        else:
            line = candidate
    return [*lines, line]


class ShopView:
    def __init__(self, world: World) -> None:
        self.world = world
        self.selected = Offer("gun", 0)
        self._last_click: tuple[Offer | None, int] = (None, -10_000)
        self._bought: tuple[Offer | None, int, int] = (None, -10_000, 0)  # offer, time, price
        self._refused: tuple[Offer | None, int, str] = (None, -10_000, "")

    # -- input -----------------------------------------------------------

    def click(self, pos: tuple, now: int) -> bool:
        """Handle a left click. False when the player asked to close the shop."""
        if CLOSE_RECT.collidepoint(pos):
            return False
        if BUY_RECT.collidepoint(pos):
            self.buy(self.selected, now)
            return True
        offer = next((o for o in OFFERS if o.rect.collidepoint(pos)), None)
        if offer is None:
            return True
        last, when = self._last_click
        self.selected = offer
        if offer == last and now - when <= DOUBLE_CLICK_MS:
            self.buy(offer, now)
            self._last_click = (None, now)  # a triple click must not buy twice
        else:
            self._last_click = (offer, now)
        return True

    def key(self, key: int, now: int) -> None:
        if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.buy(self.selected, now)
            return
        step = {pygame.K_LEFT: (-1, 0), pygame.K_RIGHT: (1, 0), pygame.K_UP: (0, -1), pygame.K_DOWN: (0, 1)}.get(key)
        if not step:
            return
        here = pygame.Vector2(self.selected.rect.center)
        ahead = [o for o in OFFERS if (pygame.Vector2(o.rect.center) - here).dot(step) > 20]
        if ahead:  # nearest card in that direction, favouring ones in line
            def cost(offer: Offer) -> float:
                delta = pygame.Vector2(offer.rect.center) - here
                along = delta.dot(step)
                return along + 3 * abs(delta.cross(pygame.Vector2(step)))

            self.selected = min(ahead, key=cost)

    def buy(self, offer: Offer, now: int) -> bool:
        deal = quote(self.world, offer)
        if deal.blocked:
            self._refused = (offer, now, deal.blocked)
            self.world.events.append("deny")
            return False
        if offer.kind == "item":
            self.world.buy_item(items.ITEMS[offer.index].key)
        elif offer.kind == "ammo":
            self.world.buy_ammo(offer.index)
        elif self.world.player.owned(WEAPONS[offer.index].name):
            self.world.upgrade_gun(offer.index)
        else:
            self.world.buy_gun(offer.index)
        self._bought = (offer, now, deal.price)
        return True

    # -- drawing ---------------------------------------------------------

    def draw(self, screen: pygame.Surface, mouse: tuple, now: int) -> None:
        shade(screen, 205, (10, 8, 6))
        self._header(screen, mouse)
        for label, y in (("Weapons", 96), ("Supplies and upgrades", 510)):
            draw_text(screen, label, 22, (24, y), DIM, "midleft")
        self._pistol_ammo(screen)
        for offer in OFFERS:
            self._card(screen, offer, mouse, now)
        self._detail(screen, mouse, now)

        offer, when, price = self._bought
        age = now - when
        if offer and 0 <= age < 700:  # the money leaves the card it was spent on
            draw_text(screen, f"-${price}", 40, (offer.rect.centerx, offer.rect.centery - age // 14), AMBER,
                      face="title")

    def _header(self, screen: pygame.Surface, mouse: tuple) -> None:
        player = self.world.player
        draw_text(screen, "SHOP", 46, (24, 50), BONE, "midleft", "title")
        for y, label, value, limit, color in (
            (38, "Health", player.hp, player.max_hp, BLOOD),
            (64, "Armor", player.armor, config.ARMOR_POINTS, ARMOR),
        ):
            draw_text(screen, label, 22, (200, y), DIM, "midleft")
            draw_bar(screen, (268, y - 6, 190, 12), value / limit, color)
            draw_text(screen, f"{value:.0f} / {limit:.0f}", 22, (470, y), BONE, "midleft")
        draw_text(screen, f"${self.world.money}", 46, (884, 50), AMBER, "midright", "title")
        button(screen, CLOSE_RECT, "Close  (B)", "plain", mouse)

    def _pistol_ammo(self, screen: pygame.Surface) -> None:
        rect = Offer("ammo", 0).rect
        plate(screen, rect, PANEL, (58, 52, 40))
        draw_text(screen, "Unlimited ammo", 22, rect.center, DIM)

    def _card(self, screen: pygame.Surface, offer: Offer, mouse: tuple, now: int) -> None:
        deal = quote(self.world, offer)
        rect = offer.rect
        refused, when, _ = self._refused
        if refused == offer and now - when < 250:
            rect = rect.move(6 if (now - when) // 40 % 2 else -6, 0)
        bought, bought_when, _ = self._bought

        fill, edge, thickness = PANEL, EDGE, 2
        if bought == offer and now - bought_when < 220:
            fill, edge, thickness = (92, 74, 34), AMBER, 3
        elif offer == self.selected:
            fill, edge, thickness = RAISED, AMBER, 3
        elif offer.rect.collidepoint(mouse):
            fill, edge = RAISED, BONE
        plate(screen, rect, fill, edge, thickness)
        getattr(self, f"_{offer.kind}_card")(screen, offer, rect, deal)

    def _price(self, screen: pygame.Surface, deal: Quote, pos: tuple, anchor: str = "center") -> None:
        if deal.price is None:
            draw_text(screen, deal.verb.upper(), 26, pos, SICK, anchor)
        else:
            color = AMBER if deal.blocked is None else ALERT if deal.price > self.world.money else DIM
            draw_text(screen, f"${deal.price}", 30, pos, color, anchor)

    def _picture(self, screen: pygame.Surface, name: str, center: tuple, width: int, height: int,
                 faded: bool = False) -> None:
        picture = assets.icon(name, width, height)
        if faded:
            picture = picture.copy()
            picture.set_alpha(110)
        screen.blit(picture, picture.get_rect(center=center))

    def _gun_card(self, screen: pygame.Surface, offer: Offer, rect: pygame.Rect, deal: Quote) -> None:
        spec = WEAPONS[offer.index]
        gun = self.world.player.owned(spec.name)
        if gun:
            tag = "Equipped" if gun is self.world.player.gun else "Owned"
            draw_text(screen, tag, 18, (rect.x + 10, rect.y + 14), SICK, "midleft")
        self._picture(screen, GUN_ICONS[spec.name], (rect.centerx, rect.y + 50), 160, 56)
        draw_text(screen, spec.name, 26, (rect.centerx, rect.y + 90))
        draw_stars(screen, rect.centerx - 34, rect.y + 110, gun.stars if gun else 0, 6)
        if deal.price is None:
            self._price(screen, deal, (rect.centerx, rect.y + 130))
            return
        draw_text(screen, "Upgrade" if gun else "Buy", 20, (rect.centerx - 6, rect.y + 130), DIM, "midright")
        self._price(screen, deal, (rect.centerx + 2, rect.y + 130), "midleft")

    def _ammo_card(self, screen: pygame.Surface, offer: Offer, rect: pygame.Rect, deal: Quote) -> None:
        spec = WEAPONS[offer.index]
        gun = self.world.player.owned(spec.name)
        self._picture(screen, "ammo", (rect.x + 24, rect.centery), 32, 28, faded=not gun)
        draw_text(screen, f"+{spec.reserve}", 24, (rect.x + 46, rect.centery), BONE if gun else DIM, "midleft")
        draw_text(screen, f"have {gun.rounds + gun.reserve}" if gun else "locked", 18,
                  (rect.x + 88, rect.centery), DIM, "midleft")
        self._price(screen, deal, (rect.right - 10, rect.centery), "midright")

    def _item_card(self, screen: pygame.Surface, offer: Offer, rect: pygame.Rect, deal: Quote) -> None:
        item = items.ITEMS[offer.index]
        self._picture(screen, item.key, (rect.x + 34, rect.centery), 54, 58)
        x = rect.x + 68
        draw_text(screen, item.name, 21, (x, rect.y + 18), BONE, "midleft")
        if item.upgrade:
            level = self.world.player.levels.get(item.key, 0)
            if item.key in STARRED:
                draw_stars(screen, x + 6, rect.y + 43, level, 6)
            else:
                for i in range(len(item.costs)):
                    pygame.draw.rect(screen, SICK if i < level else (86, 78, 60), (x + i * 18, rect.y + 40, 13, 6))
        self._price(screen, deal, (x, rect.y + 68), "midleft")

    def _detail(self, screen: pygame.Surface, mouse: tuple, now: int) -> None:
        offer, deal = self.selected, quote(self.world, self.selected)
        plate(screen, PANEL_RECT, PANEL, EDGE, 2, 16)
        x, width = PANEL_RECT.x + 24, PANEL_RECT.width - 48
        player = self.world.player

        if offer.kind == "item":
            item = items.ITEMS[offer.index]
            name, picture, note = item.name, item.key, item.note
        else:
            spec = WEAPONS[offer.index]
            gun = player.owned(spec.name)
            name, picture = spec.name, GUN_ICONS[spec.name]
            note = GUN_NOTES[spec.name]
            if offer.kind == "ammo":
                name, picture, note = f"{spec.name} ammo", "ammo", f"A pack of {spec.reserve} rounds. No carry limit."

        draw_text(screen, name, 30, (PANEL_RECT.centerx, PANEL_RECT.y + 34), face="title")
        self._picture(screen, picture, (PANEL_RECT.centerx, PANEL_RECT.y + 134), 310, 140)
        for i, line in enumerate(_wrap(note, width, 24)):
            draw_text(screen, line, 24, (PANEL_RECT.centerx, PANEL_RECT.y + 232 + i * 26), DIM)

        y = PANEL_RECT.y + 300
        if offer.kind == "gun":
            scale = gun.damage_scale if gun else 1.0
            next_scale = scale + config.STAR_DAMAGE if gun and gun.stars < config.MAX_STARS else scale
            hit = damage_shown(spec)
            flame = spec.style == "flame"
            rows = (
                ("Damage/s" if flame else "Damage", hit * scale / MAX_DAMAGE, hit * next_scale / MAX_DAMAGE,
                 f"{hit * scale:.0f}" + (f" > {hit * next_scale:.0f}" if next_scale > scale else "")),
                ("Fire rate", 1 if flame else 60 / spec.interval / MAX_RPM, 0,
                 "stream" if flame else f"{60 / spec.interval:.0f} rpm"),
                ("Fuel" if flame else "Magazine", min(1.0, (gun or spec).mag / 30), 0, f"{(gun or spec).mag}"),
            )
            for label, value, preview, shown in rows:
                draw_text(screen, label, 23, (x, y), DIM, "midleft")
                pygame.draw.rect(screen, INK, (x + 90, y - 6, 126, 12))
                if preview > value:
                    pygame.draw.rect(screen, SICK, (x + 90, y - 6, round(126 * preview), 12))
                pygame.draw.rect(screen, BONE, (x + 90, y - 6, max(3, round(126 * value)), 12))
                draw_text(screen, shown, 23, (x + width, y), BONE, "midright")
                y += 32
            if gun:
                carried = "unlimited" if gun.reserve is None else f"{gun.reserve}"
                draw_text(screen, f"In gun {gun.rounds}    Spare {carried}", 23, (x, y + 8), BONE, "midleft")
        elif offer.kind == "item" and items.ITEMS[offer.index].upgrade:
            item = items.ITEMS[offer.index]
            level = player.levels.get(item.key, 0)
            if item.key in STARRED:
                draw_stars(screen, x + 8, y, level, 9)
            else:
                draw_text(screen, f"Level {level} of {len(item.costs)}", 26, (x, y), BONE, "midleft")

        refused, when, reason = self._refused
        message = reason if refused == offer and now - when < 1600 else deal.blocked
        if message:
            color = SICK if deal.price is None else ALERT
            draw_text(screen, message, 26, (PANEL_RECT.centerx, BUY_RECT.y - 20), color)
        label = deal.verb if deal.price is None else f"{deal.verb}   ${deal.price}"
        button(screen, BUY_RECT, label, "off" if deal.blocked else "primary", mouse)
        draw_text(screen, "Double-click a card, or press Enter", 20, (PANEL_RECT.centerx, PANEL_RECT.bottom - 18), DIM)
