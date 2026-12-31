import random
import subprocess
import sys
import threading
import time
"""Run: python test_game.py"""

import os
import tempfile
import zipfile
from pathlib import Path

os.environ["ZSIEGE_SAVE"] = str(Path(tempfile.mkdtemp()) / "save.json")  # never the real progress
os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

import pygame
from pygame import Vector2

import config
import version
from engine.animation import frame_index
from entities.zombie import KINDS
from maps.generator import GameMap
from systems.pathfinding import flow_field
from systems import bosses, characters, coop, scores, throwables, updates, waves, zerotier
from systems.profile import Profile, clean_name
from systems.weapons import WEAPONS, Gun
from systems.world import Controls, World
from ui.game_scene import PlayScene
from ui.main_menu import TitleScene
from ui.coop_menu import CoopScene
from ui.coop_scene import CoopPlayScene
from ui.loader import Leaving
from ui.scores_view import ScoresScene
from systems.tasks import Task
from ui.minimap import ZOMBIES, MiniMap
from ui import overlays
from ui.ambient import Ambient
from ui.camera import Camera
from ui.world_view import draw_world
from ui.roster import RosterScene, card as survivor_card
from entities.projectile import Pickup
from ui.shop import BUY_RECT, CLOSE_RECT, OFFERS, Offer, ShopView, quote

DT = 1 / 60
PISTOL, DUALS, DEAGLE, MAGNUM, SMG, SHOTGUN, JACK, RIFLE, SNIPER, FLAMER, RPG = range(11)


def new_world(theme: str = "forest") -> World:
    world = World(GameMap(theme, seed=1), seed=1)
    world.break_left = 1e9  # no automatic waves unless a test asks
    return world


def run(world: World, seconds: float, **controls) -> None:
    for _ in range(round(seconds / DT)):
        world.update(DT, Controls(**controls))


def tick(gun: Gun, seconds: float) -> None:
    for _ in range(round(seconds / DT)):
        gun.update(DT)


def test_pistol() -> None:
    gun = Gun(WEAPONS[PISTOL])
    assert gun.fire(True, True, False)
    assert gun.fire(True, True, False) is None, "cannot beat the cycle time"
    tick(gun, 0.5)
    assert gun.fire(False, True, False) is None, "semi-auto: holding does not fire again"
    while gun.rounds:
        tick(gun, 0.2)
        assert gun.fire(True, True, False)
    assert gun.fire(True, True, False) is None

    assert gun.start_reload() and gun.reload_total == gun.spec.reload_empty
    tick(gun, gun.spec.reload_empty + 0.1)
    assert gun.rounds == 15

    tick(gun, 1)
    gun.fire(True, True, False)
    assert gun.start_reload() and gun.reload_total == gun.spec.reload_tactical < gun.spec.reload_empty
    assert gun.fire(True, True, False) is None, "no firing mid magazine change"
    tick(gun, gun.spec.reload_tactical + 0.1)
    assert gun.rounds == 16, "chambered round plus a full magazine"
    assert not gun.start_reload()

    gun.bloom = 0
    tick(gun, 1)
    gun.fire(True, True, False)
    assert gun.bloom > 0, "recoil widens the spread"
    tick(gun, 1)
    assert gun.bloom == 0, "and it settles"


def test_other_guns() -> None:
    smg = Gun(WEAPONS[SMG])
    shots = 0
    for _ in range(60):  # one second holding the trigger
        smg.update(DT)
        shots += smg.fire(False, True, False) is not None
    assert 13 <= shots <= 14, shots  # 800 rpm

    shotgun = Gun(WEAPONS[SHOTGUN])
    assert len(shotgun.fire(True, True, False)) == 8
    tick(shotgun, 1)
    shotgun.fire(True, True, False)
    shotgun.start_reload()
    tick(shotgun, 0.9)  # past the pump, one shell in, second on the way
    assert shotgun.rounds == 5 and shotgun.reloading, "one shell at a time"
    assert shotgun.fire(True, True, False) and not shotgun.reloading, "firing interrupts loading"


def test_shooting() -> None:
    world = new_world()
    player = world.player
    zombie = world.spawn("walker", player.pos + Vector2(100, 0))
    zombie.pos.update(player.pos + Vector2(100, 0))
    for _ in range(4):
        run(world, DT, aim=zombie.pos, fire_pressed=True, fire_held=True)
        run(world, 0.3, aim=zombie.pos)
    assert not world.zombies and world.kills == 1 and world.money == KINDS["walker"].reward

    # A wall stops the bullet: find one with open floor on both sides.
    walls = world.map.walls
    x, y = next((x, y) for x, y in sorted(world.map.layout.walls) if not {(x - 1, y), (x + 1, y)} & walls)
    player.pos.update(world.map.centre((x + 1, y)))
    hidden = world.spawn("walker", player.pos)
    hidden.pos.update(world.map.centre((x - 1, y)))
    before = hidden.hp
    world.bullets.clear()  # strays from the first part are still in flight
    player.gun.bloom = 0
    player.gun.cooldown = 0
    run(world, DT, aim=hidden.pos, fire_pressed=True)
    for _ in range(30):
        world._update_bullets(DT)
    assert hidden.hp == before and not world.bullets


def test_movement_and_aim() -> None:
    world = new_world()
    start = Vector2(world.player.pos)
    run(world, 0.5, move=Vector2(1, 0), aim=start + Vector2(0, 500))
    assert world.player.pos.x > start.x + 70
    assert 1.2 < world.player.angle < 1.9, "faces the cursor, not the walking direction"
    for direction in (Vector2(1, 1), Vector2(-1, 0), Vector2(0, -1), Vector2(1, 0)):
        for _ in range(600):
            run(world, DT, move=direction)
            assert world.map.cell_of(world.player.pos) not in world.map.walls, "walls hold"
    # The camera can always keep the player centred without leaving the map.
    half = Vector2(config.WIDTH, config.HEIGHT) / config.ZOOM / 2
    run(world, 30, move=Vector2(-1, -1))
    assert world.player.pos.x >= half.x - 1 and world.player.pos.y >= half.y - 1


def test_player_passes_barricades() -> None:
    world = new_world()
    barricade = world.barricades[0]
    assert barricade.intact
    centre = Vector2(barricade.rect.center)
    step = Vector2(0, 1) if barricade.rect.w > barricade.rect.h else Vector2(1, 0)
    world.player.pos.update(centre - step * 60)
    run(world, 0.7, move=step)
    assert (world.player.pos - centre).dot(step) > 30, "walked straight through"
    zombie_pos = centre - step * 60
    for _ in range(60):  # walking pace; move() checks each step's destination
        world.move(zombie_pos, step * 2, 16)
    assert (zombie_pos - centre).dot(step) < 0, "zombies are still held back"


def test_reload_while_repairing() -> None:
    world = new_world()
    barricade = world.barricades[0]
    barricade.hp = 10
    world.player.pos.update(barricade.rect.center)
    gun = world.player.gun
    gun.rounds = 3
    run(world, 0.2, repair=True)
    world.reload()
    assert gun.reloading
    run(world, 2.5, repair=True)
    assert gun.rounds == 16 and barricade.hp > 50


def test_repair() -> None:
    world = new_world()
    barricade = world.barricades[0]
    barricade.hp = 0
    world.player.pos.update(barricade.rect.center)
    run(world, 2, repair=True)
    half = barricade.hp
    assert 35 < half < 45, half
    run(world, 2)
    assert barricade.hp == half, "progress stays when you let go"
    run(world, 1, repair=True)
    assert barricade.hp > half
    ammo = world.player.gun.rounds
    run(world, DT, repair=True, fire_pressed=True)
    assert world.player.gun.rounds == ammo, "cannot shoot while repairing"


def test_zombies_reach_player() -> None:
    """On several random maps per location, every kind must be able to break in from outside."""
    for theme, name in ((t, k) for t in config.THEMES for k, kind in KINDS.items() if kind.weight):
        world = new_world(theme)
        for spawn in world.rng.sample(world.map.spawns, 4):
            world.spawn(name, spawn)
        arrived: set[int] = set()
        close = config.KEEP_DISTANCE + 10 if KINDS[name].shoot_range else 110
        for _ in range(round(200 / DT)):
            world.player.hp = config.PLAYER_HP  # immortal
            world.update(DT, Controls())
            arrived |= {z.uid for z in world.zombies if z.kind.name == name and z.pos.distance_to(world.player.pos) < close}
            if len(arrived) >= 4:
                break
        assert len(arrived) >= 4, (theme, name, len(arrived))
        if not (KINDS[name].fly_speed or KINDS[name].shoot_range):  # the rest have to break in
            assert any(not b.intact for b in world.barricades), (theme, name)


