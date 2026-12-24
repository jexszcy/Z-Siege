"""Synthesize every sound effect and the music loop, so all audio is original.

Run: python tools/make_sounds.py
"""

import math
import random
import wave
from array import array
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "assets" / "audio"
RATE = 22050


def tone(seconds: float, start: float, end: float, volume: float = 1.0, decay: float = 5.0) -> list[float]:
    """Sine that glides from start to end Hz and fades out."""
    count, phase, out = int(RATE * seconds), 0.0, []
    for i in range(count):
        t = i / count
        phase += math.tau * (start + (end - start) * t) / RATE
        out.append(math.sin(phase) * volume * math.exp(-decay * t))
    return out


def noise(seconds: float, volume: float = 1.0, decay: float = 6.0, smooth: float = 0.0) -> list[float]:
    """Noise burst. smooth (0..1) low-passes it for a duller thud."""
    rng, count, value, out = random.Random(int(seconds * 1000 + decay)), int(RATE * seconds), 0.0, []
    for i in range(count):
        value = value * smooth + rng.uniform(-1, 1) * (1 - smooth)
        out.append(value * volume * (1 + 2 * smooth) * math.exp(-decay * i / count))
    return out


def mix(*parts: list[float]) -> list[float]:
    out = [0.0] * max(map(len, parts))
    for part in parts:
        for i, value in enumerate(part):
            out[i] += value
    return out


def after(seconds: float, part: list[float]) -> list[float]:
    return [0.0] * int(RATE * seconds) + part


def gunshot(length: float, boom: float, volume: float) -> list[float]:
    return mix(noise(length, volume, 9), noise(length, volume * 0.8, 5, 0.85), tone(length, boom, 40, volume * 0.6, 7))


def music() -> list[float]:
    """8 s drone with a slow heartbeat; whole cycles so it loops without a click."""
    seconds = 8
    out = []
    for i in range(RATE * seconds):
        t = i / RATE
        swell = 0.6 + 0.4 * math.sin(math.tau * t / seconds)
        drone = math.sin(math.tau * 55 * t) + 0.6 * math.sin(math.tau * 82.5 * t) + 0.3 * math.sin(math.tau * 110.5 * t)
        beat = t % 2
        pulse = math.sin(math.tau * 48 * beat) * math.exp(-14 * beat) if beat < 0.5 else 0.0
        out.append(drone * 0.09 * swell + pulse * 0.25)
    return out


SOUNDS = {
    "pistol": lambda: gunshot(0.22, 220, 0.85),
    "duals": lambda: gunshot(0.16, 240, 0.65),
    "deagle": lambda: gunshot(0.32, 150, 0.95),
    "magnum": lambda: gunshot(0.42, 120, 0.9),
    "smg": lambda: gunshot(0.12, 260, 0.45),
    "shotgun": lambda: gunshot(0.4, 130, 0.75),
    "rifle": lambda: gunshot(0.2, 180, 0.6),
    "lmg": lambda: gunshot(0.24, 140, 0.7),
    "sniper": lambda: gunshot(0.55, 110, 0.8),
    "jack_shotgun": lambda: gunshot(0.26, 140, 0.7),
    "flamethrower": lambda: noise(0.16, 0.22, 1.5, 0.86),
    "rpg": lambda: mix(noise(0.6, 0.6, 3, 0.7), tone(0.5, 90, 320, 0.3, 2)),
    "bolt": lambda: mix(tone(0.25, 620, 240, 0.3, 4), noise(0.12, 0.12, 4, 0.5)),
    "summon": lambda: mix(tone(0.7, 130, 390, 0.3, 2), tone(0.7, 134, 398, 0.25, 2)),
    "charge": lambda: mix(tone(0.55, 90, 190, 0.5, 1.5), noise(0.55, 0.25, 2, 0.93)),
    "pickup": lambda: mix(tone(0.08, 660, 660, 0.3, 3), after(0.07, tone(0.12, 990, 990, 0.3, 4))),
    "dry": lambda: noise(0.03, 0.5, 5),
    "switch": lambda: mix(noise(0.04, 0.3, 4), after(0.07, noise(0.04, 0.25, 4))),
    "reload": lambda: mix(noise(0.05, 0.4, 4), after(0.35, noise(0.06, 0.5, 4, 0.4)), after(0.55, noise(0.04, 0.5, 3))),
    "shell": lambda: mix(noise(0.05, 0.4, 3, 0.5), tone(0.05, 500, 300, 0.2)),
    "hit": lambda: noise(0.08, 0.5, 5, 0.8),
    "die": lambda: mix(tone(0.4, 170, 60, 0.35, 3), noise(0.25, 0.3, 5, 0.9)),
    "hurt": lambda: mix(tone(0.25, 320, 140, 0.45, 4), noise(0.1, 0.3, 4, 0.6)),
    "wood_hit": lambda: mix(tone(0.15, 190, 120, 0.45, 6), noise(0.08, 0.35, 5, 0.6)),
    "wood_break": lambda: mix(noise(0.45, 0.7, 5, 0.5), tone(0.3, 140, 50, 0.5, 4)),
    "repair": lambda: mix(tone(0.06, 700, 500, 0.3, 4), noise(0.05, 0.3, 4, 0.3)),
    "explode": lambda: mix(noise(0.7, 0.8, 4, 0.9), tone(0.6, 100, 30, 0.6, 4)),
    "deny": lambda: mix(tone(0.12, 160, 150, 0.4, 2), after(0.14, tone(0.18, 120, 100, 0.45, 2))),
    "buy": lambda: mix(tone(0.12, 880, 880, 0.3, 3), after(0.09, tone(0.2, 1320, 1320, 0.3, 4))),
    "wave": lambda: mix(tone(0.9, 110, 108, 0.45, 1.5), tone(0.9, 165, 160, 0.3, 1.5)),
    "throw": lambda: noise(0.14, 0.25, 3, 0.8),
    "arm": lambda: mix(tone(0.05, 900, 900, 0.3, 3), after(0.12, tone(0.08, 1200, 1200, 0.3, 4))),
    "shatter": lambda: mix(noise(0.25, 0.6, 6, 0.1), after(0.05, noise(0.6, 0.45, 2, 0.85))),
    "roar": lambda: mix(tone(1.1, 120, 55, 0.6, 1.5), tone(1.1, 127, 60, 0.45, 1.5), noise(1.1, 0.35, 2, 0.95)),
    "slam": lambda: mix(noise(0.5, 0.7, 5, 0.93), tone(0.45, 80, 30, 0.7, 4)),
    "music": music,
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, make in SOUNDS.items():
        samples = array("h", (int(max(-1.0, min(1.0, v)) * 32000) for v in make()))
        with wave.open(str(OUT / f"{name}.wav"), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(RATE)
            f.writeframes(samples.tobytes())


if __name__ == "__main__":
    main()
