"""The shop: picture cards on the left, the selected item in detail on the right.

Click selects, double-click buys. Arrow keys and Enter do the same from the keyboard.
"""

from collections.abc import Callable
from dataclasses import dataclass

import pygame

import config
from engine import asset_manager as assets, audio
from systems import items, throwables
from systems.weapons import CRITS, PERKS, TWICE, WEAPONS, Gun, WeaponSpec
from systems.world import World
from ui.team import TeamView
from ui.widgets import (ALERT, AMBER, ARMOR, BLOOD, BONE, DIM, EDGE, INK, PANEL, RAISED, SICK, button,
                        draw_bar, draw_stars, draw_text, plate, shade, wrap)

DOUBLE_CLICK_MS = 400
STARRED = ("scope", "accuracy", "magazine", "pouch")  # equipment rated in stars, like the guns
GUN_NOTES = {
    "pistol": "Reliable sidearm. Never runs out of ammo.",
    "duals": "A pistol in each hand. Hold the trigger and spray.",
    "deagle": "Heavy pistol round that goes through one body.",
    "magnum": "Six slow shots that hit very hard.",
    "smg": "Sprays fast. Best against runners.",
    "shotgun": "Eight pellets. Brutal up close, weak far away.",
    "jack_shotgun": "Automatic shotgun. Hold the trigger and clear a doorway.",
    "rifle": "Hard-hitting automatic that passes through one body.",
    "lmg": "A belt of 100 rounds. Slow to reload, hard to stop.",
    "sniper": "Laser guide. Goes through every zombie in line.",
    "flamethrower": "Short range. Sets a whole crowd on fire.",
    "rpg": "One rocket, one explosion. Its damage comes from the second set of stars.",
}


def damage_shown(spec: WeaponSpec) -> float:
    """Per trigger pull; per second for the flamethrower, whose single puff means little."""
    if spec.style == "flame":
        return spec.damage / spec.interval + spec.burn
    return spec.damage * spec.pellets


def probe(spec: WeaponSpec, stars: int, mag_level: int) -> Gun:
    """That gun as it would be with those stars, to show before buying."""
    gun = Gun(spec)
    gun.stars, gun.mag_level = stars, mag_level
    return gun


def hit_shown(gun: Gun) -> float:
    twice = 2 if gun.maxed and gun.spec.key in TWICE else 1
    return damage_shown(gun.shot) * gun.damage_scale * twice


MAX_DAMAGE = max(map(damage_shown, WEAPONS)) * (1 + config.STAR_DAMAGE * (config.MAX_STARS - 1))  # the bar tops out
MAX_RPM = max(60 / w.interval for w in WEAPONS if w.style != "flame")

PANEL_RECT = pygame.Rect(900, 96, 356, 600)
BUY_RECT = pygame.Rect(PANEL_RECT.x + 16, PANEL_RECT.bottom - 92, PANEL_RECT.width - 32, 56)
CLOSE_RECT = pygame.Rect(1096, 28, 160, 44)
TEAM_RECT = pygame.Rect(912, 28, 168, 44)


