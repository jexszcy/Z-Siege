"""The simulation. No rendering or input handling here, so it runs headless in tests."""

import math
import random
from dataclasses import dataclass, field

from pygame import Vector2

import config
from entities.player import Player
from entities.projectile import Bolt, Bullet, Casing, Effect, Pickup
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
        self.bolts: list[Bolt] = []
        self.pickups: list[Pickup] = []
        self.born: list[Zombie] = []  # joins after this step, so the blow that made them cannot hit them
        self.events: list[str] = []  # sound cues, drained by the scene each frame
        self.money = config.START_MONEY
        self.kills = 0
        self.wave = 0
        self.wave_time = 0.0  # seconds into the current wave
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
        return len(self.queue) + len(self.zombies) + len(self.born)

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
        self.player.equip()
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
        self._update_bolts(dt)
        self._update_pickups(dt)
        self.zombies += self.born
        self.born.clear()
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
                self.wave_time = 0.0
                self.player.hp = self.player.max_hp  # every wave starts fresh
                self.events.append("wave")
            return
        self.wave_time += dt
        self.spawn_timer -= dt
        if self.queue and self.spawn_timer <= 0 and len(self.zombies) < waves.max_alive(self.wave):
            self.spawn(self.queue.pop(), self.spawn_point())
            self.spawn_timer = waves.spawn_interval(self.wave)
        if not self.queue and not self.zombies and not self.born:
            self.money += waves.clear_bonus(self.wave)
            self.bolts.clear()
            self.events.append("buy")
            self.in_wave = False
            self.break_left = config.BREAK_TIME

    def spawn_point(self) -> Vector2:
        """Anywhere outside the walls, as long as the player cannot see it appear."""
        here = self.player.pos
        zoom = config.ZOOM / self.player.view
        half_w, half_h = config.WIDTH / zoom / 2 + 40, config.HEIGHT / zoom / 2 + 40
        hidden = [s for s in self.map.spawns if abs(s.x - here.x) > half_w or abs(s.y - here.y) > half_h]
        return self.rng.choice(hidden or self.map.spawns)

    def _make(self, name: str, pos: Vector2, jitter: float = 0.0) -> Zombie:
        wave = max(self.wave, 1)
        kind = KINDS[name]
        start = pos + Vector2(self.rng.uniform(-jitter, jitter), self.rng.uniform(-jitter, jitter))
        if not kind.fly_speed and self.blocked(start, kind.radius, start):
            start = Vector2(pos)  # never begin life wedged in a wall
        zombie = Zombie(kind, start, waves.hp_scale(wave), waves.reward(name, wave), waves.speed_scale(wave),
                        waves.damage_scale(wave))
        zombie.flank = self.rng.uniform(-1, 1)
        return zombie

    def spawn(self, name: str, pos: Vector2) -> Zombie:
        zombie = self._make(name, pos, 10)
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

    @staticmethod
    def _edge() -> tuple[float, float]:
        """How close to the map edge the player may stand."""
        zoom = config.ZOOM / config.VIEW_MAX
        return config.WIDTH / zoom / 2, config.HEIGHT / zoom / 2

    def move(self, pos: Vector2, delta: Vector2, radius: float, player: bool = False) -> None:
        """Move in place, one axis at a time so circles slide along walls.

        The player climbs through barricades, and stops half a screen from the map edge
        so the camera can keep them centred without showing the void.
        """
        width, height = self.map.cols * self.map.tile, self.map.rows * self.map.tile
        margins = self._edge() if player else (radius, radius)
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
        before = Vector2(player.pos)
        if moving:
            self.move(player.pos, controls.move.normalize() * player.speed * dt, config.PLAYER_RADIUS,
                      player=True)
            player.walk_time += dt
        else:
            player.walk_time = 0.0
        player.velocity = (player.pos - before) / dt if dt else Vector2()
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
            if (int(point.x // self.map.tile), int(point.y // self.map.tile)) in self.map.tall:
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
                if t is not None and zombie.uid not in bullet.hit and (wall is None or t <= wall):
                    hits.append((t, zombie.uid, zombie))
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
                    # Go off just short of the wall, so the wall shields what is behind it.
                    where -= bullet.velocity.normalize() * 8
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
        self.effects.append(Effect("blast", pos, 0.4, data="fire"))
        self.events.append("explode")
        for zombie in self.zombies:
            gap = max(0.0, zombie.pos.distance_to(pos) - zombie.kind.radius)
            if not zombie.dead and gap <= radius and self.wall_fraction(pos, zombie.pos) is None:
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
        if zombie.kind.splits_into:
            self._split(zombie)
        if self.rng.random() < zombie.kind.drop:
            self._drop(zombie.pos)
        if zombie.kind.blast_radius:
            self._explode(zombie)

    def _split(self, parent: Zombie) -> None:
        aside = heading(parent.angle + math.pi / 2)
        for side in (-1, 1):
            child = self._make(parent.kind.splits_into, parent.pos)
            self.move(child.pos, aside * side * parent.kind.radius, child.kind.radius)
            child.angle = parent.angle
            self.born.append(child)

    def _drop(self, pos: Vector2) -> None:
        """Leave supplies where the player can actually walk to them."""
        needs_ammo = any(g.reserve is not None for g in self.player.guns)
        kind = "ammo" if needs_ammo and self.rng.random() < 0.65 else "med"
        width, height = self.map.cols * self.map.tile, self.map.rows * self.map.tile
        half_w, half_h = self._edge()
        spot = Vector2(min(max(pos.x, half_w), width - half_w), min(max(pos.y, half_h), height - half_h))
        for ring in range(6):  # a flyer can die over a wall or a rock
            for turn in range(8 if ring else 1):
                at = spot + heading(turn * math.tau / 8) * ring * 24
                if not self.blocked(at, config.PLAYER_RADIUS, at, planks=False):
                    self.pickups.append(Pickup(kind, at))
                    return

    def _explode(self, source: Zombie) -> None:
        kind = source.kind
        hurt = kind.blast_damage * source.damage / kind.damage  # grows with the wave like its bite
        self.effects.append(Effect("blast", source.pos, 0.35))
        self.events.append("explode")
        if self.player.pos.distance_to(source.pos) <= kind.blast_radius:
            self.player.hurt(hurt)
        for barricade in self.barricades:
            if barricade.distance_to(source.pos) <= kind.blast_radius:
                barricade.damage(hurt)
        for other in self.zombies:
            if not other.dead and other.pos.distance_to(source.pos) <= kind.blast_radius:
                self.damage_zombie(other, hurt * 3)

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
        zombie.bite = max(0.0, zombie.bite - dt)
        zombie.squeeze = max(0.0, zombie.squeeze - dt)
        zombie.lunge_wait -= dt
        if kind.summons:
            self._summon(zombie, dt)
        if zombie.airborne:
            self._fly(zombie, dt)
            return
        if kind.charges and self._charging(zombie, dt):
            return
        if zombie.lunge > 0 and self._lunging(zombie, dt):
            return
        distance = zombie.pos.distance_to(player.pos)
        in_reach = distance <= kind.radius + config.PLAYER_RADIUS + 4
        if kind.shoot_range and not in_reach and distance <= kind.shoot_range \
                and self.wall_fraction(zombie.pos, player.pos) is None:  # planks do not stop bolts
            self._shoot(zombie)
            if distance <= config.KEEP_DISTANCE:
                zombie.attacking = False  # it may have been clawing at planks a moment ago
                return

        target, barricade = player.pos, None
        sees = not in_reach and self._sees_player(zombie)
        if sees:
            target = self._intercept(zombie, distance)
        elif not in_reach:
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
        if in_reach:
            if zombie.bite <= 0:  # no wind-up: touching the player hurts at once
                zombie.bite = kind.interval
                player.hurt(zombie.damage)
                self.events.append("hurt")
            zombie.swing = 1 - zombie.bite / kind.interval
        elif barricade:
            zombie.cooldown -= dt
            if zombie.cooldown <= 0:
                zombie.cooldown += kind.interval
                barricade.damage(zombie.damage)
                self.effects.append(Effect("splinter", zombie.pos.lerp(barricade.rect.center, 0.5), 0.3, zombie.angle))
                self.events.append("wood_break" if not barricade.intact else "wood_hit")
            zombie.swing = 1 - zombie.cooldown / kind.interval
        else:
            # Recover the wind-up slowly: a jostling crowd must not reset the swing forever.
            if zombie.cooldown < kind.interval / 2:
                zombie.cooldown = min(kind.interval / 2, zombie.cooldown + dt / 4)
            self._unjam(zombie, dt)
            if (sees and distance <= config.LUNGE_RANGE and zombie.lunge_wait <= 0 and waves.tier(self.wave)
                    and not (kind.charges or kind.shoot_range)):
                zombie.lunge = config.LUNGE_WINDUP + config.LUNGE_TIME
                zombie.lunge_wait = config.LUNGE_EVERY
                zombie.lunge_dir = (player.pos - zombie.pos).normalize()
                return
            if toward.length_squared() > 0:
                pace = zombie.speed * (config.HURRY if distance > config.HURRY_BEYOND else 1.0)
                self.move(zombie.pos, toward.normalize() * pace * dt, kind.radius)

    def _intercept(self, zombie: Zombie, distance: float) -> Vector2:
        """Where to run: ahead of the player, each from its own side, so fleeing in a line stops working."""
        rage = waves.tier(max(self.wave, 1))
        aim = self.player.pos + self.player.velocity * min(1.0, distance / zombie.speed) * min(0.8, 0.4 * rage)
        toward = aim - zombie.pos
        if distance > 70 and toward.length_squared() > 0:
            side = Vector2(-toward.y, toward.x).normalize()
            aim += side * zombie.flank * min(distance * 0.6, 150) * (1.0 if rage else 0.4)
        toward = aim - zombie.pos
        if toward.length_squared() == 0:
            return self.player.pos
        step = zombie.pos + toward.normalize() * zombie.kind.radius * 1.5
        return self.player.pos if self.blocked(step, zombie.kind.radius, zombie.pos) else aim

    def _lunging(self, zombie: Zombie, dt: float) -> bool:
        """Crouch, then dash along the line picked at the crouch. False once it may bite as usual."""
        zombie.lunge = max(0.0, zombie.lunge - dt)
        zombie.angle = math.atan2(zombie.lunge_dir.y, zombie.lunge_dir.x)
        zombie.attacking = False
        if zombie.lunge > config.LUNGE_TIME:
            return True
        if zombie.pos.distance_to(self.player.pos) <= zombie.kind.radius + config.PLAYER_RADIUS + 4:
            zombie.lunge = 0.0  # arrived: bite this same step
            return False
        self.move(zombie.pos, zombie.lunge_dir * config.LUNGE_SPEED * dt, zombie.kind.radius)
        return True

    def _unjam(self, zombie: Zombie, dt: float) -> None:
        """Zombies meeting at an opening can wedge each other for good, and the wave would never end."""
        zombie.spot_timer -= dt
        if zombie.spot_timer > 0:
            return
        if zombie.pos.distance_to(zombie.last_spot) < 12:  # a second of walking and going nowhere
            zombie.squeeze = 1.5
        zombie.spot_timer = 1.0
        zombie.last_spot.update(zombie.pos)

    # -- special zombies -------------------------------------------------

    def _fly(self, zombie: Zombie, dt: float) -> None:
        """Straight at the player over everything, then down about two people short."""
        toward = self.player.pos - zombie.pos
        distance = toward.length()
        if distance:
            zombie.angle = math.atan2(toward.y, toward.x)
            zombie.pos += toward * min(1.0, zombie.kind.fly_speed * zombie.speed_scale * dt / distance)
        zombie.attacking = False
        radius = zombie.kind.radius
        nowhere = Vector2(-1e6, -1e6)  # as "old position": planks then count as solid
        if distance <= config.LAND_DISTANCE and not self.blocked(zombie.pos, radius, nowhere) \
                and self._sees_player(zombie):
            zombie.airborne = False
        elif distance <= radius + config.PLAYER_RADIUS and not self.blocked(zombie.pos, radius, zombie.pos, False):
            zombie.airborne = False  # the player is somewhere awkward; come down on top of them

    def _shoot(self, zombie: Zombie) -> None:
        if zombie.bite > 0:
            return
        zombie.bite = zombie.kind.interval
        aim = (self.player.pos - zombie.pos).normalize()
        zombie.angle = math.atan2(aim.y, aim.x)
        self.bolts.append(Bolt(zombie.pos + aim * zombie.kind.radius, aim * config.BOLT_SPEED, zombie.damage))
        self.events.append("bolt")

    def _summon(self, zombie: Zombie, dt: float) -> None:
        zombie.minions = [m for m in zombie.minions if not m.dead]
        if len(zombie.minions) >= config.MAX_MINIONS:
            zombie.summon_in = config.SUMMON_EVERY  # the wait starts when one falls
            return
        zombie.summon_in -= dt
        if zombie.summon_in > 0:
            return
        zombie.summon_in = config.SUMMON_EVERY
        side = heading(zombie.angle + self.rng.choice((-1.6, 1.6, 0.0)))
        minion = self._make(zombie.kind.summons, zombie.pos)
        self.move(minion.pos, side * 34, minion.kind.radius)
        zombie.minions.append(minion)
        self.born.append(minion)
        self.effects.append(Effect("summon", minion.pos, 0.5))
        self.events.append("summon")

    def _charging(self, zombie: Zombie, dt: float) -> bool:
        """Run the tanker's charge. False while it should just walk and bite like the rest."""
        player = self.player
        zombie.charge_timer -= dt
        if zombie.charge == "ready":
            distance = zombie.pos.distance_to(player.pos)
            if zombie.charge_timer > 0 or not 70 < distance <= config.CHARGE_RANGE or not self._sees_player(zombie):
                return False
            # The line is fixed now, at where the player stands: moving off it dodges the charge.
            zombie.charge, zombie.charge_timer = "windup", config.CHARGE_WINDUP
            zombie.charge_dir = (player.pos - zombie.pos) / distance
            zombie.charge_left = distance + 90
            zombie.angle = math.atan2(zombie.charge_dir.y, zombie.charge_dir.x)
            zombie.attacking = False
            self.events.append("charge")
        elif zombie.charge == "windup":
            if zombie.charge_timer <= 0:
                zombie.charge, zombie.charge_hit = "charging", False
        elif zombie.charge == "charging":
            zombie.anim += dt * 2
            step = zombie.charge_dir * config.CHARGE_SPEED * min(zombie.speed_scale, 1.2) * dt
            ahead = zombie.pos + step
            if self.blocked(ahead, zombie.kind.radius, zombie.pos):
                for barricade in self.barricades:
                    if barricade.intact and barricade.distance_to(ahead) <= zombie.kind.radius:
                        barricade.damage(zombie.damage * 2)
                        self.events.append("wood_break" if not barricade.intact else "wood_hit")
                        break
                zombie.charge, zombie.charge_timer = "recover", 1.3  # stunned
                return True
            zombie.pos.update(ahead)
            zombie.charge_left -= step.length()
            if not zombie.charge_hit and zombie.pos.distance_to(player.pos) <= zombie.kind.radius + config.PLAYER_RADIUS:
                zombie.charge_hit = True
                player.hurt(zombie.damage)
                self.move(player.pos, zombie.charge_dir * 45, config.PLAYER_RADIUS, player=True)
                self.events.append("hurt")
            if zombie.charge_left <= 0:
                zombie.charge, zombie.charge_timer = "recover", 1.0
        elif zombie.charge_timer <= 0:  # recovered
            zombie.charge, zombie.charge_timer = "ready", 2.5
        return True

    def _update_bolts(self, dt: float) -> None:
        alive = []
        for bolt in self.bolts:
            end = bolt.pos + bolt.velocity * dt
            bolt.life -= dt
            if segment_hit(bolt.pos, end, self.player.pos, config.PLAYER_RADIUS + 5) is not None:
                self.player.hurt(bolt.damage)
                self.events.append("hurt")
            elif self.wall_fraction(bolt.pos, end) is None and bolt.life > 0:
                bolt.pos = end
                alive.append(bolt)
        self.bolts = alive

    def _update_pickups(self, dt: float) -> None:
        alive = []
        for pickup in self.pickups:
            pickup.life -= dt
            if pickup.pos.distance_to(self.player.pos) <= config.PICKUP_REACH and self._collect(pickup):
                continue
            if pickup.life > 0:
                alive.append(pickup)
        self.pickups = alive

    def _collect(self, pickup: Pickup) -> bool:
        """False leaves it lying: a med kit is not wasted on full health."""
        player = self.player
        if pickup.kind == "med":
            if player.hp >= player.max_hp:
                return False
            player.hp = min(player.max_hp, player.hp + config.MED_DROP_HP)
            text = f"+{config.MED_DROP_HP} health"
        else:
            limited = [g for g in player.guns if g.reserve is not None]
            if not limited:
                return False
            # The gun in hand if it needs ammo at all, else whichever is lowest.
            gun = player.gun if player.gun.reserve is not None else min(limited, key=lambda g: g.reserve / g.spec.reserve)
            rounds = max(1, gun.spec.reserve // 4)
            gun.reserve += rounds
            text = f"+{rounds} {gun.spec.name}"
        self.effects.append(Effect("text", pickup.pos, 1.2, data=text))
        self.events.append("pickup")
        return True

    def _separate(self) -> None:
        # Flyers are overhead, and a charging tanker is not nudged off its line.
        crowd = [z for z in self.zombies if not z.airborne and z.charge != "charging" and not z.squeeze]
        for i, a in enumerate(crowd):
            for b in crowd[i + 1:]:
                gap = a.kind.radius + b.kind.radius
                offset = a.pos - b.pos
                distance = offset.length()
                if distance >= gap:
                    continue
                push = offset / distance if distance else Vector2(1, 0)
                push *= (gap - distance) / 2
                self.move(a.pos, push, a.kind.radius)
                self.move(b.pos, -push, b.kind.radius)
