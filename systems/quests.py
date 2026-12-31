"""Quest mode: one job per location, in place of waves. Part of the simulation, so every co-op
machine runs it alike: randomness only from world.rng.
"""

import math
from dataclasses import dataclass

from pygame import Rect, Vector2

from entities.projectile import Effect
from entities.zombie import KINDS
from systems import bosses, characters, waves
from systems.pathfinding import flow_field

DIFFICULTIES = ("Peaceful", "Contagious", "Deadly")
# a run's mode number. New ones are added at the end: best scores are filed under these
MODES = ("Survival: Peaceful", "Quest: Peaceful", "Quest: Contagious", "Quest: Deadly",
         "Survival: Contagious", "Survival: Deadly")
SURVIVAL = (0, 4, 5)  # the mode of each difficulty
QUESTS = (1, 2, 3)
MODE_ORDER = SURVIVAL + QUESTS  # as they are offered to a player
NEED = (10, 20, 50)
TAGS = (30, 75, 200)  # dog tags for finishing
WAVE = (2, 6, 11)  # which survival wave the zombies are as tough as
MONEY = (500, 800, 1200)
CARRY = 5  # fuel cans or syringes in hand, and survivors following
TRAIL = 20.0  # px between two footprints a follower steps on
REVIVE = 20.0  # seconds a downed team mate stays down

ABOUT = {
    "forest": "Forest Rescue: bring {n} survivors to the safe room",
    "highway": "Highway Fill: carry {n} cans of fuel to the helicopter",
    "hospital": "Hospital Cure: find syringes and cure {n} of the sick",
    "graveyard": "Graveyard Escape: find the way out of the maze",
    "warehouse": "Warehouse Bosses: kill {bosses}",
}
BOSS_ROUNDS = (((0,), (1,)), ((0, 1), (6, 7)), (range(8), range(8)))
BOSS_WAVE = (4, 8, 12)
BOSS_MONEY = (2500, 4000, 6000)
BOSS_BREAK = 15.0
BOSS_WITHIN = 1400.0  # px: a boss walks in from no farther than this

# what comes, before and after the job is 80 % done: (kind, weight)
EARLY = (
    (("walker", 6), ("runner", 3), ("bloater", 1)),
    (("walker", 5), ("runner", 4), ("bloater", 2), ("brute", 1), ("flyer", 1)),
    (("walker", 4), ("runner", 5), ("bloater", 2), ("brute", 2), ("flyer", 1), ("splitter", 1)),
)
LATE = (
    (("walker", 3), ("runner", 4), ("flyer", 3), ("bloater", 1), ("brute", 1)),
    (("walker", 2), ("runner", 5), ("flyer", 4), ("bloater", 2), ("brute", 2), ("splitter", 1), ("tanker", 1)),
    (("walker", 1), ("runner", 6), ("flyer", 4), ("bloater", 3), ("brute", 3), ("splitter", 1),
     ("summoner", 2), ("tanker", 2)),
)
ALIVE = (30, 60, waves.MOST_ALIVE)  # most at once
HORDE = (11, 25, 36)
HORDE_EVERY = (30.0, 19.0, 14.0)
TRICKLE = (3.0, 1.5, 0.9)
# how much the dead gain by the end of the job: (speed, damage, health, the slow ones catch up with walkers)
RAGE = ((0.0, 0.0, 0.0, False), (0.2, 0.5, 0.35, True), (0.3, 0.8, 0.6, True))
RAGE_SPEED = 185.0  # px/s: rage alone never makes anything faster than this; a survivor does 170
BOSS_AT = ((0.8,), (0.5, 0.8), (0.0, 0.5, 0.8, 0.8))  # share of the job done when each boss arrives
BOSS_POOL = (3, 5, 8)  # how far down the list of bosses they are drawn from
BOSS_HP = (0.6, 0.5, 0.4)  # of a full boss: these come on top of everything else
BOSS_GRACE = 15.0  # seconds before even the first one
SIGHT = 9  # tiles the maze is uncovered around a player, on the mini map and for how far the job is