def test_spawns_cover_the_map() -> None:
    world = new_world()
    here = world.player.pos
    points = [world.spawn_point() for _ in range(600)]
    width, height = world.map.cols * world.map.tile, world.map.rows * world.map.tile
    quarters = {(int(p.x * 4 // width), int(p.y * 4 // height)) for p in points}
    assert len(quarters) >= 12, "spread over the whole map, edges included"
    assert max(here.distance_to(p) for p in points) > 1500
    half_w, half_h = config.WIDTH / config.ZOOM / 2, config.HEIGHT / config.ZOOM / 2
    assert all(abs(p.x - here.x) > half_w or abs(p.y - here.y) > half_h for p in points), "never on screen"
    assert not {world.map.cell_of(p) for p in points} & world.map.layout.interior


def test_minimap() -> None:
    world = new_world()
    minimap, screen = MiniMap(world), pygame.display.get_surface()
    screen.fill((0, 0, 0))
    zombie = world.spawn("brute", world.spawn_point())
    minimap.draw(screen, world)
    for pos, colour in ((zombie.pos, ZOMBIES["brute"][0]), (world.player.pos, (80, 200, 255))):
        point = minimap.point(pos)
        assert minimap.rect.collidepoint(point)
        assert screen.get_at((int(point.x), int(point.y)))[:3] == colour


def test_random_maps() -> None:
    shapes = set()
    for theme, seed in ((t, s) for t in config.THEMES for s in range(12)):
        layout = GameMap(theme, seed=seed).layout
        solid = layout.solid
        openings = {c for run_ in layout.barricades for c in run_}
        assert 6 <= len(layout.barricades) <= 11, (theme, seed)
        assert not solid & openings, (theme, seed)
        xs, ys = [c[0] for c in layout.interior], [c[1] for c in layout.interior]
        box = (max(xs) - min(xs) + 1) * (max(ys) - min(ys) + 1)
        assert len(layout.interior) < box * 0.9, "not a rectangle"
        cols, rows = config.MAP_SIZE
        reach = flow_field((cols // 2, rows // 2), cols, rows, solid, {})
        assert openings <= set(reach) and set(layout.spawns) <= set(reach), (theme, seed)
        # Only barricades lead in: with them shut, no spawn reaches the middle.
        sealed = flow_field((cols // 2, rows // 2), cols, rows, solid | openings, {})
        assert not set(layout.spawns) & set(sealed), (theme, seed)
        shapes.add(frozenset(layout.walls))
    assert len(shapes) == len(config.THEMES) * 12 or len(shapes) >= 12, "maps differ"


def test_hurt_and_death() -> None:
    world = new_world()
    zombie = world.spawn("brute", world.player.pos)
    run(world, 1.5)
    assert world.player.hp == config.PLAYER_HP - zombie.damage  # the difficulty scales the bite
    world.damage_zombie(zombie, 1e6)
    world.zombies.clear()
    run(world, config.REGEN_DELAY + config.PLAYER_HP / config.REGEN_RATE)
    assert world.player.hp == config.PLAYER_HP
    world.player.hurt(1e6)
    assert world.over


def finish_wave(world: World) -> None:
    """Kill everything, and whatever it leaves behind, the boss included."""
    world.queue.clear()
    for _ in range(50):
        for zombie in list(world.zombies):
            world.damage_zombie(zombie, 1e9)
        world.zombies, world.born[:] = list(world.born), []
        world.update(DT, Controls())
        if not world.in_wave:
            return
    raise AssertionError("the wave never ended")


def test_waves_and_money() -> None:
    walker, runner, brute, bloater = (KINDS[n] for n in ("walker", "runner", "brute", "bloater"))
    assert runner.speed > walker.speed > brute.speed and runner.damage < walker.damage < brute.damage
    assert brute.hp > walker.hp > runner.hp and bloater.blast_damage > 0
    assert [waves.wave_size(w) for w in (1, 2, 3, 40)] == [8, 13, 18, 90]
    assert waves.reward("brute", 5) > waves.reward("runner", 5) > waves.reward("walker", 5) > waves.reward("walker", 1)

    world = World(GameMap("forest", seed=2), seed=2)
    seen = {}
    for wave in range(1, 13):
        world.born.clear()
        world.skip_break()
        world.update(DT, Controls())
        assert world.wave == wave and world.in_wave
        seen[wave] = {*world.queue, *(z.kind.name for z in world.zombies)}
        finish_wave(world)
    assert seen[1] == {"walker"}
    for wave, name in ((3, "runner"), (5, "brute"), (6, "flyer"), (7, "bloater"), (8, "splitter"), (10, "tanker"),
                       (12, "summoner")):
        assert name in seen[wave], (wave, name)
    assert set().union(*(seen[w] for w in range(1, 6))) == {"walker", "runner", "brute"}, "no specials early"


def test_shop_and_switching() -> None:
    world = new_world()
    assert not world.buy_gun(SMG), "no money"
    world.money = 10_000
    assert world.buy_gun(SMG) and world.player.gun.spec.name == "MP5K"
    assert not world.buy_gun(SMG)
    assert world.buy_gun(SHOTGUN)
    assert world.money == 10_000 - WEAPONS[SMG].price - WEAPONS[SHOTGUN].price
    world.switch(1)
    assert world.player.gun.spec.name == "SIG P226"
    world.switch(-1)
    assert world.player.gun.spec.name == "Remington 870"
    pack = WEAPONS[SHOTGUN].reserve
    for count in range(2, 7):  # as many packs as money allows
        assert world.buy_ammo(SHOTGUN) and world.player.gun.reserve == pack * count
    assert not world.buy_ammo(RIFLE), "gun not owned"


def test_auto_reload() -> None:
    world = new_world()
    gun = world.player.gun
    gun.rounds = 1
    run(world, DT, fire_pressed=True, aim=world.player.pos + Vector2(100, 0))
    run(world, DT)
    assert gun.rounds == 0 and gun.reloading, "no click needed"
    run(world, gun.spec.reload_empty + 0.1)
    assert gun.rounds == gun.spec.mag

    world.money = 5000
    world.buy_gun(SMG)
    smg = world.player.gun
    smg.rounds, smg.reserve = 0, 0
    run(world, 0.5)
    assert not smg.reloading, "nothing to load"
    world.buy_ammo(SMG)
    run(world, smg.spec.reload_empty + 0.1)
    assert smg.rounds == smg.spec.mag, "buying ammo gets an empty gun loading"


def test_star_upgrades() -> None:
    world = new_world()
    gun = world.player.gun
    assert not world.upgrade_gun(PISTOL), "no money"
    world.money = 100_000
    prices = []
    while gun.stars < config.MAX_STARS:
        prices.append(gun.upgrade_price)
        assert world.upgrade_gun(PISTOL)
    assert gun.stars == 5 and gun.damage_scale == 2.0 and prices == sorted(prices)

    zombie = world.spawn("brute", world.player.pos + Vector2(80, 0))
    zombie.pos.update(world.player.pos + Vector2(80, 0))
    before = zombie.hp
    run(world, 0.1, aim=zombie.pos, fire_pressed=True)
    assert before - zombie.hp == 2 * WEAPONS[PISTOL].damage
    while gun.upgrade_price:  # the second set of stars
        assert world.upgrade_gun(PISTOL)
    assert gun.stars == config.TOP_STARS and gun.damage_scale > 2.0 and not world.upgrade_gun(PISTOL)

    def burst(spec) -> float:
        return spec.damage * spec.pellets / spec.interval

    assert burst(WEAPONS[SHOTGUN]) > burst(WEAPONS[SMG]), "shotgun hits harder up close"


def test_supplies() -> None:
    world = new_world()
    player = world.player
    world.money = 100_000
    assert not world.buy_item("medkit"), "already at full health"
    player.hp = 30
    assert world.buy_item("medkit") and player.hp == 80
    assert world.buy_item("fullkit") and player.hp == 100

    assert world.buy_item("armor")
    player.hurt(50)
    assert player.hp == 85 and player.armor == 65
    assert world.buy_item("armor") and player.armor == 100

    slow, slow_reload = player.speed, player.reload_rate
    for key, levels in (("speed", 3), ("health", 4), ("reload", 3), ("repair", 3)):
        for _ in range(levels):
            assert world.buy_item(key), key
        assert not world.buy_item(key), "maxed"
    assert player.speed > slow and player.reload_rate > slow_reload and player.repair_rate > 2
    assert player.max_hp == 200


def test_shop_double_click() -> None:
    world = new_world()
    view = ShopView(world)
    screen = pygame.display.get_surface()
    smg, card = Offer("gun", SMG), Offer("gun", SMG).rect.center

    view.click(card, 1000)
    view.click(card, 1000)
    assert not world.player.owned("MP5K") and quote(world, smg).blocked == "Need $600 more"
    assert world.events[-1] == "deny", "a refusal is heard"
    view.draw(screen, (0, 0), 1100)

    world.money = 10_000
    view.click(card, 5000)
    view.click(card, 5500)
    assert not world.player.owned("MP5K"), "too slow to be a double click"
    view.click(card, 5700)
    assert world.player.owned("MP5K") and world.money == 9400
    view.click(card, 5800)
    assert world.money == 9400 and world.player.owned("MP5K").stars == 1, "a triple click buys once"
    view.click(card, 9000)
    view.click(card, 9100)
    assert world.player.owned("MP5K").stars == 2, "double click again upgrades"

    money = world.money
    view.click(BUY_RECT.center, 9500)
    assert world.player.owned("MP5K").stars == 2, "one click on the button buys nothing"
    view.click(BUY_RECT.center, 9550)
    assert world.player.owned("MP5K").stars == 3 and world.money < money, "double click on the button buys"
    assert not view.click(CLOSE_RECT.center, 9600)

    # Cards never overlap, and the keyboard reaches every one of them.
    for i, a in enumerate(OFFERS):
        assert all(not a.rect.colliderect(b.rect) for b in OFFERS[i + 1:]), a
    seen, frontier = {view.selected}, [view.selected]
    while frontier:
        here = frontier.pop()
        for key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN):
            view.selected = here
            view.key(key, 0)
            if view.selected not in seen:
                seen.add(view.selected)
                frontier.append(view.selected)
    assert seen == set(OFFERS), set(OFFERS) - seen

    world.money = 100_000
    for offer in OFFERS:  # every card can be bought and drawn
        view.selected = offer
        view.buy(offer, 20_000)
        view.draw(screen, offer.rect.center, 20_100)


def arm(world: World, index: int) -> Gun:
    world.money = 100_000
    assert world.buy_gun(index)
    return world.player.gun


def line_up(world: World, gaps: tuple, name: str = "walker") -> list:
    """Zombies standing still in a row to the player's right, in open ground."""
    zombies = [world.spawn(name, world.player.pos) for _ in gaps]
    for zombie, gap in zip(zombies, gaps):
        zombie.pos = world.player.pos + Vector2(gap, 0)
    return zombies


def shoot(world: World, seconds: float, held: bool = False) -> None:
    """Fire east with the zombies frozen, so only the gun is under test."""
    aim = world.player.pos + Vector2(500, 0)
    world.update(DT, Controls(aim=aim, fire_pressed=True, fire_held=held))
    for _ in range(round(seconds / DT)):
        for zombie in world.zombies:
            zombie.cooldown = 99
        world._update_player(DT, Controls(aim=aim, fire_held=held))
        world._update_bullets(DT)
        for zombie in list(world.zombies):
            if zombie.burn > 0:
                zombie.burn -= DT
                world.damage_zombie(zombie, zombie.burn_dps * DT)
        world.zombies = [z for z in world.zombies if not z.dead]


def test_heavy_weapons() -> None:
    world = new_world()
    gun = arm(world, JACK)
    shoot(world, 1.0, held=True)
    assert gun.rounds <= gun.spec.mag - 4, "an automatic shotgun keeps firing"

    world = new_world()
    gun = arm(world, SNIPER)
    assert gun.spec.aim_line
    row = line_up(world, (60, 100, 140, 180, 220, 260, 300))
    shoot(world, 0.5)
    assert all(z.dead for z in row), "the sniper round goes through everyone in line"

    world = new_world()
    gun = arm(world, FLAMER)
    near, far = line_up(world, (90, 130), "brute")
    out_of_reach, = line_up(world, (420,), "brute")
    shoot(world, 0.6, held=True)
    assert near.burn > 0 and far.burn > 0 and near.hp < near.max_hp and far.hp < far.max_hp
    assert out_of_reach.hp == out_of_reach.max_hp and not world.casings
    hp = near.hp
    shoot_nothing = Controls()
    world.update(0.05, shoot_nothing)
    assert near.hp < hp, "they keep burning after the flame stops"

    world = new_world()
    gun = arm(world, RPG)
    assert gun.rounds == 1
    crowd = line_up(world, (200, 215, 230))
    bystander, = line_up(world, (200,))
    bystander.pos += Vector2(0, 80)
    health = world.player.hp
    shoot(world, 1.0)
    assert all(z.dead for z in crowd) and bystander.hp < bystander.max_hp, "one rocket hits the group"
    assert world.player.hp == health
    assert gun.rounds + gun.reserve == gun.spec.reserve, "nothing lost but the one rocket"
    run(world, 3.0)
    assert gun.rounds == 1, "reloads itself, and never holds two"


def still(world: World, seconds: float, **controls) -> None:
    """Run the game with the player standing (world.update, so every rule applies)."""
    run(world, seconds, **{"aim": world.player.pos + Vector2(500, 0), **controls})


def test_wave_patches_up() -> None:
    world = new_world()
    world.player.hp = 12
    world.break_left = 0
    world.update(DT, Controls())
    assert world.in_wave and world.player.hp < world.player.max_hp
    world.queue.clear()
    world.zombies.clear()
    money = world.money
    world.update(DT, Controls())
    assert not world.in_wave and world.money == money + waves.clear_bonus(1)


def test_bite_is_immediate() -> None:
    world = new_world()
    zombie, = line_up(world, (30,))
    zombie.pos = world.player.pos + Vector2(30, 0)
    world.update(DT, Controls())
    assert world.player.hp == world.player.max_hp - zombie.damage, "no wind-up on contact"
    still(world, zombie.kind.interval - 0.2)
    assert world.player.hp == world.player.max_hp - zombie.damage, "but not every frame"
    still(world, 0.4)
    assert world.player.hp == world.player.max_hp - zombie.damage * 2


def test_toughness_steps() -> None:
    for wave in range(1, 30):
        assert waves.hp_scale(wave + 1) > waves.hp_scale(wave)
        assert waves.speed_scale(wave + 1) >= waves.speed_scale(wave)
    assert waves.speed_scale(100) == 1.6 and waves.damage_scale(100) == 2.25, "not absurd"
    for wave in range(2, 18):  # everything grows every wave, until speed reaches its cap
        assert waves.speed_scale(wave) > waves.speed_scale(wave - 1)
        assert waves.damage_scale(wave) > waves.damage_scale(wave - 1)
    assert [waves.rage(w) for w in (4, 5, 6, 10)] == [0, 1, 0, 2]
    world = new_world()
    world.wave = 11
    assert world.spawn("runner", world.player.pos).speed > config.PLAYER_SPEED, "late runners catch a plain runner"
    world.wave = 40
    assert world.spawn("runner", world.player.pos).speed <= 200
    for wave in range(1, 25):
        names = waves.composition(wave, random.Random(wave))
        assert len(names) == waves.wave_size(wave)
        for kind in KINDS.values():
            if kind.weight and kind.first_wave == wave:
                assert kind.name in names, f"{kind.name} debuts on wave {wave}"
            if (most := waves.limit(kind.name, wave)) is not None and kind.first_wave <= wave:
                assert names.count(kind.name) <= most + 1


def test_flyer() -> None:
    world = new_world()
    start = max(world.map.spawns, key=lambda s: s.distance_to(world.player.pos))
    flyer = world.spawn("flyer", start)
    assert flyer.airborne
    crossed = False
    for _ in range(3000):
        world.update(DT, Controls())
        crossed |= (int(flyer.pos.x // world.map.tile), int(flyer.pos.y // world.map.tile)) in world.map.walls
        if not flyer.airborne:
            break
    assert not flyer.airborne and crossed, "it flies over walls and props, then lands"
    assert 60 <= flyer.pos.distance_to(world.player.pos) <= config.LAND_DISTANCE + 1
    assert not world.blocked(flyer.pos, flyer.kind.radius, flyer.pos)


def test_splitter() -> None:
    world = new_world()
    world.spawn("splitter", world.player.pos + Vector2(200, 0))
    bodies = 0
    while world.zombies:
        for zombie in list(world.zombies):
            world.damage_zombie(zombie, 10_000)
            bodies += 1
        world.zombies = []
        assert world.remaining == len(world.born), "the wave is not over while pieces are on their way"
        world.update(DT, Controls())
    assert bodies == 1 + 2 + 4 + 8

    world = new_world()  # one rocket must not wipe out the whole family
    world.spawn("splitter", world.player.pos + Vector2(200, 0))
    world.blast(world.player.pos + Vector2(200, 0), 130, 10_000)
    assert len(world.born) == 2


def endure(world: World, seconds: int) -> None:
    """Run a while with the player patched up each second, so the fight never ends."""
    for _ in range(seconds * 2):
        world.player.hp = world.player.max_hp
        still(world, 0.5)


def test_summoner() -> None:
    world = new_world()
    summoner = world.spawn("summoner", world.player.pos + Vector2(250, 0))
    summoner.pos = world.player.pos + Vector2(250, 0)
    still(world, 1.0)
    assert world.player.hp == world.player.max_hp - summoner.damage, "a cheap bolt from range"
    endure(world, 10)
    assert len(summoner.minions) == 1, "one skeleton every 10 s"
    endure(world, 40)
    assert len(summoner.minions) == 3, "never more than three"
    money = world.money
    world.damage_zombie(summoner.minions[0], 10_000)
    assert world.money == money + waves.reward("skeleton", 1) and 0 < waves.reward("skeleton", 1) < KINDS["walker"].reward / 4
    endure(world, 9)
    assert len([m for m in summoner.minions if not m.dead]) == 2
    endure(world, 2)
    assert len(summoner.minions) == 3, "resummons ten seconds after a loss"


def test_skeleton_rises_and_every_frame_exists() -> None:
    """A called skeleton digs out before it moves, and no state asks a sheet for a frame it does not have."""
    from engine import asset_manager as assets
    from ui.world_view import player_art, zombie_art, zombie_frame

    world = new_world()
    summoner = world.spawn("summoner", world.player.pos + Vector2(250, 0))
    summoner.pos = world.player.pos + Vector2(250, 0)
    summoner.summon_in = DT
    run(world, 0.1)
    skeleton = summoner.minions[0]
    assert summoner.cast > 0 and skeleton.rising > 0
    where = Vector2(skeleton.pos)
    run(world, 0.3)
    assert skeleton.pos.distance_to(where) < 20 and zombie_frame(skeleton)[0] == 3, "still digging"
    run(world, 1.5)
    assert skeleton.rising <= 0 and skeleton.pos.distance_to(where) > 20

    pygame.display.get_surface() or pygame.display.set_mode((config.WIDTH, config.HEIGHT))
    for theme in config.THEMES:
        for kind in KINDS:
            assert all(len(row) == 12 for row in assets.sheet(*zombie_art(theme, kind))), (theme, kind)
    for character in characters.ROSTER:
        for spec in WEAPONS:
            assert len(assets.sheet(*player_art(character.key, spec.key))) == 2, (character.key, spec.key)


def test_bolt_can_be_dodged() -> None:
    world = new_world()
    summoner = world.spawn("summoner", world.player.pos + Vector2(250, 0))
    summoner.pos = world.player.pos + Vector2(250, 0)
    world.update(DT, Controls())
    assert world.bolts
    summoner.dead = True
    run(world, 1.5, move=Vector2(0, 1))
    assert world.player.hp == world.player.max_hp


def test_tanker_charge() -> None:
    for dodge in (False, True):
        world = new_world()
        tanker = world.spawn("tanker", world.player.pos + Vector2(200, 0))
        tanker.pos = world.player.pos + Vector2(200, 0)
        world.update(DT, Controls())
        assert tanker.charge == "windup" and world.player.hp == world.player.max_hp
        run(world, 1.3, move=Vector2(0, 1) if dodge else Vector2())
        hit = world.player.hp < world.player.max_hp
        assert hit != dodge, f"dodge={dodge}: it runs at where you were"


def test_drops() -> None:
    world = new_world()
    world.player.hp = 50
    world._drop(world.player.pos)
    world.update(DT, Controls())
    assert not world.pickups and 0 <= world.player.hp - (50 + config.MED_DROP_HP) < 1, "pistol only: a med kit"
    world.player.hp = world.player.max_hp
    world._drop(world.player.pos)
    world.update(DT, Controls())
    assert len(world.pickups) == 1, "a med kit waits until it is needed"
    run(world, 26)
    assert not world.pickups

    gun = arm(world, SMG)
    kinds = set()
    for _ in range(40):
        world._drop(world.player.pos + Vector2(300, 0))
        kinds.add(world.pickups.pop().kind)
    assert kinds == {"ammo", "med"}
    reserve = gun.reserve
    world.pickups.append(Pickup("ammo", world.player.pos))
    world.update(DT, Controls())
    assert gun.reserve == reserve + gun.spec.reserve // 4 and not world.pickups

    world._drop(Vector2(0, 0))  # died in the far corner: still put where the player can go
    pickup = world.pickups[-1]
    assert not world.blocked(pickup.pos, config.PLAYER_RADIUS, pickup.pos, planks=False)
    assert pickup.pos.x >= config.WIDTH / config.ZOOM / 2 and pickup.pos.y >= config.HEIGHT / config.ZOOM / 2


def test_walls_shield_from_blasts() -> None:
    world = new_world()
    x, y = next((x, y) for x, y in world.map.walls
                if (x - 1, y) not in world.map.walls and (x + 1, y) not in world.map.walls)
    hidden = world.spawn("brute", world.player.pos)
    hidden.pos = world.map.centre((x + 1, y))
    world.blast(world.map.centre((x - 1, y)), 130, 100)
    assert hidden.hp == hidden.max_hp


def test_scene_input() -> None:
    def send(scene, kind, **data) -> None:
        scene.handle(pygame.event.Event(kind, **data))
        scene.update(DT)

    title = TitleScene()
    title.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_3))
    title.draw(pygame.display.get_surface())
    title.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    scene = title.next
    assert isinstance(scene, PlayScene) and scene.world.map.theme == "hospital"
    gun = scene.world.player.gun

    send(scene, pygame.KEYDOWN, key=pygame.K_RETURN, mod=0)  # read what to do, then start
    assert not scene.briefing

    send(scene, pygame.MOUSEBUTTONDOWN, button=1, pos=(900, 360))
    send(scene, pygame.MOUSEBUTTONUP, button=1, pos=(900, 360))
    assert gun.rounds == 14, "left click fires"
    assert scene.world.player.flash > 0, "and shows a muzzle flash"
    send(scene, pygame.KEYDOWN, key=pygame.K_r)
    assert gun.reloading, "R reloads"
    scene.world.player.throwables["frag"], scene.world.player.throw_kind = 1, "frag"
    send(scene, pygame.MOUSEBUTTONDOWN, button=3, pos=(900, 360))
    assert not scene.world.player.throwables["frag"], "right click throws"

    scene.world.money = 5000
    send(scene, pygame.KEYDOWN, key=pygame.K_b)
    assert scene.shop_open
    send(scene, pygame.MOUSEBUTTONDOWN, button=1, pos=Offer("gun", SMG).rect.center)
    assert not scene.world.player.owned("MP5K"), "one click only selects"
    send(scene, pygame.MOUSEBUTTONDOWN, button=1, pos=Offer("gun", SMG).rect.center)
    assert scene.world.player.owned("MP5K") and gun.rounds == 14, "double click buys, never fires"
    scene.draw(pygame.display.get_surface())
    send(scene, pygame.KEYDOWN, key=pygame.K_b)
    assert not scene.shop_open
    send(scene, pygame.KEYDOWN, key=pygame.K_1)
    assert scene.world.player.gun.spec.name == "SIG P226", "number keys pick a gun"
    send(scene, pygame.KEYDOWN, key=pygame.K_2)
    assert scene.world.player.gun.spec.name == "MP5K"

    send(scene, pygame.MOUSEWHEEL, y=-1)
    assert scene.world.player.gun.spec.name == "SIG P226", "wheel changes gun"

    screen = pygame.display.get_surface()
    scene.draw(screen)
    here = scene.minimap.point(scene.world.player.pos)
    assert screen.get_at((int(here.x), int(here.y)))[:3] == (80, 200, 255), "mini map is on the game screen"

    send(scene, pygame.KEYDOWN, key=pygame.K_ESCAPE)
    assert scene.paused
    scene.draw(pygame.display.get_surface())
    send(scene, pygame.KEYDOWN, key=pygame.K_q)
    assert scene.next is None and scene.quit_armed, "one press never ends a run"
    scene.draw(pygame.display.get_surface())
    send(scene, pygame.MOUSEBUTTONDOWN, button=1, pos=overlays.RESUME.center)
    assert not scene.paused and not scene.quit_armed
    send(scene, pygame.KEYDOWN, key=pygame.K_ESCAPE)
    send(scene, pygame.MOUSEBUTTONDOWN, button=1, pos=overlays.QUIT.center)
    send(scene, pygame.MOUSEBUTTONDOWN, button=1, pos=overlays.QUIT.center)
    assert isinstance(scene.next, TitleScene)

    scene.world.player.hurt(1e6)
    scene.paused = False
    scene.draw(pygame.display.get_surface())
    send(scene, pygame.KEYDOWN, key=pygame.K_RETURN)
    assert isinstance(scene.next, PlayScene) and not scene.next.world.over


def open_ground(world: World) -> Vector2:
    """Clear the map so only the rule under test is in play."""
    world.map.walls, world.map.tall, world.barricade_at, world.barricades = set(), set(), {}, []
    world._field_timer = 1e9
    return world.player.pos


def test_lunge() -> None:
    for wave, dodge, expected in ((1, False, False), (6, False, True), (6, True, False)):
        world = new_world()
        here = open_ground(world)
        world.wave = wave
        zombie = world.spawn("walker", here + Vector2(75, 0))
        zombie.flank, zombie.lunge_wait = 0.0, 0.0
        world._update_zombies(DT)
        if wave == 1:
            assert zombie.lunge == 0, "no lunges in the first five waves"
            continue
        assert zombie.lunge > 0, "crouches first"
        for _ in range(30):
            if dodge:
                here.y += config.PLAYER_SPEED * DT  # sidestep the line
            else:
                here.x -= config.PLAYER_SPEED * DT  # backing straight away
            world._update_zombies(DT)
        assert (world.player.hp < world.player.max_hp) == expected, (wave, dodge)


def test_flanking() -> None:
    world = new_world()
    here = open_ground(world)
    world.wave = 6
    zombie = world.spawn("walker", here + Vector2(300, 0))
    zombie.flank = 1.0
    assert abs(world._intercept(zombie, 300).y - here.y) > 100, "comes in from the side"
    world.player.velocity = Vector2(0, config.PLAYER_SPEED)
    zombie.flank = 0.0
    assert world._intercept(zombie, 300).y > here.y + 30, "heads for where you are going"


def test_low_cover() -> None:
    world = new_world()
    low = world.map.walls - world.map.tall
    assert low and world.map.tall
    assert low == {(x + i, y + j) for n, x, y, w, h in world.map.layout.props if n == 2
                   for i in range(w) for j in range(h)}, "in the forest only the logs are low"
    for cells, blocks in ((low, False), (world.map.tall, True)):
        x, y = sorted(cells)[0]
        middle = world.map.centre((x, y))
        assert (world.wall_fraction(middle, middle) is not None) == blocks
        assert world.blocked(middle, 4, middle), "both stop feet"


def test_equipment() -> None:
    world = new_world()
    world.money = 100_000
    player = world.player
    assert player.view == 1.0
    for key in ("scope", "accuracy", "magazine"):
        for _ in range(5):
            assert world.buy_item(key)
        assert not world.buy_item(key), "five stars is the most"
    assert abs(player.view - 1.35) < 1e-9
    gun = player.gun
    assert gun.spread_scale == 0.5 and gun.mag == 25  # 15 + 5 * 2
    gun.rounds = 0
    assert gun.start_reload()
    tick(gun, gun.reload_total + 0.1)
    assert gun.rounds == 25, "the bigger magazine fills"
    assert world.buy_gun(SNIPER), "a gun bought later gets the same fittings"
    assert player.gun.spread_scale == 0.5 and player.gun.mag == 10  # 5 + 5 * 1
    assert abs(player.view - config.VIEW_MAX) < 1e-9, "the sniper's own scope adds to it"
    world.switch(-1)
    assert abs(player.view - 1.35) < 1e-9, "only while it is in hand"

    camera = Camera(player.pos, view=1.55)
    spot = player.pos + Vector2(120, -80)
    assert camera.to_world(camera.on_screen(spot)).distance_to(spot) < 0.01, "the cursor still aims true"


def test_scenery() -> None:
    screen = pygame.display.get_surface()
    for theme in config.THEMES:
        world = new_world(theme)
        scenery = Ambient(world.map)
        everything = scenery.ground + scenery.air
        assert len({effect for effect, _, _ in everything}) >= 3, theme
        near = [p for _, p, _ in everything if p.distance_to(world.player.pos) < 450]
        assert near, f"{theme}: something moves close to the start"
        for effect, pos, phase in everything:  # every effect draws at any time of its cycle
            for step in range(12):
                effect(screen, Vector2(200, 200), step * 0.73, phase)
        draw_world(screen, world, Camera(world.player.pos))


def test_dual_berettas() -> None:
    world = new_world()
    arm(world, DUALS)
    aim = world.player.pos + Vector2(500, 0)
    sides = []
    for _ in range(4):
        world.player.gun.cooldown = 0
        world.bullets.clear()
        world._update_player(DT, Controls(aim=aim, fire_held=True))
        sides.append(round(world.bullets[0].pos.y - world.player.pos.y))
    assert sides == [14, -14, 14, -14] or sides == [-14, 14, -14, 14], sides


def test_grenades() -> None:
    world = new_world()
    here = open_ground(world)
    assert not world.throw(here), "nothing in the bag"
    world.money = 100_000
    for _ in range(throwables.CARRY_MAX):
        assert world.buy_throwable("frag")
    assert not world.buy_throwable("frag"), "full"
    target, = line_up(world, (200,))
    world.throw(target.pos)
    world._update_thrown(2.9)
    assert target.hp == target.max_hp, "three second fuse"
    world._update_thrown(0.2)
    assert target.dead and world.player.hp == world.player.max_hp

    world.zombies.clear()
    assert world.buy_throwable("mine")
    world.player.throw_kind = "mine"
    world.throw(here)
    mine_at = Vector2(here)
    world.player.pos += Vector2(600, 0)
    flyer = world.spawn("flyer", mine_at)
    flyer.pos.update(mine_at)
    world._update_thrown(2.0)
    assert flyer.airborne and len(world.thrown) == 1 and flyer.hp == flyer.max_hp, "flyers pass over"
    walker = world.spawn("walker", mine_at)
    walker.pos.update(mine_at)
    world._update_thrown(DT)
    assert walker.dead and not world.thrown and flyer.hp == flyer.max_hp

    world.zombies.clear()
    world.player.throwables, world.player.throw_kind = {"cluster": 1}, "cluster"
    world.throw(world.player.pos + Vector2(200, 0))
    world._update_thrown(3.6)
    assert [t.kind for t in world.thrown] == ["bomblet"] * throwables.BOMBLETS
    world.events.clear()
    world._update_thrown(1.0)
    assert not world.thrown and world.events.count("explode") == throwables.BOMBLETS

    world.player.throwables, world.player.throw_kind = {"molotov": 1}, "molotov"
    brute, = line_up(world, (200,), "brute")
    brute.hp = brute.max_hp = 1e6
    world.throw(brute.pos)
    world._update_thrown(throwables.FLIGHT)
    for _ in range(round(12 / DT)):
        world._update_pools(DT)
    burnt = 1e6 - brute.hp
    assert not world.pools and abs(burnt - 70 * throwables.FIRE_TIME) < 5, burnt


def test_bought_barricades_and_gear_bag() -> None:
    world = new_world()
    world.money = 100_000
    default = world.barricades[0]
    world.player.pos.update(default.rect.center)
    assert not world.pick_up() and default in world.barricades, "the map's own stay put"
    open_ground(world)
    assert world.buy_throwable("barricade")
    world.player.throw_kind = "barricade"
    before = len(world.barricades)
    aim = world.player.pos + Vector2(200, 0)
    assert world.throw(aim) and len(world.barricades) == before + 1
    mine = world.barricades[-1]
    cell = mine.cells[0]
    centre = world.map.centre(cell)
    assert world.blocked(centre, 16, world.player.pos), "zombies cannot walk through it"
    assert not world.blocked(centre, 16, world.player.pos, planks=False), "players climb it"
    mine.damage(40)
    assert not world.pick_up() and mine in world.barricades, "repair first"
    run(world, 3, repair=True)
    assert mine.hp == config.BARRICADE_HP
    assert world.pick_up() and mine not in world.barricades and cell not in world.barricade_at
    assert not world.blocked(centre, 16, world.player.pos) and world.player.throwables["barricade"] == 1

    for _ in range(throwables.CARRY_MAX - 1):
        assert world.buy_throwable("barricade")
    assert not world.buy_throwable("barricade")
    assert world.buy_item("pouch")
    assert world.buy_throwable("barricade") and world.buy_throwable("barricade")
    assert not world.buy_throwable("barricade") and world.owned_count("barricade") == throwables.CARRY_MAX + 2


def test_magazines_grow_per_gun() -> None:
    sizes = {}
    for spec in WEAPONS:
        gun = Gun(spec)
        sizes[spec.key] = [gun.mag]
        for gun.mag_level in range(1, 6):
            sizes[spec.key].append(gun.mag)
    assert sizes["lmg"] == [100, 150, 200, 250, 300, 350]
    assert sizes["pistol"] == [15, 17, 19, 21, 23, 25]
    assert sizes["rpg"] == [1] * 6
    world = new_world()
    world.money = 100_000
    assert world.buy_item("magazine") and world.buy_gun([w.key for w in WEAPONS].index("lmg"))
    assert world.player.gun.mag == 150, "a gun bought later gets the bigger magazine too"


def test_less_free_health() -> None:
    world = new_world()
    world.player.hp = 20
    world.break_left = 0
    world.update(DT, Controls())
    assert abs(world.player.hp - 20 - config.PLAYER_HP * config.WAVE_HEAL) < 0.1, "a wave no longer heals in full"
    assert config.PLAYER_HP / config.REGEN_RATE > 60, "resting is slow"


def test_wire_and_repair_all() -> None:
    world = new_world()
    world.money = 100_000
    assert not world.buy_item("fixall"), "nothing is damaged"
    for barricade in world.barricades[:3]:
        barricade.hp = 0
    assert world.buy_item("fixall") and all(b.hp == config.BARRICADE_HP for b in world.barricades)

    here = open_ground(world)
    while world.player.throwables.get("wire", 0) < throwables.CARRY_MAX:  # sold in pairs
        assert world.buy_throwable("wire")
    world.player.throw_kind = "wire"
    assert world.throw(here) and not world.throw(here), "rolls do not stack"
    assert not world.buy_throwable("wire"), "laid wire counts toward the limit"
    spot = Vector2(here)
    walker, flyer = world.spawn("brute", spot), world.spawn("flyer", spot)
    for zombie in (walker, flyer):
        zombie.pos.update(spot)
    for _ in range(60):
        world._update_thrown(DT)
    assert abs(walker.max_hp - walker.hp - 40) < 1 and flyer.hp == flyer.max_hp and len(world.laid()) == 1

    world.player.pos += Vector2(300, 0)
    assert not world.pick_up(), "too far"
    world.player.pos.update(spot)
    assert world.pick_up() and not world.laid() and world.player.throwables["wire"] == throwables.CARRY_MAX
    world.player.pos += Vector2(300, 0)
    assert world.throw(here) and world.laid()[0].pos == world.player.pos, "laid again somewhere else"
    draw_world(pygame.display.get_surface(), world, Camera(world.player.pos))


def test_boss() -> None:
    world = new_world()
    here = open_ground(world)
    world.wave = 9
    world.skip_break()
    world.update(DT, Controls())
    assert world.boss_due.title == "Patient Zero" and world.boss is None
    world.queue.clear()
    world.zombies.clear()
    world.update(DT, Controls())
    boss = world.boss
    assert boss and world.in_wave and boss.max_hp > 20 * KINDS["brute"].hp
    boss.pos.update(here + Vector2(400, 0))
    boss.timers["horde"] = 0
    world._boss(boss, DT)
    assert len(world.born) == boss.boss.horde and all(m.kind.name == "walker" and m.drop <= config.CALLED_DROP
                                                   and m.reward == round(waves.reward("walker", 10) * config.CALLED_PAY)
                                                   for m in world.born)
    speed, damage = boss.speed, boss.damage
    world.damage_zombie(boss, boss.max_hp * (1 - bosses.RAGE_AT) + 1)
    world._boss(boss, DT)
    assert boss.raged and boss.speed > speed and boss.damage > damage
    MiniMap(world).draw(pygame.display.get_surface(), world)
    draw_world(pygame.display.get_surface(), world, Camera(world.player.pos))
    tags, money = world.tags, world.money
    finish_wave(world)
    assert world.tags == tags + waves.tags(10) and world.money > money + boss.reward

    for number, spec in enumerate(bosses.BOSSES, 1):  # every boss fights, raged and not, without tripping
        assert bosses.for_wave(number * bosses.EVERY) is spec
        world = new_world()
        here = open_ground(world)
        world.wave = number * bosses.EVERY
        boss = world.spawn_boss(spec, here + Vector2(320, 0))
        for half in range(40):
            world.player.hp = world.player.max_hp
            if half == 20:
                boss.hp = boss.max_hp * 0.2
            run(world, 0.5)
            draw_world(pygame.display.get_surface(), world, Camera(world.player.pos))
        assert boss.raged and world.kills >= 0, spec.title


def test_survivors_and_save() -> None:
    by_key = characters.BY_NAME
    assert by_key["survivor"].price == 0
    assert all(c.price == sum(characters.TRAITS[t].cost for t in c.traits) > 0 for c in characters.ROSTER[1:])

    tank = World(GameMap("forest", seed=1), seed=1, character="juggernaut")
    assert tank.player.armor == tank.player.max_armor == tank.player.hp == tank.player.max_hp == 260
    bomber = World(GameMap("forest", seed=1), seed=1, character="demolitionist")
    assert bomber.player.throwables == {"frag": 5, "cluster": 5, "mine": 5} and bomber.player.gun.spec.key == "rpg"
    sharp = World(GameMap("forest", seed=1), seed=1, character="marksman")
    assert sharp.player.gun.spec.key == "sniper"
    sharp.act(0, "vanish")
    sharp.update(DT, Controls(aim=sharp.player.pos + Vector2(100, 0), fire_pressed=True))
    assert sharp.player.ghost and sharp.bullets[0].crit and not sharp.touchable()

    Path(os.environ["ZSIEGE_SAVE"]).write_text("{not json")
    profile = Profile.load()
    assert profile.tags == 0 and profile.chosen == "survivor"
    gunslinger = by_key["gunslinger"]
    profile.bank(gunslinger.price - 1)
    assert not profile.pick(gunslinger) and Profile.load().owned == {"survivor"}
    profile.bank(1)
    assert profile.pick(gunslinger)
    saved = Profile.load()
    assert saved.tags == 0 and saved.chosen == "gunslinger" and "gunslinger" in saved.owned

    screen = pygame.display.get_surface()
    title = TitleScene()
    title.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_c))
    roster = title.next
    assert isinstance(roster, RosterScene)
    roster.draw(screen)
    for _ in range(2):
        roster.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=survivor_card(2).center))
    assert roster.message and Profile.load().chosen == "gunslinger", "cannot afford it"
    roster.draw(screen)
    scene = PlayScene(TitleScene, "forest")
    assert scene.world.player.gun.spec.key == "magnum"
    scene.world.tags = 30
    scene.update(DT)
    scene.update(DT)
    assert Profile.load().tags == 30, "banked once"
    for character in characters.ROSTER:
        scene.world.character = character
        for gun in WEAPONS:
            scene.world.player.guns, scene.world.player.index = [Gun(gun)], 0
            scene.draw(screen)


def release(tag: str, repo: str = "o/g") -> dict:
    ours = f"https://github.com/{repo}/releases"
    return {"tag_name": tag, "html_url": f"{ours}/tag/{tag}", "body": "- more zombies",
            "assets": [{"browser_download_url": f"{ours}/download/{tag}/Z-Siege-{tag}.zip"}]}


def test_update_check() -> None:
    found = updates.newer(release("v1.10.0"), "o/g", "1.9.0")
    assert found and found.version == "1.10.0" and found.download.endswith(".zip"), "1.10 is newer than 1.9"
    for tag in ("v1.0.0", "v0.9.9", "nightly", ""):
        assert updates.newer(release(tag), "o/g", "1.0.0") is None, tag
    assert updates.newer(release("v9.0.0", "evil/g"), "o/g", "1.0.0") is None, "only our own repository"
    updater = updates.Updater()
    updater.check("")
    assert not updater.pending, "no repository yet, no check"


def test_update_prompt() -> None:
    screen = pygame.display.get_surface()
    saved, updates.current = updates.current, updates.Updater()
    updates.current.offer = updates.newer(release("v9.9.9"), "o/g")
    try:
        title = TitleScene()
        title.draw(screen)
        title.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_c))
        assert title.next is None, "the prompt is in front of the menu"
        title.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        assert not updates.current.pending
    finally:
        updates.current = saved


