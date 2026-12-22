from collections.abc import Callable

import pygame

import config
from engine.scene_manager import Scene
from maps.map_loader import Cell, GameMap
from ui.widgets import draw_text

SIDEBAR = (30, 36, 44)


class PlayScene(Scene):
    def __init__(self, back: Callable[[], Scene]) -> None:
        self.back = back
        self.map = GameMap("level1.tmx")
        self.hover: Cell | None = None
        self.show_path = False
        size = (self.map.tile, self.map.tile)
        self.cursors = {}
        for allowed, color in ((True, (120, 255, 120)), (False, (255, 90, 90))):
            cursor = pygame.Surface(size, pygame.SRCALPHA)
            cursor.fill((*color, 70))
            pygame.draw.rect(cursor, color, cursor.get_rect(), 3)
            self.cursors[allowed] = cursor

    def handle(self, event: pygame.event.Event) -> None:
        if event.type == pygame.MOUSEMOTION:
            self.hover = self.map.cell_at(event.pos)
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.next = self.back()
            elif event.key == pygame.K_d:
                self.show_path = not self.show_path

    def draw(self, screen: pygame.Surface) -> None:
        screen.fill(SIDEBAR)
        screen.blit(self.map.background, (0, 0))
        if self.show_path:
            pygame.draw.lines(screen, (255, 230, 80), False, self.map.waypoints, 3)
        if self.hover:
            x, y = self.hover
            screen.blit(self.cursors[self.hover in self.map.buildable], (x * self.map.tile, y * self.map.tile))
        # Sidebar is drawn last so enemies leaving the map pass under it.
        left = self.map.background.get_width()
        screen.fill(SIDEBAR, (left, 0, config.WIDTH - left, config.HEIGHT))
        middle = (left + config.WIDTH) // 2
        draw_text(screen, "Towers: Phase 3", 30, (middle, 40))
        draw_text(screen, "D: show path", 26, (middle, config.HEIGHT - 70))
        draw_text(screen, "Esc: back", 26, (middle, config.HEIGHT - 40))
