import pygame

import config
from systems.weapons import WEAPONS
from systems.world import World
from ui.widgets import DIM, GOLD, PANEL, WHITE, draw_text, shade

PANEL_RECT = pygame.Rect(0, 0, 820, 500)
PANEL_RECT.center = (config.WIDTH // 2, config.HEIGHT // 2)
ROW_TOP = PANEL_RECT.top + 90
ROW_HEIGHT = 76


def gun_button(index: int) -> pygame.Rect:
    return pygame.Rect(PANEL_RECT.right - 320, ROW_TOP + index * ROW_HEIGHT + 12, 140, 44)


def ammo_button(index: int) -> pygame.Rect:
    return pygame.Rect(PANEL_RECT.right - 164, ROW_TOP + index * ROW_HEIGHT + 12, 140, 44)


def click(world: World, pos: tuple) -> None:
    for i in range(len(WEAPONS)):
        if gun_button(i).collidepoint(pos):
            world.buy_gun(i)
        elif ammo_button(i).collidepoint(pos):
            world.buy_ammo(i)


def _button(screen: pygame.Surface, rect: pygame.Rect, label: str, enabled: bool) -> None:
    hover = enabled and rect.collidepoint(pygame.mouse.get_pos())
    fill = (96, 134, 80) if hover else (68, 100, 60) if enabled else (48, 52, 60)
    pygame.draw.rect(screen, fill, rect, border_radius=8)
    draw_text(screen, label, 28, rect.center, WHITE if enabled else DIM)


def draw_shop(screen: pygame.Surface, world: World) -> None:
    shade(screen, 150)
    pygame.draw.rect(screen, PANEL, PANEL_RECT, border_radius=12)
    draw_text(screen, "SHOP", 52, (PANEL_RECT.centerx, PANEL_RECT.top + 34))
    draw_text(screen, f"${world.money}", 36, (PANEL_RECT.right - 24, PANEL_RECT.top + 34), GOLD, "midright")
    draw_text(screen, "B / Esc: close", 24, (PANEL_RECT.left + 24, PANEL_RECT.top + 34), DIM, "midleft")

    for i, spec in enumerate(WEAPONS):
        top = ROW_TOP + i * ROW_HEIGHT
        left = PANEL_RECT.left + 24
        damage = f"{spec.damage:g} x{spec.pellets}" if spec.pellets > 1 else f"{spec.damage:g}"
        rate = f"{'auto' if spec.auto else 'semi'} {60 / spec.interval:.0f} rpm"
        draw_text(screen, spec.name, 36, (left, top + 12), WHITE, "topleft")
        draw_text(screen, f"damage {damage}   {rate}   mag {spec.mag}", 24, (left, top + 44), DIM, "topleft")

        gun = world.player.owned(spec.name)
        if gun:
            _button(screen, gun_button(i), "Owned", False)
        else:
            _button(screen, gun_button(i), f"Buy ${spec.price}", world.money >= spec.price)

        if spec.reserve is None:
            continue
        if gun and gun.reserve >= spec.reserve:
            _button(screen, ammo_button(i), "Ammo full", False)
        else:
            _button(screen, ammo_button(i), f"Ammo ${spec.ammo_price}",
                    bool(gun) and world.money >= spec.ammo_price)