def test_update_package() -> None:
    folder = Path(tempfile.mkdtemp())
    with zipfile.ZipFile(folder / "update.zip", "w") as zipped:
        zipped.writestr("Z-Siege/Z-Siege.exe", "new")
    new = updates.stage(folder / "update.zip")
    assert (new / "Z-Siege.exe").read_text() == "new"
    assert "o''brien" in updates.swap_command(new, folder / "o'brien", 1), "quotes are escaped"


def test_changelog_has_this_version() -> None:
    assert f"## v{version.VERSION} " in Path(__file__).with_name("CHANGELOG.md").read_text(encoding="utf-8")


def team_world(seed: int = 5) -> World:
    return World(GameMap("forest", seed=seed), seed=seed, team=("survivor", "gunslinger"))


def test_coop_world() -> None:
    world = team_world()
    world.break_left = 1e9
    one, two = world.players
    assert one.money == two.money == config.START_MONEY and two.gun.spec.key == "magnum"

    zombie = world.spawn("walker", two.pos + Vector2(120, 0))
    near = zombie.pos.distance_to(two.pos)
    world.update(DT, Controls(), Controls())
    assert zombie.pos.distance_to(two.pos) < near, "goes for whoever is closest"
    world.damage_zombie(zombie, 1e9)
    assert one.money == two.money > config.START_MONEY, "a kill pays the team"
    world.zombies.clear()

    two.hp = 0.0
    assert not world.over and world.standing() == [one]
    one.money = two.money = bag = 5000
    world.act(1, "buy_throwable", "frag")
    assert two.money == bag, "the fallen cannot shop"
    world.act(0, "buy_throwable", "frag")
    assert one.money < bag and one.throwables["frag"] and world.player is one
    world.break_left = 0.0
    world.update(DT, Controls(), Controls())
    assert two.hp >= two.max_hp / 2, "the next wave gets the fallen back up"

    world.leave(1)
    world.in_wave, world.break_left = False, 0.0
    world.update(DT, Controls(), Controls())
    assert two.hp == 0, "whoever left stays gone"
    one.hp = 0.0
    assert world.over


