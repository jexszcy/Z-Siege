"""Draw the world. Reads state only."""

import math
import random
from functools import cache, lru_cache

import pygame
from pygame import Vector2

import config
from engine import asset_manager as assets
from engine.animation import frame_index
from entities.zombie import KINDS, Zombie
from systems import throwables, waves
from systems.barricades import Barricade
from systems.weapons import WEAPONS
from systems.world import World, heading
from ui.ambient import Ambient
from ui.camera import Camera
from ui.hud import RAGE_COLOURS
from ui.quest_view import draw_quest
from ui.widgets import AMBER, BLOOD as RED, BONE, INK, SICK as GREEN, draw_bar, draw_text

GUN_ROWS = {spec.key: row for row, spec in enumerate(WEAPONS)}
ANGLE_STEP = 8  # degrees; limits the rotation cache
WALK, ATTACK, DEATH, SPECIAL = range(4)  # zombie sheet rows; special is flying, summoning or rising
FRAMES = 12  # per row
STANDING = 4  # the walk frame with the feet passing, for standing still
HAMMER_FPS = 16  # the hammer lands on frame 6
ZOOM = config.ZOOM


def blit_turned(screen: pygame.Surface, sheet: str, size: int, row: int, col: int, angle: float,
                pos: Vector2, alpha: int = 255) -> None:
    degrees = round(math.degrees(angle) / ANGLE_STEP) * ANGLE_STEP % 360
    image, left, top = assets.rotated(sheet, size, row, col, degrees)
    if alpha < 255:
        image = image.copy()
        image.set_alpha(alpha)
    screen.blit(image, (round(pos.x) + left, round(pos.y) + top))


def zombie_art(theme: str, kind: str) -> tuple[str, int]:
    """Sheet and cell size. Every location has its own dead; the bosses look the same everywhere."""
    if kind.startswith("boss_"):
        theme = "bosses"
    return f"sprites/{theme}/zombie_{kind}.png", assets.meta("sprites/zombies.json")[theme][kind]


def walk_rate(speed: float) -> float:
    """Frames a second: a full two step cycle takes longer the slower it is."""
    return 6 + speed / 14


def zombie_frame(zombie: Zombie) -> tuple[int, int]:
    """(sheet row, column). Attack frames are timed so the blow lands with the damage."""
    kind = zombie.kind
    if zombie.airborne:  # a flyer beats its wings; a leaping boss has none to beat
        return SPECIAL if kind.name.endswith("flyer") else WALK, frame_index(zombie.anim, 14, FRAMES)
    for left, total in ((zombie.rising, config.RISE_TIME), (zombie.cast, config.CAST_TIME)):
        if left > 0:
            return SPECIAL, min(FRAMES - 1, int((1 - left / total) * FRAMES))
    if zombie.charge == "windup":
        return ATTACK, max(0, min(3, int((1 - zombie.charge_timer / config.CHARGE_WINDUP) * 4)))
    if zombie.attacking:
        return ATTACK, (int(zombie.swing * FRAMES) + 7) % FRAMES  # swing wraps as it hits: frame 7 is the blow
    if kind.shoot_range and zombie.bite > kind.interval / zombie.haste - 0.5:  # the thrust that threw a bolt
        return ATTACK, min(FRAMES - 1, 6 + int((kind.interval / zombie.haste - zombie.bite) * FRAMES))
    return WALK, frame_index(zombie.anim, walk_rate(zombie.speed), FRAMES)


@cache
def _shadow(radius: int) -> pygame.Surface:
    surface = pygame.Surface((radius * 3, radius * 3), pygame.SRCALPHA)
    pygame.draw.ellipse(surface, (0, 0, 0, 80), (radius * 0.4, radius * 0.6, radius * 2.2, radius * 2.0))
    return surface


@cache
def _glow(radius: int) -> pygame.Surface:
    """Soft warm light, meant to be added onto the scene."""
    surface = pygame.Surface((radius * 2, radius * 2))
    for r in range(radius, 0, -3):
        k = (1 - r / radius) ** 1.5
        pygame.draw.circle(surface, (int(150 * k), int(100 * k), int(35 * k)), (radius, radius), r)
    return surface


