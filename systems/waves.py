import random

from entities.zombie import KINDS


def wave_size(wave: int) -> int:
    return 6 + 4 * (wave - 1)


def hp_scale(wave: int) -> float:
    return 1.0 + 0.08 * (wave - 1)


def reward(kind_name: str, wave: int) -> int:
    """Stronger zombies pay more, both by type and as waves toughen them."""
    return round(KINDS[kind_name].reward * hp_scale(wave))


def spawn_interval(wave: int) -> float:
    return max(0.35, 1.6 - 0.1 * wave)


def composition(wave: int, rng: random.Random) -> list[str]:
    available = [k for k in KINDS.values() if k.first_wave <= wave]
    names = rng.choices([k.name for k in available], [k.weight for k in available], k=wave_size(wave))
    # A newly unlocked mutant always shows up on its first wave.
    names[-1:] = [next((k.name for k in available if k.first_wave == wave), names[-1])]
    return names
