"""The whole map at a glance: walls, cover, barricades, every zombie and the player."""

import pygame
from pygame import Vector2

import config
from systems.world import World, heading
from ui.widgets import EDGE

SCALE = 4  # pixels per tile
COLS, ROWS = config.MAP_SIZE
RECT = pygame.Rect(config.WIDTH - COLS * SCALE - 16, 44, COLS * SCALE, ROWS * SCALE)

ZOMBIES = {  # kind: (colour, dot radius)
    "walker": ((120, 220, 90), 2),
    "runner": ((255, 80, 80), 2),
    "brute": ((200, 100, 255), 4),
    "bloater": ((240, 230, 60), 3),
    "flyer": ((90, 230, 240), 3),
    "splitter": ((255, 140, 200), 3),
    "splitter2": ((255, 140, 200), 2),
    "splitter3": ((255, 140, 200), 2),
    "splitter4": ((255, 140, 200), 1),
    "summoner": ((170, 110, 255), 4),
    "tanker": ((255, 150, 40), 4),
    "skeleton": ((225, 225, 210), 2),
}


class MiniMap:
    def __init__(self, world: World) -> None:
        layout = world.map.layout
        self.base = pygame.Surface(RECT.size, pygame.SRCALPHA)
        self.base.fill((8, 10, 14, 200))
        props = world.map.walls - layout.walls
        for cells, colour in ((layout.interior, (52, 60, 56, 230)), (props, (130, 104, 76, 255)),
                              (layout.walls, (190, 192, 200, 255))):
            for x, y in cells:
                self.base.fill(colour, (x * SCALE, y * SCALE, SCALE, SCALE))

    @staticmethod
    def point(world_pos: Vector2) -> Vector2:
        return Vector2(RECT.topleft) + Vector2(world_pos) * (SCALE / config.TILE_SIZE)

    def draw(self, screen: pygame.Surface, world: World) -> None:
        screen.blit(self.base, RECT)

        blink = pygame.time.get_ticks() % 400 < 200
        for barricade in world.barricades:
            ratio = barricade.hp / config.BARRICADE_HP
            colour = (235, 160, 50) if ratio > 0.5 else (230, 110, 40) if ratio > 0 else (200, 40, 40)
            if barricade.alarm and blink:
                colour = (255, 255, 255)
            for x, y in barricade.cells:
                screen.fill(colour, (RECT.x + x * SCALE - 1, RECT.y + y * SCALE - 1, SCALE + 2, SCALE + 2))

        for pickup in world.pickups:
            here = self.point(pickup.pos)
            screen.fill((255, 255, 255), (here.x - 2, here.y - 2, 4, 4))

        for zombie in world.zombies:
            if zombie.boss:
                pygame.draw.circle(screen, (255, 40, 40), self.point(zombie.pos), 6)
                pygame.draw.circle(screen, (255, 255, 255), self.point(zombie.pos), 6, 1)
                continue
            colour, radius = ZOMBIES[zombie.kind.name]
            pygame.draw.circle(screen, colour, self.point(zombie.pos), radius)

        zoom = config.ZOOM / world.player.view
        view = pygame.Rect(0, 0, config.WIDTH / zoom * SCALE / config.TILE_SIZE,
                           config.HEIGHT / zoom * SCALE / config.TILE_SIZE)
        view.center = self.point(world.player.pos)
        pygame.draw.rect(screen, (110, 120, 140), view, 1)

        for mate in world.standing():
            if mate is not world.player:
                pygame.draw.circle(screen, (80, 255, 160), self.point(mate.pos), 4)

        here, angle = self.point(world.player.pos), world.player.angle
        arrow = [here + heading(angle) * 7, here + heading(angle + 2.5) * 5, here + heading(angle - 2.5) * 5]
        pygame.draw.polygon(screen, (80, 200, 255), arrow)
        pygame.draw.polygon(screen, (255, 255, 255), arrow, 1)
        pygame.draw.rect(screen, EDGE, RECT.inflate(4, 4), 2)