GLOWS = {"med": (70, 255, 130), "ammo": (255, 205, 60)}  # what lies on the ground shines in its own colour
PULSE = 8  # sizes a glow breathes through


@cache
def _beacon(kind: str, step: int) -> pygame.Surface:
    """A halo to add onto the ground under a drop, with a bright rim."""
    radius = 34 + step * 2
    surface = pygame.Surface((radius * 2, radius * 2))
    color = GLOWS[kind]
    for r in range(radius, 0, -3):
        k = 0.75 * (1 - r / radius) ** 0.8
        pygame.draw.circle(surface, [int(c * k) for c in color], (radius, radius), r)
    pygame.draw.circle(surface, [c * 3 // 5 for c in color], (radius, radius), radius - 9, 3)
    return surface


@cache
def _drop(kind: str) -> pygame.Surface:
    """The supply's picture with a light outline, so it reads on any floor."""
    picture = assets.icon("ammo" if kind == "ammo" else "medkit", 50, 44)
    rim = pygame.mask.from_surface(picture).to_surface(setcolor=(255, 255, 240, 255), unsetcolor=(0, 0, 0, 0))
    surface = pygame.Surface((picture.get_width() + 6, picture.get_height() + 6), pygame.SRCALPHA)
    for offset in ((0, 3), (6, 3), (3, 0), (3, 6), (1, 1), (5, 1), (1, 5), (5, 5)):
        surface.blit(rim, offset)
    surface.blit(picture, (3, 3))
    return surface


@cache
def _aura(radius: int, rage: int) -> pygame.Surface:
    """Coloured light under an enraged zombie, meant to be added onto the scene."""
    surface = pygame.Surface((radius * 4, radius * 4))
    colour = RAGE_COLOURS[rage]
    for r in range(radius * 2, 0, -3):
        k = min(1.0, (1 - r / (radius * 2)) * 1.5) * 0.55
        pygame.draw.circle(surface, [int(c * k) for c in colour], (radius * 2, radius * 2), r)
    return surface


@lru_cache(maxsize=1)
def ambient(game_map) -> Ambient:
    return Ambient(game_map)


def player_art(survivor: str, gun: str) -> tuple[str, int]:
    """Sheet and cell size: a gun key, or "repair". A survivor without repair art keeps the gun in hand."""
    return f"sprites/player_{survivor}_{gun}.png", assets.meta("sprites/player.json")["cell"][f"{survivor}_{gun}"]


def preload(theme: str, survivor: str) -> None:
    """Load sheets before the fight so the first zombie of a kind does not stall a frame."""
    for kind in KINDS:
        assets.sheet(*zombie_art(theme, kind))
    assets.sheet(*player_art(survivor, WEAPONS[0].key))
    for i in range(4):
        assets.image(f"sprites/plank_{i}.png")


def draw_world(screen: pygame.Surface, world: World, camera: Camera) -> None:
    theme = world.map.theme
    corner = -camera.to_screen(Vector2())
    world.map.draw(screen, (round(corner.x), round(corner.y)))

    scenery = ambient(world.map)
    scenery.draw(screen, camera, scenery.ground)

    for effect in world.effects:
        if effect.kind == "corpse" and camera.sees(effect.pos):
            sheet, cell = zombie_art(theme, effect.data)
            fade = min(255, int((effect.life - effect.age) / 2 * 255))
            blit_turned(screen, sheet, cell, DEATH, frame_index(effect.age, 14, FRAMES, loop=False),
                        effect.angle, camera.to_screen(effect.pos), fade)

    for casing in world.casings:
        tip = Vector2(5 * ZOOM, 0).rotate(casing.angle)
        pos = camera.to_screen(casing.pos)
        pygame.draw.line(screen, (230, 184, 74), pos - tip / 2, pos + tip / 2, 4)

    for index, barricade in enumerate(world.barricades):
        if camera.sees(Vector2(barricade.rect.center), 160):
            _draw_barricade(screen, barricade, index, camera,
                            any(p.repairing is barricade for p in world.standing()), world.time)

    _draw_pools(screen, world, camera)
    _draw_pickups(screen, world, camera)
    _draw_grounded(screen, world, camera)
    if world.quest:
        sheet, cell = zombie_art(theme, "walker")
        draw_quest(screen, world, camera, assets.sheet(sheet, cell)[0])
    for zombie in world.zombies:
        if zombie.charge == "windup":
            _draw_charge_warning(screen, zombie, camera)
        if zombie.slam > 0:
            _draw_slam_warning(screen, camera.to_screen(zombie.pos), world._slam_radius(zombie) * ZOOM)
    # Flyers last, so they pass over everyone else.
    for zombie in sorted(world.zombies, key=lambda z: z.airborne):
        if camera.sees(zombie.pos, 120):
            _draw_zombie(screen, theme, zombie, camera, 0 if world.quest else min(3, waves.rage(world.wave)))

    viewer = world.player
    for player in world.standing() or [viewer]:
        world.player = player
        _draw_player(screen, world, camera)
    world.player = viewer
    for friend in world.companions:
        if camera.sees(friend.pos, 80):
            _draw_companion(screen, world, camera, friend)
    _draw_airborne(screen, world, camera)

    for bolt in world.bolts:
        pos = camera.to_screen(bolt.pos)
        screen.blit(_glow(30), _glow(30).get_rect(center=pos), special_flags=pygame.BLEND_ADD)
        tail = bolt.velocity.normalize() * 22
        pygame.draw.line(screen, (120, 40, 170), pos - tail, pos, 7)
        pygame.draw.circle(screen, (190, 90, 255), pos, 9)
        pygame.draw.circle(screen, (240, 220, 255), pos, 4)

    for bullet in world.bullets:
        if bullet.spec.style == "flame":
            if bullet.travelled > 40:  # it leaves the nozzle, not the man's chest
                size = (7 + 30 * bullet.travelled / bullet.spec.reach) * ZOOM
                pos, back = camera.to_screen(bullet.pos), bullet.velocity.normalize() * 11 * ZOOM
                if bullet.travelled > 60:  # fill the gap to the puff behind
                    _flame(screen, pos - back, size * 0.75)
                _flame(screen, pos, size)
        elif bullet.spec.style == "rocket":
            _draw_rocket(screen, camera.to_screen(bullet.pos), bullet.velocity.normalize())
        elif bullet.travelled > 16:
            tail = bullet.velocity.normalize() * min(70.0, bullet.travelled - 8) * ZOOM
            head = camera.to_screen(bullet.pos)
            pygame.draw.line(screen, (255, 150, 40), head - tail, head, 6)
            pygame.draw.line(screen, (255, 250, 200), head - tail * 0.6, head, 3)

    for effect in world.effects:
        pos = camera.to_screen(effect.pos)
        if effect.kind == "blood":
            for spread in (-0.6, -0.2, 0.15, 0.5):
                end = pos + heading(effect.angle + spread) * (10 + effect.age * 130) * ZOOM
                pygame.draw.circle(screen, (140, 14, 20), end, 6)
        elif effect.kind == "spark":
            for i in range(6):
                pygame.draw.line(screen, (255, 210, 110), pos + heading(i) * 4,
                                 pos + heading(i) * (8 + effect.age * 60) * ZOOM, 3)
        elif effect.kind == "splinter":
            for spread in (-0.9, -0.3, 0.4, 1.0):
                begin = pos + heading(effect.angle + math.pi + spread) * (6 + effect.age * 80) * ZOOM
                pygame.draw.line(screen, (170, 122, 70), begin, begin + heading(spread * 3) * 12, 4)
        elif effect.kind == "text":
            draw_text(screen, effect.data, 30, (pos.x, pos.y - 30 - effect.age * 34), AMBER)
        elif effect.kind == "slam":
            fade = 1 - effect.age / effect.life
            radius = float(effect.data) * ZOOM * (0.4 + 0.6 * effect.age / effect.life)
            pygame.draw.circle(screen, (214, 190, 150), pos, radius, max(2, int(18 * fade)))
        elif effect.kind == "summon":
            fade = 1 - effect.age / effect.life
            pygame.draw.circle(screen, (176, 90, 255), pos, (10 + effect.age * 70) * ZOOM, max(1, int(6 * fade)))
        elif effect.kind == "damage":
            crit = bool(effect.size)
            text, size = (effect.data + "!", 34) if crit else (effect.data, 24)
            x, y = pos.x, pos.y - 34 - effect.age * 40
            draw_text(screen, text, size, (x + 2, y + 2), INK)
            draw_text(screen, text, size, (x, y), AMBER if crit else BONE)
        elif effect.kind == "tracer":
            end = pos + heading(effect.angle) * effect.size * ZOOM
            pygame.draw.line(screen, (255, 150, 40), pos, end, 6)
            pygame.draw.line(screen, (255, 250, 200), pos, end, 2)
        elif effect.kind == "blast":
            fire = effect.data == "fire"
            radius = ((effect.size or (130 if fire else 95)) * effect.age / effect.life + 8) * ZOOM
            if fire:
                screen.blit(_glow(135), _glow(135).get_rect(center=pos), special_flags=pygame.BLEND_ADD)
                for i in range(9):
                    _flame(screen, pos + heading(i * 0.7) * radius * 0.6, 26 * (1 - effect.age / effect.life) * ZOOM)
            hot = fire or effect.data == "pop"  # else a bloater's green
            pygame.draw.circle(screen, (255, 160, 50) if hot else (200, 230, 80), pos, radius, 8)
            pygame.draw.circle(screen, (255, 235, 170) if hot else (240, 250, 170), pos, radius * 0.5, 4)


    scenery.draw(screen, camera, scenery.air)

@lru_cache(maxsize=128)
def _tongue(radius: int, variant: int) -> pygame.Surface:
    """A ragged lick of fire: scattered see-through blobs, hotter toward the middle."""
    rng = random.Random(variant)
    surface = pygame.Surface((radius * 3, radius * 3), pygame.SRCALPHA)
    for count, spread, size, color in ((7, 0.75, 0.55, (214, 62, 18, 120)), (6, 0.45, 0.45, (255, 140, 28, 170)),
                                       (3, 0.2, 0.3, (255, 226, 120, 220))):
        for _ in range(count):
            blob = pygame.Surface((radius * 3, radius * 3), pygame.SRCALPHA)
            offset = Vector2(rng.uniform(0, radius * spread), 0).rotate(rng.uniform(0, 360))
            pygame.draw.circle(blob, color, Vector2(radius * 1.5) + offset, radius * size * rng.uniform(0.7, 1.2))
            surface.blit(blob, (0, 0))
    return surface


def _flame(screen: pygame.Surface, pos: Vector2, size: float) -> None:
    radius = max(3, int(size) // 3 * 3)  # steps of 3 keep the cache small
    screen.blit(_glow(radius * 2), _glow(radius * 2).get_rect(center=pos), special_flags=pygame.BLEND_ADD)
    tongue = _tongue(radius, random.randrange(4))  # a new shape each frame makes it flicker
    screen.blit(tongue, tongue.get_rect(center=pos))


def _draw_rocket(screen: pygame.Surface, pos: Vector2, forward: Vector2) -> None:
    side = Vector2(-forward.y, forward.x)
    _flame(screen, pos - forward * 30, 12)
    pygame.draw.line(screen, (58, 74, 44), pos - forward * 22, pos + forward * 6, 9)
    pygame.draw.polygon(screen, (120, 140, 80), [pos + forward * 22, pos + forward * 4 + side * 8,
                                                 pos + forward * 4 - side * 8])


def _aim_line(screen: pygame.Surface, world: World, camera: Camera, muzzle: float) -> None:
    """The sniper's laser: from the barrel to the first wall, straight through any zombie."""
    player = world.player
    forward = heading(player.angle)
    start = player.pos + forward * (muzzle / ZOOM)
    end = player.pos + forward * 1000
    wall = world.wall_fraction(start, end)
    if wall is not None:
        end = start.lerp(end, wall)
    a, b = camera.to_screen(start), camera.to_screen(end)
    pygame.draw.line(screen, (150, 24, 18), a, b, 3)
    pygame.draw.line(screen, (255, 92, 70), a, b, 1)
    pygame.draw.circle(screen, (255, 110, 90), b, 4)


def _draw_zombie(screen: pygame.Surface, theme: str, zombie: Zombie, camera: Camera, rage: int) -> None:
    row, col = zombie_frame(zombie)
    pos = camera.to_screen(zombie.pos)
    radius = int(zombie.kind.radius * ZOOM)
    angle = zombie.angle
    if zombie.raged:
        aura = _aura(radius, 2)
        screen.blit(aura, aura.get_rect(center=pos), special_flags=pygame.BLEND_ADD)
    if zombie.airborne:  # the shadow stays on the ground while the body rides above it, rising and banking
        screen.blit(_shadow(radius * 2 // 3), _shadow(radius * 2 // 3).get_rect(center=(pos.x, pos.y + 22)))
        pos = pos - Vector2(0, 36 + math.sin(zombie.anim * 3 + zombie.uid) * 7)
        angle += math.sin(zombie.anim * 1.7 + zombie.uid) * 0.22
    else:
        screen.blit(_shadow(radius), _shadow(radius).get_rect(center=pos))
        if rage:
            aura = _aura(radius, rage)
            screen.blit(aura, aura.get_rect(center=pos), special_flags=pygame.BLEND_ADD)
    if zombie.lunge > config.LUNGE_TIME:  # the crouch: it flashes before it dashes
        screen.blit(_glow(radius * 2), _glow(radius * 2).get_rect(center=pos), special_flags=pygame.BLEND_ADD)
    sheet, cell = zombie_art(theme, zombie.kind.name)
    if row >= len(assets.sheet(sheet, cell)):  # no special row for this one
        row = WALK
    jolt = Vector2(random.uniform(-3, 3), random.uniform(-3, 3)) if zombie.charge == "windup" else Vector2()
    blit_turned(screen, sheet, cell, row, col, angle, pos + jolt)
    if zombie.burn > 0:
        _flame(screen, pos + Vector2(random.uniform(-8, 8), random.uniform(-10, 4)), radius * 0.5)
    if zombie.charge == "recover":
        for i in range(3):  # seeing stars: free hits
            turn = pygame.time.get_ticks() / 180 + i * math.tau / 3
            pygame.draw.circle(screen, AMBER, pos + Vector2(math.cos(turn) * 18, math.sin(turn) * 7 - radius), 4)
    if zombie.hp < zombie.max_hp and not zombie.boss:  # a boss has its bar at the top of the screen
        draw_bar(screen, (pos.x - radius, pos.y - radius - 26, radius * 2, 5), zombie.hp / zombie.max_hp, RED)


def _draw_charge_warning(screen: pygame.Surface, zombie: Zombie, camera: Camera) -> None:
    """A red lane showing where the tanker is about to run."""
    start = camera.to_screen(zombie.pos)
    end = start + zombie.charge_dir * zombie.charge_left * ZOOM
    side = Vector2(-zombie.charge_dir.y, zombie.charge_dir.x) * zombie.kind.radius * ZOOM
    corners = [start + side, end + side, end - side, start - side]
    blink = pygame.time.get_ticks() // 90 % 2
    pygame.draw.polygon(screen, (255, 90, 60) if blink else (170, 40, 30), corners, 3)
    pygame.draw.line(screen, (255, 90, 60), start, end, 2)


def _draw_slam_warning(screen: pygame.Surface, pos: Vector2, radius: float) -> None:
    """The ground a boss is about to hit: get out of the ring."""
    blink = pygame.time.get_ticks() // 90 % 2
    pygame.draw.circle(screen, (255, 90, 60) if blink else (170, 40, 30), pos, radius, 4)


def _draw_pools(screen: pygame.Surface, world: World, camera: Camera) -> None:
    for number, pool in enumerate(world.pools):
        if not camera.sees(pool.pos, pool.radius):
            continue
        pos, radius = camera.to_screen(pool.pos), pool.radius * ZOOM
        if pool.delay > 0:
            _draw_slam_warning(screen, pos, radius)
        elif pool.kind == "toxic":
            screen.blit(_puddle(int(radius)), _puddle(int(radius)).get_rect(center=pos))
        else:
            dying = min(1.0, pool.life / 2)
            spread = random.Random(number)  # the same spots every frame
            for _ in range(14 if pool.radius > 60 else 5):  # embers are small and many
                at = pos + Vector2(radius * spread.random() ** 0.5 * 0.85, 0).rotate(spread.uniform(0, 360))
                _flame(screen, at, spread.uniform(12, 26) * dying)


@cache
def _puddle(radius: int) -> pygame.Surface:
    surface = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
    pygame.draw.circle(surface, (90, 170, 20, 90), (radius, radius), radius)
    pygame.draw.circle(surface, (170, 230, 60, 170), (radius, radius), radius, 5)
    return surface


def _draw_grounded(screen: pygame.Surface, world: World, camera: Camera) -> None:
    """Mines, and grenades that have come down and are counting."""
    ticks = pygame.time.get_ticks()
    for item in world.thrown:
        if item.flight and item.age < item.flight or not camera.sees(item.pos, 80):
            continue
        pos = camera.to_screen(item.pos)
        if item.kind == "wire":
            reach = throwables.BY_KEY["wire"].radius * ZOOM
            picture = assets.icon("wire", int(reach * 2), int(reach * 2))
            screen.blit(picture, picture.get_rect(center=pos))
            if item.wear:  # how much of the roll is left
                left = 1 - item.wear / throwables.wire_life(item.owner)
                draw_bar(screen, (pos.x - 20, pos.y + reach * 0.6, 40, 4), left, AMBER)
            continue
        name = "frag" if item.kind == "bomblet" else item.kind
        size = 22 if item.kind == "bomblet" else 36
        picture = assets.icon(name, size, size)
        if item.kind == "mine" and item.age < 0:  # a ghost of the one on its way back
            picture = picture.copy()
            picture.set_alpha(70)
        screen.blit(picture, picture.get_rect(center=pos))
        if item.kind == "mine":
            if item.age >= throwables.ARM_TIME and ticks // 300 % 2:
                pygame.draw.circle(screen, (255, 60, 40), pos, 4)
        elif ticks // (60 if item.fuse - item.age < 1 else 180) % 2:  # faster just before it goes
            pygame.draw.circle(screen, (255, 90, 60), pos, size * 0.7, 2)


def _draw_airborne(screen: pygame.Surface, world: World, camera: Camera) -> None:
    for item in world.thrown:
        if not item.flight or item.age >= item.flight or not camera.sees(item.pos):
            continue
        pos = camera.to_screen(item.pos)
        screen.blit(_shadow(9), _shadow(9).get_rect(center=pos))
        height = math.sin(math.pi * item.age / item.flight)
        picture = assets.icon("frag" if item.kind == "bomblet" else item.kind, 34, 34)
        turned = pygame.transform.rotozoom(picture, -item.age * 620, 0.65 + 0.5 * height)
        screen.blit(turned, turned.get_rect(center=(pos.x, pos.y - 46 * height)))


def _draw_pickups(screen: pygame.Surface, world: World, camera: Camera) -> None:
    ticks = pygame.time.get_ticks()
    for pickup in world.pickups:
        if not camera.sees(pickup.pos) or (pickup.life < 5 and ticks // 150 % 2):
            continue  # blinks before it is gone
        pos = camera.to_screen(pickup.pos)
        halo = _beacon(pickup.kind, round((math.sin(ticks / 260) + 1) * (PULSE - 1) / 2))
        screen.blit(halo, halo.get_rect(center=pos), special_flags=pygame.BLEND_ADD)
        picture = _drop(pickup.kind)
        screen.blit(picture, picture.get_rect(center=(pos.x, pos.y - 6 + math.sin(ticks / 220) * 5)))


def _draw_companion(screen: pygame.Surface, world: World, camera: Camera, friend) -> None:
    gun, survivor = friend.gun, friend.character.key
    if gun.reloading:
        row, col = 1, min(FRAMES - 1, int((1 - gun.reload_left / gun.reload_total) * FRAMES))
    else:
        row, col = 0, frame_index(friend.walk_time, 14, FRAMES) if friend.walk_time else STANDING
    pos = camera.to_screen(friend.pos)
    screen.blit(_shadow(23), _shadow(23).get_rect(center=pos))
    blit_turned(screen, *player_art(survivor, gun.spec.key), row, col, friend.angle, pos)
    number = [c for c in world.companions if c.owner is friend.owner].index(friend) + 1
    draw_text(screen, f"#{number}", 22, (pos.x, pos.y - 46), GREEN)
    if friend.flash > 0 and gun.spec.style != "flame":
        reach = assets.meta("sprites/player.json")["muzzle"][survivor][GUN_ROWS[gun.spec.key]]
        muzzle = pos + heading(friend.angle) * reach
        screen.blit(_glow(60), _glow(60).get_rect(center=muzzle), special_flags=pygame.BLEND_ADD)
        pygame.draw.circle(screen, (255, 252, 220), muzzle, 6)


def _draw_player(screen: pygame.Surface, world: World, camera: Camera) -> None:
    player = world.player
    gun = player.gun
    survivor = world.character.key
    muzzle_reach = assets.meta("sprites/player.json")["muzzle"][survivor][GUN_ROWS[gun.spec.key]]
    nailing = player.repairing
    # bought back: faint while unseen, and blinking as it wears off
    solid = 255 if not player.ghost else 180 if player.ghost < 1 and pygame.time.get_ticks() // 100 % 2 else 90
    if nailing and f"{survivor}_repair" in assets.meta("sprites/player.json")["cell"]:
        toward = Vector2(nailing.rect.center) - player.pos  # the hammer goes to the planks, wherever the mouse is
        pos = camera.to_screen(player.pos)
        screen.blit(_shadow(23), _shadow(23).get_rect(center=pos))
        blit_turned(screen, *player_art(survivor, "repair"), 0, frame_index(world.time, HAMMER_FPS, FRAMES),
                    math.atan2(toward.y, toward.x), pos, solid)
        return
    if gun.reloading:
        row, col = 1, min(FRAMES - 1, int((1 - gun.reload_left / gun.reload_total) * FRAMES))
    else:
        row, col = 0, frame_index(player.walk_time, 14, FRAMES) if player.walk_time else STANDING

    pos = camera.to_screen(player.pos)
    if gun.spec.aim_line and not gun.reloading:
        _aim_line(screen, world, camera, muzzle_reach)
    screen.blit(_shadow(23), _shadow(23).get_rect(center=pos))
    kick = heading(player.angle) * -(3 + min(5, gun.spec.recoil_push)) * ZOOM * (player.flash / config.FLASH_TIME)
    blit_turned(screen, *player_art(survivor, gun.spec.key), row, col, player.angle, pos + kick, solid)

    if player.flash <= 0 or gun.spec.style == "flame":
        return
    side = heading(player.angle + math.pi / 2)
    muzzle = pos + kick + heading(player.angle) * muzzle_reach + side * gun.side() * ZOOM
    screen.blit(_glow(135), _glow(135).get_rect(center=muzzle), special_flags=pygame.BLEND_ADD)
    length = random.uniform(24, 34) * ZOOM
    for scale, color in ((1.0, (255, 140, 30)), (0.6, (255, 232, 130))):
        forward = heading(player.angle) * length * scale
        pygame.draw.polygon(screen, color, [muzzle + side * 13 * scale, muzzle + forward, muzzle - side * 13 * scale,
                                            muzzle - forward * 0.2])
    pygame.draw.circle(screen, (255, 252, 220), muzzle, 7)


@lru_cache(maxsize=128)
def _plank(index: int, length: int) -> pygame.Surface:
    image = assets.image(f"sprites/plank_{index}.png")
    return pygame.transform.smoothscale(image, (length, image.get_height()))


@lru_cache(maxsize=256)
def _barricade_surface(seed: int, width: int, depth: int, ratio: float, nailing: bool) -> pygame.Surface:
    """Planks drawn horizontally. They come off one at a time and go back on from one end.
    While someone is nailing, the next plank swings into place instead of growing back."""
    rng = random.Random(seed)
    layer = pygame.Surface((width + 80, depth + 60), pygame.SRCALPHA)
    for i in range(config.PLANKS):
        turn = rng.uniform(-5, 5)
        amount = min(1.0, max(0.0, ratio * config.PLANKS - i))
        loose = 1 - amount if nailing and 0 < amount < 1 else 0.0
        plank = pygame.transform.rotate(_plank(i % 4, width + 12), turn + loose * 24)
        home = (layer.get_width() / 2, 36 + i * (depth - 12) / (config.PLANKS - 1))
        place = plank.get_rect(center=(home[0] + loose * width * 0.2, home[1] - loose * 26))
        if amount >= 1 or loose:
            layer.blit(plank, place)
            continue
        # Splintered stubs stay nailed to the frame.
        for x in (0, plank.get_width() - 21):
            layer.blit(plank, (place.x + x, place.y), (x, 0, 21, plank.get_height()))
        if amount > 0:
            layer.blit(plank, place.topleft, (0, 0, int(plank.get_width() * amount), plank.get_height()))
    return layer


def _screen_rect(rect: pygame.Rect, camera: Camera) -> pygame.Rect:
    return pygame.Rect(camera.to_screen(Vector2(rect.topleft)), (round(rect.w * ZOOM), round(rect.h * ZOOM)))


def _draw_barricade(screen: pygame.Surface, barricade: Barricade, index: int, camera: Camera,
                    repairing: bool, time: float) -> None:
    rect = _screen_rect(barricade.rect, camera)
    ratio = barricade.hp / barricade.max_hp
    layer = _barricade_surface(index, max(rect.size), min(rect.size), round(ratio, 2), repairing)
    upright = rect.width < rect.height
    if upright:
        layer = pygame.transform.rotate(layer, 90)
    screen.blit(layer, layer.get_rect(center=rect.center))
    if repairing and frame_index(time, HAMMER_FPS, FRAMES) in (6, 7):  # the hammer lands: chips fly off a nail
        along = Vector2(0, 1) if upright else Vector2(1, 0)
        nail = Vector2(rect.center) + along * max(rect.size) * 0.4 * (-1 if int(time * HAMMER_FPS / FRAMES) % 2 else 1)
        for i in range(5):
            away = heading(i * 1.3 + time)
            pygame.draw.line(screen, (255, 222, 150), nail + away * 5, nail + away * 15, 3)
    if ratio < 1:
        draw_bar(screen, (rect.centerx - 40, rect.top - 14, 80, 8), ratio, GREEN if repairing else RED)


def draw_prompt(screen: pygame.Surface, world: World, camera: Camera) -> None:
    mine = world.barricade_near()
    loose = world.wire_near() or world.mine_near()
    if loose or mine:
        under = camera.on_screen(world.player.pos) + Vector2(0, 104)
        note = f"Q: pick up {throwables.BY_KEY[loose.kind].name.lower()}" if loose else "Q: take the barricade back" \
            if mine.hp >= mine.max_hp else "Repair it fully, then Q takes it back"
        draw_text(screen, note, 28, (under.x, under.y))
    target = world.repair_target()
    if target:
        label = "Nailing planks..." if target is world.repairing else "Hold E to repair"
        below = camera.on_screen(world.player.pos) + Vector2(0, 70)
        draw_text(screen, label, 34, (below.x, below.y))