def busy_turns(count: int) -> list:
    """Two players running about, shooting and shopping: the same list every time."""
    rng = random.Random(11)
    turns = []
    for turn in range(count):
        inputs = []
        for who in range(2):
            keys = coop.idle() | {"move": [rng.choice((-1, 0, 1)), rng.choice((-1, 0, 1))],
                                  "aim": [rng.uniform(0, 4000), rng.uniform(0, 3000)],
                                  "fire": rng.random() < 0.3, "held": rng.random() < 0.6}
            if turn % 90 == 5 + who:
                keys["acts"] = [["skip_break"], ["buy_throwable", "frag"], ["buy_gun", 4]]
            if turn % 70 == 40:
                keys["acts"] = [["throw", keys["aim"]], ["switch", 1]]
            inputs.append(keys)
        turns.append(inputs)
    return turns


def replay(count: int) -> int:
    world = team_world()
    world.players[0].money = world.players[1].money = 5000
    world.players[0].hp = world.players[1].hp = 1e9  # keep them in the fight for the whole tape
    for inputs in busy_turns(count):
        coop.apply(world, inputs)
    assert world.wave and world.kills + len(world.zombies), "nothing happened, nothing was tested"
    return world.checksum()


def test_coop_is_deterministic() -> None:
    """Another process, with other hash seeds and a used-up global random, must agree to the last bit."""
    random.seed()
    here = replay(900)
    code = "import random, pygame, test_game; random.random(); pygame.init(); " \
           "pygame.display.set_mode((8, 8)); print(test_game.replay(900))"
    there = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                           env=os.environ | {"PYTHONHASHSEED": "7"}, cwd=Path(__file__).parent)
    assert int(there.stdout.split()[-1]) == here, "the two machines would fall out of step"


