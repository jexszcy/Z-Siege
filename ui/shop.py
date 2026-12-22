import pygame

import config
from systems import items
from systems.weapons import WEAPONS
from systems.world import World
from ui.widgets import DIM, GOLD, PANEL, WHITE, draw_stars, draw_text, shade

PANEL_RECT = pygame.Rect(20, 30, config.WIDTH - 40, config.HEIGHT - 60)
TOP = PANEL_RECT.top + 74
GUN_ROW, ITEM_ROW = 108, 80
GUN_LEFT, ITEM_LEFT = PANEL_RECT.left + 22, PANEL_RECT.left + 810


def _gun_column(index: int, column: int) -> pygame.Rect:
    return pygame.Rect(GUN_LEFT + 330 + column * 148, TOP + index * GUN_ROW + 28, 138, 44)


def gun_button(index: int) -> pygame.Rect:
    return _gun_column(index, 0)


def upgrade_button(index: int) -> pygame.Rect:
    return _gun_column(index, 1)


def ammo_button(index: int) -> pygame.Rect:
    return _gun_column(index, 2)


def item_button(index: int) -> pygame.Rect:
    return pygame.Rect(PANEL_RECT.right - 150, TOP + index * ITEM_ROW + 14, 128, 44)


def click(world: World, pos: tuple) -> None:
    for i in range(len(WEAPONS)):
        if gun_button(i).collidepoint(pos):
            world.buy_gun(i)
        elif upgrade_button(i).collidepoint(pos):
            world.upgrade_gun(i)
        elif ammo_button(i).collidepoint(pos):
            world.buy_ammo(i)
    for i, item in enumerate(items.ITEMS):
        if item_button(i).collidepoint(pos):
            world.buy_item(item.key)


def _button(screen: pygame.Surface, rect: pygame.Rect, label: str, enabled: bool) -> None:
    hover = enabled and rect.collidepoint(pygame.mouse.get_pos())
    fill = (96, 134, 80) if hover else (68, 100, 60) if enabled else (48, 52, 60)
    pygame.draw.rect(screen, fill, rect, border_radius=8)
    draw_text(screen, label, 26, rect.center, WHITE if enabled else DIM)


def _guns(screen: pygame.Surface, world: World) -> None:
    for i, spec in enumerate(WEAPONS):
        top = TOP + i * GUN_ROW
        gun = world.player.owned(spec.name)
        scale = gun.damage_scale if gun else 1.0
        damage = f"{spec.damage * scale:g}" + (f" x{spec.pellets}" if spec.pellets > 1 else "")
        rate = f"{'auto' if spec.auto else 'semi'} {60 / spec.interval:.0f} rpm"
        draw_text(screen, spec.name, 36, (GUN_LEFT, top + 10), WHITE, "topleft")
        draw_stars(screen, GUN_LEFT, top + 52, gun.stars if gun else 0, 9)
        draw_text(screen, f"damage {damage}   {rate}   mag {spec.mag}", 23, (GUN_LEFT, top + 70), DIM, "topleft")

        if gun:
            _button(screen, gun_button(i), "Owned", False)
            cost = gun.upgrade_price
            label = f"Upgrade ${cost}" if cost else "Max stars"
            _button(screen, upgrade_button(i), label, cost is not None and world.money >= cost)
        else:
            _button(screen, gun_button(i), f"Buy ${spec.price}", world.money >= spec.price)
            _button(screen, upgrade_button(i), "Upgrade", False)

        if spec.reserve is None:
            draw_text(screen, "ammo unlimited", 24, ammo_button(i).center, DIM)
        else:
            _button(screen, ammo_button(i), f"+{spec.reserve} ${spec.ammo_price}",
                    bool(gun) and world.money >= spec.ammo_price)


def _supplies(screen: pygame.Surface, world: World) -> None:
    player = world.player
    for i, item in enumerate(items.ITEMS):
        top = TOP + i * ITEM_ROW
        name = item.name
        if item.upgrade:
            name += f"  {player.levels.get(item.key, 0)}/{len(item.costs)}"
        draw_text(screen, name, 32, (ITEM_LEFT, top + 16), WHITE, "topleft")
        draw_text(screen, item.note, 22, (ITEM_LEFT, top + 46), DIM, "topleft")
        cost = items.price(item, player)
        label = f"${cost}" if cost is not None else "Max" if item.upgrade else "Full"
        _button(screen, item_button(i), label, cost is not None and world.money >= cost)


def draw_shop(screen: pygame.Surface, world: World) -> None:
    shade(screen, 150)
    pygame.draw.rect(screen, PANEL, PANEL_RECT, border_radius=12)
    middle = PANEL_RECT.top + 36
    draw_text(screen, "SHOP", 52, (PANEL_RECT.centerx, middle))
    draw_text(screen, f"${world.money}", 40, (PANEL_RECT.right - 24, middle), GOLD, "midright")
    draw_text(screen, "B / Esc: close", 24, (PANEL_RECT.left + 22, middle), DIM, "midleft")
    pygame.draw.line(screen, (60, 66, 80), (ITEM_LEFT - 20, TOP), (ITEM_LEFT - 20, PANEL_RECT.bottom - 16), 2)
    _guns(screen, world)
    _supplies(screen, world)
