import math
import random
from collections.abc import Callable

import pygame
from pygame import Vector2

import config
from engine import asset_manager as assets, audio
from engine.scene_manager import Scene
from maps.generator import GameMap
from systems import bosses, quests, scores
from systems.profile import Profile
from systems.world import Controls, World
from ui import cinematics, loader, overlays
from ui.camera import Camera, canvas_size
from ui.hud import draw_alarms, draw_crosshair, draw_hud, draw_objective
from ui.minimap import MiniMap
from ui.quest_view import preload as preload_quest
from ui.shop import ShopView
from ui.widgets import Clicks, shade
from ui.world_view import draw_prompt, draw_world, preload, zombie_art

SHAKE = {"pistol": 3.0, "duals": 2.5, "deagle": 5.0, "magnum": 7.0, "smg": 2.0, "shotgun": 7.0, "sniper": 8.0,
         "rifle": 3.0, "lmg": 3.0, "explode": 8.0, "slam": 10.0, "roar": 6.0, "boss": 6.0, "horde": 6.0, "rage": 6.0,
         "hurt": 4.0}
HEARD = 700.0  # px: how far off a zombie can still be heard, a little past the edge of the screen


class PlayScene(Scene):
    def __init__(self, back: Callable[[], Scene], theme: str, world: World | None = None,
                 level: int | None = None, briefing: bool = False, difficulty: int = 0) -> None:
        self.back, self.theme, self.level = back, theme, level
        self.profile = Profile.load()
        self.loadout = {} if world else self.profile.loadout  # a team's world is built without it
        self.world = world or World(GameMap(theme, level=level), character=self.profile.chosen,
                                    difficulty=difficulty, loadout=self.loadout)
        self.banked = 0  # this run's tags already saved
        for player in self.world.players:
            preload(theme, player.character.key)
        preload_quest(self.world)
        if quest := self.world.quest:
            for boss in bosses.BOSSES if theme == "warehouse" else quest.lineup:
                assets.sheet(*zombie_art(theme, boss.kind.name))
        self.minimap = MiniMap(self.world)
        self.mouse = Vector2(pygame.mouse.get_pos())
        self.fire_pressed = False
        self.fire_held = False
        self.shop_open = False
        self.shop = ShopView(self.world, self.act)
        self.quit_armed = False
        self.paused = False
        self.briefing = briefing  # reading what to do; nothing moves until it is dismissed
        self.recorded = self.best = False  # this run is in the scores, and tops them
        self.started = self.ended = False  # the sounds for either end of the run have played
        self.buybacks = 0  # this run: each one costs double the last
        self.offer: float | None = None  # seconds left to buy back; 0 once that has been answered
        self.rising = 0.0  # seconds of the way back still to show
        self.clicks = Clicks()  # buying back takes a double click
        self.up = len(self.world.standing())  # who was on their feet, to hear them fall and get up
        self.next_voice = 0  # ticks before which no other zombie is heard
        self.shake = 0.0
        self.view = self.world.player.view  # eases toward what the scope and gun allow
        self.canvas = pygame.Surface(canvas_size(config.VIEW_TOP)).convert()
        first = self.canvas.subsurface((0, 0, *canvas_size(self.view)))  # paint the ground around the start now,
        corner = -Camera(self.world.player.pos, view=self.view).to_screen(Vector2())  # not on the first frame
        self.world.map.draw(first, (round(corner.x), round(corner.y)))

    @property
    def ambience(self) -> str | None:
        return None if self.world.over else self.theme  # the end of a run is heard on its own

    def handle(self, event: pygame.event.Event) -> None:
        if self.briefing:
            self._dismiss(event)
        elif event.type == pygame.MOUSEMOTION:
            self.mouse.update(event.pos)
        elif event.type == pygame.KEYDOWN:
            self._key(event.key)
        elif event.type == pygame.MOUSEBUTTONDOWN:
            self._click(event)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.fire_held = False
            if self.shop_open:
                self.shop.release(event.pos)
        elif event.type == pygame.MOUSEWHEEL and self._playing and event.y:
            self.act("switch", -1 if event.y > 0 else 1)
        elif event.type == pygame.WINDOWFOCUSLOST and self._playing:
            self.paused, self.fire_held = True, False

    def _dismiss(self, event: pygame.event.Event) -> None:
        if event.type == pygame.MOUSEMOTION:
            self.mouse.update(event.pos)
        elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self._to_title()
        elif (event.type == pygame.KEYDOWN and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)) \
                or (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1):
            self.briefing = False

    @property
    def _playing(self) -> bool:
        return not (self.briefing or self.paused or self.shop_open or self.world.over or self.world.hold > 0)

    def act(self, name: str, *args) -> None:
        self.world.act(self.world.local, name, *args)

    def _eye(self):
        """Who the camera follows: you, or a teammate still standing once you are down."""
        standing = self.world.standing()
        return self.world.player if self.world.player.hp > 0 or not standing else standing[0]

    def _resume(self) -> None:
        audio.play("ui_back")
        self.paused = self.quit_armed = False

    def _quit(self) -> None:
        """Two presses, so a run is never lost by accident."""
        if self.quit_armed:
            self._to_title()
        else:
            audio.play("ui_click")
        self.quit_armed = True

    def _to_title(self) -> None:
        audio.play("ui_back")
        self._abandon()
        self.next = self.back()

    def _abandon(self) -> None:
        """Survival is scored by how far it got, even when left early. An unfinished quest is not."""
        if not self.world.quest and self.world.wave:
            self._record()

    def _record(self) -> None:
        if self.recorded:
            return
        self.recorded = True
        world = self.world
        self.best = scores.record(
            name=self.profile.name, theme=self.theme, mode=quests.mode_of(bool(world.quest), world.quest.level if world.quest else world.difficulty),
            won=world.won, wave=world.wave, kills=world.kills, seconds=world.time, tags=world.tags,
            money=world.earned, players=len(world.players))

    def _restart(self) -> None:
        audio.play("ui_click")
        loader.flash("Building the map...")
        self.next = PlayScene(self.back, self.theme, level=self.level, difficulty=self.world.difficulty)

    # -- buying back ------------------------------------------------------

    @property
    def down(self) -> bool:
        """Dead, but the run may not be over yet."""
        return bool(self.offer) or self.rising > 0

    @property
    def buyback_price(self) -> int:
        return config.BUYBACK_PRICE * 2 ** self.buybacks

    def _can_buy_back(self) -> bool:
        return self.profile.tags >= self.buyback_price

    def _downed(self, dt: float) -> None:
        """Offer the way back to the fallen, and bring them up once it has been shown."""
        if self.rising > 0:
            self.rising = max(0.0, self.rising - dt)
            if not self.rising:
                self.offer = None
                self.act("buy_back")
        elif self.world.player.hp <= 0 and not self.world.won:
            if self.offer is None:
                self.offer = config.BUYBACK_TIME if self._can_buy_back() else 0.0
            else:
                self.offer = max(0.0, self.offer - dt)

    @property
    def _armed(self) -> bool:
        return self.offer <= config.BUYBACK_TIME - config.BUYBACK_ARM

    def _answer(self, yes: bool) -> None:
        if not self._armed:
            return
        audio.play("ui_click" if yes else "ui_back")
        if yes and self.profile.spend(self.buyback_price):
            self.buybacks += 1
            self.rising = config.BUYBACK_ANIM
        self.offer = 0.0

    def _key(self, key: int) -> None:
        if self.down:
            if self.offer and key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self._answer(True)
            elif self.offer and key == pygame.K_ESCAPE:
                self._answer(False)
        elif self.world.over:
            if not cinematics.settled(self.world):
                return
            if key == pygame.K_RETURN:
                self._restart()
            elif key == pygame.K_ESCAPE:
                self._to_title()
        elif key == pygame.K_b and not self.paused:
            self.shop_open = not self.shop_open
            self.shop.show_team(False)
            self.fire_held = False
            audio.play("ui_open" if self.shop_open else "ui_back")
        elif key == pygame.K_t and not self.paused:
            self.shop_open = not (self.shop_open and self.shop.team_open)
            self.shop.show_team(self.shop_open)
            self.fire_held = False
            audio.play("ui_open" if self.shop_open else "ui_back")
        elif key == pygame.K_ESCAPE:
            if self.shop_open:
                self.shop_open = False
                audio.play("ui_back")
            elif self.paused:
                self._resume()
            else:
                self.paused, self.fire_held = True, False
                audio.play("ui_click")
        elif self.shop_open:
            self.shop.key(key, pygame.time.get_ticks())
        elif self.paused:
            if key == pygame.K_q:
                self._quit()
        elif key == pygame.K_SPACE:
            self.act("skip_break")
        elif key == pygame.K_r:
            self.act("reload")
        elif key == pygame.K_f:
            self.act("cycle_throwable")
        elif key == pygame.K_q:
            self.act("pick_up")
        elif key == pygame.K_v:
            self.act("vanish")
        else:
            slot = 9 if key == pygame.K_0 else key - pygame.K_1
            if 0 <= slot < len(self.world.player.guns):
                self.act("switch", slot - self.world.player.index)

    def _click(self, event: pygame.event.Event) -> None:
        self.mouse.update(event.pos)
        left = event.button == 1
        if self.down:
            if left and self.offer:
                if cinematics.YES.collidepoint(event.pos):
                    if self._armed and self.clicks.twice("buy back", pygame.time.get_ticks()):
                        self._answer(True)
                elif cinematics.NO.collidepoint(event.pos):
                    self._answer(False)
        elif self.world.over:
            if not (left and cinematics.settled(self.world)):
                return
            if cinematics.AGAIN.collidepoint(event.pos):
                self._restart()
            elif cinematics.TITLE.collidepoint(event.pos):
                self._to_title()
        elif self.shop_open:
            if left:
                self.shop_open = self.shop.click(event.pos, pygame.time.get_ticks())
                if not self.shop_open:
                    audio.play("ui_back")
        elif self.paused:
            if left and overlays.RESUME.collidepoint(event.pos):
                self._resume()
            elif left and overlays.QUIT.collidepoint(event.pos):
                self._quit()
        elif left:
            self.fire_pressed = self.fire_held = True
        elif event.button == 3:
            aim = Camera(self._eye().pos, view=self.view).to_world(self.mouse)
            self.act("throw", [aim.x, aim.y])

    def _controls(self) -> Controls:
        keys = pygame.key.get_pressed()
        return Controls(
            move=Vector2(keys[pygame.K_d] - keys[pygame.K_a], keys[pygame.K_s] - keys[pygame.K_w]),
            aim=Camera(self._eye().pos, view=self.view).to_world(self.mouse),
            fire_pressed=self.fire_pressed,
            fire_held=self.fire_held,
            repair=keys[pygame.K_e],
        )

    def update(self, dt: float) -> None:
        if self._playing or (self.world.won and not self.paused):  # a won quest plays itself out
            self.world.update(dt, self._controls())
        self.fire_pressed = False
        self._after(dt)

    def _after(self, dt: float) -> None:
        """What follows the simulation: saving, the camera, the noise."""
        if not self.paused:
            self.shake *= max(0.0, 1 - 12 * dt)
        if not (self.world.in_wave or self.world.quest) and (boss := bosses.for_wave(self.world.wave + 1)):
            # its sheet is big: read it during the break, not as it walks on
            assets.sheet(*zombie_art(self.theme, boss.kind.name))
        if self.world.tags > self.banked:  # saved as each wave clears, so closing the window loses nothing
            self.profile.bank(self.world.tags - self.banked)
            self.banked = self.world.tags
        self._downed(dt)  # after banking: this wave's tags can pay for it
        if self.world.over and not self.down:
            self._record()
        self.view += (self.world.player.view - self.view) * min(1.0, 8 * dt)
        if abs(self.view - self.world.player.view) < 0.005:
            self.view = self.world.player.view
        for name in set(self.world.events):
            audio.play(name)
            self.shake = max(self.shake, SHAKE.get(name, 0.0))
        self.world.events.clear()
        self._milestones()
        if self._playing:
            self._voices()

    def _milestones(self) -> None:
        """What the simulation does not call out: a run starting and ending, people falling and rising."""
        world = self.world
        if not (self.started or self.briefing or world.hold > 0 or world.over):
            self.started = True
            audio.play("start")
            if self.loadout:  # spent only now: backing out of the briefing keeps it
                self.profile.use_loadout()
        up = len(world.standing())
        if world.over and not self.down:
            if not self.ended:
                self.ended = True
                audio.play("win" if world.won else "gameover")
        elif up != self.up:
            audio.play("down" if up < self.up else "revive")
        self.up = up

    def _voices(self) -> None:
        """Now and then one of the dead nearby is heard: one at a time, however big the crowd."""
        now = pygame.time.get_ticks()
        if now < self.next_voice:
            return
        self.next_voice = now + audio.rng.randint(350, 1200)
        ears = self._eye().pos
        near = [z for z in self.world.zombies if z.pos.distance_squared_to(ears) < HEARD * HEARD]
        if near:
            zombie = audio.rng.choice(near)
            mood = "attack" if zombie.attacking else "groan"
            volume = 1 - 0.7 * zombie.pos.distance_to(ears) / HEARD  # fainter the farther off
            audio.play(f"{mood}_{audio.family(zombie.kind.name)}", volume)

    def draw(self, screen: pygame.Surface) -> None:
        pygame.mouse.set_visible(not self._playing)
        jitter = Vector2(random.uniform(-1, 1), random.uniform(-1, 1)) * self.shake
        camera = Camera(self._eye().pos, jitter, self.view)
        if self.view == 1.0:
            draw_world(screen, self.world, camera)
        else:  # draw wider than the window, then shrink it to fit
            canvas = self.canvas.subsurface((0, 0, *canvas_size(self.view)))
            draw_world(canvas, self.world, camera)
            # ponytail: the rough, cheap shrink in a big crowd; smoothing costs 5 ms a frame
            shrink = pygame.transform.scale if len(self.world.zombies) > 45 else pygame.transform.smoothscale
            shrink(canvas, screen.get_size(), screen)
        if self.world.player.since_hurt < 0.3:
            shade(screen, int(90 * (1 - self.world.player.since_hurt / 0.3)), (160, 0, 0))
        if self.world.slow_left > 0 and self.world.banner and not self.world.over:
            cinematics.draw_boss_banner(screen, self.world.banner, self.world.slow_left)
        if not (self.shop_open or self.world.won):  # the shop has its own header; the HUD would show through it
            draw_prompt(screen, self.world, camera)
            draw_alarms(screen, self.world, camera)
            draw_objective(screen, self.world, camera)
            draw_hud(screen, self.world)
            self.minimap.draw(screen, self.world)

        if self.briefing:
            cinematics.draw_briefing(screen, self.world, "Press Enter or click to start")
        elif self.world.hold > 0:
            cinematics.draw_briefing(screen, self.world, f"Starting in {math.ceil(self.world.hold)}...")
        elif self.rising > 0:
            cinematics.draw_rising(screen, self.world, camera, 1 - self.rising / config.BUYBACK_ANIM)
        elif self.offer:
            cinematics.draw_buyback(screen, self.mouse, self.offer, self.buyback_price, self.profile.tags)
        elif self.world.over:
            self._death(screen)
        elif self.shop_open:
            self.shop.draw(screen, self.mouse, pygame.time.get_ticks())
        elif self.paused:
            self._pause_screen(screen)
        else:
            draw_crosshair(screen, self.world, self.mouse, camera)

    def _death(self, screen: pygame.Surface) -> None:
        cinematics.draw_result(screen, self.mouse, self.world, config.THEMES[self.theme], self.profile.tags, self.best)

    def _pause_screen(self, screen: pygame.Surface) -> None:
        overlays.draw_pause(screen, self.mouse, self.quit_armed)