def quest_world(theme: str, level: int, team: tuple = ("survivor",), seed: int = 3) -> World:
    return World(GameMap(theme, seed=seed, level=level), seed=seed, team=team)


def play_quest(world: World, seconds: float = 0.0) -> None:
    """Carry the players to each thing the arrow would point at, until the quest is won."""
    quest = world.quest
    for _ in range(4000):
        if world.won:
            return
        for player in world.players:
            player.hp = player.max_hp
        if world.map.theme == "warehouse":
            world.break_left = 0.0
            for zombie in [z for z in world.zombies if z.boss]:
                world.damage_zombie(zombie, 1e9)
        else:
            spot = quest.target(world) or quest.goal
            if world.map.theme == "forest":
                trail = quest.trails[0]
                if spot == quest.goal:  # followers need the walk home, not a jump
                    safe = quest.sanctuary
                    for step in range(1, 13):
                        world.player.pos.update(world.player.pos.lerp(safe.center, step / 12))
                        for _ in range(4):
                            quest.step(world, 0.1)
                else:
                    trail.clear()
                    for npc in quest.following(0):
                        npc.pos.update(spot)
            if world.map.theme != "forest" or spot != quest.goal:
                world.player.pos.update(spot)
        world.update(DT, *(Controls() for _ in world.players))
    raise AssertionError(f"{world.map.theme} quest stuck at {quest.done}/{quest.need}")


