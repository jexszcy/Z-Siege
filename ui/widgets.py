import pygame

from engine import asset_manager as assets


def draw_text(screen: pygame.Surface, message: str, size: int, center: tuple[int, int]) -> None:
    surface = assets.font(size).render(message, True, (235, 235, 225))
    screen.blit(surface, surface.get_rect(center=center))
