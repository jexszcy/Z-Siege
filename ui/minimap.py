"""The whole map at a glance: walls, cover, barricades, every zombie and the player."""

import pygame
from pygame import Vector2

import config
from systems.quests import SIGHT
from systems.world import World, heading
from ui.widgets import EDGE

SCALE = 4  # pixels per tile, on a map small enough for it
ROOM = (288, 224)  # the most of the screen it takes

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
        cols, rows = world.map.cols, world.map.rows
        self.scale = min(SCALE, ROOM[0] / cols, ROOM[1] / rows)
        size = (round(cols * self.scale), round(rows * self.scale))
        self.rect = pygame.Rect((config.WIDTH - size[0] - 16, 44), size)
        layout = world.map.layout
        tiles = pygame.Surface((cols, rows), pygame.SRCALPHA)  # a pixel a tile, then sized to fit
        tiles.fill((8, 10, 14, 200))
        props = world.map.walls - layout.walls
        for cells, colour in ((layout.interior, (52, 60, 56, 230)), (props, (130, 104, 76, 255)),
                              (layout.walls, (190, 192, 200, 255))):
            for cell in cells:
                tiles.set_at(cell, colour)
        self.base = pygame.transform.scale(tiles, size)
        # In the maze only what someone has walked past is shown.
        self.fog = None
        if world.quest and world.map.theme == "graveyard":
            self.fog = pygame.Surface((cols, rows), pygame.SRCALPHA)
            self.fog.fill((8, 10, 14, 255))
            self._lifted: set = set()
            self._cover = pygame.transform.scale(self.fog, size)

    def point(self, world_pos: Vector2) -> Vector2:
        return Vector2(self.rect.topleft) + Vector2(world_pos) * (self.scale / config.TILE_SIZE)

    def _uncover(self, world: World) -> None:
        fresh = {world.map.cell_of(p.pos) for p in world.standing()} - self._lifted
        for cell in fresh:
            pygame.draw.circle(self.fog, (0, 0, 0, 0), cell, SIGHT)
        if fresh:
            self._lifted |= fresh
            self._cover = pygame.transform.scale(self.fog, self.rect.size)

    def _hidden(self, world: World, pos: Vector2) -> bool:
        return self.fog is not None and self.fog.get_at(world.map.cell_of(pos)).a > 0

    def draw(self, screen: pygame.Surface, world: World) -> None:
        screen.blit(self.base, self.rect)
        if self.fog is not None:
            self._uncover(world)
            screen.blit(self._cover, self.rect)

        blink = pygame.time.get_ticks() % 400 < 200
        size = max(2, round(self.scale))
        for barricade in world.barricades:
            ratio = barricade.hp / barricade.max_hp
            colour = (235, 160, 50) if ratio > 0.5 else (230, 110, 40) if ratio > 0 else (200, 40, 40)
            if barricade.alarm and blink:
                colour = (255, 255, 255)
            for x, y in barricade.cells:
                screen.fill(colour, (self.rect.x + x * self.scale - 1, self.rect.y + y * self.scale - 1,
                                     size + 2, size + 2))

        for friend in world.companions:
            pygame.draw.circle(screen, (150, 198, 80), self.point(friend.pos), 3)

        for pickup in world.pickups:
            here = self.point(pickup.pos)
            colour = (90, 255, 140) if pickup.kind == "med" else (255, 205, 60)
            screen.fill(colour, (here.x - 3, here.y - 3, 6, 6))

        if quest := world.quest:
            for item in quest.items:
                pygame.draw.circle(screen, (255, 214, 90), self.point(item), 3)
            for npc in quest.npcs:
                pygame.draw.circle(screen, (90, 220, 255), self.point(npc.pos), 3)
            if not self._hidden(world, quest.goal) and world.map.theme != "warehouse":
                pygame.draw.rect(screen, (110, 220, 130), pygame.Rect(0, 0, 9, 9).move(self.point(quest.goal) - (4, 4)))

        for zombie in world.zombies:
            if zombie.boss:
                pygame.draw.circle(screen, (255, 40, 40), self.point(zombie.pos), 6)
                pygame.draw.circle(screen, (255, 255, 255), self.point(zombie.pos), 6, 1)
                continue
            if self._hidden(world, zombie.pos):
                continue
            colour, radius = ZOMBIES[zombie.kind.name]
            pygame.draw.circle(screen, colour, self.point(zombie.pos), radius)

        zoom = config.ZOOM / world.player.view
        view = pygame.Rect(0, 0, config.WIDTH / zoom * self.scale / config.TILE_SIZE,
                           config.HEIGHT / zoom * self.scale / config.TILE_SIZE)
        view.center = self.point(world.player.pos)
        pygame.draw.rect(screen, (110, 120, 140), view, 1)

        for mate in world.standing():
            if mate is not world.player:
                pygame.draw.circle(screen, (80, 255, 160), self.point(mate.pos), 4)

        here, angle = self.point(world.player.pos), world.player.angle
        arrow = [here + heading(angle) * 7, here + heading(angle + 2.5) * 5, here + heading(angle - 2.5) * 5]
        pygame.draw.polygon(screen, (80, 200, 255), arrow)
        pygame.draw.polygon(screen, (255, 255, 255), arrow, 1)
        pygame.draw.rect(screen, EDGE, self.rect.inflate(4, 4), 2)