def test_quest_maps() -> None:
    """Everything can be walked to, from where the players start."""
    for theme, level, seed in ((t, l, s) for t in config.THEMES for l in range(3) for s in range(2)):
        game_map = GameMap(theme, seed=seed, level=level)
        plan = game_map.plan
        reach = flow_field(plan.start, plan.cols, plan.rows, game_map.walls, {})
        wanted = [plan.goal, *plan.spots] if theme != "warehouse" else []
        assert all(c in reach for c in wanted), (theme, level, seed)
        assert theme != "hospital" or set(plan.spots) - plan.indoor, "the yard can be reached"
        world = World(game_map, seed=seed, team=("survivor",) * 4)
        for player in world.players:
            assert not world.blocked(player.pos, config.PLAYER_RADIUS, player.pos, planks=False), (theme, level)
        assert plan.cols * plan.rows > 1.5 * config.MAP_SIZE[0] * config.MAP_SIZE[1], (theme, "much bigger")
        if theme == "warehouse":
            assert len(game_map.layout.interior) > 2.5 * len(GameMap(theme, seed=seed).layout.interior)
            assert len(game_map.barricade_cells) >= 8 and game_map.spawns
        else:
            quest = world.quest
            assert theme == "graveyard" or len(quest.items) + len(quest.npcs) >= quest.need, (theme, level)


def test_maze_dead_ends() -> None:
    def dead_ends(level: int) -> int:
        game_map = GameMap("graveyard", seed=5, level=level)
        count = 0
        for x, y in game_map.plan.squares:
            ways = sum((x + dx, y + dy) not in game_map.walls for dx, dy in ((3, 1), (-1, 1), (1, 3), (1, -1)))
            count += ways == 1
        return count

    few, some, all_of_them = dead_ends(0), dead_ends(1), dead_ends(2)
    assert few < some < all_of_them, (few, some, all_of_them)


def test_quests_can_be_won() -> None:
    for theme in config.THEMES:
        for level in (0, 2):
            world = quest_world(theme, level)
            run(world, 0.5)
            play_quest(world)
            assert world.won and world.over and world.tags >= 30, theme


def test_quest_rules() -> None:
    world = quest_world("forest", 0)
    quest = world.quest
    assert not world.blocked(world.player.pos, 16, world.player.pos, planks=False)
    assert world.blocked(Vector2(quest.sanctuary.center), 16, quest.goal), "no zombie in the safe room"
    world = quest_world("hospital", 0)
    quest = world.quest
    sick = quest.npcs[0]
    world.player.pos.update(sick.pos)
    world.update(DT, Controls())
    assert quest.done == 0 and world.player.hp < world.player.max_hp, "without a syringe it bites"
    quest.carried[0] = 1
    world.player.pos.update(sick.pos)
    world.update(DT, Controls())
    assert quest.done == 1 and quest.carried[0] == 0
    world = quest_world("highway", 1, ("survivor", "survivor"))
    quest = world.quest
    quest.carried[1] = 3
    world.players[1].pos.x += 400  # out of the other's reach
    world.players[1].hp = 0
    before = len(quest.items)
    run(world, 0.1)
    assert len(quest.items) == before + 3 and not quest.carried[1], "the fallen put down what they held"
    for _ in range(int(21 / DT)):
        world.players[0].hp = world.players[0].max_hp
        world.update(DT, Controls(), Controls())
    assert world.players[1].hp > 0, "and get up again next to a team mate"
    world = quest_world("warehouse", 1)
    world.break_left = 0
    world.update(DT, Controls())
    assert sorted(z.boss.title for z in world.zombies if z.boss) == ["Patient Zero", "The Sprinter"]
    world = quest_world("warehouse", 2)
    world.break_left = 0
    world.update(DT, Controls())
    assert sum(1 for z in world.zombies if z.boss) == 8
    assert all(z.pos.distance_to(world.player.pos) < 1400 and not world.seen(z.pos) for z in world.zombies if z.boss), \
        "they arrive from off screen, not from the far end of the map"