def split(mode: int) -> tuple[bool, int]:
    """(is it a quest, which difficulty)"""
    return (True, QUESTS.index(mode)) if mode in QUESTS else (False, SURVIVAL.index(mode))


def mode_of(quest: bool, difficulty: int) -> int:
    return (QUESTS if quest else SURVIVAL)[difficulty]


def brief(theme: str, mode: int) -> tuple[str, str]:
    """What a run of this mode is, and what stands in the way."""
    quest, difficulty = split(mode)
    if not quest:
        return (("Survive the waves for as long as you can", "Bigger, tougher waves. Dog tags x1.5",
                 "Huge waves that hit hard. Dog tags x2")[difficulty], "A boss every tenth wave.")
    threat = "" if theme == "warehouse" else (
        "A boss arrives at 80%.", "Bosses at 50% and 80%. The dead grow as you progress.",
        "A boss early, one at 50%, two at 80%. The dead grow fast.")[difficulty]
    return about(theme, difficulty), threat


def about(theme: str, level: int) -> str:
    return ABOUT[theme].format(n=NEED[level], bosses=("two bosses, one at a time", "two pairs of bosses",
                                                      "every boss at once, twice")[level])


@dataclass
class Npc:
    pos: Vector2
    look: int  # which of the four civilians
    leader: int = -1  # the player being followed; -1 waits
    angle: float = 0.0
    anim: float = 0.0
    bite: float = 0.0


