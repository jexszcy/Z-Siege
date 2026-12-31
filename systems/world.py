"""The simulation. No rendering or input handling here, so it runs headless in tests."""

import math
import random
import zlib
from dataclasses import dataclass, field

from pygame import Vector2

import config
from entities.player import Player
from entities.projectile import Bolt, Bullet, Casing, Effect, Pickup, Pool, Thrown
from entities.zombie import KINDS, Zombie
from maps.generator import Cell, GameMap
from systems import bosses, characters, companions, items, quests, throwables, waves
from systems.barricades import Barricade
from systems.companions import Companion
from systems.pathfinding import flow_search, neighbours
from systems.weapons import CRITS, WEAPONS, Gun

RICOCHETS = 10  # zombies a five-star sniper round jumps to
RICOCHET_REACH = 320.0  # px from one to the next
JACK_PUSH = 12.0  # px per pellet from a five-star Saiga
EMBER_EVERY = 5  # one flame puff in this many leaves the ground burning
EMBER_RADIUS = 40.0
EMBER_TIME = 2.0
NUMBERS_EVERY = 0.25  # seconds between one zombie's damage numbers
MOST_NUMBERS = 40  # on screen at once: more would cost frames and say nothing
RPG_BOMBLET = 0.25  # share of the rocket's damage in each of its bomblets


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
    """One player, or a co-op team running the same simulation on every machine.

    self.player is whoever the code is acting for right now: the one taking an action, or the one a
    zombie is after. Between calls it is the player at this keyboard.
    """

    ACTIONS = ("reload", "switch", "buy_gun", "buy_ammo", "upgrade_gun", "buy_item", "buy_throwable",
               "upgrade_gear", "hand_over", "pick_up", "cycle_throwable", "throw", "skip_break", "buy_back",
               "vanish")
    PLACES = ((0, 0), (72, 0), (-72, 0), (0, 72))  # where a team starts, around the middle

    def __init__(self, game_map: GameMap, seed: int | None = None, character: str = "survivor",
                 team: tuple = (), difficulty: int = 0, loadout: dict | None = None) -> None:
        self.map = game_map
        self.difficulty = difficulty  # survival's; a quest has it in the map's level
        self.rng = random.Random(seed)
        self.players = []
        for key, place in zip(team or (character,), self.PLACES):
            player = Player(game_map.start + Vector2(place) * (0.55 if game_map.level is not None else 1.0))
            player.character = characters.BY_NAME[key]
            player.money = config.START_MONEY
            characters.equip(player.character, player)
            self.players.append(player)
        if loadout:  # bought at home; a team goes without
            characters.supply(self.players[0].character, self.players[0], loadout)
        self.local = 0  # which of them is at this keyboard
        self.companions: list[Companion] = []
        self.player = self.players[0]
        self.barricades = [Barricade(cells) for cells in game_map.barricade_cells]
        self.barricade_at: dict[Cell, Barricade] = {c: b for b in self.barricades for c in b.cells}
        self.zombies: list[Zombie] = []
        self.bullets: list[Bullet] = []
        self.casings: list[Casing] = []
        self.effects: list[Effect] = []
        self.bolts: list[Bolt] = []
        self.pickups: list[Pickup] = []
        self.thrown: list[Thrown] = []
        self.pools: list[Pool] = []
        self.tags = 0  # earned this run
        self.boss_due: bosses.Boss | None = None  # waiting for the wave to thin out
        self.born: list[Zombie] = []  # joins after this step, so the blow that made them cannot hit them
        self.events: list[str] = []  # sound cues, drained by the scene each frame
        self.kills = 0
        self.wave = 0
        self.wave_time = 0.0  # seconds into the current wave
        self.in_wave = False
        self.break_left = config.FIRST_BREAK
        self.queue: list[str] = []
        self.spawn_timer = 0.0
        self._near_solid: set[Cell] | None = None  # cells on or next to a wall or barricade
        self._field: dict[Cell, float] = {}
        self._field_timer = 0.0
        self._field_goal: tuple = ()
        self._search = None  # flow field being built, a slice per frame
        self.won = False
        self.time = 0.0  # seconds of play
        self.earned = 0  # money each player was paid this run
        self.hold = 0.0  # seconds nothing moves yet, while the team reads what to do
        self.slow_left = 0.0  # seconds of slow motion left
        self.banner: list[bosses.Boss] = []  # the bosses being introduced
        self.outro = 0.0  # seconds since the quest was won
        self._pop_timer = 0.6
        self.quest = quests.create(self) if game_map.level is not None else None

    @property
    def hard(self) -> tuple:
        """(how many, health, speed, damage, dog tags) for everything but the bosses."""
        return waves.QUEST_HARD if self.map.level is not None else waves.HARD[self.difficulty]

    @property
    def over(self) -> bool:
        return self.won or not self.standing()

    def standing(self) -> list[Player]:
        return [p for p in self.players if p.hp > 0]

    def touchable(self) -> list[Player]:
        """Who the dead can see and hurt."""
        return [p for p in self.standing() if not p.ghost]

    @property
    def money(self) -> int:
        return self.player.money

    @money.setter
    def money(self, value: int) -> None:
        self.player.money = value

    @property
    def character(self) -> characters.Character:
        return self.player.character

    @character.setter
    def character(self, value: characters.Character) -> None:
        self.player.character = value

    @property
    def repairing(self) -> Barricade | None:
        return self.player.repairing

    @repairing.setter
    def repairing(self, value: Barricade | None) -> None:
        self.player.repairing = value

    def act(self, who: int, name: str, *args) -> None:
        """Do one of the things a player can press a key for. The dead only watch, or buy their way back."""
        viewer, self.player = self.player, self.players[who]
        if name in self.ACTIONS and (self.player.hp > 0) != (name == "buy_back"):
            getattr(self, name)(*args)
        self.player = viewer

    def leave(self, who: int) -> None:
        self.players[who].gone, self.players[who].hp = True, 0.0
        self.companions = [c for c in self.companions if c.owner is not self.players[who]]
        if self.quest:
            self.quest.dropped(self, who)

    def checksum(self) -> int:
        """Equal on every machine while they agree on what happened."""
        state = (self.wave, self.kills, self.rng.getstate()[1][-4:], self.rng.getstate()[1][0],
                 [(p.pos.x, p.pos.y, p.hp, p.money) for p in self.players],
                 [(z.pos.x, z.pos.y, z.hp) for z in self.zombies],
                 [(b.cells[0], b.hp) for b in self.barricades],
                 [(c.pos.x, c.pos.y) for c in self.companions],
                 self.quest.state() if self.quest else ())
        return zlib.crc32(repr(state).encode())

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
        if self.gun_of(spec.name) or self.money < spec.price:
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
        gun = self.gun_of(spec.name)
        if not gun or gun.reserve is None or self.money < spec.ammo_price:
            return False
        self.money -= spec.ammo_price
        gun.add_ammo()
        self.events.append("buy")
        return True

    def upgrade_gun(self, index: int) -> bool:
        gun = self.gun_of(WEAPONS[index].name)
        if not gun or gun.upgrade_price is None or self.money < gun.upgrade_price:
            return False
        self.money -= gun.upgrade_price
        gun.stars += 1
        self.events.append("buy")
        return True

    def buy_item(self, key: str) -> bool:
        item = items.BY_KEY[key]
        cost = items.price(item, self.player, self.barricades)
        if cost is None or self.money < cost:
            return False
        self.money -= cost
        items.apply(item, self.player, self.barricades)
        for friend in self.friends():
            for gun in (friend.sidearm, friend.lent):
                if gun:
                    self.player.fit(gun)
        self.events.append("buy")
        return True

    def buy_throwable(self, key: str) -> bool:
        spec, player = throwables.BY_KEY[key], self.player
        room = throwables.capacity(player, key) - self.owned_count(key)
        if room <= 0 or self.money < spec.price:
            return False
        self.money -= spec.price
        if not player.throwables.get(player.throw_kind):
            player.throw_kind = key
        player.throwables[key] = player.throwables.get(key, 0) + min(spec.pack, room)
        self.events.append("buy")
        return True

    def friends(self) -> list[Companion]:
        return [c for c in self.companions if c.owner is self.player]

    def holder(self, name: str) -> Companion | None:
        """Which of your companions has that gun."""
        return next((c for c in self.friends() if c.lent and c.lent.spec.name == name), None)

    def gun_of(self, name: str) -> Gun | None:
        """A gun you bought, whether it is in your hands or a companion's."""
        friend = self.holder(name)
        return friend.lent if friend else self.player.owned(name)

    def hand_over(self, index: int, slot: int) -> bool:
        """Give a gun to your companion number slot, or take it back if they already hold it."""
        name, friends = WEAPONS[index].name, self.friends()
        gun, holder = self.gun_of(name), self.holder(name)
        if not gun or slot >= len(friends) or (not holder and len(self.player.guns) < 2):  # keep one for yourself
            return False
        taker = friends[slot]
        gun.cancel_reload()
        gun.echo = 0.0
        if holder:
            holder.lent = None
        else:
            current = self.player.gun
            self.player.guns.remove(gun)
            self.player.index = self.player.guns.index(current) if current is not gun \
                else min(self.player.index, len(self.player.guns) - 1)
        if taker is holder:
            self.player.guns.append(gun)
        else:
            if taker.lent:
                self.player.guns.append(taker.lent)
            taker.lent = gun
        self.events.append("switch")
        return True

    def upgrade_gear(self, key: str) -> bool:
        cost = throwables.upgrade_price(self.player, key)
        if cost is None or self.money < cost:
            return False
        self.money -= cost
        if key == "barricade":  # the ones already standing grow with it
            for barricade in self.barricades:
                if barricade.owner is self.player:
                    barricade.hp += config.BARRICADE_HP * config.BARRICADE_STEP
        throwables.upgrade(self.player, key)
        self.events.append("buy")
        return True

    def laid_mines(self) -> list[Thrown]:
        """Your five-star mines on the ground: they come back, so they can be taken back."""
        if not throwables.maxed(self.player, "mine"):
            return []
        return [t for t in self.thrown if t.kind == "mine" and t.owner is self.player]

    def mine_near(self) -> Thrown | None:
        near = [t for t in self.laid_mines()  # one still on its way back cannot be taken
                if t.age >= 0 and t.pos.distance_to(self.player.pos) <= throwables.MINE_REACH]
        return min(near, key=lambda t: t.pos.distance_to(self.player.pos), default=None)

    def laid(self) -> list[Thrown]:
        return [t for t in self.thrown if t.kind == "wire"]

    def owned_count(self, key: str) -> int:
        """In the bag, plus what is set out and can be taken back."""
        out = self.laid() if key == "wire" else self.barricades if key == "barricade" \
            else self.laid_mines() if key == "mine" else []
        mine = sum(1 for thing in out if thing.owner is self.player)
        return self.player.throwables.get(key, 0) + mine

    def wire_near(self) -> Thrown | None:
        reach = throwables.BY_KEY["wire"].radius + config.PLAYER_RADIUS
        near = [t for t in self.laid() if t.pos.distance_to(self.player.pos) <= reach]
        return min(near, key=lambda t: t.pos.distance_to(self.player.pos), default=None)

    def pick_up(self) -> bool:
        """Take what is underfoot, or a barricade you bought, back to set up somewhere else."""
        thing = self.wire_near() or self.mine_near()
        if not thing:
            return self._take_down()
        self.thrown.remove(thing)
        if thing.kind == "wire" and thing.wear:
            self.player.worn.append(thing.wear)  # or picking it up would make it new
        self.player.throwables[thing.kind] = self.player.throwables.get(thing.kind, 0) + 1
        self.player.throw_kind = thing.kind
        self.events.append("switch")
        return True

    def barricade_near(self) -> Barricade | None:
        """One of your own within reach."""
        near = [b for b in self.barricades
                if b.owner is self.player and b.distance_to(self.player.pos) <= config.REPAIR_REACH]
        return min(near, key=lambda b: b.distance_to(self.player.pos), default=None)

    def _take_down(self) -> bool:
        barricade = self.barricade_near()
        if not barricade:
            return False
        if barricade.hp < barricade.max_hp:  # or picking it up would be a free repair
            self.events.append("dry")
            return False
        self.barricades.remove(barricade)
        for cell in barricade.cells:
            del self.barricade_at[cell]
        self._near_solid, self._field_timer = None, 0.0
        for player in self.players:
            if player.repairing is barricade:
                player.repairing = None
        self.player.throwables["barricade"] = self.player.throwables.get("barricade", 0) + 1
        self.player.throw_kind = "barricade"
        self.events.append("switch")
        return True

    def barricade_site(self, aim: Vector2) -> list[Cell] | None:
        """Two tiles across the way just ahead of the player, or None where it cannot stand."""
        toward = aim - self.player.pos
        if not toward.length_squared():
            return None
        if abs(toward.x) > abs(toward.y):
            ahead, across = Vector2(math.copysign(1, toward.x), 0), Vector2(0, 1)
        else:
            ahead, across = Vector2(0, math.copysign(1, toward.y)), Vector2(1, 0)
        tile = self.map.tile
        first = self.map.cell_of(self.player.pos + ahead * tile * 1.2 - across * tile / 2)
        cells = [first, (first[0] + int(across.x), first[1] + int(across.y))]
        free = all(0 <= x < self.map.cols and 0 <= y < self.map.rows and (x, y) not in self.map.walls
                   and (x, y) not in self.barricade_at for x, y in cells)
        return cells if free else None

    def cycle_throwable(self) -> None:
        """Move on to the next kind that is actually in the bag."""
        keys = [t.key for t in throwables.THROWABLES]
        at = keys.index(self.player.throw_kind)
        for step in range(1, len(keys)):
            key = keys[(at + step) % len(keys)]
            if self.player.throwables.get(key):
                self.player.throw_kind = key
                self.events.append("switch")
                return

    def throw(self, aim: Vector2) -> bool:
        player = self.player
        key = player.throw_kind
        if not player.throwables.get(key):
            self.events.append("dry")
            return False
        spec = throwables.BY_KEY[key]
        if key == "wire" and any(t.pos.distance_to(player.pos) < spec.radius for t in self.laid()):
            self.events.append("dry")  # one roll per spot, they do not stack
            return False
        if key == "mine" and len(self.laid_mines()) >= throwables.capacity(player, key):
            self.events.append("dry")  # they never run out, so there is a limit on the ground
            return False
        if key == "barricade":
            cells = self.barricade_site(Vector2(aim))
            if not cells:
                self.events.append("dry")
                return False
        player.throwables[key] -= 1
        if key == "barricade":
            barricade = Barricade(cells)
            barricade.owner = player
            barricade.hp = barricade.max_hp
            self.barricades.append(barricade)
            self.barricade_at.update({c: barricade for c in cells})
            self._near_solid, self._field_timer = None, 0.0
            self.events.append("wood_hit")
        elif key == "wire":
            wire = Thrown(key, player.pos, player.pos, 0.0, 0.0)
            wire.owner = player
            wire.wear = player.worn.pop() if player.worn else 0.0
            self.thrown.append(wire)
            self.events.append("arm")
        elif key == "mine":
            mine = Thrown(key, player.pos, player.pos, 0.0, 0.0)
            mine.owner = player
            self.thrown.append(mine)
            self.events.append("arm")
        else:
            target = Vector2(aim)
            if player.pos.distance_to(target) > throwables.THROW_RANGE:
                target = player.pos + (target - player.pos).normalize() * throwables.THROW_RANGE
            wall = self.wall_fraction(player.pos, target)
            if wall is not None:  # it drops at the foot of anything tall
                target = player.pos.lerp(target, max(0.0, wall - 12 / max(1.0, player.pos.distance_to(target))))
            item = Thrown(key, player.pos, target, spec.fuse or throwables.FLIGHT, throwables.FLIGHT)
            item.owner = player
            self.thrown.append(item)
            self.events.append("throw")
        if not player.throwables[key]:
            self.cycle_throwable()
        return True

    def skip_break(self) -> None:
        if not self.in_wave:
            self.break_left = 0.0

    def buy_back(self) -> None:
        """Up again where you fell: whole, unseen for a while, and the dead close by burst, bar a boss.
        The price is the scene's business: dog tags are not part of the simulation."""
        player = self.player
        player.hp, player.armor = player.max_hp, player.max_armor
        player.ghost = config.GHOST_TIME
        player.since_hurt = 99.0
        self.effects.append(Effect("blast", Vector2(player.pos), 0.6, data="fire", size=config.BUYBACK_BLAST))
        self.events.append("explode")
        for group in (self.zombies, self.born):  # born second: what the blast splits off goes too
            for zombie in group:
                if not (zombie.dead or zombie.boss) and zombie.pos.distance_to(player.pos) <= config.BUYBACK_BLAST \
                        and self.wall_fraction(player.pos, zombie.pos) is None:
                    self.damage_zombie(zombie, zombie.hp)
        self.zombies = [z for z in self.zombies if not z.dead]
        self.born = [z for z in self.born if not z.dead]

    def vanish(self) -> None:
        """The marksman's trick: unseen for a few seconds, and every shot a double critical."""
        player = self.player
        if not player.vanisher or player.vanish_wait:
            return
        player.ghost = max(player.ghost, config.VANISH_TIME)
        player.deadeye = config.VANISH_TIME
        player.vanish_wait = config.VANISH_EVERY
        self.events.append("throw")

    def resupply(self, player: Player) -> None:
        """What a survivor gets back with each wave."""
        lent = [c.lent for c in self.companions if c.owner is player and c.lent]
        characters.restock(player.character, player, self.barricades, lent)

    # -- simulation ------------------------------------------------------

    def update(self, dt: float, *controls: Controls) -> None:
        """One Controls per player, in the order of self.players."""
        if self.hold > 0:
            self.hold -= dt
            return
        if self.won:
            self._outro(dt)
            return
        if self.over:
            return
        self.time += dt
        if self.slow_left > 0:
            self.slow_left -= dt
            dt *= config.SLOWMO
        viewer = self.player
        if self.quest:
            self.quest.update(self, dt)
        else:
            self._update_waves(dt)
        for self.player, wanted in zip(self.players, controls):
            if self.player.hp > 0:
                self._update_player(dt, wanted)
        for friend in self.companions:
            self._update_companion(dt, friend)
        self._update_bullets(dt)
        self._update_thrown(dt)
        self._update_pools(dt)
        self._update_zombies(dt)
        self._update_bolts(dt)
        self._update_pickups(dt)
        self._introduce()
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
        self.player = viewer

    def _introduce(self) -> None:
        """The first time a boss walks onto a screen, everything slows while it is named."""
        for zombie in self.zombies:
            if zombie.boss and not zombie.introduced and self.seen(zombie.pos):
                zombie.introduced = True
                if self.slow_left <= 0:
                    self.banner = []
                self.banner.append(zombie.boss)
                self.slow_left = config.BOSS_INTRO
                self.events.append("boss")

    def _outro(self, dt: float) -> None:
        """The quest is won: what is left of the dead bursts, one after another, in slow motion."""
        self.outro += dt
        slow = dt * config.SLOWMO
        for effect in self.effects:
            effect.age += slow
        for casing in self.casings:
            casing.update(slow)
        self.effects = [e for e in self.effects if e.age < e.life]
        for zombie in self.zombies:
            zombie.anim += slow
        self.bolts.clear()
        self._pop_timer -= dt
        if self.zombies and self._pop_timer <= 0:
            here = self.players[0].pos  # the same on every machine
            zombie = min(self.zombies, key=lambda z: z.pos.distance_squared_to(here))
            self.zombies.remove(zombie)
            self.effects.append(Effect("blast", zombie.pos, 0.35))
            self.effects.append(Effect("corpse", zombie.pos, 8.0, zombie.angle, zombie.kind.name))
            self.events.append("explode")
            self._pop_timer = max(0.05, min(0.25, 2.0 / (len(self.zombies) + 1)))

    def _update_waves(self, dt: float) -> None:
        if not self.in_wave:
            self.break_left -= dt
            if self.break_left <= 0:
                self.wave += 1
                self.in_wave = True
                self.queue = waves.composition(self.wave, self.rng, self.hard[0])
                self.spawn_timer = 0.0
                self.wave_time = 0.0
                self.boss_due = bosses.for_wave(self.wave)
                for player in self.players:
                    if not player.gone:  # every wave patches people up a little and restocks them
                        player.hp = min(player.max_hp, player.hp + player.max_hp * config.WAVE_HEAL) \
                            if player.hp > 0 else player.max_hp / 2
                        self.resupply(player)
                self.events.append("wave")
                if waves.rage(self.wave):
                    self.events.append("rage")  # the dead go wild for this one
            return
        self.wave_time += dt
        self.spawn_timer -= dt
        many = self.hard[0]
        most = min(waves.MOST_ALIVE, round(waves.max_alive(self.wave) * many))
        if self.queue and self.spawn_timer <= 0 and len(self.zombies) < most:
            self.spawn(self.queue.pop(), self.spawn_point())
            self.spawn_timer = waves.spawn_interval(self.wave) / many
        if not self.queue and not self.zombies and not self.born:
            if self.boss_due:
                self.spawn_boss(self.boss_due, self.spawn_point())
                self.boss_due = None
                return
            self.tags += round(waves.tags(self.wave) * self.hard[4])
            self.pools.clear()
            self.earned += waves.clear_bonus(self.wave)
            for player in self.players:
                player.money += waves.clear_bonus(self.wave)
                if not player.gone and player.hp <= 0:
                    player.hp = player.max_hp / 2  # up again in time to shop
            self.bolts.clear()
            self.events.append("clear")
            self.in_wave = False
            self.break_left = config.BREAK_TIME

    def seen(self, spot: Vector2) -> bool:
        """Is it on anyone's screen?"""
        for player in self.standing():
            zoom = config.ZOOM / player.view
            if (abs(spot.x - player.pos.x) <= config.WIDTH / zoom / 2 + 40
                    and abs(spot.y - player.pos.y) <= config.HEIGHT / zoom / 2 + 40):
                return True
        return False

    def spawn_point(self) -> Vector2:
        """Anywhere outside the walls, as long as the player cannot see it appear."""
        for _ in range(40):  # thousands of places, few on screen: try some, do not sift them all
            spot = self.rng.choice(self.map.spawns)
            if not self.seen(spot):
                break
        return spot

    def _make(self, name: str, pos: Vector2, jitter: float = 0.0) -> Zombie:
        wave = max(self.wave, 1)
        kind = KINDS[name]
        start = pos + Vector2(self.rng.uniform(-jitter, jitter), self.rng.uniform(-jitter, jitter))
        if not kind.fly_speed and self.blocked(start, kind.radius, start):
            start = Vector2(pos)  # never begin life wedged in a wall
        _, health, speed, damage, _ = self.hard
        zombie = Zombie(kind, start, waves.hp_scale(wave) * health, waves.reward(name, wave),
                        waves.speed_scale(wave) * speed, waves.damage_scale(wave) * damage)
        if self.quest:
            self.quest.toughen(self, zombie)
        elif waves.rage(wave):
            pace, bite, haste = waves.RAGE_WAVE
            zombie.mad, zombie.haste = True, haste
            zombie.speed_scale *= pace
            zombie.speed = min(zombie.speed * pace, 200.0)
            zombie.damage *= bite
        zombie.flank = self.rng.uniform(-1, 1)
        return zombie

    def spawn(self, name: str, pos: Vector2) -> Zombie:
        zombie = self._make(name, pos, 10)
        self.zombies.append(zombie)
        return zombie

    def spawn_boss(self, boss: bosses.Boss, pos: Vector2) -> Zombie:
        wave = max(self.wave, 1)
        health, speed, damage = bosses.SURVIVAL[self.difficulty]  # a quest's is 0 here: its level is the map's
        boost = bosses.BOOST[self.difficulty if self.map.level is None else self.map.level]
        zombie = Zombie(boss.kind, pos, waves.hp_scale(wave) * health * boost,
                        round(boss.kind.reward * waves.hp_scale(wave) * waves.thrift(wave)),
                        waves.speed_scale(wave) * speed, waves.damage_scale(wave) * damage * boost)
        zombie.speed = min(zombie.speed * boost, max(zombie.speed, bosses.BOOST_SPEED))
        zombie.boss = boss
        zombie.timers = {name: bosses.COOLDOWN.get(name, 0.0) / 2 for name in boss.abilities}
        zombie.timers["horde"] = 3.0
        self.zombies.append(zombie)
        self.events.append("roar")
        return zombie

    @property
    def boss(self) -> Zombie | None:
        return next((z for z in self.zombies if z.boss), None)

    def blocked(self, pos: Vector2, radius: float, old: Vector2, planks: bool = True) -> bool:
        """Would a circle at pos overlap a wall, or (with planks) a barricade it was not already inside?"""
        tile = self.map.tile
        safe = self.quest.sanctuary if planks and self.quest else None
        if safe and safe.left - radius < pos.x < safe.right + radius and safe.top - radius < pos.y < safe.bottom + radius:
            return True  # no zombie sets foot in the safe room
        # Most of the map is open ground, and this is asked a thousand times a step: answer that first.
        if self._near_solid is None:
            self._near_solid = {(x + i, y + j) for x, y in (*self.map.walls, *self.barricade_at)
                                for i in (-1, 0, 1) for j in (-1, 0, 1)}
        if radius <= tile and (int(pos.x // tile), int(pos.y // tile)) not in self._near_solid:
            return False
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
        player.ghost = max(0.0, player.ghost - dt)
        player.deadeye = max(0.0, player.deadeye - dt)
        player.vanish_wait = max(0.0, player.vanish_wait - dt)
        player.flash = max(0.0, player.flash - dt)
        mend = player.boosts.get("regen", 1.0)
        if player.since_hurt > config.REGEN_DELAY / (2 if mend > 1 else 1):
            player.hp = min(player.max_hp, player.hp + config.REGEN_RATE * mend * dt)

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
        for other in player.guns:
            if other is not gun:
                other.echo = 0.0  # a second shot is not saved for later
        free = gun.free_shot(dt, moving, self.rng)
        if free is not None:
            self._volley(gun, free, player, player)
        offsets = gun.fire(controls.fire_pressed, controls.fire_held, moving, self.rng)
        if offsets is None:
            if controls.fire_pressed and not gun.rounds and not gun.reloading:
                self.events.append("dry")
            return
        self._volley(gun, offsets, player, player)

    def _volley(self, gun: Gun, offsets: list[float], shooter: Player | Companion, owner: Player) -> None:
        origin = shooter.pos + gun.side() * heading(shooter.angle + math.pi / 2)
        bullets = [Bullet(origin, shooter.angle + offset, gun.shot, gun.damage_scale) for offset in offsets]
        self._arm_rounds(gun, bullets, owner, sure=shooter is owner and owner.deadeye > 0)
        self.bullets += bullets
        if gun.spec.style == "bullet":
            self.casings.append(Casing(shooter.pos + heading(shooter.angle) * 18, shooter.angle))
        self.move(shooter.pos, heading(shooter.angle) * -gun.spec.recoil_push, config.PLAYER_RADIUS, player=True)
        shooter.flash = config.FLASH_TIME
        self.events.append(gun.spec.key)

    def _recruit(self) -> None:
        """A boss is down: somebody comes out to help."""
        team = [p for p in self.players if not p.gone]
        if len(self.companions) >= companions.MOST or not team:
            return
        owner = team[len(self.companions) % len(team)]
        friend = Companion(self.rng.choice(characters.ROSTER), owner, owner.pos)
        owner.fit(friend.sidearm)
        self.companions.append(friend)
        self.effects.append(Effect("summon", friend.pos, 0.6))
        self.effects.append(Effect("text", friend.pos, 2.5, data=f"{friend.character.name} joins you. T: give them a gun"))
        self.events.append("revive")

    def _pick_spot(self, friend: Companion) -> None:
        """Anywhere round the one they follow, clear of walls and of the other companions."""
        owner = friend.owner
        others = [c.offset for c in self.companions if c is not friend and c.owner is owner]
        for _ in range(8):  # the last try stands, good or not
            offset = heading(self.rng.uniform(0, math.tau)) * self.rng.uniform(companions.NEAR, companions.FAR)
            if all(offset.distance_to(o) >= companions.APART for o in others) \
                    and self.wall_fraction(owner.pos, owner.pos + offset) is None:
                break
        friend.offset, friend.stay = offset, self.rng.uniform(*companions.STAY)

    def _update_companion(self, dt: float, friend: Companion) -> None:
        """Keep near the one they follow and shoot the nearest of the dead in sight."""
        owner = friend.owner
        friend.flash = max(0.0, friend.flash - dt)
        friend.stay -= dt
        if friend.stay <= 0:
            self._pick_spot(friend)
        gap = owner.pos + friend.offset - friend.pos
        distance = gap.length()
        before = Vector2(friend.pos)
        if distance > companions.LOST:
            friend.pos.update(owner.pos)
        elif distance > 8:
            step = min(distance, owner.speed * 1.15 * dt)
            self.move(friend.pos, gap * (step / distance), config.PLAYER_RADIUS, player=True)
        friend.walk_time = friend.walk_time + dt if friend.pos != before else 0.0
        for gun in (friend.sidearm, friend.lent):
            if gun:
                gun.update(dt, owner.reload_rate)
        gun = friend.gun
        if not gun.rounds:
            gun.start_reload()
        target = self._nearest_seen(friend.pos, min(companions.SIGHT, gun.spec.reach))
        if not target:
            friend.angle = owner.angle
            return
        aim = target.pos - friend.pos
        friend.angle = math.atan2(aim.y, aim.x)
        free = gun.free_shot(dt, False, self.rng)
        if free is not None:
            self._volley(gun, free, friend, owner)
        offsets = gun.fire(True, True, False, self.rng)
        if offsets is not None:
            self._volley(gun, offsets, friend, owner)

    def _arm_rounds(self, gun: Gun, bullets: list[Bullet], owner: Player, sure: bool = False) -> None:
        """What the stars add to the rounds just fired."""
        key = gun.spec.key
        for bullet in bullets:
            bullet.owner = owner
            bullet.scale *= owner.boosts.get(key, 1.0)
            if key == "rpg":  # every star of the first set widens the blast
                bullet.blast *= 1 + config.RADIUS_STEP * (min(gun.stars, config.MAX_STARS) - 1)
        chance, times = CRITS.get(key, (0.0, 1.0))
        if sure:  # a gun with no critical hit of its own takes the pistol's, doubled like the rest
            chance, times = 1.0, CRITS.get(key, CRITS["pistol"])[1] * config.VANISH_CRIT
        for bullet in bullets:
            if chance and self.rng.random() < chance:
                bullet.scale *= times
                bullet.crit = True
        if not gun.maxed:
            return
        for bullet in bullets:
            if key == "rifle":
                bullet.pierce = 99
            elif key == "jack_shotgun":
                bullet.knockback = JACK_PUSH
            elif key == "rpg":
                bullet.perk = "cluster"
            elif key == "flamethrower":
                bullet.perk = "embers" if gun.rounds % EMBER_EVERY == 0 else "slow"
        if key == "sniper":
            bullets[0].perk = "ricochet"
        elif key == "pistol" and not gun.rounds:  # the last one in the magazine
            bullets[0].perk = "grenade"
            bullets[0].blast = throwables.BY_KEY["frag"].radius * throwables.width(owner, "frag")
            bullets[0].reach = throwables.THROW_RANGE

    def repair_target(self) -> Barricade | None:
        damaged = [
            b for b in self.barricades
            if b.hp < b.max_hp and b.distance_to(self.player.pos) <= config.REPAIR_REACH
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
                if bullet.blast:
                    impact, stopped = bullet.pos.lerp(end, t), True
                    break
                bullet.hit.add(key)
                self._hit(zombie, bullet)
                if bullet.pierce == 0:
                    stopped = True
                    break
                bullet.pierce -= 1
            bullet.travelled += bullet.pos.distance_to(end)
            done = bullet.travelled >= bullet.reach or not (0 <= end.x <= width and 0 <= end.y <= height)
            if wall is not None and not stopped:
                stopped = True
                where = bullet.pos.lerp(end, wall)
                if bullet.blast:
                    # Go off just short of the wall, so the wall shields what is behind it.
                    where -= bullet.velocity.normalize() * 8
                    impact = where
                elif bullet.spec.style == "bullet":
                    self.effects.append(Effect("spark", where, 0.15))
            if bullet.blast and done and not stopped:
                impact = Vector2(end)
            if impact is not None:
                self._detonate(impact, bullet)
            if bullet.perk == "embers" and (stopped or done):
                self._embers(bullet, bullet.pos.lerp(end, wall) if wall is not None else end)
            bullet.pos = end
            if not stopped and not done:
                alive.append(bullet)
        self.bullets = alive
        self.zombies = [z for z in self.zombies if not z.dead]

    def _power(self) -> float:
        """Thrown things keep pace with zombie health."""
        return waves.hp_scale(max(self.wave, 1))

    def _detonate(self, pos: Vector2, bullet: Bullet) -> None:
        if bullet.perk == "grenade":  # a free frag
            damage = throwables.BY_KEY["frag"].damage * throwables.strength(bullet.owner, "frag")
            self.blast(pos, bullet.blast, damage * self._power())
            return
        self.blast(pos, bullet.blast, bullet.damage)
        if bullet.perk == "cluster":  # its own bomblets: not the thrown grenade's stars or wave scaling
            self._scatter(pos, bullet.owner, throwables.BOMBLETS, throwables.BOMBLET_SPREAD, (0.45, 0.9),
                          damage=bullet.damage * RPG_BOMBLET)

    def _embers(self, bullet: Bullet, pos: Vector2) -> None:
        pool = Pool("embers", pos, EMBER_RADIUS, EMBER_TIME, bullet.spec.burn * bullet.scale)
        self.pools.append(pool)

    def _nearest_seen(self, spot: Vector2, reach: float, skip: set = frozenset()) -> Zombie | None:
        """The closest zombie with no wall in the way. Nearest first: the wall check is the dear part."""
        near = sorted((z.pos.distance_squared_to(spot), z.uid, z) for z in self.zombies
                      if not z.dead and z.uid not in skip and z.pos.distance_squared_to(spot) <= reach * reach)
        return next((z for _, _, z in near if self.wall_fraction(spot, z.pos) is None), None)

    def _ricochet(self, first: Zombie, bullet: Bullet) -> None:
        """From body to body, each time to the nearest one not yet hit."""
        at = first
        for _ in range(RICOCHETS):
            target = self._nearest_seen(at.pos, RICOCHET_REACH, bullet.hit)
            if not target:
                return
            bullet.hit.add(target.uid)
            line = target.pos - at.pos
            self.effects.append(Effect("tracer", at.pos, 0.15, math.atan2(line.y, line.x), size=line.length()))
            self.effects.append(Effect("blood", target.pos, 0.25, math.atan2(line.y, line.x)))
            self.damage_zombie(target, bullet.damage, bullet.crit)
            at = target

    def blast(self, pos: Vector2, radius: float, damage: float, ground: bool = False, small: bool = False,
              budget: dict | None = None) -> None:
        """Full damage at the centre, half at the rim. It spares the player and the planks.

        A ground blast (a mine) does not reach anything in the air.
        """
        # Bomblets come by the dozen, so theirs is the cheap one to draw.
        self.effects.append(Effect("blast", pos, 0.4, data="pop" if small else "fire", size=radius))
        self.events.append("explode")
        for zombie in self.zombies:
            gap = max(0.0, zombie.pos.distance_to(pos) - zombie.kind.radius)
            if ground and zombie.airborne:
                continue
            if not zombie.dead and gap <= radius and self.wall_fraction(pos, zombie.pos) is None:
                taken = damage * (1 - 0.5 * gap / radius)
                if budget is not None and zombie.boss:
                    left = budget.get(zombie.uid, zombie.max_hp * throwables.BOSS_CAP)
                    taken = min(taken, left)
                    budget[zombie.uid] = left - taken
                if taken > 0:
                    self.damage_zombie(zombie, taken)

    def _hit(self, zombie: Zombie, bullet: Bullet) -> None:
        if bullet.spec.style == "flame":
            zombie.burn = 2.0
            zombie.burn_dps = max(zombie.burn_dps, bullet.spec.burn * bullet.scale)
            if bullet.perk:
                zombie.slow_down(throwables.SLOW, 1.0)
            self.damage_zombie(zombie, bullet.damage)
            return
        direction = bullet.velocity.normalize()
        self.move(zombie.pos, direction * bullet.knockback * zombie.kind.knockback_taken, zombie.kind.radius)
        self.effects.append(Effect("blood", zombie.pos, 0.25, math.atan2(direction.y, direction.x)))
        self.events.append("hit")
        self.damage_zombie(zombie, bullet.damage, bullet.crit)
        if bullet.perk == "ricochet":
            bullet.perk = ""
            self._ricochet(zombie, bullet)

    def _number(self, zombie: Zombie) -> None:
        """What was done to it lately, as one figure: a stream of flame must not fill the screen."""
        if zombie.dealt >= 1 and sum(e.kind == "damage" for e in self.effects) < MOST_NUMBERS:
            self.effects.append(Effect("damage", zombie.pos, 0.7, data=str(round(zombie.dealt)),
                                       size=zombie.dealt_crit))
        zombie.dealt, zombie.dealt_crit, zombie.dealt_wait = 0.0, False, NUMBERS_EVERY

    def damage_zombie(self, zombie: Zombie, amount: float, crit: bool = False) -> None:
        zombie.hp -= amount
        zombie.since_hit = 0.0
        zombie.dealt += amount
        zombie.dealt_crit |= crit
        if zombie.hp > 0 or zombie.dead:
            return
        zombie.dead = True
        self._number(zombie)
        if zombie.boss:
            self._recruit()
        self.kills += 1
        chance = waves.thrift(self.wave)  # late on not every kill pays; a boss always does
        pay = zombie.reward if zombie.boss or chance >= 1 or self.rng.random() < chance else 0
        self.earned += pay
        for player in self.players:  # a team does not squabble over who got the last shot
            player.money += pay
        self.effects.append(Effect("corpse", zombie.pos, 8.0, zombie.angle, zombie.kind.name))
        self.events.append("die_" + zombie.kind.name)
        if zombie.kind.splits_into:
            self._split(zombie)
        if self.rng.random() < zombie.drop:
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
        needs_ammo = any(g.reserve is not None for p in self.standing() for g in p.guns)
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
        for player in self.standing():
            if player.pos.distance_to(source.pos) <= kind.blast_radius:
                player.hurt(hurt)
        for barricade in self.barricades:
            if barricade.distance_to(source.pos) <= kind.blast_radius:
                barricade.damage(hurt)
        for other in self.zombies:
            if not other.dead and other.pos.distance_to(source.pos) <= kind.blast_radius:
                self.damage_zombie(other, hurt * 3)

    # -- thrown things ---------------------------------------------------

    def _update_thrown(self, dt: float) -> None:
        flying, self.thrown = self.thrown, []
        power = self._power()
        for item in flying:
            item.age += dt
            if item.flight:
                item.pos = item.start.lerp(item.target, min(1.0, item.age / item.flight))
            if item.kind == "wire":  # stays until picked up; flyers pass over it
                spec = throwables.BY_KEY["wire"]
                damage = spec.damage * throwables.strength(item.owner, "wire") * power * dt
                keep = 1 - throwables.WIRE_SLOW_STEP * item.owner.levels.get("wire_slow", 0)
                for zombie in self.zombies:
                    if not zombie.dead and not zombie.airborne \
                            and zombie.pos.distance_squared_to(item.pos) <= (spec.radius + zombie.kind.radius) ** 2:
                        if keep < 1:
                            zombie.slow_down(keep, 0.15)
                        self.damage_zombie(zombie, damage)
                        item.wear += dt
                if item.wear < throwables.wire_life(item.owner):
                    self.thrown.append(item)
                else:
                    self.events.append("wood_break")
                continue
            if item.kind == "mine":
                spec = throwables.BY_KEY["mine"]
                stepped = item.age >= throwables.ARM_TIME and any(
                    not z.dead and not z.airborne
                    and z.pos.distance_to(item.pos) <= z.kind.radius + throwables.TRIGGER
                    for z in self.zombies)
                if stepped:
                    self.blast(item.pos, spec.radius * throwables.width(item.owner, "mine"),
                               spec.damage * throwables.strength(item.owner, "mine") * power, ground=True)
                if stepped and throwables.maxed(item.owner, "mine"):
                    item.age = -throwables.REARM  # a fresh one in the same place
                if not stepped or item.age < 0:
                    self.thrown.append(item)
                continue
            if item.age < item.fuse:
                self.thrown.append(item)
                continue
            if item.kind == "molotov":
                spec = throwables.BY_KEY["molotov"]
                pool = Pool("fire", item.pos, spec.radius * throwables.width(item.owner, "molotov"),
                            throwables.FIRE_TIME, spec.damage * throwables.strength(item.owner, "molotov") * power)
                pool.slow = throwables.SLOW if throwables.maxed(item.owner, "molotov") else 0.0
                self.pools.append(pool)
                self.events.append("shatter")
            elif item.kind == "bomblet" and item.damage is not None:
                self.blast(item.pos, throwables.BOMBLET_RADIUS, item.damage, small=True)
            elif item.kind == "bomblet":
                damage = throwables.BY_KEY["cluster"].damage * throwables.strength(item.owner, "cluster")
                self.blast(item.pos, throwables.BOMBLET_RADIUS * throwables.width(item.owner, "cluster"),
                           damage * throwables.BOMBLET_DAMAGE * power, small=True, budget=item.budget)
                if item.splits:
                    self._scatter(item.pos, item.owner, item.splits, throwables.SUB_SPREAD, (0.15, 0.3),
                                  budget=item.budget)
            elif item.kind == "cluster":
                self._cluster(item.pos, item.owner)
            else:
                spec = throwables.BY_KEY[item.kind]
                self.blast(item.pos, spec.radius * throwables.width(item.owner, item.kind),
                           spec.damage * throwables.strength(item.owner, item.kind) * power)

    def _cluster(self, pos: Vector2, owner) -> None:
        """A cluster grenade going off: its own blast, then the bomblets."""
        spec = throwables.BY_KEY["cluster"]
        budget: dict = {}
        self.blast(pos, spec.radius * throwables.width(owner, "cluster"),
                   spec.damage * throwables.strength(owner, "cluster") * self._power(), budget=budget)
        self._scatter(pos, owner, throwables.BOMBLETS, throwables.BOMBLET_SPREAD, (0.45, 0.9),
                      throwables.SUB_BOMBLETS if throwables.maxed(owner, "cluster") else 0, budget=budget)

    def _scatter(self, centre: Vector2, owner, count: int, spread: float, fuses: tuple, splits: int = 0,
                 damage: float | None = None, budget: dict | None = None) -> None:
        for i in range(count):
            turn = (i + self.rng.uniform(-0.3, 0.3)) * math.tau / count
            target = centre + heading(turn) * spread * self.rng.uniform(0.7, 1.1)
            wall = self.wall_fraction(centre, target)
            if wall is not None:
                target = centre.lerp(target, wall * 0.8)
            fuse = self.rng.uniform(*fuses)
            bomblet = Thrown("bomblet", centre, target, fuse, fuse * 0.8)
            bomblet.owner, bomblet.splits, bomblet.damage, bomblet.budget = owner, splits, damage, budget
            self.thrown.append(bomblet)

    def _update_pools(self, dt: float) -> None:
        alive = []
        for pool in self.pools:
            if pool.delay > 0:
                pool.delay -= dt
                alive.append(pool)
                continue
            pool.life -= dt
            if pool.kind == "fire":
                for zombie in self.zombies:
                    if not zombie.dead and not zombie.airborne \
                            and zombie.pos.distance_to(pool.pos) <= pool.radius + zombie.kind.radius:
                        zombie.burn = max(zombie.burn, 0.3)  # shows the flames on it
                        if pool.slow:
                            zombie.slow_down(pool.slow, 0.3)
                        self.damage_zombie(zombie, pool.damage * dt)
            elif pool.kind == "embers":  # sets alight and no more, so overlapping patches do not add up
                for zombie in self.zombies:
                    if not zombie.dead and not zombie.airborne \
                            and zombie.pos.distance_squared_to(pool.pos) <= (pool.radius + zombie.kind.radius) ** 2:
                        zombie.burn = max(zombie.burn, 0.3)
                        zombie.burn_dps = max(zombie.burn_dps, pool.damage)
            else:
                pool.tick -= dt
                inside = [p for p in self.touchable() if p.pos.distance_to(pool.pos) <= pool.radius]
                if pool.tick <= 0 and inside:
                    pool.tick = 0.5
                    for player in inside:
                        player.hurt(pool.damage * 0.5)
                    self.events.append("hurt")
            if pool.life > 0:
                alive.append(pool)
        self.pools = alive

    # -- bosses ----------------------------------------------------------

    def _boss(self, zombie: Zombie, dt: float) -> bool:
        """Rage, horde and tricks. True while it is busy and must not walk or bite."""
        boss, player = zombie.boss, self.player
        zombie.since_hit += dt
        if not zombie.raged and zombie.hp <= zombie.max_hp * bosses.RAGE_AT:
            self._enrage(zombie)
        if "regen" in boss.abilities and zombie.since_hit >= bosses.REGEN_AFTER:
            zombie.hp = min(zombie.max_hp, zombie.hp + zombie.max_hp * bosses.REGEN * dt)
        for name in zombie.timers:
            zombie.timers[name] -= dt * zombie.haste

        if zombie.timers["horde"] <= 0:
            self._horde(zombie)

        if zombie.slam > 0:
            zombie.slam -= dt * zombie.haste
            zombie.attacking = False
            if zombie.slam <= 0:
                self._slam(zombie)
            return True
        if zombie.airborne or zombie.charge != "ready":
            return False

        def ready(name: str) -> bool:
            return name in zombie.timers and zombie.timers[name] <= 0

        def used(name: str) -> None:
            zombie.timers[name] = bosses.COOLDOWN[name]

        distance = zombie.pos.distance_to(player.pos)
        if ready("slam") and distance <= self._slam_radius(zombie) * 0.9:
            used("slam")
            zombie.slam = bosses.SLAM_WINDUP
            self.events.append("charge")
            return True
        if ready("blink") and distance <= bosses.BLINK_FROM and self._blink(zombie):
            used("blink")
        if ready("leap") and distance > 200:
            used("leap")
            zombie.airborne = True
            zombie.landing_slam = True
        if ready("volley") and distance <= 520:
            used("volley")
            count = 18 if zombie.raged else 12
            turn = self.rng.uniform(0, math.tau)
            for i in range(count):
                self._bolt(zombie, turn + i * math.tau / count)
        if ready("fan") and distance <= 480 and self.wall_fraction(zombie.pos, player.pos) is None:
            used("fan")
            aim = math.atan2(player.pos.y - zombie.pos.y, player.pos.x - zombie.pos.x)
            spread = 3 if zombie.raged else 2
            for i in range(-spread, spread + 1):
                self._bolt(zombie, aim + i * 0.17)
        if ready("pool") and distance <= 560:
            used("pool")
            self.pools.append(Pool("toxic", player.pos, bosses.POOL_RADIUS, bosses.POOL_TIME,
                                   zombie.damage * 0.6, delay=0.8))
        return False

    def _enrage(self, zombie: Zombie) -> None:
        zombie.raged = True
        zombie.speed = min(zombie.speed * bosses.RAGE_SPEED, bosses.TOP_SPEED)
        zombie.damage *= bosses.RAGE_DAMAGE
        zombie.haste = bosses.RAGE_HASTE
        zombie.timers["horde"] = 0.0
        self.effects.append(Effect("text", zombie.pos, 2.0, data="ENRAGED"))
        self.events.append("roar")

    def _horde(self, zombie: Zombie) -> None:
        boss = zombie.boss
        zombie.minions = [m for m in zombie.minions if not m.dead]
        rounds = bosses.HORDE_ROUNDS + (1 if zombie.raged else 0)
        room = boss.horde * rounds - len(zombie.minions)
        if self.quest and self.quest.reach:  # several bosses on a map quest must not crowd out a small PC
            room = min(room, waves.MOST_ALIVE - len(self.zombies) - len(self.born))
        zombie.timers["horde"] = bosses.HORDE_EVERY
        for i in range(min(room, boss.horde)):
            minion = self._make(boss.base, zombie.pos)
            minion.reward = round(minion.reward * config.CALLED_PAY)  # not worth farming
            minion.drop = min(minion.drop, config.CALLED_DROP)
            self.move(minion.pos, heading(i * math.tau / boss.horde) * (zombie.kind.radius + 24), minion.girth)
            zombie.minions.append(minion)
            self.born.append(minion)
            self.effects.append(Effect("summon", minion.pos, 0.5))
        if room > 0:
            self.events.append("summon")

    @staticmethod
    def _slam_radius(zombie: Zombie) -> float:
        return bosses.SLAM_RADIUS * (1.3 if zombie.raged else 1.0)

    def _slam(self, zombie: Zombie) -> None:
        radius = self._slam_radius(zombie)
        self.effects.append(Effect("slam", zombie.pos, 0.35, data=str(radius)))
        self.events.append("slam")
        for player in self.touchable():
            if player.pos.distance_to(zombie.pos) <= radius + config.PLAYER_RADIUS:
                player.hurt(zombie.damage * 1.2)
                self.events.append("hurt")
        for barricade in self.barricades:
            if barricade.distance_to(zombie.pos) <= radius:
                barricade.damage(zombie.damage * 2)

    def _blink(self, zombie: Zombie) -> bool:
        for _ in range(12):
            spot = self.player.pos + heading(self.rng.uniform(0, math.tau)) * 300
            inside = 0 < spot.x < self.map.cols * self.map.tile and 0 < spot.y < self.map.rows * self.map.tile
            if inside and not self.blocked(spot, zombie.girth, spot) \
                    and self.wall_fraction(spot, self.player.pos) is None:
                self.effects.append(Effect("summon", zombie.pos, 0.5))
                zombie.pos.update(spot)
                self.effects.append(Effect("summon", spot, 0.5))
                self.events.append("summon")
                return True
        return False

    def _bolt(self, zombie: Zombie, angle: float) -> None:
        aim = heading(angle)
        self.bolts.append(Bolt(zombie.pos + aim * zombie.kind.radius * 0.6, aim * config.BOLT_SPEED,
                               zombie.damage * 0.6))
        self.events.append("bolt")

    def _sees_player(self, zombie: Zombie) -> bool:
        """Clear straight walk to the player, wide enough for this body."""
        start, end = zombie.pos, self.player.pos
        if start.distance_squared_to(end) > 400 * 400:
            return False  # follow the flow field; long sight checks cost too much
        steps = int(start.distance_to(end) // 12) + 1
        previous = start
        for i in range(1, steps + 1):
            point = start.lerp(end, i / steps)
            if self.blocked(point, zombie.girth, previous):
                return False
            previous = point
        return True

    def _update_zombies(self, dt: float) -> None:
        self._field_timer -= dt
        hunted = self.standing()
        if not hunted:
            return
        goal = tuple(self.map.cell_of(p.pos) for p in hunted)  # one field leads to the nearest of them
        # The search covers the whole map: redo it when the player changes tile, or once a second.
        if self._search is None and (self._field_timer <= 0 or (goal != self._field_goal and self._field_timer < 0.75)):
            # Stronger barricades are a longer "detour", so zombies favour broken openings.
            extra = {c: b.hp / 10 for c, b in self.barricade_at.items() if b.intact}
            reach = self.quest.reach if self.quest and self.quest.reach else math.inf
            self._search = flow_search(goal[0], self.map.cols, self.map.rows, self.map.walls, extra, also=goal[1:],
                                       reach=reach)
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
                alive = self.touchable()
                if alive:
                    self.player = min(alive, key=lambda p: p.pos.distance_squared_to(zombie.pos))  # its prey
                    self._think(zombie, dt)
                else:
                    self._wander(zombie, dt)
            zombie.dealt_wait -= dt
            if zombie.dealt >= 1 and zombie.dealt_wait <= 0 and not zombie.dead:
                self._number(zombie)
        self._separate()
        self.zombies = [z for z in self.zombies if not z.dead]

    def _wander(self, zombie: Zombie, dt: float) -> None:
        """Nobody in sight: it roams, turning whenever the fancy takes it."""
        zombie.attacking = False
        zombie.slam = zombie.lunge = 0.0  # whatever it was about to do, it has lost the thread
        zombie.charge = "ready"
        zombie.anim += dt * 0.5
        zombie.rising = max(0.0, zombie.rising - dt)
        if zombie.rising:
            return
        zombie.roam -= dt
        if zombie.roam <= 0:
            zombie.roam = self.rng.uniform(0.5, 2.0)
            zombie.angle = self.rng.uniform(-math.pi, math.pi)
        self.move(zombie.pos, heading(zombie.angle) * zombie.speed * zombie.pace * 0.5 * dt, zombie.girth)

    def _think(self, zombie: Zombie, dt: float) -> None:
        kind, player = zombie.kind, self.player
        zombie.anim += dt
        zombie.bite = max(0.0, zombie.bite - dt)
        zombie.squeeze = max(0.0, zombie.squeeze - dt)
        zombie.lunge_wait -= dt
        zombie.cast = max(0.0, zombie.cast - dt)
        zombie.slow = max(0.0, zombie.slow - dt)
        if zombie.rising > 0:
            zombie.rising -= dt
            return
        if kind.summons:
            self._summon(zombie, dt)
        if zombie.boss and self._boss(zombie, dt):
            return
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
                zombie.bite = kind.interval / zombie.haste
                player.hurt(zombie.damage)
                self.events.append("hurt")
            zombie.swing = max(0.0, 1 - zombie.bite / kind.interval)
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
            reach = config.LUNGE_RANGE * (1.5 if zombie.mad else 1.0)
            if (sees and distance <= reach and zombie.lunge_wait <= 0 and (zombie.mad or waves.tier(self.wave))
                    and not (kind.charges or kind.shoot_range or zombie.boss)):
                zombie.lunge = config.LUNGE_WINDUP + config.LUNGE_TIME
                zombie.lunge_wait = config.LUNGE_EVERY / (2 if zombie.mad else 1)
                zombie.lunge_dir = (player.pos - zombie.pos).normalize()
                self.events.append("lunge")
                return
            if toward.length_squared() > 0:
                pace = zombie.speed * zombie.pace * (config.HURRY if distance > config.HURRY_BEYOND else 1.0)
                self.move(zombie.pos, toward.normalize() * pace * dt, zombie.girth)

    def _intercept(self, zombie: Zombie, distance: float) -> Vector2:
        """Where to run: ahead of the player, each from its own side, so fleeing in a line stops working."""
        rage = max(waves.tier(max(self.wave, 1)), 2 if zombie.mad else 0)
        aim = self.player.pos + self.player.velocity * min(1.0, distance / zombie.speed) * min(0.8, 0.4 * rage)
        toward = aim - zombie.pos
        if distance > 70 and toward.length_squared() > 0:
            side = Vector2(-toward.y, toward.x).normalize()
            aim += side * zombie.flank * min(distance * 0.6, 150) * (1.0 if rage else 0.4)
        toward = aim - zombie.pos
        if toward.length_squared() == 0:
            return self.player.pos
        step = zombie.pos + toward.normalize() * zombie.girth * 1.5
        return self.player.pos if self.blocked(step, zombie.girth, zombie.pos) else aim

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
        self.move(zombie.pos, zombie.lunge_dir * config.LUNGE_SPEED * zombie.pace * dt, zombie.girth)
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
            ahead = zombie.pos + toward * min(1.0, zombie.kind.fly_speed * zombie.speed_scale * zombie.pace * dt / distance)
            if not (self.quest and self.quest.sanctuary and self.quest.sanctuary.collidepoint(ahead)):
                zombie.pos.update(ahead)
        zombie.attacking = False
        radius = zombie.girth
        nowhere = Vector2(-1e6, -1e6)  # as "old position": planks then count as solid
        if distance <= config.LAND_DISTANCE and not self.blocked(zombie.pos, radius, nowhere) \
                and self._sees_player(zombie):
            zombie.airborne = False
        elif distance <= radius + config.PLAYER_RADIUS and not self.blocked(zombie.pos, radius, zombie.pos, False):
            zombie.airborne = False  # the player is somewhere awkward; come down on top of them
        if not zombie.airborne and zombie.landing_slam:
            zombie.landing_slam, zombie.slam = False, bosses.SLAM_WINDUP

    def _shoot(self, zombie: Zombie) -> None:
        if zombie.bite > 0:
            return
        zombie.bite = zombie.kind.interval / zombie.haste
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
        if minion.kind.name == "skeleton":
            minion.rising = config.RISE_TIME
        zombie.cast = config.CAST_TIME
        zombie.minions.append(minion)
        self.born.append(minion)
        self.effects.append(Effect("summon", minion.pos, 0.5))
        self.events.append("summon")

    def _charging(self, zombie: Zombie, dt: float) -> bool:
        """Run the tanker's charge. False while it should just walk and bite like the rest."""
        player = self.player
        zombie.charge_timer -= dt * zombie.haste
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
            step = zombie.charge_dir * config.CHARGE_SPEED * min(zombie.speed_scale, 1.2) * zombie.pace * dt
            ahead = zombie.pos + step
            if self.blocked(ahead, zombie.girth, zombie.pos):
                for barricade in self.barricades:
                    if barricade.intact and barricade.distance_to(ahead) <= zombie.girth:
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
            struck = next((p for p in self.touchable()
                           if segment_hit(bolt.pos, end, p.pos, config.PLAYER_RADIUS + 5) is not None), None)
            safe = self.quest.sanctuary if self.quest else None
            if safe and safe.collidepoint(end):
                continue
            if struck:
                struck.hurt(bolt.damage)
                self.events.append("hurt")
            elif self.wall_fraction(bolt.pos, end) is None and bolt.life > 0:
                bolt.pos = end
                alive.append(bolt)
        self.bolts = alive

    def _update_pickups(self, dt: float) -> None:
        alive = []
        for pickup in self.pickups:
            pickup.life -= dt
            taken = False
            for self.player in self.standing():
                if pickup.pos.distance_to(self.player.pos) <= config.PICKUP_REACH and self._collect(pickup):
                    taken = True
                    break
            if taken:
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
            gun = player.gun if player.gun.reserve is not None else min(limited, key=lambda g: (g.rounds if g.beltfed else g.reserve) / g.spec.reserve)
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
                if a.pos.distance_squared_to(b.pos) >= gap * gap:  # nearly every pair: keep it cheap
                    continue
                offset = a.pos - b.pos
                distance = offset.length()
                push = offset / distance if distance else Vector2(1, 0)
                push *= (gap - distance) / 2
                if not a.boss:  # the little ones give way to a boss
                    self.move(a.pos, push * (2 if b.boss else 1), a.girth)
                if not b.boss:
                    self.move(b.pos, -push * (2 if a.boss else 1), b.girth)