def test_quest_hordes() -> None:
    world = quest_world("highway", 2)
    for _ in range(int(60 / DT)):
        world.player.hp = world.player.max_hp
        world.update(DT, Controls())
    assert 8 <= len(world.zombies) <= waves.MOST_ALIVE
    assert min(z.pos.distance_to(world.player.pos) for z in world.zombies) < 600, "they find you"
    world.quest.done = 45
    world.update(DT, Controls())
    assert world.quest.final and {"flyer", "runner"} & set(world.quest.queue)


def quest_replay(theme: str, steps: int = 700) -> int:
    world = quest_world(theme, 2, ("survivor", "juggernaut"), seed=11)
    for step in range(steps):
        turn = Vector2(1, 0).rotate(step * 0.7)
        keys = [Controls(Vector2(turn), world.players[i].pos + turn * 200, step % 9 == 0, True) for i in range(2)]
        for player in world.players:
            player.hp = player.max_hp
        world.update(coop.TICK, *keys)
    return world.checksum()


def test_quests_are_deterministic() -> None:
    random.seed()
    here = [quest_replay(theme) for theme in ("forest", "hospital")]
    code = "import pygame, test_game; pygame.init(); pygame.display.set_mode((8, 8)); " \
           "print(test_game.quest_replay('forest'), test_game.quest_replay('hospital'))"
    there = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                           env=os.environ | {"PYTHONHASHSEED": "7"}, cwd=Path(__file__).parent)
    assert [int(n) for n in there.stdout.split()[-2:]] == here


def test_quest_screens() -> None:
    screen = pygame.display.get_surface()
    for theme in config.THEMES:
        scene = PlayScene(TitleScene, theme, level=1)
        for _ in range(90):
            scene.update(DT)
        scene.draw(screen)
        scene.world.player.pos.update(scene.world.quest.goal)
        scene.draw(screen)
        scene.world.won = True
        scene.draw(screen)
    title = TitleScene()
    title.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_q))
    title.draw(screen)
    title.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    assert title.next.world.quest and title.next.level == 0
    TitleScene.mode = 0


def test_briefing_holds_the_start() -> None:
    screen = pygame.display.get_surface()
    for level in (None, 1):
        for theme in config.THEMES:
            scene = PlayScene(TitleScene, theme, level=level, briefing=True)
            scene.draw(screen)
            scene.update(DT)
            assert scene.world.time == 0, "nothing moves while you read"
            scene.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))
            scene.update(DT)
            assert scene.world.time > 0


def test_boss_introduction() -> None:
    world = new_world()
    boss = world.spawn_boss(bosses.BOSSES[0], world.player.pos + Vector2(3000, 0))
    world.update(DT, Controls())
    assert not world.slow_left, "not before it is on screen"
    boss.pos.update(world.player.pos + Vector2(200, 0))
    world.update(DT, Controls())
    assert world.slow_left == config.BOSS_INTRO and world.banner == [bosses.BOSSES[0]]
    scene = PlayScene(TitleScene, "forest", world)
    scene.draw(pygame.display.get_surface())
    before = world.time
    run(world, config.BOSS_INTRO + 0.1)
    assert world.time - before > config.BOSS_INTRO and world.slow_left <= 0
    run(world, 0.1)
    assert world.slow_left <= 0, "each boss is introduced once"


def test_quest_outro() -> None:
    screen = pygame.display.get_surface()
    scene = PlayScene(TitleScene, "highway", level=0)
    world = scene.world
    for i in range(5):
        world.spawn("walker", world.player.pos + Vector2(150 + i * 40, 0))
    world.earned, world.quest.done = 120, world.quest.need
    scene.update(DT)
    assert world.won and scene.recorded
    for _ in range(int(1 / DT)):
        scene.update(DT)
    assert 0 < len(world.zombies) < 5, "they burst one after another"
    scene.draw(screen)
    scene.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))
    assert scene.next is None, "not before the figures are shown"
    for _ in range(int(config.OUTRO_DONE / DT)):
        scene.update(DT)
    scene.draw(screen)
    assert not world.zombies
    scene.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
    assert isinstance(scene.next, TitleScene)


def test_scores() -> None:
    scores.file().unlink(missing_ok=True)
    run_ = {"name": "Mika", "theme": "forest", "mode": 0, "won": False, "wave": 7, "kills": 90, "seconds": 300.0,
            "tags": 50, "money": 900, "players": 1}
    assert scores.record(**run_)
    assert not scores.record(**run_ | {"wave": 3})
    assert scores.record(**run_ | {"wave": 12, "name": "Ren"})
    assert [r["wave"] for r in scores.best(0)] == [12, 7, 3]
    assert scores.record(**run_ | {"mode": 2, "won": True, "seconds": 500.0})
    assert scores.record(**run_ | {"mode": 2, "won": True, "seconds": 400.0}), "a quest is about speed"
    assert not scores.record(**run_ | {"mode": 2, "won": False, "seconds": 10.0})
    assert [r["seconds"] for r in scores.best(2)] == [400.0, 500.0, 10.0]
    page = ScoresScene(TitleScene)
    page.draw(pygame.display.get_surface())
    page.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_n, mod=0))
    page.draft = ""
    page.handle(pygame.event.Event(pygame.TEXTINPUT, text="Ash"))
    page.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))
    assert Profile.load().name == "Ash"
    page.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
    assert isinstance(page.next, TitleScene)
    scores.file().write_bytes(b"not a database")
    assert scores.best(0) == [] and not scores.record(**run_), "a damaged file is not a crash"
    scores.file().unlink()


def test_coop_quest_over_sockets() -> None:
    """The host's mode reaches the guest, and both play the same quest on the same map."""
    real_leave, zerotier.leave = zerotier.leave, lambda: None
    host = coop.Host("127.0.0.1", "K7QF2M", "survivor", port=47655)
    try:
        guest = coop.Client("127.0.0.1", "K7QF2M", "survivor", port=47655)
        until(lambda: len(host.characters) == 2, host.poll)
        host.theme, host.mode = "highway", 3
        start = host.start()
        got: list = []
        until(lambda: any(m["type"] == "start" for m in got), lambda: got.extend(guest.poll()))
        at = next(i for i, m in enumerate(got) if m["type"] == "start")
        ours = CoopPlayScene(TitleScene, host, start)
        theirs = CoopPlayScene(TitleScene, guest, coop.room(got[at]), got[at + 1:])
        assert theirs.world.quest.need == 50 and ours.world.map.walls == theirs.world.map.walls
        ours.world.hold = theirs.world.hold = 0.0
        for _ in range(120):
            ours.update(coop.TICK)
            theirs.update(coop.TICK)
        until(lambda: theirs.world.checksum() == ours.world.checksum(), lambda: theirs.update(coop.TICK))
        assert not theirs.lost and ours.turns >= 120
        theirs.draw(pygame.display.get_surface())
        ours.session.close()
    finally:
        host.close()
        zerotier.leave = real_leave


def test_coop_rejects_nonsense() -> None:
    good = coop.clean(coop.idle() | {"acts": [["buy_item", "medkit"], ["throw", [1, 2]]]})
    assert good["acts"] == [["buy_item", "medkit"], ["throw", [1, 2]]]
    for bad in ({"acts": [["leave", 0]]}, {"acts": [["buy_gun", 99]]}, {"acts": [["buy_gun", -1]]},
                {"acts": [["reload"]] * 17}, {"aim": [float("nan"), 0]}, {"aim": "xy"}, {"move": [1]}):
        try:
            coop.clean(coop.idle() | bad)
        except coop.BAD:
            continue
        raise AssertionError(f"accepted {bad}")
    assert coop.parse_code(" 1a2b3c4d5e-k7qf2m ") == ("1a2b3c4d5e", "K7QF2M")
    assert coop.parse_code(coop.join_code("0a0b0c0d0e", coop.new_secret()))
    assert not coop.parse_code("hello") and not coop.parse_code("1a2b3c4d5e-000000")


def until(ready, *steps) -> None:
    deadline = time.monotonic() + 15
    while not ready():
        assert time.monotonic() < deadline, "timed out"
        for step in steps:
            step()
        time.sleep(0.005)


def test_coop_over_sockets() -> None:
    """A real host and guest on this PC, from the code to a disconnect."""
    screen = pygame.display.get_surface()
    host = coop.Host("127.0.0.1", "K7QF2M", "survivor", port=0)
    intruder = coop.Client("127.0.0.1", "WRONG2", "survivor", port=host.port)
    until(lambda: intruder.error, host.poll, intruder.poll)
    assert intruder.error == "Wrong code" and host.characters == ["survivor"]

    guest = coop.Client("127.0.0.1", "K7QF2M", "juggernaut", port=host.port)
    heard = []
    until(lambda: heard, host.poll, lambda: heard.extend(guest.poll()))
    assert coop.room(heard[0]) == {"theme": "forest", "mode": 0, "characters": ["survivor", "juggernaut"], "you": 1,
                                   "names": ["Player", "Player"], "ready": [False, False]}

    assert not host.begin_countdown(), "nobody starts over someone who is not ready"
    guest.send({"type": "ready", "ready": True})
    until(lambda: host.all_ready, host.poll)
    assert host.begin_countdown() and not host.counted_down, "three seconds first"
    guest.send({"type": "ready", "ready": False})
    until(lambda: host.starts_at is None, host.poll)
    guest.send({"type": "ready", "ready": True})
    guest.send({"type": "name", "name": "  Rin\u202e <3!  "})
    until(lambda: host.all_ready and host.names[1] == "Rin 3", host.poll)
    assert host.begin_countdown()
    host.starts_at = 0.0
    assert host.counted_down

    start = host.start()
    got = []
    until(lambda: any(m["type"] == "start" for m in got), lambda: got.extend(guest.poll()))
    at = next(i for i, m in enumerate(got) if m["type"] == "start")
    ours = CoopPlayScene(TitleScene, host, start)
    theirs = CoopPlayScene(TitleScene, guest, coop.room(got[at]), got[at + 1:])
    assert theirs.names == ["Player", "Rin 3"]
    assert ours.world.hold == theirs.world.hold == config.BRIEFING, "both read what to do first"
    ours.world.hold = theirs.world.hold = 0.0
    assert ours.world.local == 0 and theirs.world.local == 1
    theirs.act("skip_break")
    real_leave, zerotier.leave = zerotier.leave, lambda: None  # never touch this PC's ZeroTier
    for frame in range(240):
        theirs.fire_pressed = frame % 20 == 0
        ours.update(coop.TICK)
        theirs.update(coop.TICK)
        time.sleep(0.002)
    until(lambda: theirs.world.checksum() == ours.world.checksum(), lambda: theirs.update(coop.TICK))
    assert ours.world.wave == 1, "the guest's key press reached the host"
    assert not theirs.lost, theirs.lost
    assert theirs.world.checksum() == ours.world.checksum(), "both see the same fight"
    for scene in (ours, theirs):
        scene.draw(screen)
        scene.shop_open = True
        scene.draw(screen)
        scene.shop_open, scene.paused = False, True
        scene.draw(screen)
        scene.paused = False

    theirs.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
    theirs.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
    assert not theirs.paused, "Esc opens and closes the menu"
    theirs.world.players[0].hp = theirs.world.players[1].hp = 0.0
    theirs.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
    assert theirs.next and theirs.session.closed, "leaving from the death screen closes the link"
    until(lambda: ours.world.players[1].gone, lambda: ours.update(coop.TICK))
    ours.session.close()
    zerotier.leave = real_leave