class Quest:
    reach = 48.0  # tiles: how far from a player the zombies' way-finding goes
    title = "QUEST"

    def __init__(self, world) -> None:
        self.level = world.map.level
        self.plan = world.map.plan
        self.need = NEED[self.level]
        self.done = 0
        self.goal = world.map.centre(self.plan.goal)
        self.sanctuary: Rect | None = None
        self.items: list[Vector2] = []
        self.npcs: list[Npc] = []
        self.carried = [0] * len(world.players)
        self.down = [0.0] * len(world.players)
        self.queue: list[str] = []
        self.horde_in = 25.0
        self.trickle_in = 8.0
        self.spawn_in = 0.0
        self.sweep_in = 2.0
        self.final = False  # the last push has started
        self.peak = 0.0  # the furthest the job has been: dropping what you carry calms nothing
        self.rage = 0  # peak in tenths
        self.sent = 0  # bosses so far
        self.lineup = world.rng.sample(bosses.BOSSES[:BOSS_POOL[self.level]], len(BOSS_AT[self.level]))
        self._near: tuple = (None, [])  # flow field it was made from, cells to spawn on
        world.wave = WAVE[self.level]
        world.in_wave = True
        for player in world.players:
            player.money = MONEY[self.level]

    # -- each step -------------------------------------------------------

    def update(self, world, dt: float) -> None:
        world.wave_time += dt
        self._revive(world, dt)
        self.step(world, dt)
        self._rise(world)
        self.pressure(world, dt)
        self._send_boss(world)
        self._sweep(world, dt)
        if self.done >= self.need and not world.won:
            self.win(world)

    def step(self, world, dt: float) -> None:
        """The job itself."""

    def win(self, world) -> None:
        world.won = True
        world.tags += TAGS[self.level]

    @property
    def collected(self) -> int:
        """What is done, and what is on its way."""
        return self.done

    @property
    def progress(self) -> float:
        return min(1.0, self.collected / self.need)

    def dropped(self, world, index: int) -> None:
        """A player fell or left: what they held is put down where they are."""
        self.carried[index] = 0

    def _revive(self, world, dt: float) -> None:
        for i, player in enumerate(world.players):
            if player.hp > 0:
                self.down[i] = 0.0
                continue
            if self.down[i] == 0.0:
                self.dropped(world, i)
            self.down[i] += dt
            mates = world.standing()
            if self.down[i] >= REVIVE and mates and not player.gone:
                player.hp = player.max_hp
                player.pos.update(mates[0].pos)
                characters.restock(player.character, player)
                world.effects.append(Effect("summon", player.pos, 0.5))

    # -- zombies ---------------------------------------------------------

    def pressure(self, world, dt: float) -> None:
        level = self.level
        late = self.peak >= 0.8
        self.horde_in -= dt
        self.trickle_in -= dt
        self.spawn_in -= dt
        if late and not self.final:
            self.final, world.wave = True, WAVE[level] + 2
            self.queue += self._pick(world, HORDE[level] * 2)
            self.horde_in = HORDE_EVERY[level]
            world.events.append("horde")
        if self.horde_in <= 0:
            self.queue += self._pick(world, HORDE[level] + int(self.peak * HORDE[level]))
            self.horde_in = HORDE_EVERY[level]
            world.events.append("horde")
        if self.trickle_in <= 0:
            self.trickle_in = TRICKLE[level]
            if len(world.zombies) < ALIVE[level] // 2:
                self.queue += self._pick(world, 1)
        del self.queue[ALIVE[level]:]  # a long stand does not bank an endless army
        if self.queue and self.spawn_in <= 0 and len(world.zombies) < ALIVE[level]:
            spot = self.spawn_point(world)
            if spot:
                world.spawn(self.queue.pop(), spot)
                self.spawn_in = 0.2

    def _rise(self, world) -> None:
        """Every tenth of the job done, the dead already here grow, and more of them come."""
        self.peak = max(self.peak, self.progress)
        rage = int(self.peak * 10)
        if rage <= self.rage:
            return
        self.rage = rage
        for player in world.players:  # a quest's stand-in for a new wave
            if not player.gone:
                world.resupply(player)
        if self.level:
            for zombie in world.zombies:
                self.toughen(world, zombie, fresh=False)
            self.queue += self._pick(world, HORDE[self.level] // 2)
            world.events.append("horde")

    def toughen(self, world, zombie, fresh: bool = True) -> None:
        """The further the job, the faster and harder the dead. Bosses are as they are."""
        speed, damage, health, catch_up = RAGE[self.level]
        rage = self.rage / 10
        if zombie.boss or not rage or not self.level:
            return
        wave = max(world.wave, 1)
        base = zombie.kind.speed
        if catch_up:  # in the end a tanker comes on as fast as a walker
            base += max(0.0, KINDS["walker"].speed - base) * rage
        usual = waves.speed_scale(wave) * world.hard[2]
        zombie.speed_scale = usual * (1 + speed * rage)
        zombie.speed = min(base * zombie.speed_scale, max(RAGE_SPEED, zombie.kind.speed * usual))
        zombie.damage = zombie.kind.damage * waves.damage_scale(wave) * world.hard[3] * (1 + damage * rage)
        if fresh:
            zombie.hp = zombie.max_hp = zombie.max_hp * (1 + health * rage)

    def _send_boss(self, world) -> None:
        due = BOSS_AT[self.level]
        if self.sent >= len(due) or self.peak < due[self.sent] or world.wave_time < BOSS_GRACE:
            return
        spot = self.spawn_point(world)
        if spot:
            zombie = world.spawn_boss(self.lineup[self.sent], spot)
            zombie.hp = zombie.max_hp = zombie.max_hp * BOSS_HP[self.level]
            self.sent += 1

    def _pick(self, world, count: int) -> list[str]:
        pool = (LATE if self.final else EARLY)[self.level]
        return world.rng.choices([k for k, _ in pool], [w for _, w in pool], k=count)

    def spawn_point(self, world) -> Vector2 | None:
        """A walk away, and off everyone's screen."""
        field = world._field
        if self._near[0] is not field:
            walls, safe = world.map.walls, self.sanctuary
            self._near = (field, [c for c, far in field.items() if 11 <= far <= 40 and c not in walls
                                  and not (safe and safe.collidepoint(world.map.centre(c)))])
        cells = self._near[1]
        if not cells:
            return None
        for _ in range(8):
            spot = world.map.centre(world.rng.choice(cells))
            if not world.seen(spot):
                return spot
        return spot

    def _sweep(self, world, dt: float) -> None:
        """Zombies left far behind are taken off the board, so they do not hold up new ones."""
        self.sweep_in -= dt
        if self.sweep_in > 0:
            return
        self.sweep_in = 2.0
        players = world.standing()
        for zombie in world.zombies:
            if not zombie.boss and players and world.map.cell_of(zombie.pos) not in world._field \
                    and all(zombie.pos.distance_squared_to(p.pos) > 1300 * 1300 for p in players):
                zombie.dead = True

    # -- what the player is told -----------------------------------------

    def objective(self, world) -> tuple[str, str]:
        return self.title, ""

    def target(self, world) -> Vector2 | None:
        """Where the arrow for the player at this keyboard points."""
        return None

    def _nearest(self, pos: Vector2, spots: list) -> Vector2 | None:
        return min(spots, key=pos.distance_squared_to, default=None)

    def state(self) -> tuple:
        return (self.done, self.rage, self.sent, len(self.queue), tuple(self.carried), tuple((n.pos.x, n.pos.y) for n in self.npcs),
                len(self.items))


def _scatter(world, spots: list, count: int, spacing: float) -> list:
    """count cells out of spots, spread apart, closer together only if they must be."""
    order = list(spots)
    world.rng.shuffle(order)
    chosen: list = []
    while True:
        for cell in order:
            if len(chosen) == count:
                return chosen
            if all(math.dist(cell, other) >= spacing for other in chosen):
                chosen.append(cell)
        if spacing <= 0:
            return chosen
        spacing = spacing - 2 if spacing > 2 else 0


class Rescue(Quest):
    def __init__(self, world) -> None:
        super().__init__(world)
        x, y, w, h = self.plan.safe
        tile = world.map.tile
        self.sanctuary = Rect(x * tile, y * tile, w * tile, h * tile)
        self.npcs = [Npc(world.map.centre(c), i % 4) for i, c in
                     enumerate(_scatter(world, self.plan.spots, self.need, 10))]
        self.saved: list[Npc] = []
        self.trails: list[list[Vector2]] = [[] for _ in world.players]

    @property
    def collected(self) -> int:
        return self.done + sum(1 for n in self.npcs if n.leader >= 0)

    def following(self, index: int) -> list[Npc]:
        return [n for n in self.npcs if n.leader == index]

    def dropped(self, world, index: int) -> None:
        for npc in self.following(index):
            npc.leader = -1

    def step(self, world, dt: float) -> None:
        for i, player in enumerate(world.players):
            if player.hp <= 0:
                continue
            trail = self.trails[i]
            if not trail or player.pos.distance_squared_to(trail[-1]) >= TRAIL * TRAIL:
                trail.append(Vector2(player.pos))
                del trail[:-24]
            line = self.following(i)
            for npc in self.npcs:
                if npc.leader < 0 and len(line) < CARRY and npc.pos.distance_squared_to(player.pos) < 48 * 48:
                    npc.leader = i
                    line.append(npc)
                    world.events.append("follow")
            for place, npc in enumerate(line):  # each walks in the leader's footprints, so never into a wall
                back = 2 + place * 2
                spot = trail[-back] if len(trail) >= back else trail[0]
                self._walk(npc, spot, player.speed * 1.15 * dt)
        for npc in [n for n in self.npcs if n.leader >= 0 and self.sanctuary.collidepoint(n.pos)]:
            self.npcs.remove(npc)
            column, row = self.done % 9, self.done // 9  # they stand in rows along the back wall
            npc.pos = Vector2(self.sanctuary.x + 30 + column * 56, self.sanctuary.y + 26 + row * 34)
            npc.angle, npc.leader = math.pi / 2, -1
            self.saved.append(npc)
            self.done += 1
            world.events.append("deliver")

    @staticmethod
    def _walk(npc: Npc, spot: Vector2, step: float) -> None:
        toward = spot - npc.pos
        distance = toward.length()
        if distance > 4:
            npc.pos += toward * min(1.0, step / distance)
            npc.angle = math.atan2(toward.y, toward.x)
            npc.anim += step / 190

    def objective(self, world) -> tuple[str, str]:
        mine = len(self.following(world.local))
        note = f"Following you: {mine}/{CARRY}" if mine else "Walk up to survivors, lead them to the safe room"
        return f"RESCUED {self.done}/{self.need}", note

    def target(self, world) -> Vector2 | None:
        waiting = [n.pos for n in self.npcs if n.leader < 0]
        mine = len(self.following(world.local))
        if mine >= CARRY or (mine and not waiting):
            return self.goal
        return self._nearest(world.player.pos, waiting)


class Fetch(Quest):
    """Shared by the quests where something is picked up and used elsewhere."""

    @property
    def collected(self) -> int:
        return self.done + sum(self.carried)

    def dropped(self, world, index: int) -> None:
        pos = world.players[index].pos
        self.items += [pos + Vector2(20 * i - 40, 24) for i in range(self.carried[index])]
        self.carried[index] = 0

    def gather(self, world) -> None:
        for i, player in enumerate(world.players):
            if player.hp <= 0:
                continue
            for item in list(self.items):
                if self.carried[i] < CARRY and item.distance_squared_to(player.pos) < 40 * 40:
                    self.items.remove(item)
                    self.carried[i] += 1
                    world.events.append("pickup")


class Fuel(Fetch):
    def __init__(self, world) -> None:
        super().__init__(world)
        self.items = [world.map.centre(c) for c in _scatter(world, self.plan.spots, self.need + 3, 11)]

    def step(self, world, dt: float) -> None:
        self.gather(world)
        for i, player in enumerate(world.players):
            if player.hp > 0 and self.carried[i] and player.pos.distance_squared_to(self.goal) < 150 * 150:
                self.done = min(self.need, self.done + self.carried[i])
                self.carried[i] = 0
                world.events.append("deliver")

    def objective(self, world) -> tuple[str, str]:
        return (f"FUEL {self.done}/{self.need}",
                f"Carrying {self.carried[world.local]}/{CARRY}  ·  take it to the helicopter")

    def target(self, world) -> Vector2 | None:
        if self.carried[world.local] >= CARRY or not self.items:
            return self.goal
        return self._nearest(world.player.pos, self.items)


class Cure(Fetch):
    def __init__(self, world) -> None:
        super().__init__(world)
        inside = [c for c in self.plan.spots if c in self.plan.indoor]
        outside = [c for c in self.plan.spots if c not in self.plan.indoor]
        total = self.need + max(3, self.need // 5)  # a few to spare
        out = total * 2 // 5
        self.items = [world.map.centre(c) for c in
                      _scatter(world, inside, total - out, 7) + _scatter(world, outside, out, 9)]
        self.npcs = [Npc(world.map.centre(c), 0) for c in _scatter(world, inside, self.need, 6)]

    def step(self, world, dt: float) -> None:
        self.gather(world)
        standing = world.standing()
        if not standing:
            return
        for npc in list(self.npcs):
            npc.bite = max(0.0, npc.bite - dt)
            player = min(standing, key=lambda p: p.pos.distance_squared_to(npc.pos))
            gap = npc.pos.distance_to(player.pos)
            if gap > 260:
                continue
            i = world.players.index(player)
            if gap < 40:
                if self.carried[i]:  # the needle goes in
                    self.carried[i] -= 1
                    self.npcs.remove(npc)
                    self.done += 1
                    world.effects.append(Effect("summon", npc.pos, 0.6))
                    world.events.append("cure")
                elif npc.bite <= 0:
                    npc.bite = 1.2
                    player.hurt(8 + 4 * self.level)
                    world.events.append("hurt")
                continue
            toward = (player.pos - npc.pos) / gap
            world.move(npc.pos, toward * 55 * dt, 16)
            npc.angle = math.atan2(toward.y, toward.x)
            npc.anim += dt

    def objective(self, world) -> tuple[str, str]:
        held = self.carried[world.local]
        note = f"Syringes {held}/{CARRY}  ·  touch a sick one to cure it" if held else "Find a syringe"
        return f"CURED {self.done}/{self.need}", note

    def target(self, world) -> Vector2 | None:
        if self.carried[world.local]:
            return self._nearest(world.player.pos, [n.pos for n in self.npcs])
        return self._nearest(world.player.pos, self.items)


class Escape(Quest):
    reach = 60.0

    def __init__(self, world) -> None:
        super().__init__(world)
        self.need = 1
        self.way: dict = {}  # steps to the gate, from anywhere
        self.walkable: set = set()
        self.lit: set = set()  # what has been uncovered, as on the mini map
        self.walked: set = set()
        self.enough = 1  # as much as the shortest way to the gate uncovers
        self.disc = [(x, y) for x in range(-SIGHT, SIGHT + 1) for y in range(-SIGHT, SIGHT + 1)
                     if x * x + y * y <= SIGHT * SIGHT]

    @property
    def progress(self) -> float:
        return 1.0 if self.done else min(0.99, len(self.lit) / self.enough)

    def _around(self, cell: tuple) -> set:
        return {(cell[0] + x, cell[1] + y) for x, y in self.disc} & self.walkable

    def _measure(self, world) -> None:
        cols, rows = world.map.cols, world.map.rows
        self.way = flow_field(self.plan.goal, cols, rows, world.map.walls, {})
        self.walkable = {(x, y) for x in range(cols) for y in range(rows)} - world.map.walls
        cell, route = self.plan.start, set()
        while self.way[cell] > 0:
            route |= self._around(cell)
            x, y = cell
            cell = min(((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)), key=lambda c: self.way.get(c, math.inf))
        self.enough = max(1, len(route | self._around(cell)))

    def step(self, world, dt: float) -> None:
        if not self.way:
            self._measure(world)
        for player in world.standing():
            cell = world.map.cell_of(player.pos)
            if cell not in self.walked:
                self.walked.add(cell)
                self.lit |= self._around(cell)
            if player.pos.distance_squared_to(self.goal) < 90 * 90:
                self.done = 1

    def objective(self, world) -> tuple[str, str]:
        return "ESCAPE THE GRAVEYARD", "Find the gate. Some paths lead nowhere."


class Bosses(Quest):
    reach = None  # bosses come from anywhere, so way-finding covers the whole map

    def __init__(self, world) -> None:
        super().__init__(world)
        self.rounds = BOSS_ROUNDS[self.level]
        self.need = len(self.rounds)
        self.fighting = False
        world.wave = BOSS_WAVE[self.level]
        world.in_wave, world.break_left = False, BOSS_BREAK
        for player in world.players:
            player.money = BOSS_MONEY[self.level]

    def update(self, world, dt: float) -> None:
        if not self.fighting:
            world.break_left -= dt
            if world.break_left > 0:
                return
            self.fighting, world.in_wave, world.wave_time = True, True, 0.0
            world.events.append("wave")
            players = world.standing()
            near = [s for s in world.map.spawns  # looked up once: the list is long
                    if any(s.distance_squared_to(p.pos) < BOSS_WITHIN ** 2 for p in players) and not world.seen(s)]
            for number in self.rounds[self.done]:
                world.spawn_boss(bosses.BOSSES[number], world.rng.choice(near or world.map.spawns))
            for player in world.players:
                if not player.gone:  # every round starts fresh
                    player.hp = player.max_hp
                    world.resupply(player)
            return
        world.wave_time += dt
        if any(z.boss and not z.dead for z in world.zombies):
            return
        self.done += 1
        self.fighting = False
        world.in_wave, world.break_left = False, BOSS_BREAK
        world.tags += waves.tags(world.wave)
        world.bolts.clear()
        world.pools.clear()
        world.earned += waves.clear_bonus(world.wave) * 4
        for player in world.players:
            player.money += waves.clear_bonus(world.wave) * 4
            if not player.gone and player.hp <= 0:
                player.hp = player.max_hp
        if self.done >= self.need:
            self.win(world)
        else:
            world.events.append("clear")

    def objective(self, world) -> tuple[str, str]:
        if self.fighting:
            alive = sum(1 for z in world.zombies if z.boss)
            return f"BOSS ROUND {self.done + 1}/{self.need}", f"{alive} to kill"
        return f"ROUND {self.done + 1} IN {math.ceil(world.break_left)}s", "Space: start now    B: shop"

    def target(self, world) -> Vector2 | None:
        return self._nearest(world.player.pos, [z.pos for z in world.zombies if z.boss])


def create(world) -> Quest:
    kinds = {"forest": Rescue, "highway": Fuel, "hospital": Cure, "graveyard": Escape, "warehouse": Bosses}
    return kinds[world.map.theme](world)
