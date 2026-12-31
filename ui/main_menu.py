import pygame

import config
import version
from engine import asset_manager as assets, audio
from ui import ambient as fx, loader, update_prompt
from engine.animation import Animation
from engine.scene_manager import Scene
from entities.zombie import KINDS
from systems import quests, updates
from systems.quests import DIFFICULTIES
from systems.characters import BY_NAME
from systems.profile import Profile
from ui.coop_menu import CoopScene
from ui.game_scene import PlayScene
from ui.gear_view import GearScene
from ui.lobby import thumbnail
from ui.roster import RosterScene
from ui.scores_view import ScoresScene
from ui.shop import DOUBLE_CLICK_MS
from ui.widgets import (ALERT, AMBER, BONE, DIM, EDGE, INK, PANEL, RAISED, SICK, button, draw_text, plate,
                        shade)
from ui.world_view import walk_rate, zombie_art

HELP = (
    "W A S D: move     Mouse: aim     Left click: fire     Right click: throw or lay     R: reload",
    "Wheel / 1-9: gun    B: shop    F: switch gear    Q: pick up    E: repair    Space: wave",
)
SURVIVORS = pygame.Rect(config.WIDTH - 296, 22, 276, 44)
COOP = pygame.Rect(20, 22, 200, 44)
SCORES = pygame.Rect(20, 74, 200, 38)
GEAR = pygame.Rect(20, 118, 200, 38)
CARD = (228, 128)
# how to play it: the kind of run, how hard, and go
SETUP = pygame.Rect(config.WIDTH // 2 - 560, 362, 1120, 110)
KINDS_ON = [pygame.Rect(SETUP.x + 20 + i * 154, SETUP.y + 16, 150, 48) for i in range(2)]
HARDNESS = [pygame.Rect(SETUP.x + 374 + i * 164, SETUP.y + 16, 160, 48) for i in range(3)]
START = pygame.Rect(SETUP.right - 240, SETUP.y + 16, 220, 48)
HARD_COLOURS = (SICK, AMBER, ALERT)
# a little life on each location card: (effect, x, y as a share of the card, phase)
TEASERS = {
    "forest": [(fx.firefly, x / 7, 0.3 + x % 3 * 0.2, x / 6) for x in range(1, 7)] + [(fx.leaf, 0.5, 0.4, 0.2)],
    "highway": [(fx.fire, 0.76, 0.72, 0.1), (fx.fire, 0.2, 0.3, 0.6), (fx.litter, 0.4, 0.6, 0.5)],
    "hospital": [(fx.lamp, 0.5, 0.3, 0.3), (fx.sparks, 0.82, 0.3, 0.7), (fx.drip, 0.25, 0.7, 0.0)],
    "graveyard": [(fx.grave, 0.72, 0.66, 0.3), (fx.fog, 0.4, 0.6, 0.4), (fx.wisp, 0.3, 0.4, 0.6)],
    "warehouse": [(fx.steam, 0.25, 0.8, 0.1), (fx.bubbles, 0.62, 0.55, 0.4), (fx.beacon, 0.86, 0.22, 0.0)],
}
BESTIARY = [kind for kind in KINDS.values() if kind.weight]  # in the order they appear


def choice(screen: pygame.Surface, rect: pygame.Rect, label: str, on: bool, colour: tuple, mouse: tuple) -> None:
    """One of a row of options: the chosen one is filled with its colour."""
    hover = rect.collidepoint(mouse)
    plate(screen, rect, colour if on else RAISED, BONE if hover else colour if on else EDGE, 2, 10)
    draw_text(screen, label, 28, rect.center, INK if on else BONE)


def card(index: int) -> pygame.Rect:
    gap = 16
    left = (config.WIDTH - len(config.THEMES) * (CARD[0] + gap) + gap) // 2
    return pygame.Rect((left + index * (CARD[0] + gap), 188), CARD)


class TitleScene(Scene):
    selected = 0  # remembered between visits
    mode = 0  # systems.quests.MODES, remembered too
    notice = ""  # why the player is back here, until they press something

    def __init__(self) -> None:
        self.themes = list(config.THEMES)
        self.thumbs = [thumbnail(theme, *CARD) for theme in self.themes]
        self._load_walkers()
        self.profile = Profile.load()
        self.clicked = (-1, 0)  # the place last clicked, and when: twice in a row starts it

    def _load_walkers(self) -> None:
        theme = self.themes[TitleScene.selected]
        self.walkers = []
        for kind in BESTIARY:
            sheet, cell = zombie_art(theme, kind.name)
            self.walkers.append(Animation(assets.sheet(sheet, cell)[0], fps=walk_rate(kind.speed)))

    def _select(self, index: int) -> None:
        audio.play("ui_move")
        TitleScene.selected = index % len(self.themes)
        self._load_walkers()

    def _play(self) -> None:
        audio.play("ui_click")
        loader.flash("Building the map...")
        quest, difficulty = quests.split(TitleScene.mode)
        self.next = PlayScene(back=TitleScene, theme=self.themes[TitleScene.selected],
                              level=difficulty if quest else None, difficulty=0 if quest else difficulty,
                              briefing=True)

    def _scores(self) -> None:
        audio.play("ui_click")
        self.next = ScoresScene(TitleScene, TitleScene.mode)

    def _kind(self, quest: bool) -> None:
        audio.play("ui_move")
        TitleScene.mode = quests.mode_of(quest, quests.split(TitleScene.mode)[1])

    def _harder(self, difficulty: int) -> None:
        audio.play("ui_move")
        TitleScene.mode = quests.mode_of(quests.split(TitleScene.mode)[0], difficulty % len(DIFFICULTIES))

    def _clicked(self, index: int) -> None:
        now = pygame.time.get_ticks()
        twice = self.clicked[0] == index and now - self.clicked[1] <= DOUBLE_CLICK_MS
        self.clicked = (index, now)
        if index != TitleScene.selected:
            self._select(index)
        if twice:
            self._play()

    def _survivors(self) -> None:
        audio.play("ui_click")
        self.next = RosterScene(back=TitleScene)

    def _gear(self) -> None:
        audio.play("ui_click")
        self.next = GearScene(back=TitleScene)

    def _coop(self) -> None:
        audio.play("ui_click")
        self.next = CoopScene(back=TitleScene)

    def handle(self, event: pygame.event.Event) -> None:
        if updates.current.checking:
            return  # the loader is up
        if event.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
            self.notice = updates.current.notice = ""
        if updates.current.pending:
            update_prompt.handle(updates.current, event)
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_RETURN:
                self._play()
            elif event.key == pygame.K_h:
                self._scores()
            elif event.key == pygame.K_g:
                self._gear()
            elif event.key == pygame.K_o:
                self._coop()
            elif event.key == pygame.K_c:
                self._survivors()
            elif event.key == pygame.K_q:
                self._kind(not quests.split(TitleScene.mode)[0])
            elif event.key in (pygame.K_DOWN, pygame.K_s):
                self._harder(quests.split(TitleScene.mode)[1] + 1)
            elif event.key in (pygame.K_UP, pygame.K_w):
                self._harder(quests.split(TitleScene.mode)[1] - 1)
            elif event.key in (pygame.K_LEFT, pygame.K_a):
                self._select(TitleScene.selected - 1)
            elif event.key in (pygame.K_RIGHT, pygame.K_d):
                self._select(TitleScene.selected + 1)
            elif 0 <= event.key - pygame.K_1 < len(self.themes):
                self._select(event.key - pygame.K_1)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for quest, rect in enumerate(KINDS_ON):
                if rect.collidepoint(event.pos):
                    self._kind(bool(quest))
            for difficulty, rect in enumerate(HARDNESS):
                if rect.collidepoint(event.pos):
                    self._harder(difficulty)
            if START.collidepoint(event.pos):
                self._play()
            if SCORES.collidepoint(event.pos):
                self._scores()
            if GEAR.collidepoint(event.pos):
                self._gear()
            if COOP.collidepoint(event.pos):
                self._coop()
            if SURVIVORS.collidepoint(event.pos):
                self._survivors()
            for i in range(len(self.themes)):
                if card(i).collidepoint(event.pos):
                    self._clicked(i)

    def update(self, dt: float) -> None:
        updates.current.watch()
        if updates.current.state == "restart":  # the new version is waiting for us to close
            pygame.event.post(pygame.event.Event(pygame.QUIT))
        for walker in self.walkers:
            walker.update(dt)

    def _draw_setup(self, screen: pygame.Surface, mouse: tuple) -> None:
        quest, difficulty = quests.split(TitleScene.mode)
        plate(screen, SETUP, PANEL, EDGE, 2, 16)
        for i, (rect, label) in enumerate(zip(KINDS_ON, ("Survival", "Quest"))):
            choice(screen, rect, label, quest == bool(i), BONE, mouse)
        for i, (rect, label) in enumerate(zip(HARDNESS, DIFFICULTIES)):
            choice(screen, rect, label, i == difficulty, HARD_COLOURS[i], mouse)
        button(screen, START, "Start  (Enter)", "primary", mouse)
        job, threat = quests.brief(self.themes[TitleScene.selected], TitleScene.mode)
        draw_text(screen, f"{job}.  {threat}".replace("..", "."), 23, (SETUP.centerx, SETUP.bottom - 22),
                  HARD_COLOURS[difficulty])

    def draw(self, screen: pygame.Surface) -> None:
        pygame.mouse.set_visible(True)
        screen.fill(INK)
        middle = config.WIDTH // 2
        name = draw_text(screen, config.TITLE.upper(), 112, (middle, 92), (222, 76, 60), face="title")
        logo = assets.icon("app", 128, 128)
        screen.blit(logo, logo.get_rect(midright=(name.left - 24, 92)))
        draw_text(screen, "Click a place to pick it. Double-click it, or press Start, to play.", 26, (middle, 166), DIM)
        mouse = pygame.mouse.get_pos()
        button(screen, COOP, "Co-op  (O)", "plain", mouse)
        button(screen, SCORES, "Best scores  (H)", "plain", mouse)
        button(screen, GEAR, "Starting gear  (G)", "plain", mouse)
        button(screen, SURVIVORS, f"{BY_NAME[self.profile.chosen].name}  (C)", "plain", mouse)
        draw_text(screen, f"{self.profile.tags} dog tags", 22, (SURVIVORS.centerx, SURVIVORS.bottom + 18), AMBER)
        for i, (theme, thumb) in enumerate(zip(self.themes, self.thumbs)):
            rect = card(i)
            chosen = i == TitleScene.selected
            edge = AMBER if chosen else BONE if rect.collidepoint(mouse) else EDGE
            plate(screen, rect.inflate(12, 12).union(rect.move(0, 40)), PANEL, edge, 3 if chosen else 2)
            screen.blit(thumb, rect)
            screen.set_clip(rect)
            for effect, x, y, phase in TEASERS[theme]:
                effect(screen, pygame.Vector2(rect.x + x * rect.w, rect.y + y * rect.h),
                       pygame.time.get_ticks() / 1000, phase)
            screen.set_clip(None)
            draw_text(screen, config.THEMES[theme], 27, (rect.centerx, rect.bottom + 20), BONE if chosen else DIM)
        self._draw_setup(screen, mouse)
        for i, (walker, kind) in enumerate(zip(self.walkers, BESTIARY)):
            x = middle + (i - (len(BESTIARY) - 1) / 2) * 148
            big = pygame.transform.smoothscale_by(walker.frame, 0.56)
            screen.blit(big, big.get_rect(center=(x, 522)))
            draw_text(screen, kind.name.title(), 22, (x, 574), DIM)
        plate(screen, pygame.Rect(middle - 470, 596, 940, 76))
        for i, line in enumerate(HELP):
            draw_text(screen, line, 25, (middle, 619 + i * 30), BONE)
        draw_text(screen, "A / D: place    Q: mode    W / S: difficulty    Enter: start    F11: fullscreen    M: mute", 20, (middle, config.HEIGHT - 22), DIM)
        draw_text(screen, f"v{version.VERSION}", 20, (config.WIDTH - 14, config.HEIGHT - 12), DIM, "bottomright")
        if message := self.notice or updates.current.notice:
            plate(screen, pygame.Rect(middle - 420, 118, 840, 40), PANEL, AMBER)
            draw_text(screen, message, 24, (middle, 138), AMBER)
        if updates.current.checking:
            shade(screen, 200)
            loader.draw_loader(screen, "Checking for updates...")
        elif updates.current.pending:
            update_prompt.draw(screen, updates.current, mouse)
