"""The simulation. No rendering or input handling here, so it runs headless in tests."""

import math
import random
from dataclasses import dataclass, field

from pygame import Vector2

import config
from entities.player import Player
from entities.projectile import Bullet, Casing, Effect
from entities.zombie import KINDS, Zombie
from maps.generator import Cell, GameMap
from systems import items, waves
from systems.barricades import Barricade
from systems.pathfinding import flow_search, neighbours
from systems.weapons import WEAPONS, Gun


@dataclass
class Controls:
    move: Vector2 = field(default_factory=Vector2)
    aim: Vector2 = field(default_factory=Vector2)  # world position of the cursor
    fire_pressed: bool = False  # went down this frame
    fire_held: bool = False
    repair: bool = False


def heading(angle: float) -> Vector2:
    return Vector2(math.cos(angle), math.sin(angle))


def segment_hit(start: Vector2, end: Vector2, centre: Vector2, radius: float) -> float | None:
    """Position (0..1) along the segment where it comes within radius of centre."""
    line = end - start
    length = line.length_squared()
    t = 0.0 if length == 0 else min(1.0, max(0.0, (centre - start).dot(line) / length))
    return t if (start + line * t).distance_squared_to(centre) <= radius * radius else None


class World:
    def __init__(self, game_map: GameMap, seed: int | None = None) -> None:
        self.map = game_map
        self.rng = random.Random(seed)
        self.player = Player(game_map.start)
        self.barricades = [Barricade(cells) for cells in game_map.barricade_cells]
        self.barricade_at: dict[Cell, Barricade] = {c: b for b in self.barricades for c in b.cells}
        self.zombies: list[Zombie] = []
        self.bullets: list[Bullet] = []
        self.casings: list[Casing] = []
        self.effects: list[Effect] = []
        self.events: list[str] = []  # sound cues, drained by the scene each frame
        self.money = config.START_MONEY
        self.kills = 0
        self.wave = 0
        self.in_wave = False
        self.break_left = config.FIRST_BREAK
        self.queue: list[str] = []
        self.spawn_timer = 0.0
        self.repairing: Barricade | None = None
        self._field: dict[Cell, float] = {}
        self._field_timer = 0.0
        self._field_goal: Cell | None = None
        self._search = None  # flow field being built, a slice per frame

    @property
    def over(self) -> bool:
        return self.player.hp <= 0

    @property
    def remaining(self) -> int:
        return len(self.queue) + len(self.zombies)

    # -- actions ---------------------------------------------------------

    def reload(self) -> None:
        if self.player.gun.start_reload():
            self.events.append("reload")

    def switch(self, step: int) -> None:
        if self.player.switch(step):
            self.events.append("switch")

    def buy_gun(self, index: int) -> bool:
        spec = WEAPONS[index]
        if self.player.owned(spec.name) or self.money < spec.price:
            return False
        self.money -= spec.price
        self.player.gun.cancel_reload()
        self.player.guns.append(Gun(spec))
        self.player.index = len(self.player.guns) - 1
        self.events.append("buy")
        return True

    def buy_ammo(self, index: int) -> bool:
        spec = WEAPONS[index]
        gun = self.player.owned(spec.name)
        if not gun or gun.reserve is None or self.money < spec.ammo_price:
            return False
        self.money -= spec.ammo_price
        gun.add_ammo()
        self.events.append("buy")
        return True

    def upgrade_gun(self, index: int) -> bool:
        gun = self.player.owned(WEAPONS[index].name)
        if not gun or gun.upgrade_price is None or self.money < gun.upgrade_price:
            return False
        self.money -= gun.upgrade_price
        gun.stars += 1
        self.events.append("buy")
        return True

    def buy_item(self, key: str) -> bool:
        item = items.BY_KEY[key]
        cost = items.price(item, self.player)
        if cost is None or self.money < cost:
            return False
        self.money -= cost
        items.apply(item, self.player)
        self.events.append("buy")
        return True

    def skip_break(self) -> None:
        if not self.in_wave:
            self.break_left = 0.0

    # -- simulation ------------------------------------------------------

    def update(self, dt: float, controls: Controls) -> None:
        if self.over:
            return
        self._update_waves(dt)
        self._update_player(dt, controls)
        self._update_bullets(dt)
        self._update_zombies(dt)
        for casing in self.casings:
            casing.update(dt)
        for effect in self.effects:
            effect.age += dt
        for barricade in self.barricades:
            barricade.alarm = max(0.0, barricade.alarm - dt)
        self.casings = [c for c in self.casings if c.life > 0][-150:]
        self.effects = [e for e in self.effects if e.age < e.life]

    def _update_waves(self, dt: float) -> None:
        if not self.in_wave:
            self.break_left -= dt
            if self.break_left <= 0:
                self.wave += 1
                self.in_wave = True
                self.queue = waves.composition(self.wave, self.rng)
                self.spawn_timer = 0.0
                self.events.append("wave")
            return
        self.spawn_timer -= dt
        if self.queue and self.spawn_timer <= 0 and len(self.zombies) < config.MAX_ALIVE:
            self.spawn(self.queue.pop(), self.spawn_point())
            self.spawn_timer = waves.spawn_interval(self.wave)
        if not self.queue and not self.zombies:
            self.in_wave = False
            self.break_left = config.BREAK_TIME

    def spawn_point(self) -> Vector2:
        """Anywhere outside the walls, as long as the player cannot see it appear."""
        here = self.player.pos
        half_w, half_h = config.WIDTH / config.ZOOM / 2 + 40, config.HEIGHT / config.ZOOM / 2 + 40
        hidden = [s for s in self.map.spawns if abs(s.x - here.x) > half_w or abs(s.y - here.y) > half_h]
        return self.rng.choice(hidden or self.map.spawns)

    def spawn(self, name: str, pos: Vector2) -> Zombie:
        wave = max(self.wave, 1)
        jitter = Vector2(self.rng.uniform(-10, 10), self.rng.uniform(-10, 10))
        kind = KINDS[name]
        start = pos + jitter
        if self.blocked(start, kind.radius, start):
            start = Vector2(pos)  # never begin life wedged in a wall
        zombie = Zombie(kind, start, waves.hp_scale(wave), waves.reward(name, wave))
        self.zombies.append(zombie)
        return zombie

    def blocked(self, pos: Vector2, radius: float, old: Vector2, planks: bool = True) -> bool:
        """Would a circle at pos overlap a wall, or (with planks) a barricade it was not already inside?"""
        tile = self.map.tile
        for x in range(int((pos.x - radius) // tile), int((pos.x + radius) // tile) + 1):
            for y in range(int((pos.y - radius) // tile), int((pos.y + radius) // tile) + 1):
                barricade = self.barricade_at.get((x, y)) if planks else None
                if (x, y) not in self.map.walls and not (barricade and barricade.intact):
                    continue
                near = Vector2(min(max(pos.x, x * tile), (x + 1) * tile), min(max(pos.y, y * tile), (y + 1) * tile))
                if pos.distance_squared_to(near) >= radius * radius:
                    continue
                # Planks nailed back around someone must not trap them.
                if barricade and old.distance_squared_to(near) < radius * radius:
                    continue
                return True
        return False

    def move(self, pos: Vector2, delta: Vector2, radius: float, player: bool = False) -> None:
        """Move in place, one axis at a time so circles slide along walls.

        The player climbs through barricades, and stops half a screen from the map edge
        so the camera can keep them centred without showing the void.
        """
        width, height = self.map.cols * self.map.tile, self.map.rows * self.map.tile
        margins = (config.WIDTH / config.ZOOM / 2, config.HEIGHT / config.ZOOM / 2) if player else (radius, radius)
        for axis, limit in ((0, width), (1, height)):
            target = Vector2(pos)
            target[axis] = min(max(target[axis] + delta[axis], margins[axis]), limit - margins[axis])
            if not self.blocked(target, radius, pos, planks=not player):
                pos[axis] = target[axis]

    def _update_player(self, dt: float, controls: Controls) -> None:
        player = self.player
        player.since_hurt += dt
        player.flash = max(0.0, player.flash - dt)
        if player.since_hurt > config.REGEN_DELAY:
            player.hp = min(player.max_hp, player.hp + config.REGEN_RATE * dt)

        moving = controls.move.length_squared() > 0
        if moving:
            self.move(player.pos, controls.move.normalize() * player.speed * dt, config.PLAYER_RADIUS,
                      player=True)
            player.walk_time += dt
        else:
            player.walk_time = 0.0
        aim = controls.aim - player.pos
        if aim.length_squared() > 1:
            player.angle = math.atan2(aim.y, aim.x)

        self.repairing = self.repair_target() if controls.repair else None
        for gun in player.guns:
            if gun.update(dt, player.reload_rate) and gun.spec.per_shell:
                self.events.append("shell")
        # An empty gun reloads by itself as long as there is ammo for it.
        if not player.gun.rounds and player.gun.start_reload():
            self.events.append("reload")
        if self.repairing:  # no shooting while nailing, but a reload carries on
            before = self.repairing.hp
            self.repairing.repair(dt * player.repair_rate)
            if int(before // 10) != int(self.repairing.hp // 10):
                self.events.append("repair")
            return

        gun = player.gun
        offsets = gun.fire(controls.fire_pressed, controls.fire_held, moving)
        if offsets is None:
            if controls.fire_pressed and not gun.rounds and not gun.reloading:
                self.events.append("dry")
            return
        self.bullets += [Bullet(player.pos, player.angle + offset, gun.spec, gun.damage_scale) for offset in offsets]
        if gun.spec.style == "bullet":
            self.casings.append(Casing(player.pos + heading(player.angle) * 18, player.angle))
        self.move(player.pos, heading(player.angle) * -gun.spec.recoil_push, config.PLAYER_RADIUS, player=True)
        player.flash = config.FLASH_TIME
        self.events.append(gun.spec.name)

    def repair_target(self) -> Barricade | None:
        damaged = [
            b for b in self.barricades
            if b.hp < config.BARRICADE_HP and b.distance_to(self.player.pos) <= config.REPAIR_REACH
        ]
        return min(damaged, key=lambda b: b.distance_to(self.player.pos), default=None)

    def wall_fraction(self, start: Vector2, end: Vector2) -> float | None:
        """Where along the segment a wall is first met. Bullets pass between the planks."""
        steps = int(start.distance_to(end) // 6) + 1
        for i in range(steps + 1):
            point = start.lerp(end, i / steps)
            if (int(point.x // self.map.tile), int(point.y // self.map.tile)) in self.map.walls:
                return i / steps
        return None

    def _update_bullets(self, dt: float) -> None:
        alive = []
        width, height = self.map.cols * self.map.tile, self.map.rows * self.map.tile
        for bullet in self.bullets:
            end = bullet.pos + bullet.velocity * dt
            wall = self.wall_fraction(bullet.pos, end)
            hits = []
            for zombie in self.zombies:
                t = segment_hit(bullet.pos, end, zombie.pos, zombie.kind.radius)
                if t is not None and id(zombie) not in bullet.hit and (wall is None or t <= wall):
                    hits.append((t, id(zombie), zombie))
            stopped = False
            impact = None  # where a rocket goes off
            for t, key, zombie in sorted(hits, key=lambda h: h[:2]):
                if zombie.dead:
                    continue
                if bullet.spec.blast:
                    impact, stopped = bullet.pos.lerp(end, t), True
                    break
                bullet.hit.add(key)
                self._hit(zombie, bullet)
                if bullet.pierce == 0:
                    stopped = True
                    break
                bullet.pierce -= 1
            bullet.travelled += bullet.pos.distance_to(end)
            done = bullet.travelled >= bullet.spec.reach or not (0 <= end.x <= width and 0 <= end.y <= height)
            if wall is not None and not stopped:
                stopped = True
                where = bullet.pos.lerp(end, wall)
                if bullet.spec.blast:
                    impact = where
                elif bullet.spec.style == "bullet":
                    self.effects.append(Effect("spark", where, 0.15))
            if bullet.spec.blast and done and not stopped:
                impact = Vector2(end)
            if impact is not None:
                self.blast(impact, bullet.spec.blast, bullet.damage)
            bullet.pos = end
            if not stopped and not done:
                alive.append(bullet)
        self.bullets = alive
        self.zombies = [z for z in self.zombies if not z.dead]

    def blast(self, pos: Vector2, radius: float, damage: float) -> None:
        """A rocket: full damage at the centre, half at the rim. It spares the player and the planks."""
        # ponytail: the blast goes through walls; add a line-of-sight test if that gets abused.
        self.effects.append(Effect("blast", pos, 0.4, data="fire"))
        self.events.append("explode")
        for zombie in self.zombies:
            gap = max(0.0, zombie.pos.distance_to(pos) - zombie.kind.radius)
            if not zombie.dead and gap <= radius:
                self.damage_zombie(zombie, damage * (1 - 0.5 * gap / radius))

    def _hit(self, zombie: Zombie, bullet: Bullet) -> None:
        if bullet.spec.style == "flame":
            zombie.burn = 2.0
            zombie.burn_dps = max(zombie.burn_dps, bullet.spec.burn * bullet.scale)
            self.damage_zombie(zombie, bullet.damage)
            return
        direction = bullet.velocity.normalize()
        self.move(zombie.pos, direction * bullet.spec.knockback * zombie.kind.knockback_taken, zombie.kind.radius)
        self.effects.append(Effect("blood", zombie.pos, 0.25, math.atan2(direction.y, direction.x)))
        self.events.append("hit")
        self.damage_zombie(zombie, bullet.damage)

    def damage_zombie(self, zombie: Zombie, amount: float) -> None:
        zombie.hp -= amount
        if zombie.hp > 0 or zombie.dead:
            return
        zombie.dead = True
        self.kills += 1
        self.money += zombie.reward
        self.effects.append(Effect("corpse", zombie.pos, 8.0, zombie.angle, zombie.kind.name))
        self.events.append("die")
        if zombie.kind.blast_radius:
            self._explode(zombie)

    def _explode(self, source: Zombie) -> None:
        kind = source.kind
        self.effects.append(Effect("blast", source.pos, 0.35))
        self.events.append("explode")
        if self.player.pos.distance_to(source.pos) <= kind.blast_radius:
            self.player.hurt(kind.blast_damage)
        for barricade in self.barricades:
            if barricade.distance_to(source.pos) <= kind.blast_radius:
                barricade.damage(kind.blast_damage)
        for other in self.zombies:
            if not other.dead and other.pos.distance_to(source.pos) <= kind.blast_radius:
                self.damage_zombie(other, kind.blast_damage * 3)

    def _sees_player(self, zombie: Zombie) -> bool:
        """Clear straight walk to the player, wide enough for this body."""
        start, end = zombie.pos, self.player.pos
        if start.distance_squared_to(end) > 400 * 400:
            return False  # follow the flow field; long sight checks cost too much
        steps = int(start.distance_to(end) // 12) + 1
        previous = start
        for i in range(1, steps + 1):
            point = start.lerp(end, i / steps)
            if self.blocked(point, zombie.kind.radius, previous):
                return False
            previous = point
        return True

    def _update_zombies(self, dt: float) -> None:
        self._field_timer -= dt
        goal = self.map.cell_of(self.player.pos)
        # The search covers the whole map: redo it when the player changes tile, or once a second.
        if self._search is None and (self._field_timer <= 0 or (goal != self._field_goal and self._field_timer < 0.75)):
            # Stronger barricades are a longer "detour", so zombies favour broken openings.
            extra = {c: b.hp / 10 for c, b in self.barricade_at.items() if b.intact}
            self._search = flow_search(goal, self.map.cols, self.map.rows, self.map.walls, extra)
            self._field_goal = goal
            self._field_timer = 1.0

        if self._search is not None:
            field = next(self._search)
            if field is not None:
                self._field, self._search = field, None

        for zombie in self.zombies:
            if zombie.burn > 0:
                zombie.burn -= dt
                self.damage_zombie(zombie, zombie.burn_dps * dt)
            if not zombie.dead:
                self._think(zombie, dt)
        self._separate()
        self.zombies = [z for z in self.zombies if not z.dead]

    def _think(self, zombie: Zombie, dt: float) -> None:
        kind, player = zombie.kind, self.player
        zombie.anim += dt
        target, barricade = player.pos, None
        in_reach = zombie.pos.distance_to(player.pos) <= kind.radius + config.PLAYER_RADIUS + 4

        if not in_reach and not self._sees_player(zombie):
            cell = self.map.cell_of(zombie.pos)
            options = [c for c in neighbours(cell, self.map.cols, self.map.rows) if c in self._field]
            if options and self._field.get(cell) != 0:
                def cost(c: Cell) -> float:
                    b = self.barricade_at.get(c)
                    return self._field[c] + (b.hp / 10 if b and b.intact else 0.0)

                step = min(options, key=cost)
                target = self.map.centre(step)
                found = self.barricade_at.get(step)
                if found and found.intact and found.distance_to(zombie.pos) <= kind.radius + 8:
                    barricade = found

        toward = target - zombie.pos
        if toward.length_squared() > 0:
            zombie.angle = math.atan2(toward.y, toward.x)

        zombie.attacking = in_reach or barricade is not None
        if not zombie.attacking:
            # Recover the wind-up slowly: a jostling crowd must not reset the swing forever.
            if zombie.cooldown < kind.interval / 2:
                zombie.cooldown = min(kind.interval / 2, zombie.cooldown + dt / 4)
            if toward.length_squared() > 0:
                self.move(zombie.pos, toward.normalize() * kind.speed * dt, kind.radius)
            return
        zombie.cooldown -= dt
        if zombie.cooldown > 0:
            return
        zombie.cooldown += kind.interval
        if in_reach:
            player.hurt(kind.damage)
            self.events.append("hurt")
        elif barricade:
            barricade.damage(kind.damage)
            self.effects.append(Effect("splinter", zombie.pos.lerp(barricade.rect.center, 0.5), 0.3, zombie.angle))
            self.events.append("wood_break" if not barricade.intact else "wood_hit")

    def _separate(self) -> None:
        for i, a in enumerate(self.zombies):
            for b in self.zombies[i + 1:]:
                gap = a.kind.radius + b.kind.radius
                offset = a.pos - b.pos
                distance = offset.length()
                if distance >= gap:
                    continue
                push = offset / distance if distance else Vector2(1, 0)
                push *= (gap - distance) / 2
                self.move(a.pos, push, a.kind.radius)
                self.move(b.pos, -push, b.kind.radius)
