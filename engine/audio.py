"""Sound effects and the background loop of wherever the player is. Silently does nothing on a
machine without an audio device. The sounds are made by tools/make_sounds.py.

Only what draws the game plays anything, and which take is heard comes from this module's own
random generator: sound cannot touch the simulation, which co-op runs in lockstep.
"""

import random
from functools import cache

import pygame

from utils.resource_paths import resource

muted = False
rng = random.Random()
FADE = 1500  # ms from one background loop into the next
BACKGROUND = 0.5  # how loud the loops are; each effect's level is mixed into its file
VOICES = range(2, 5)  # channels for zombies: three at once is a horde to the ear,
DEATHS = range(5, 7)  # and two for the falling, so a kill is heard over the groaning
KEPT = DEATHS.stop  # channels 0 and 1 are for the loops, as one fades into the other
# ms before the same cue is heard again, so a crowd or a hail of shot does not turn into noise
GAPS = {"groan": 250, "attack": 400, "die": 90, "hit": 60, "hurt": 250, "lunge": 300, "bolt": 90,
        "flamethrower": 110, "explode": 120, "wood_hit": 90, "roar": 600, "horde": 2000, "boss": 2000}
GAP = 30  # for everything else
_last: dict[str, int] = {}
_place: str | None = None  # whose loop is wanted
_loop = 0  # the channel that has it


@cache
def takes() -> dict[str, tuple[str, ...]]:
    """Cue -> its files: cue.wav, or cue_1.wav, cue_2.wav and so on."""
    found: dict[str, list[str]] = {}
    for file in sorted(resource("audio").glob("*.wav")):
        stem, _, take = file.stem.rpartition("_")
        found.setdefault(stem if take.isdigit() else file.stem, []).append(file.stem)
    return {cue: tuple(files) for cue, files in found.items()}


@cache
def load(name: str) -> pygame.mixer.Sound:
    return pygame.mixer.Sound(resource("audio", f"{name}.wav"))


def names() -> list[str]:
    """Every file there is to load: none without an audio device."""
    if not pygame.mixer.get_init():
        return []
    return [name for files in takes().values() for name in files]


def family(kind: str) -> str:
    """Whose voice a zombie has: the bosses share one, and so do splitters of every size."""
    return "boss" if kind.startswith("boss_") else kind.rstrip("234")


def start() -> None:
    if pygame.mixer.get_init():
        pygame.mixer.set_num_channels(32)
        pygame.mixer.set_reserved(KEPT)  # Sound.play leaves these alone


def play(cue: str, volume: float = 1.0) -> None:
    """One take of a cue. die_<kind of zombie> is heard in that kind's voice."""
    if muted or not pygame.mixer.get_init():
        return
    if cue.startswith("die_"):
        cue = "die_" + family(cue[4:])
    mood = cue.partition("_")[0]
    voiced = mood in ("groan", "attack", "die") and cue != "die_boss"  # a boss's end is never crowded out
    key = mood if voiced else cue  # one gap for all groans, whoever is groaning
    now = pygame.time.get_ticks()
    if now - _last.get(key, -10_000) < GAPS.get(key, GAP) or cue not in takes():
        return
    if voiced:
        kept = map(pygame.mixer.Channel, DEATHS if mood == "die" else VOICES)
        channel = next((c for c in kept if not c.get_busy()), None)
        if not channel:
            return
    _last[key] = now
    sound = load(rng.choice(takes()[cue]))
    if voiced:
        channel.play(sound)
    else:
        channel = sound.play()
    if channel:
        channel.set_volume(volume)


def ambience(place: str | None) -> None:
    """The loop behind wherever the player is, "menu" or a map; None for none. Changes cross-fade."""
    global _place
    if place != _place:
        _place = place
        _change_loop()


def _change_loop() -> None:
    global _loop
    if muted or not pygame.mixer.get_init():
        return
    pygame.mixer.Channel(_loop).fadeout(FADE)
    if _place:
        _loop = 1 - _loop
        channel = pygame.mixer.Channel(_loop)
        channel.set_volume(BACKGROUND)  # before play: it is what the fade rises to
        channel.play(load(f"amb_{_place}"), loops=-1, fade_ms=FADE)


def toggle_mute() -> None:
    global muted
    muted = not muted
    if pygame.mixer.get_init():
        if muted:
            pygame.mixer.stop()
        else:
            _change_loop()