@dataclass(frozen=True)
class Offer:
    kind: str  # "gun", "ammo", "throwable", "gear" (a throwable's stars) or "item"
    index: int

    @property
    def rect(self) -> pygame.Rect:
        if self.kind == "item":
            return pygame.Rect(24 + self.index % 6 * 144, 570 + self.index // 6 * 74, 140, 70)
        if self.kind == "throwable":
            return pygame.Rect(24 + self.index * 144, 452, 140, 54)
        if self.kind == "gear":
            return pygame.Rect(24 + self.index * 144, 510, 140, 30)
        x, y = 24 + self.index % 6 * 144, 108 + self.index // 6 * 162
        if self.kind == "ammo":
            return pygame.Rect(x, y + 128, 140, 30)
        return pygame.Rect(x, y, 140, 124)


OFFERS = (
    [Offer("gun", i) for i in range(len(WEAPONS))]
    + [Offer("ammo", i) for i, w in enumerate(WEAPONS) if w.reserve is not None]
    + [Offer("throwable", i) for i in range(len(throwables.THROWABLES))]
    + [Offer("gear", i) for i in range(len(throwables.THROWABLES))]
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
        price = items.price(item, world.player, world.barricades)
        if price is None:
            if item.upgrade:
                return Quote("Maxed", None, "Fully upgraded")
            full = {"armor": "Armor is already full", "fixall": "No barricade is damaged"}
            return Quote("Full", None, full.get(item.key, "Health is already full"))
        verb = "Upgrade" if item.upgrade else "Buy"
    elif offer.kind == "throwable":
        thing = throwables.THROWABLES[offer.index]
        most = throwables.capacity(world.player, thing.key)
        if world.owned_count(thing.key) >= most:
            return Quote("Full", None, f"You can carry {most}. The gear bag holds more.")
        price, verb = thing.price, "Buy"
    elif offer.kind == "gear":
        key = throwables.THROWABLES[offer.index].key
        price = throwables.upgrade_price(world.player, key)
        if price is None:
            return Quote("Maxed", None, "Fully upgraded")
        level = throwables.stars(world.player, key)
        if throwables.slowing(world.player, key):
            verb = f"Slow star {world.player.levels.get('wire_slow', 0) + 1}"
        elif level >= config.MAX_STARS:
            verb = f"Power star {level - config.MAX_STARS + 1}"
        else:
            verb = f"Upgrade to {level + 1} stars"
    else:
        spec = WEAPONS[offer.index]
        gun = world.gun_of(spec.name)
        if offer.kind == "ammo":
            price, verb = spec.ammo_price, f"Buy {spec.reserve} rounds"
            if not gun:
                return Quote(verb, price, "Buy the gun first")
        elif not gun:
            price, verb = spec.price, "Buy"
        else:
            price = gun.upgrade_price
            verb = f"Power star {gun.stars - config.MAX_STARS + 1}" if gun.maxed else f"Upgrade to {gun.stars + 1} stars"
            if price is None:
                return Quote("Maxed", None, "Fully upgraded")
    return Quote(verb, price, f"Need ${price - money} more" if money < price else None)


class ShopView:
    def __init__(self, world: World, act: Callable | None = None) -> None:
        self.world = world
        self.act = act or (lambda name, *args: world.act(world.local, name, *args))  # co-op sends it instead
        self.selected = Offer("gun", 0)
        self._last_click: tuple[Offer | None, int] = (None, -10_000)
        self._bought: tuple[Offer | None, int, int] = (None, -10_000, 0)  # offer, time, price
        self._refused: tuple[Offer | None, int, str] = (None, -10_000, "")
        self.team = TeamView(world, self.act)
        self.team_open = False

    def show_team(self, on: bool) -> None:
        self.team_open = on
        self.team.reset()

    # -- input -----------------------------------------------------------

    def release(self, pos: tuple) -> None:
        if self.team_open:
            self.team.release(pos)

    def click(self, pos: tuple, now: int) -> bool:
        """Handle a left click. False when the player asked to close the shop."""
        if CLOSE_RECT.collidepoint(pos):
            return False
        if TEAM_RECT.collidepoint(pos):
            self.show_team(not self.team_open)
            return True
        if self.team_open:
            self.team.press(pos)
            return True
        if BUY_RECT.collidepoint(pos):
            self.buy(self.selected, now)
            return True
        offer = next((o for o in OFFERS if o.rect.collidepoint(pos)), None)
        if offer is None:
            return True
        last, when = self._last_click
        self._select(offer)
        if offer == last and now - when <= DOUBLE_CLICK_MS:
            self.buy(offer, now)
            self._last_click = (None, now)  # a triple click must not buy twice
        else:
            self._last_click = (offer, now)
        return True

    def key(self, key: int, now: int) -> None:
        if self.team_open:  # mouse only: Enter must not buy something unseen
            return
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

            self._select(min(ahead, key=cost))

    def _select(self, offer: Offer) -> None:
        if offer != self.selected:
            audio.play("ui_move")
        self.selected = offer

    def buy(self, offer: Offer, now: int) -> bool:
        deal = quote(self.world, offer)
        if deal.blocked:
            self._refused = (offer, now, deal.blocked)
            self.world.events.append("deny")
            return False
        if offer.kind == "item":
            self.act("buy_item", items.ITEMS[offer.index].key)
        elif offer.kind == "throwable":
            self.act("buy_throwable", throwables.THROWABLES[offer.index].key)
        elif offer.kind == "gear":
            self.act("upgrade_gear", throwables.THROWABLES[offer.index].key)
        elif offer.kind == "ammo":
            self.act("buy_ammo", offer.index)
        elif self.world.gun_of(WEAPONS[offer.index].name):
            self.act("upgrade_gun", offer.index)
        else:
            self.act("buy_gun", offer.index)
        self._bought = (offer, now, deal.price)
        return True

    # -- drawing ---------------------------------------------------------

    def draw(self, screen: pygame.Surface, mouse: tuple, now: int) -> None:
        shade(screen, 205, (10, 8, 6))
        self._header(screen, mouse)
        if self.team_open:
            self.team.draw(screen, mouse)
            return
        for label, y in (("Weapons", 96), ("Gear   (right click uses, F switches, Q picks up wire and your barricades)", 440),
                         ("Supplies and upgrades", 556)):
            draw_text(screen, label, 22, (24, y), DIM, "midleft")
        for i, spec in enumerate(WEAPONS):
            if spec.reserve is None:
                self._no_ammo(screen, Offer("ammo", i).rect)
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
        draw_text(screen, "TEAM" if self.team_open else "SHOP", 46, (24, 50), BONE, "midleft", "title")
        for y, label, value, limit, color in (
            (38, "Health", player.hp, player.max_hp, BLOOD),
            (64, "Armor", player.armor, player.max_armor, ARMOR),
        ):
            draw_text(screen, label, 22, (200, y), DIM, "midleft")
            draw_bar(screen, (268, y - 6, 190, 12), value / limit, color)
            draw_text(screen, f"{value:.0f} / {limit:.0f}", 22, (470, y), BONE, "midleft")
        draw_text(screen, f"${self.world.money}", 46, (884, 50), AMBER, "midright", "title")
        button(screen, TEAM_RECT, "Back to shop" if self.team_open else "Team  (T)", "plain", mouse)
        button(screen, CLOSE_RECT, "Close  (B)", "plain", mouse)

    def _no_ammo(self, screen: pygame.Surface, rect: pygame.Rect) -> None:
        plate(screen, rect, PANEL, (58, 52, 40))
        draw_text(screen, "Unlimited ammo", 18, rect.center, DIM)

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
        gun = self.world.gun_of(spec.name)
        if gun:
            holder = self.world.holder(spec.name)
            tag = f"#{self.world.friends().index(holder) + 1} {holder.character.name}" if holder \
                else "Equipped" if gun is self.world.player.gun else "Owned"
            draw_text(screen, tag, 16, (rect.x + 8, rect.y + 11), SICK, "midleft")
        self._picture(screen, spec.key, (rect.centerx, rect.y + 38), 124, 42)
        draw_text(screen, spec.name, 20, (rect.centerx, rect.y + 68))
        draw_stars(screen, rect.centerx - 34, rect.y + 86, gun.stars if gun else 0, 6)
        if deal.price is None:
            self._price(screen, deal, (rect.centerx, rect.y + 108))
            return
        draw_text(screen, "Upgrade" if gun else "Buy", 18, (rect.centerx - 6, rect.y + 108), DIM, "midright")
        self._price(screen, deal, (rect.centerx + 2, rect.y + 108), "midleft")

    def _ammo_card(self, screen: pygame.Surface, offer: Offer, rect: pygame.Rect, deal: Quote) -> None:
        spec = WEAPONS[offer.index]
        gun = self.world.gun_of(spec.name)
        self._picture(screen, "ammo", (rect.x + 20, rect.centery), 26, 24, faded=not gun)
        draw_text(screen, f"+{spec.reserve}", 20, (rect.x + 38, rect.centery), BONE if gun else DIM, "midleft")
        self._price(screen, deal, (rect.right - 8, rect.centery), "midright")

    def _throwable_card(self, screen: pygame.Surface, offer: Offer, rect: pygame.Rect, deal: Quote) -> None:
        thing = throwables.THROWABLES[offer.index]
        have = self.world.player.throwables.get(thing.key, 0)
        self._picture(screen, thing.key, (rect.x + 24, rect.centery), 38, 44)
        draw_text(screen, thing.short, 18, (rect.x + 46, rect.y + 15), BONE, "midleft")
        draw_text(screen, f"x{have}", 22, (rect.x + 46, rect.y + 38), SICK if have else DIM, "midleft")
        self._price(screen, deal, (rect.right - 8, rect.y + 38), "midright")

    def _gear_card(self, screen: pygame.Surface, offer: Offer, rect: pygame.Rect, deal: Quote) -> None:
        key, player = throwables.THROWABLES[offer.index].key, self.world.player
        slowing = throwables.slowing(player, key)
        level = player.levels.get("wire_slow", 0) if slowing else throwables.stars(player, key)
        draw_stars(screen, rect.x + 10, rect.centery, level, 5)
        self._price(screen, deal, (rect.right - 8, rect.centery), "midright")

    def _item_card(self, screen: pygame.Surface, offer: Offer, rect: pygame.Rect, deal: Quote) -> None:
        item = items.ITEMS[offer.index]
        self._picture(screen, item.key, (rect.x + 22, rect.centery), 38, 46)
        x = rect.x + 44
        draw_text(screen, item.name, 18, (x, rect.y + 14), BONE, "midleft")
        if item.upgrade:
            level = self.world.player.levels.get(item.key, 0)
            if item.key in STARRED:
                draw_stars(screen, x + 6, rect.y + 34, level, 6)
            else:
                for i in range(len(item.costs)):
                    pygame.draw.rect(screen, SICK if i < level else (86, 78, 60), (x + i * 18, rect.y + 31, 13, 6))
        self._price(screen, deal, (x, rect.y + 54), "midleft")

    def _detail(self, screen: pygame.Surface, mouse: tuple, now: int) -> None:
        offer, deal = self.selected, quote(self.world, self.selected)
        plate(screen, PANEL_RECT, PANEL, EDGE, 2, 16)
        x, width = PANEL_RECT.x + 24, PANEL_RECT.width - 48
        player = self.world.player

        if offer.kind == "item":
            item = items.ITEMS[offer.index]
            name, picture, note = item.name, item.key, item.note
        elif offer.kind in ("throwable", "gear"):
            thing = throwables.THROWABLES[offer.index]
            name, picture = thing.name, thing.key
            note = f"{thing.note} You own {self.world.owned_count(thing.key)} of " \
                   f"{throwables.capacity(player, thing.key)}."
            if offer.kind == "gear":
                note = throwables.UPGRADE_NOTES[thing.key]
        else:
            spec = WEAPONS[offer.index]
            gun = self.world.gun_of(spec.name)
            name, picture = spec.name, spec.key
            note = GUN_NOTES[spec.key]
            if spec.key in CRITS:
                chance, times = CRITS[spec.key]
                note += f" {chance:.0%} crit x{times:g}."
            if offer.kind == "ammo":
                name, picture, note = f"{spec.name} ammo", "ammo", f"A pack of {spec.reserve} rounds. No carry limit."

        draw_text(screen, name, 30, (PANEL_RECT.centerx, PANEL_RECT.y + 34), face="title")
        self._picture(screen, picture, (PANEL_RECT.centerx, PANEL_RECT.y + 134), 310, 140)
        for i, line in enumerate(wrap(note, width, 24)):
            draw_text(screen, line, 24, (PANEL_RECT.centerx, PANEL_RECT.y + 232 + i * 26), DIM)

        y = PANEL_RECT.y + 300
        if offer.kind == "gun":
            stars, drum = gun.stars if gun else 1, player.levels.get("magazine", 0)
            held = probe(spec, stars, drum)
            after = probe(spec, min(config.TOP_STARS, stars + 1), drum) if gun else held
            hit, better = hit_shown(held), hit_shown(after)
            flame = spec.style == "flame"
            rows = (
                ("Damage/s" if flame else "Damage", min(1.0, hit / MAX_DAMAGE), min(1.0, better / MAX_DAMAGE),
                 f"{hit:.0f}" + (f" > {better:.0f}" if better > hit else "")),
                ("Fire rate", 1 if flame else min(1.0, 60 / held.interval / MAX_RPM), 0,
                 "stream" if flame else f"{60 / held.interval:.0f} rpm"),
                ("Fuel" if flame else "Magazine", min(1.0, held.mag / 30), 0,
                 "belt" if held.beltfed else f"{held.mag}"),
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
            for i, line in enumerate(wrap(f"5 stars: {PERKS[spec.key]}", width, 21)):
                draw_text(screen, line, 21, (PANEL_RECT.centerx, PANEL_RECT.y + 432 + i * 22),
                          AMBER if held.maxed else DIM)
        elif offer.kind in ("throwable", "gear"):
            key = throwables.THROWABLES[offer.index].key
            sets = [("Damage" if key != "barricade" else "Strength", throwables.stars(player, key))]
            if key == "wire":
                sets.append(("Slow", player.levels.get("wire_slow", 0)))
            for label, level in sets:
                draw_text(screen, label, 23, (x, y + 40), DIM, "midleft")
                draw_stars(screen, x + 100, y + 40, level, 9)
                y += 32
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
