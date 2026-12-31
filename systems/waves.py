"""What each wave sends. Zombies grow a little every wave, and every fifth wave they go wild."""

import random

from entities.zombie import KINDS

STEP = 5  # waves between rage waves
RAGE_WAVE = (1.25, 1.3, 1.35)  # that wave only: speed, damage, how often they swing and lunge


# survival's difficulties: (how many, health, speed, damage, dog tags). Speed rises less than the rest:
# at half again, runners would outrun a survivor from the third wave.
HARD = ((1.5, 1.5, 1.1, 1.5, 1.0), (2.0, 1.8, 1.23, 1.9, 1.5), (2.55, 2.2, 1.34, 2.25, 2.0))
QUEST_HARD = (1.3, 1.3, 1.05, 1.3, 1.0)  # the same for quests, which set their own numbers in systems/quests.py
MORE_SPECIALS = 1.5  # times the most of each nasty kind a wave may hold
PAY_FLOOR = 0.5  # what is left, late on, of both the chance a kill pays and the sum it pays
PAY_FLOOR_WAVE = 20  # the wave it gets that low
MOST_ALIVE = 70  # on screen and off: more would cost frames on a small PC


def tier(wave: int) -> int:
    return (wave - 1) // STEP


def rage(wave: int) -> int:
    """0, or on every fifth wave which rage wave this is."""
    return 0 if wave % STEP else wave // STEP


def wave_size(wave: int) -> int:
    return min(90, 8 + 5 * (wave - 1))


def hp_scale(wave: int) -> float:
    return (1.0 + 0.08 * (wave - 1)) * (1.0 + 0.07 * (wave - 1))


def speed_scale(wave: int) -> float:
    return min(1.6, 1.0 + 0.038 * (wave - 1))


def damage_scale(wave: int) -> float:
    return 1.0 + 0.05 * min(wave - 1, 25)


def max_alive(wave: int) -> int:
    return min(70, 40 + 10 * tier(wave))


def thrift(wave: int) -> float:
    """All of it at wave 1, down to PAY_FLOOR: the chance a kill pays, and how much."""
    return 1.0 - (1.0 - PAY_FLOOR) * min(1.0, max(0, wave - 1) / (PAY_FLOOR_WAVE - 1))


def reward(kind_name: str, wave: int) -> int:
    """Pay grows with toughness, thinned out as the waves go on."""
    return round(KINDS[kind_name].reward * hp_scale(wave) * thrift(wave))


def clear_bonus(wave: int) -> int:
    return 40 + 20 * wave


def tags(wave: int) -> int:
    """Dog tags for surviving a wave; they buy survivors, starting gear and buy backs."""
    return 5 + wave + (50 if wave % 10 == 0 else 0)


def spawn_interval(wave: int) -> float:
    return max(0.22, 1.0 - 0.07 * wave)


def limit(kind_name: str, wave: int) -> int | None:
    """Most of the nastier ones per wave, so a bad roll cannot make a wave hopeless."""
    first = KINDS[kind_name].first_wave
    if kind_name == "splitter":  # fifteen bodies each, past the cap on how many are alive: no more of them
        return min(5, 1 + (wave - first) // 3)
    most = {
        "flyer": min(12, 2 + (wave - first)),
        "summoner": min(3, 1 + (wave - first) // STEP),
        "tanker": min(5, 1 + (wave - first) // 4),
        "brute": min(8, 1 + (wave - first) // 2),
    }.get(kind_name)
    return None if most is None else round(most * MORE_SPECIALS)


def composition(wave: int, rng: random.Random, many: float = 1.0) -> list[str]:
    available = [k for k in KINDS.values() if k.weight and k.first_wave <= wave]
    names = rng.choices([k.name for k in available], [k.weight for k in available], k=round(wave_size(wave) * many))
    seen: dict[str, int] = {}
    for i, name in enumerate(names):
        seen[name] = seen.get(name, 0) + 1
        most = limit(name, wave)
        if most is not None and seen[name] > most:
            names[i] = "walker"
    # A newly unlocked mutant always shows up on its first wave.
    names[-1:] = [next((k.name for k in available if k.first_wave == wave), names[-1])]
    return names
