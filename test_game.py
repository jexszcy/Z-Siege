"""Run: python test_game.py"""

import os

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

import pygame
from pygame import Vector2

import config
from engine.animation import frame_index
from entities.zombie import KINDS
from maps.map_loader import GameMap
from systems import waves
from systems.weapons import WEAPONS, Gun
from systems.world import Controls, World
from ui.game_scene import PlayScene
from ui.main_menu import TitleScene
from ui.shop import ammo_button, gun_button

DT = 1 / 60
PISTOL, SMG, SHOTGUN, RIFLE, SNIPER = range(5)


def new_world(theme: str = "forest") -> World:
    world = World(GameMap(theme), seed=1)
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

    # A wall stops the bullet.
    hidden = world.spawn("walker", Vector2(2, 2) * 48)
    player.pos.update(world.map.centre((8, 4)))
    wall = world.map.centre((7, 4))
    assert (7, 4) in world.map.walls
    hidden.pos.update(wall - Vector2(100, 0))
    before = hidden.hp
    player.gun.bloom = 0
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
    run(world, 10, move=Vector2(1, 1))
    cell = world.map.cell_of(world.player.pos)
    assert cell not in world.map.walls and cell[0] < 19 and cell[1] < 11, "walls hold"


def test_repair() -> None:
    world = new_world()
    barricade = world.barricades[0]
    barricade.hp = 0
    world.player.pos.update(Vector2(barricade.rect.center) + Vector2(0, 60))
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
    """In every location, every spawn point and every kind must be able to break in."""
    for theme, name in ((t, k) for t in config.THEMES for k in KINDS):
        world = new_world(theme)
        for spawn in world.map.spawns:
            world.spawn(name, spawn)
        for _ in range(round(150 / DT)):
            world.player.hp = config.PLAYER_HP  # immortal
            world.update(DT, Controls())
            if all(z.attacking and z.pos.distance_to(world.player.pos) < 90 for z in world.zombies[:1]):
                break
        assert world.zombies[0].pos.distance_to(world.player.pos) < 90, (theme, name)
        assert any(not b.intact for b in world.barricades), (theme, name)


def test_every_location() -> None:
    """Spawns and the player start in the open, and barricades are not buried under props."""
    for theme in config.THEMES:
        world = new_world(theme)
        for pos in (*world.map.spawns, world.map.start):
            assert world.map.cell_of(pos) not in world.map.walls, (theme, pos)
        assert not world.map.walls & set(world.barricade_at), theme


def test_hurt_and_death() -> None:
    world = new_world()
    zombie = world.spawn("brute", world.player.pos)
    run(world, 1.5)
    assert world.player.hp == config.PLAYER_HP - KINDS["brute"].damage
    world.damage_zombie(zombie, 1e6)
    world.zombies.clear()
    run(world, config.REGEN_DELAY + 4)
    assert world.player.hp == config.PLAYER_HP
    world.player.hurt(1e6)
    assert world.over


def test_waves_and_money() -> None:
    walker, runner, brute, bloater = (KINDS[n] for n in ("walker", "runner", "brute", "bloater"))
    assert runner.speed > walker.speed > brute.speed and runner.damage < walker.damage < brute.damage
    assert brute.hp > walker.hp > runner.hp and bloater.blast_damage > 0
    assert [waves.wave_size(w) for w in (1, 2, 3)] == [6, 10, 14]
    assert waves.reward("brute", 5) > waves.reward("runner", 5) > waves.reward("walker", 5) > waves.reward("walker", 1)

    world = World(GameMap("forest"), seed=2)
    seen = {}
    for wave in range(1, 9):
        world.skip_break()
        world.update(DT, Controls())
        assert world.wave == wave and world.in_wave
        seen[wave] = {*world.queue, *(z.kind.name for z in world.zombies)}
        world.queue.clear()
        for zombie in list(world.zombies):
            world.damage_zombie(zombie, 1e9)
        world.zombies.clear()
        world.update(DT, Controls())
        assert not world.in_wave
    assert seen[1] == {"walker"}
    assert "runner" in seen[3] and "brute" in seen[5] and "bloater" in seen[7]


def test_shop_and_switching() -> None:
    world = new_world()
    assert not world.buy_gun(SMG), "no money"
    world.money = 10_000
    assert world.buy_gun(SMG) and world.player.gun.spec.name == "SMG"
    assert not world.buy_gun(SMG)
    assert world.buy_gun(SHOTGUN)
    assert world.money == 10_000 - WEAPONS[SMG].price - WEAPONS[SHOTGUN].price
    world.switch(1)
    assert world.player.gun.spec.name == "Pistol"
    world.switch(-1)
    assert world.player.gun.spec.name == "Shotgun"
    assert not world.buy_ammo(SHOTGUN), "already full"
    world.player.gun.reserve = 0
    assert world.buy_ammo(SHOTGUN) and world.player.gun.reserve == WEAPONS[SHOTGUN].reserve
    assert not world.buy_ammo(RIFLE), "gun not owned"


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

    send(scene, pygame.MOUSEBUTTONDOWN, button=1, pos=(900, 360))
    send(scene, pygame.MOUSEBUTTONUP, button=1, pos=(900, 360))
    assert gun.rounds == 14, "left click fires"
    assert scene.world.player.flash > 0, "and shows a muzzle flash"
    send(scene, pygame.MOUSEBUTTONDOWN, button=3, pos=(900, 360))
    assert gun.reloading, "right click reloads"

    scene.world.money = 5000
    send(scene, pygame.KEYDOWN, key=pygame.K_b)
    assert scene.shop_open
    send(scene, pygame.MOUSEBUTTONDOWN, button=1, pos=gun_button(SMG).center)
    assert scene.world.player.owned("SMG") and gun.rounds == 14, "shop click buys, never fires"
    scene.world.player.gun.reserve = 0
    send(scene, pygame.MOUSEBUTTONDOWN, button=1, pos=ammo_button(SMG).center)
    assert scene.world.player.gun.reserve == WEAPONS[SMG].reserve
    scene.draw(pygame.display.get_surface())
    send(scene, pygame.KEYDOWN, key=pygame.K_b)
    assert not scene.shop_open

    send(scene, pygame.MOUSEWHEEL, y=-1)
    assert scene.world.player.gun.spec.name == "Pistol", "wheel changes gun"

    send(scene, pygame.KEYDOWN, key=pygame.K_ESCAPE)
    assert scene.paused
    scene.draw(pygame.display.get_surface())
    send(scene, pygame.KEYDOWN, key=pygame.K_q)
    assert isinstance(scene.next, TitleScene)

    scene.world.player.hurt(1e6)
    scene.paused = False
    scene.draw(pygame.display.get_surface())
    send(scene, pygame.KEYDOWN, key=pygame.K_RETURN)
    assert isinstance(scene.next, PlayScene) and not scene.next.world.over


def main() -> None:
    pygame.init()
    pygame.display.set_mode((config.WIDTH, config.HEIGHT))
    assert frame_index(0.75, 10, 6) == 1 and frame_index(2, 10, 6, loop=False) == 5
    for test in [f for name, f in globals().items() if name.startswith("test_")]:
        test()
        print("ok", test.__name__)


if __name__ == "__main__":
    main()