def test_coop_menu() -> None:
    screen = pygame.display.get_surface()
    saved = zerotier.ready, zerotier.leave
    zerotier.ready, zerotier.leave = lambda: False, lambda: None
    try:
        menu = CoopScene(TitleScene)
        until(lambda: menu.state == "setup", lambda: menu.update(DT))
        for state in ("working", "setup", "menu", "code", "error"):
            menu.state = state
            menu.draw(screen)
        menu.host = coop.Host("127.0.0.1", "K7QF2M", "survivor", port=0)
        menu.code, menu.state = "0a0b0c0d0e-K7QF2M", "lobby"
        menu.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN, mod=0))
        menu.draw(screen)
        assert menu.host.theme == "highway"
        menu.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_n, mod=0))
        assert menu.typing
        menu.draft = ""
        menu.handle(pygame.event.Event(pygame.TEXTINPUT, text="Mika"))
        menu.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))
        assert menu.host.names == ["Mika"] and Profile.load().name == "Mika"
        menu.draw(screen)
        menu.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))
        assert menu.countdown == 3 and menu.next is None
        menu.draw(screen)
        menu.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
        assert menu.countdown is None and menu.next is None, "the countdown can be called off"
        menu.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))
        menu.host.starts_at = 0.0
        menu.update(DT)
        assert isinstance(menu.next, CoopPlayScene)
        menu.next.session.close()
    finally:
        zerotier.ready, zerotier.leave = saved


def test_names() -> None:
    assert clean_name("  Ash   the\tBrave_of the North ") == "Ash theBrave_o"
    assert clean_name("<>/\\") == "" and clean_name(None) == "None"
    profile = Profile.load()
    profile.rename("!!!")
    assert profile.name, "a name with nothing usable in it keeps the old one"


def test_zerotier_addresses_and_setup() -> None:
    assert zerotier.NETWORK == "ffba08ba08000000" and len(zerotier.NETWORK) == 16
    assert zerotier.host_address("89e92ceee5") == "fcf7:ba08:ba89:e92c:eee5::1"
    script = zerotier.setup_script(Path("C:/Users/O'Brien/zerotier.token"), Path("C:/Games/My Game/Z-Siege.exe"))
    assert '"' not in script, "it travels inside double quotes"
    assert "O''Brien" in script and "-Program 'C:" in script and "Get-AuthenticodeSignature" in script
    calls = []
    saved = zerotier.api
    zerotier.api = lambda method, path, patience=5: calls.append((method, path)) or {
        "address": "89e92ceee5", "assignedAddresses": ["x/40"]}
    try:
        assert zerotier.ready() and zerotier.join() == "89e92ceee5"
        zerotier.leave()
    finally:
        zerotier.api = saved
    assert ("POST", f"/network/{zerotier.NETWORK}") in calls and calls[-1][0] == "DELETE"


def test_zerotier_errors() -> None:
    """A key only administrators can read must not hide what really went wrong, and a busy
    service is waited for."""
    folder = Path(tempfile.mkdtemp())
    (folder / "token").write_text("k")
    (folder / "authtoken.secret").mkdir()  # reading a folder fails like reading a locked file
    saved = zerotier.user_token, zerotier._service_folder, zerotier._direct.open, zerotier.api
    zerotier.user_token, zerotier._service_folder = lambda: folder / "token", lambda: folder

    def busy(*args, **kwargs):
        raise TimeoutError("timed out")

    zerotier._direct.open = busy
    try:
        try:
            zerotier.api("GET", "/status")
        except OSError as error:
            assert isinstance(error, TimeoutError), error
        answers = iter([TimeoutError(), {}, {"assignedAddresses": ["x"]}, {"address": "89e92ceee5"}])

        def slow(method, path, patience=5):
            answer = next(answers)
            if isinstance(answer, OSError):
                raise answer
            return answer

        zerotier.api = slow
        assert zerotier.join() == "89e92ceee5"
    finally:
        zerotier.user_token, zerotier._service_folder, zerotier._direct.open, zerotier.api = saved


def test_network_waits() -> None:
    """A loader, nothing clickable, and after the limit the player gets the game back."""
    screen = pygame.display.get_surface()
    stopped, dropped = threading.Event(), []
    task = Task(lambda cancel: cancel.wait(5) and stopped.set(), limit=0.05)
    until(lambda: task.overdue, lambda: None)
    task.stop()
    until(lambda: task.done and stopped.is_set(), lambda: None)
    late = threading.Event()
    task = Task(lambda cancel: late.wait(5) and "room", discard=dropped.append)
    task.stop()
    late.set()
    until(lambda: task.done, lambda: None)
    assert dropped == ["room"] and task.value is None, "a room that opens too late is closed again"

    saved = zerotier.ready, zerotier.join, zerotier.leave
    left = threading.Event()
    zerotier.ready = lambda: True

    def never_joins(cancel=None, **_):
        cancel.wait(5)
        raise OSError("Stopped")

    zerotier.join = never_joins
    zerotier.leave = left.set
    try:
        menu = CoopScene(TitleScene)
        until(lambda: menu.state == "menu", lambda: menu.update(DT))
        menu._create()
        assert menu.busy
        menu.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
        menu.draw(screen)
        assert menu.next is None, "nothing works while it loads"
        menu.deadline = 0.0
        menu.update(DT)
        assert isinstance(menu.next, TitleScene) and "minute" in menu.next.notice
        menu.next.draw(screen)
        until(left.is_set, lambda: None)

        left.clear()
        leaving = Leaving(TitleScene)
        leaving.draw(screen)
        until(lambda: leaving.next, lambda: leaving.update(DT))
        assert left.is_set() and isinstance(leaving.next, TitleScene)
    finally:
        zerotier.ready, zerotier.join, zerotier.leave = saved


def test_update_gives_up() -> None:
    screen = pygame.display.get_surface()
    saved, updates.current = updates.current, updates.Updater()
    updater = updates.current
    try:
        updater.checking, updater.deadline = True, time.monotonic() + 60
        title = TitleScene()
        title.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_c))
        title.draw(screen)
        assert title.next is None, "nothing works while it loads"
        updater.deadline = 0.0
        title.update(DT)
        assert not updater.busy
        updater.offer = updates.newer(release("v9.9.9"), "o/g")
        updater.state, updater.deadline = "downloading", 0.0
        title.update(DT)
        assert not updater.pending and "minute" in updater.notice
        title.draw(screen)
    finally:
        updates.current = saved


def test_starting_gear_and_buy_back() -> None:
    Path(os.environ["ZSIEGE_SAVE"]).unlink(missing_ok=True)
    profile = Profile.load()
    profile.bank(1000)
    assert profile.stock("rifle") and profile.stock("mine") and not profile.stock("rifle")
    assert Profile.load().loadout == {"rifle": 1, "mine": 1}
    world = World(GameMap("forest", seed=1), seed=1, loadout=profile.loadout)
    assert world.player.gun.spec.key == "rifle" and world.player.throwables == {"mine": 1}
    profile.use_loadout()
    assert Profile.load().loadout == {}

    zombie = world.spawn("walker", world.player.pos + Vector2(40, 0))
    world.player.hurt(1000)
    world.act(0, "buy_back")
    assert zombie not in world.zombies and world.player.hp == world.player.max_hp
    world.player.hurt(1000)
    assert world.player.hp == world.player.max_hp, "untouchable"


def test_wire_in_pairs_and_pay() -> None:
    Path(os.environ["ZSIEGE_SAVE"]).unlink(missing_ok=True)
    profile = Profile.load()
    profile.bank(1000)
    for packed in (2, 4, 5):
        assert profile.stock("wire") and profile.loadout["wire"] == packed
    assert not profile.stock("wire")
    for left in (4, 2, 0):
        assert profile.unstock("wire") and profile.loadout.get("wire", 0) == left
    assert profile.tags == 1000, "sold back for what they cost"

    world = new_world()
    world.money = 1000
    assert world.buy_throwable("wire") and world.player.throwables["wire"] == 2
    assert waves.thrift(1) == 1.0 and waves.thrift(20) == waves.thrift(50) == 0.5


def main() -> None:
    pygame.init()
    pygame.display.set_mode((config.WIDTH, config.HEIGHT))
    assert frame_index(0.75, 10, 6) == 1 and frame_index(2, 10, 6, loop=False) == 5
    for test in [f for name, f in globals().items() if name.startswith("test_")]:
        test()
        print("ok", test.__name__)


if __name__ == "__main__":
    main()
