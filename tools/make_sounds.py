"""Synthesize every sound effect and background loop, so all audio is original.

Run: python tools/make_sounds.py [cue ...]     (no cue: all of them, about a minute)

A cue with several takes is written as cue_1.wav, cue_2.wav, ...; the game picks one each time.
engine/audio.py plays them, and finds them by these names.
"""

import math
import random
import sys
import wave
from array import array
from collections.abc import Callable
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "assets" / "audio"
RATE = 22050
LOOP = 24.0  # seconds a background loop lasts before it comes round
Sound = list[float]


# -- building blocks -----------------------------------------------------

def count(seconds: float) -> int:
    return int(RATE * seconds)


def noise(rng: random.Random, seconds: float) -> Sound:
    return [rng.uniform(-1, 1) for _ in range(count(seconds))]


def glide(start: float, end: float, seconds: float) -> Callable[[float], float]:
    return lambda t: start + (end - start) * min(1.0, t / seconds)


def tone(seconds: float, freq: float | Callable, shape: str = "sine") -> Sound:
    """freq: Hz, or a function of the seconds gone by. shape: sine or saw."""
    phase, out = 0.0, []
    for i in range(count(seconds)):
        phase += (freq(i / RATE) if callable(freq) else freq) / RATE
        out.append(math.sin(math.tau * phase) if shape == "sine" else 2 * (phase % 1.0) - 1)
    return out


def filtered(sound: Sound, kind: str, freq: float | Callable, q: float = 0.707) -> Sound:
    """Two-pole "low", "high" or "band" pass. freq may be a function of the share of the way through."""
    out, x1, x2, y1, y2 = [], 0.0, 0.0, 0.0, 0.0
    b0 = b1 = b2 = a1 = a2 = 0.0
    for i, x in enumerate(sound):
        if i == 0 or (callable(freq) and i % 64 == 0):
            hertz = freq(i / len(sound)) if callable(freq) else freq
            w = math.tau * min(max(hertz, 20.0), RATE * 0.45) / RATE
            alpha, c = math.sin(w) / (2 * q), math.cos(w)
            top = {"low": ((1 - c) / 2, 1 - c, (1 - c) / 2), "high": ((1 + c) / 2, -1 - c, (1 + c) / 2),
                   "band": (alpha, 0.0, -alpha)}[kind]
            b0, b1, b2 = (value / (1 + alpha) for value in top)
            a1, a2 = -2 * c / (1 + alpha), (1 - alpha) / (1 + alpha)
        y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, x, y1, y
        out.append(y)
    return out


def fall(sound: Sound, seconds: float) -> Sound:
    """Die away; seconds is the time it takes to drop to about a third."""
    step, level, out = math.exp(-1 / (seconds * RATE)), 1.0, []
    for value in sound:
        out.append(value * level)
        level *= step
    return out


def ends(sound: Sound, attack: float = 0.004, release: float = 0.02) -> Sound:
    """Fade both ends, so nothing starts or stops with a click."""
    last, rise, drop = len(sound) - 1, max(1, count(attack)), max(1, count(release))
    return [value * min(1.0, i / rise, (last - i) / drop) for i, value in enumerate(sound)]


def mix(*parts: Sound) -> Sound:
    out = [0.0] * max(map(len, parts))
    for part in parts:
        for i, value in enumerate(part):
            out[i] += value
    return out


def gain(sound: Sound, level: float) -> Sound:
    return [value * level for value in sound]


def after(seconds: float, sound: Sound) -> Sound:
    return [0.0] * count(seconds) + sound


def norm(sound: Sound, peak: float = 1.0) -> Sound:
    top = max(map(abs, sound)) or 1.0
    return [value * peak / top for value in sound]


def drive(sound: Sound, amount: float) -> Sound:
    """Soft clipping: louder and grittier without harsh edges."""
    return [math.tanh(value * amount) / math.tanh(amount) for value in sound]


def reverb(sound: Sound, tail: float = 0.4, wet: float = 0.25) -> Sound:
    """A room around it: four echoing combs and two smearing all-passes."""
    dry = sound + [0.0] * count(tail)
    room = [0.0] * len(dry)
    for delay in (0.0297, 0.0371, 0.0411, 0.0437):
        line, at, held, back = [0.0] * count(delay), 0, 0.0, 10 ** (-3 * delay / tail)
        for i, value in enumerate(dry):
            echo = line[at]
            held = echo * 0.6 + held * 0.4  # the highs die first
            line[at] = value + held * back
            at = (at + 1) % len(line)
            room[i] += echo * 0.25
    for delay in (0.005, 0.0017):
        line, at = [0.0] * count(delay), 0
        for i, value in enumerate(room):
            echo = line[at]
            line[at] = value + echo * 0.5
            room[i] = echo - line[at] * 0.5
            at = (at + 1) % len(line)
    return ends([d * (1 - wet) + r * wet for d, r in zip(dry, room)], 0.0005, min(0.08, tail / 2))


def lay(bed: Sound, seconds: float, sound: Sound, level: float = 1.0) -> None:
    """Add a sound at a time, wrapping round the end so a loop keeps the whole of it."""
    start = count(seconds)
    for i, value in enumerate(sound):
        bed[(start + i) % len(bed)] += value * level


# -- instruments ---------------------------------------------------------

def click(rng: random.Random, freq: float = 2500.0, ring: float = 0.012, thud: float = 0.0) -> Sound:
    """Metal on metal: a snap of noise, the ping it sets off and, if asked, the weight behind it."""
    parts = [fall(filtered(noise(rng, ring * 4), "band", freq, 1.5), ring * 0.5),
             gain(fall(tone(ring * 6, freq * 1.37), ring), 0.2)]
    if thud:
        parts.append(gain(fall(tone(0.09, glide(thud * 1.6, thud, 0.04)), 0.018), 0.8))
    return ends(mix(*parts), 0.0005, 0.004)


def knock(rng: random.Random, freq: float, ring: float = 0.03) -> Sound:
    """A blow on wood."""
    return ends(mix(fall(tone(ring * 6, glide(freq * 1.4, freq, ring)), ring),
                    gain(fall(filtered(noise(rng, ring * 4), "band", freq * 3.3, 2.0), ring * 0.5), 1.4)), 0.0005, 0.01)


def boom(rng: random.Random, seconds: float, high: float, low: float, ring: float) -> Sound:
    """A deep hit: a falling sine under a thump of dull noise."""
    return ends(mix(fall(tone(seconds, glide(high, low, ring)), ring),
                    gain(fall(filtered(noise(rng, seconds), "low", 380), ring * 0.5), 1.2)), 0.001, 0.03)


def bell(freq: float, seconds: float, ring: float) -> Sound:
    partials = ((0.5, 0.4, 1.2), (1.0, 1.0, 1.0), (1.19, 0.45, 0.8), (1.56, 0.3, 0.6), (2.0, 0.35, 0.5),
                (2.66, 0.2, 0.35))
    return ends(mix(*(gain(fall(tone(seconds, freq * ratio), ring * last), level)
                      for ratio, level, last in partials)), 0.002, 0.05)


def chime(freq: float, seconds: float = 0.5, ring: float = 0.12) -> Sound:
    """A soft mallet note, for the things that are good news."""
    return ends(mix(fall(tone(seconds, freq), ring), gain(fall(tone(seconds, freq * 2.0), ring * 0.5), 0.3),
                    gain(fall(tone(seconds, freq * 3.01), ring * 0.3), 0.12)), 0.004, 0.03)


def brass(freq: float, seconds: float, bright: float = 2200.0) -> Sound:
    saws = mix(tone(seconds, freq, "saw"), tone(seconds, freq * 1.007, "saw"),
               gain(tone(seconds, freq * 0.5, "saw"), 0.7))
    return ends(filtered(saws, "low", bright), 0.03, seconds * 0.35)


VOWELS = {"a": (730, 1090, 2440), "o": (570, 840, 2410), "u": (350, 870, 2240), "e": (530, 1840, 2480),
          "i": (320, 2200, 2900), "uh": (620, 1190, 2390)}


def voice(rng: random.Random, seconds: float, pitch: tuple, vowels: tuple, size: float = 1.0,
          rattle: float = 30.0, grit: float = 0.5, breath: float = 0.2) -> Sound:
    """A throat: an unsteady buzz shaped by three resonances that move from one vowel to another.
    size < 1 is a bigger chest, rattle and grit the gurgle in it."""
    total, phase, drift, source = count(seconds), 0.0, 0.0, []
    for i in range(total):
        if i % 140 == 0:
            drift += (rng.uniform(-0.07, 0.07) - drift) * 0.5
        phase += (pitch[0] + (pitch[1] - pitch[0]) * i / total) * (1 + drift) / RATE
        buzz = (1 - phase % 1.0) ** 2 * 3 - 1  # a sharp-edged pulse, as vocal cords give
        rough = 1 - grit * (0.5 + 0.5 * math.sin(math.tau * rattle * i / RATE + 40 * drift))
        source.append(buzz * rough + rng.uniform(-breath, breath))
    bands = [gain(filtered(source, "band", lambda t, a=a, b=b: (a + (b - a) * t) * size, q), level)
             for a, b, q, level in zip(VOWELS[vowels[0]], VOWELS[vowels[1]], (4.0, 7.0, 9.0), (1.0, 0.7, 0.35))]
    chest = gain(filtered(source, "low", 240 * size), 0.35)
    return ends(drive(norm(mix(*bands, chest)), 1.6), 0.05, seconds * 0.35)


def bubbles(rng: random.Random, seconds: float, how_many: int, low: float = 180, high: float = 520) -> Sound:
    out = [0.0] * count(seconds)
    for _ in range(how_many):
        freq, length = rng.uniform(low, high), rng.uniform(0.02, 0.05)
        pop = ends(tone(length, glide(freq, freq * 1.8, length)), 0.005, 0.01)
        lay(out, rng.uniform(0, seconds - length), pop, rng.uniform(0.3, 1.0))
    return out


# -- zombies -------------------------------------------------------------

# seconds, pitch from, to, vowel from, to, chest size, rattle Hz, grit, breath
THROATS = {
    "walker": (1.15, 92, 68, "uh", "o", 0.95, 31, 0.55, 0.25),
    "runner": (0.6, 180, 250, "e", "a", 1.1, 55, 0.5, 0.5),
    "brute": (1.35, 58, 42, "o", "u", 0.72, 23, 0.7, 0.2),
    "flyer": (0.65, 540, 350, "i", "e", 1.25, 70, 0.35, 0.35),
    "bloater": (1.1, 75, 58, "u", "o", 0.8, 11, 0.85, 0.3),
    "splitter": (0.8, 135, 100, "e", "uh", 1.05, 63, 0.75, 0.3),
    "tanker": (1.3, 70, 50, "a", "o", 0.68, 27, 0.6, 0.4),
    "summoner": (1.3, 150, 180, "u", "i", 1.0, 7, 0.35, 0.15),
    "boss": (1.7, 56, 38, "a", "o", 0.6, 21, 0.6, 0.35),
}
FAMILIES = (*THROATS, "skeleton")


def bones(rng: random.Random, mood: str) -> Sound:
    """The skeleton has no throat: jaws and joints rattle instead."""
    seconds, knocks = {"groan": (0.8, 10), "attack": (0.35, 8), "die": (0.9, 18)}[mood]
    out = [0.0] * count(seconds)
    for _ in range(knocks):
        tap = fall(filtered(noise(rng, 0.05), "band", rng.uniform(900, 2600), 7.0), 0.011)
        lay(out, (seconds - 0.06) * rng.random() ** (1.6 if mood == "die" else 1.0), tap, rng.uniform(0.5, 1.0))
    return reverb(out, 0.3, 0.2)


def creature(rng: random.Random, family: str, mood: str) -> Sound:
    """mood: groan, attack or die."""
    if family == "skeleton":
        return bones(rng, mood)
    seconds, start, end, first, second, size, rattle, grit, breath = THROATS[family]
    seconds *= rng.uniform(0.85, 1.15)
    pitch = rng.uniform(0.88, 1.14)
    start, end = start * pitch, end * pitch
    if mood == "groan" and rng.random() < 0.5:
        first, second = second, first
    elif mood == "attack":
        seconds, start, end, first, second = seconds * 0.5, start * 1.45, end * 1.3, "a", "e"
        grit, breath = min(0.85, grit + 0.1), breath + 0.2
    elif mood == "die":
        seconds, start, end, second = seconds * 0.85, start * 1.35, end * 0.55, "u"

    def throat(scale: float = 1.0) -> Sound:
        return voice(rng, seconds, (start * scale, end * scale), (first, second), size, rattle, grit, breath)

    parts = [throat()]
    if family in ("brute", "tanker", "boss"):
        parts.append(gain(throat(0.5), 0.6))  # an octave under, for the bulk
    elif family == "summoner":
        parts.append(gain(throat(1.5), 0.5))  # two voices at once: something is wrong with it
    elif family == "bloater":
        parts.append(gain(bubbles(rng, seconds, 16), 0.7))
    elif family == "flyer":
        parts.append(gain(ends(filtered(noise(rng, seconds), "band", 3400, 4.0), 0.05, seconds / 2), 0.6))
    if mood == "die":
        parts.append(after(seconds * 0.55, gain(bubbles(rng, seconds * 0.45, 14), 0.45)))
        parts.append(after(seconds * 0.85, gain(boom(rng, 0.16, 110, 50, 0.04), 0.7)))
    echo = family in ("boss", "summoner", "tanker")
    return reverb(mix(*parts), 0.8 if echo else 0.3, 0.32 if echo else 0.15)


# -- guns and hands ------------------------------------------------------

def gun(rng: random.Random, length: float, thump: float, bright: float, snap: float = 1.0,
        roll: float = 0.45) -> Sound:
    """The crack, the blast, the thump in the chest and the roll of the echo."""
    bright *= rng.uniform(0.9, 1.1)
    thump *= rng.uniform(0.92, 1.08)
    shot = mix(gain(fall(filtered(noise(rng, 0.03), "high", 2500), 0.005), snap),
               fall(filtered(noise(rng, length), "low", bright), length * 0.11),
               gain(fall(tone(length, glide(thump * 2.4, thump * 0.6, length * 0.3)), length * 0.16), 0.8),
               gain(fall(filtered(noise(rng, length), "low", 700), length * 0.32), roll))
    return reverb(ends(drive(shot, 2.0), 0.0005, 0.04), 0.15 + length * 0.4, 0.2)


def flame(rng: random.Random) -> Sound:
    """A puff of the flamethrower; they overlap into one roar."""
    flutter = rng.uniform(17, 29)
    body = filtered(filtered(noise(rng, 0.24), "low", 1900), "high", 180)
    return ends([v * (0.75 + 0.25 * math.sin(math.tau * flutter * i / RATE)) for i, v in enumerate(body)], 0.04, 0.09)


def rocket(rng: random.Random) -> Sound:
    whoosh = filtered(noise(rng, 0.7), "band", lambda t: 500 + 2400 * t, 1.1)
    return reverb(ends(mix(gain(ends(whoosh, 0.03, 0.35), 2.0), boom(rng, 0.35, 190, 55, 0.08)), 0.001, 0.1), 0.4)


def reload(rng: random.Random) -> Sound:
    """Magazine out, magazine in, and the slide let go."""
    slide = ends(filtered(noise(rng, 0.13), "band", 1300, 1.2), 0.03, 0.06)
    return mix(click(rng, 1900, 0.010), after(0.05, gain(slide, 0.5)), after(0.36, click(rng, 1400, 0.018, 150)),
               after(0.58, click(rng, 2700, 0.010)), after(0.66, click(rng, 2100, 0.022, 230)))


def shell(rng: random.Random) -> Sound:
    push = fall(filtered(noise(rng, 0.07), "low", 1700), 0.015)
    return mix(gain(push, 0.6), after(0.035, click(rng, rng.uniform(1300, 1700), 0.011, 180)))


def switch(rng: random.Random) -> Sound:
    cloth = ends(filtered(noise(rng, 0.1), "band", 800, 0.8), 0.04, 0.05)
    return mix(gain(cloth, 0.55), after(0.085, click(rng, 2300, 0.010, 200)))


def flesh(rng: random.Random) -> Sound:
    """A round going into a body."""
    start = rng.uniform(1300, 2000)
    squelch = filtered(noise(rng, 0.1), "band", lambda t: start - 900 * t, 2.5)
    return ends(mix(fall(filtered(noise(rng, 0.09), "low", rng.uniform(450, 750)), 0.018),
                    gain(fall(squelch, 0.025), 1.3),
                    gain(fall(tone(0.08, glide(170, 70, 0.05)), 0.02), 0.6)), 0.0005, 0.015)


# -- the survivor --------------------------------------------------------

def grunt(rng: random.Random) -> Sound:
    pitch = rng.uniform(150, 195)
    cry = voice(rng, rng.uniform(0.2, 0.28), (pitch, pitch * 0.72), (rng.choice(("uh", "a", "o")), "uh"),
                rattle=80, grit=0.2, breath=0.35)
    return mix(cry, gain(boom(rng, 0.12, 130, 60, 0.025), 0.45))


def fallen(rng: random.Random) -> Sound:
    cry = voice(rng, 0.95, (215, 85), ("a", "u"), size=0.95, rattle=24, grit=0.35, breath=0.4)
    return reverb(mix(cry, after(0.8, gain(boom(rng, 0.3, 100, 40, 0.08), 0.9))), 0.5)


def revive(rng: random.Random) -> Sound:
    rise = mix(*(after(i * 0.09, chime(freq, 0.6, 0.2)) for i, freq in enumerate((392, 494, 587, 784))))
    return reverb(rise, 0.6, 0.35)


# -- the world -----------------------------------------------------------

def explosion(rng: random.Random) -> Sound:
    blast = filtered(noise(rng, 1.1), "low", lambda t: 4200 * (1 - t) ** 3 + 180)
    debris = [0.0] * count(0.9)
    for _ in range(45):
        spark = fall(filtered(noise(rng, 0.012), "high", rng.uniform(1200, 4000)), 0.002)
        at = rng.random() ** 1.5
        lay(debris, 0.05 + at * 0.8, spark, rng.uniform(0.2, 0.6) * (1 - at))
    return reverb(drive(mix(gain(fall(blast, 0.22), 1.4), boom(rng, 0.9, 95, 28, 0.22), debris), 2.2), 0.9, 0.25)


def shatter(rng: random.Random) -> Sound:
    glass = [0.0] * count(0.3)
    for _ in range(18):
        ping = fall(tone(0.12, rng.uniform(2400, 7500)), rng.uniform(0.008, 0.03))
        lay(glass, rng.random() ** 2 * 0.15, ping, rng.uniform(0.2, 0.7))
    crash = fall(filtered(noise(rng, 0.2), "high", 3500), 0.04)
    whoosh = ends(filtered(noise(rng, 0.75), "low", 850), 0.2, 0.45)
    return mix(glass, crash, after(0.05, gain(whoosh, 1.7)))


def crack(rng: random.Random) -> Sound:
    """Planks giving way."""
    parts = [fall(filtered(noise(rng, 0.15), "high", 1200), 0.02), boom(rng, 0.3, 140, 55, 0.06)]
    parts += [after(rng.uniform(0.02, 0.32), gain(knock(rng, rng.uniform(150, 420), 0.02), rng.uniform(0.3, 0.8)))
              for _ in range(7)]
    return reverb(drive(mix(*parts), 1.6), 0.35, 0.2)


def hammer(rng: random.Random) -> Sound:
    ping = fall(tone(0.12, rng.uniform(2100, 2500)), 0.018)
    return mix(gain(ping, 0.4), click(rng, 3000, 0.006), gain(knock(rng, rng.uniform(170, 210), 0.022), 0.9))


def arm(rng: random.Random) -> Sound:
    return mix(click(rng, 2000, 0.01), after(0.06, chime(1050, 0.1, 0.06)), after(0.17, chime(1400, 0.14, 0.07)))


def swish(rng: random.Random) -> Sound:
    air = filtered(noise(rng, 0.22), "band", lambda t: 500 + 1500 * math.sin(math.pi * t), 1.6)
    return ends(air, 0.07, 0.1)


# -- boss tricks and special zombies -------------------------------------

def roar(rng: random.Random) -> Sound:
    throat = voice(rng, 1.7, (92, 46), ("a", "o"), size=0.62, rattle=25, grit=0.55, breath=0.45)
    under = voice(rng, 1.7, (46, 30), ("o", "u"), size=0.6, rattle=17, grit=0.6, breath=0.3)
    rumble = ends(filtered(noise(rng, 1.7), "low", 170), 0.2, 0.9)
    return reverb(drive(mix(throat, gain(under, 0.8), gain(rumble, 1.6)), 1.5), 1.0, 0.3)


def arrival(rng: random.Random) -> Sound:
    """The boss is named: a low stab, the ground, then it speaks."""
    stab = fall(mix(brass(55, 1.6, 900), brass(58.3, 1.6, 900), brass(82.4, 1.6, 700)), 0.8)
    return reverb(mix(gain(norm(stab), 0.8), boom(rng, 1.2, 100, 30, 0.35), after(0.55, gain(roar(rng), 0.75))), 0.8, 0.2)


def enrage(rng: random.Random) -> Sound:
    """The dead take a step up: a sour swell over a growl."""
    swell = mix(tone(1.3, glide(105, 150, 1.3), "saw"), tone(1.3, glide(111, 160, 1.3), "saw"))
    swell = ends(filtered(swell, "low", lambda t: 200 + 1700 * t), 0.5, 0.35)
    growl = voice(rng, 1.0, (75, 60), ("o", "a"), size=0.75, rattle=28, grit=0.65)
    return reverb(mix(gain(norm(swell), 0.7), after(0.45, gain(growl, 0.8))), 0.6, 0.25)


def horde(rng: random.Random) -> Sound:
    """Many of them, a way off."""
    parts = [after(i * 0.19 + rng.uniform(0, 0.12), gain(creature(rng, family, "groan"), rng.uniform(0.4, 0.9)))
             for i, family in enumerate(("walker", "runner", "walker", "brute", "walker", "splitter", "walker"))]
    return reverb(filtered(mix(*parts), "low", 2200), 1.2, 0.4)


def lunge(rng: random.Random) -> Sound:
    hiss = ends(filtered(noise(rng, 0.28), "band", lambda t: 2200 + 2600 * t, 2.0), 0.08, 0.1)
    snarl = voice(rng, 0.25, (210, 300), ("e", "a"), size=1.1, rattle=60, grit=0.5, breath=0.5)
    return mix(gain(hiss, 1.4), gain(snarl, 0.6))


def windup(rng: random.Random) -> Sound:
    """Before a charge or a slam: a rising grunt and three stamps, each sooner than the last."""
    grunting = voice(rng, 0.75, (55, 105), ("o", "a"), size=0.72, rattle=26, grit=0.55, breath=0.35)
    stamps = [after(at, boom(rng, 0.2, 90, 40, 0.05)) for at in (0.0, 0.3, 0.52)]
    return mix(gain(grunting, 0.8), *stamps)


def slam(rng: random.Random) -> Sound:
    rubble = [after(rng.uniform(0.05, 0.4), gain(knock(rng, rng.uniform(90, 260), 0.02), rng.uniform(0.2, 0.5)))
              for _ in range(9)]
    burst = fall(filtered(noise(rng, 0.6), "low", 1100), 0.09)
    return reverb(drive(mix(boom(rng, 0.8, 105, 26, 0.2), burst, *rubble), 2.0), 0.7, 0.2)


def spit(rng: random.Random) -> Sound:
    wet = filtered(noise(rng, 0.24), "band", lambda t: 2600 - 2000 * t, 3.0)
    return ends(mix(gain(wet, 1.6), gain(fall(tone(0.2, glide(720, 180, 0.15)), 0.06), 0.6),
                    gain(bubbles(rng, 0.2, 5, 300, 800), 0.4)), 0.004, 0.06)


def chant(rng: random.Random) -> Sound:
    """Something is being called up: a chord that swells the wrong way round."""
    notes = mix(*(tone(1.1, lambda t, f=f: f * (1 + 0.012 * math.sin(math.tau * 5.5 * t))) for f in (220, 233, 329, 466)))
    swell = [v * (i / len(notes)) ** 2 for i, v in enumerate(notes)]
    return reverb(ends(mix(swell, gain(bubbles(rng, 1.1, 12, 500, 1200), 0.35)), 0.05, 0.12), 0.9, 0.4)


# -- good and bad news ---------------------------------------------------

def coins(rng: random.Random) -> Sound:
    jingle = [after(0.06 + i * 0.028, gain(fall(tone(0.18, rng.uniform(2600, 4600)), 0.04), 0.3)) for i in range(5)]
    return mix(click(rng, 1600, 0.012, 190), after(0.05, bell(1568, 0.55, 0.14)), *jingle)


def pickup(_rng: random.Random) -> Sound:
    return mix(chime(660, 0.2, 0.06), after(0.07, chime(990, 0.3, 0.09)))


def deny(_rng: random.Random) -> Sound:
    buzz = ends(filtered(mix(tone(0.1, 130, "saw"), tone(0.1, 138, "saw")), "low", 900), 0.005, 0.02)
    return mix(buzz, after(0.14, buzz))


def intro(rng: random.Random) -> Sound:
    """The game opens: the ground, a low swell, something far off."""
    swell = mix(brass(55, 2.4, 500), brass(82.4, 2.4, 420))
    far = filtered(voice(rng, 1.4, (80, 55), ("uh", "o"), rattle=29, grit=0.6), "low", 1400)
    return reverb(mix(boom(rng, 1.4, 85, 30, 0.4), gain(norm(swell), 0.45), after(0.85, gain(far, 0.55))), 1.3, 0.35)


def start(rng: random.Random) -> Sound:
    """A run begins."""
    swell = mix(brass(73.4, 1.3, 800), brass(110, 1.3, 800))
    return reverb(mix(boom(rng, 0.8, 130, 40, 0.2), gain(norm(swell), 0.5), after(0.02, click(rng, 1500, 0.02, 200)),
                      after(0.32, boom(rng, 0.8, 100, 35, 0.22))), 0.8, 0.25)


def siren(rng: random.Random) -> Sound:
    """A wave is on its way."""
    rise_and_fall = lambda t: 240 + 300 * math.sin(math.pi * min(1.0, t / 1.9)) ** 0.7  # noqa: E731
    horn = mix(tone(1.9, rise_and_fall, "saw"), tone(1.9, lambda t: rise_and_fall(t) * 1.01, "saw"))
    horn = ends(filtered(horn, "low", 1500), 0.15, 0.5)
    drums = mix(boom(rng, 0.5, 120, 45, 0.12), after(0.28, boom(rng, 0.5, 120, 45, 0.12)))
    return reverb(mix(gain(norm(horn), 0.55), drums), 0.8, 0.25)


def cleared(_rng: random.Random) -> Sound:
    """The wave is over: breathe."""
    phrase = [after(i * 0.15, chime(freq, 0.9, 0.3)) for i, freq in enumerate((523, 659, 784))]
    return reverb(mix(*phrase, after(0.45, gain(chime(1047, 1.0, 0.35), 0.8))), 0.8, 0.3)


def gameover(rng: random.Random) -> Sound:
    def sinking(freq: float) -> Sound:
        saw = mix(tone(3.2, glide(freq, freq * 0.82, 3.2), "saw"), tone(3.2, glide(freq * 1.006, freq * 0.815, 3.2), "saw"))
        return ends(filtered(saw, "low", lambda t: 1100 - 850 * t), 0.08, 1.4)

    chord = norm(mix(sinking(110), sinking(130.8), sinking(164.8)))
    tolls = mix(after(0.25, bell(147, 2.6, 0.9)), after(1.7, gain(bell(139, 2.4, 0.9), 0.8)))
    hearts = mix(*(after(at, boom(rng, 0.3, 80, 35, 0.06)) for at in (0.0, 0.22, 1.1, 1.36, 2.7)))
    return reverb(mix(gain(chord, 0.6), gain(tolls, 0.35), gain(hearts, 0.55)), 1.2, 0.3)


def victory(rng: random.Random) -> Sound:
    call = [after(at, gain(norm(brass(freq, length, 3000)), 0.7))
            for at, freq, length in ((0.0, 262, 0.2), (0.17, 330, 0.2), (0.34, 392, 0.2))]
    chord = norm(mix(*(brass(freq, 1.9, 2600) for freq in (523, 659, 784, 262))))
    drums = mix(boom(rng, 0.4, 120, 50, 0.1), after(0.55, boom(rng, 0.9, 130, 40, 0.25)))
    shine = [after(0.55 + i * 0.07, gain(chime(freq, 0.8, 0.25), 0.35)) for i, freq in enumerate((1047, 1319, 1568, 2093))]
    return reverb(mix(*call, after(0.55, chord), drums, *shine), 1.0, 0.3)


def follow(_rng: random.Random) -> Sound:
    return mix(chime(587, 0.25, 0.08), after(0.11, chime(880, 0.4, 0.13)))


def deliver(_rng: random.Random) -> Sound:
    return reverb(mix(*(after(i * 0.08, chime(freq, 0.5, 0.15)) for i, freq in enumerate((784, 988, 1175)))), 0.4)


def cure(_rng: random.Random) -> Sound:
    up = fall(tone(0.45, glide(500, 1500, 0.3)), 0.2)
    return reverb(mix(gain(ends(up, 0.05, 0.1), 0.4), after(0.18, chime(1319, 0.5, 0.16)),
                      after(0.27, chime(1760, 0.6, 0.2))), 0.6, 0.35)


# -- menus ---------------------------------------------------------------

def ui_move(rng: random.Random) -> Sound:
    return click(rng, 1800, 0.006)


def ui_click(rng: random.Random) -> Sound:
    return mix(click(rng, 2200, 0.008, 240), after(0.02, gain(chime(720, 0.1, 0.03), 0.3)))


def ui_back(rng: random.Random) -> Sound:
    return mix(ends(fall(tone(0.11, glide(760, 430, 0.08)), 0.045), 0.003, 0.02), gain(click(rng, 1200, 0.006), 0.4))


def ui_open(rng: random.Random) -> Sound:
    slide = ends(filtered(noise(rng, 0.16), "band", lambda t: 700 + 1600 * t, 1.5), 0.08, 0.05)
    return mix(gain(slide, 0.7), after(0.13, click(rng, 1900, 0.012, 180)))


def tick(_rng: random.Random) -> Sound:
    return ends(mix(tone(0.09, 880), gain(tone(0.09, 1760), 0.25)), 0.003, 0.04)


# cue: (takes, peak loudness, how one take is made)
CUES: dict[str, tuple[int, float, Callable[[random.Random], Sound]]] = {
    "pistol": (3, 0.62, lambda r: gun(r, 0.24, 105, 4200)),
    "duals": (3, 0.55, lambda r: gun(r, 0.18, 120, 4600, roll=0.3)),
    "deagle": (2, 0.76, lambda r: gun(r, 0.38, 80, 3600, roll=0.6)),
    "magnum": (2, 0.8, lambda r: gun(r, 0.48, 66, 3100, roll=0.7)),
    "smg": (3, 0.5, lambda r: gun(r, 0.13, 135, 5200, roll=0.2)),
    "shotgun": (2, 0.82, lambda r: gun(r, 0.46, 62, 2400, snap=0.8, roll=0.8)),
    "jack_shotgun": (2, 0.72, lambda r: gun(r, 0.28, 72, 2600, snap=0.8, roll=0.55)),
    "rifle": (3, 0.66, lambda r: gun(r, 0.22, 92, 3400, snap=1.2)),
    "lmg": (3, 0.68, lambda r: gun(r, 0.2, 74, 2700, roll=0.55)),
    "sniper": (2, 0.88, lambda r: gun(r, 0.75, 55, 3800, snap=1.4, roll=0.8)),
    "flamethrower": (3, 0.3, flame),
    "rpg": (1, 0.72, rocket),
    "reload": (1, 0.6, reload),
    "shell": (3, 0.45, shell),
    "dry": (1, 0.55, lambda r: click(r, 2800, 0.012)),
    "switch": (1, 0.42, switch),
    "hit": (4, 0.42, flesh),
    "hurt": (4, 0.55, grunt),
    "down": (1, 0.66, fallen),
    "revive": (1, 0.4, revive),
    "explode": (3, 0.9, explosion),
    "shatter": (1, 0.6, shatter),
    "wood_hit": (3, 0.5, lambda r: mix(knock(r, r.uniform(150, 230)), after(0.012, gain(click(r, 900, 0.01), 0.5)))),
    "wood_break": (2, 0.66, crack),
    "repair": (3, 0.4, hammer),
    "arm": (1, 0.35, arm),
    "throw": (2, 0.3, swish),
    "roar": (2, 0.75, roar),
    "boss": (1, 0.85, arrival),
    "rage": (1, 0.6, enrage),
    "horde": (2, 0.55, horde),
    "lunge": (2, 0.38, lunge),
    "charge": (1, 0.62, windup),
    "slam": (1, 0.86, slam),
    "bolt": (2, 0.4, spit),
    "summon": (1, 0.45, chant),
    "buy": (1, 0.4, coins),
    "pickup": (1, 0.36, pickup),
    "deny": (1, 0.34, deny),
    "intro": (1, 0.72, intro),
    "start": (1, 0.66, start),
    "wave": (1, 0.6, siren),
    "clear": (1, 0.45, cleared),
    "gameover": (1, 0.72, gameover),
    "win": (1, 0.66, victory),
    "follow": (1, 0.36, follow),
    "deliver": (1, 0.4, deliver),
    "cure": (1, 0.4, cure),
    "ui_move": (1, 0.3, ui_move),
    "ui_click": (1, 0.36, ui_click),
    "ui_back": (1, 0.28, ui_back),
    "ui_open": (1, 0.42, ui_open),
    "tick": (1, 0.26, tick),
}
for _family in FAMILIES:
    _many = 3 if _family == "walker" else 2
    CUES[f"groan_{_family}"] = (_many, 0.42, lambda r, f=_family: creature(r, f, "groan"))
    CUES[f"attack_{_family}"] = (_many - 1, 0.48, lambda r, f=_family: creature(r, f, "attack"))
    CUES[f"die_{_family}"] = (2, 0.5, lambda r, f=_family: creature(r, f, "die"))


# -- background loops ----------------------------------------------------
# Each comes round without a join: steady tones make whole cycles in LOOP seconds, noise is
# cross-faded from its end into its start, and single sounds wrap past the end.

def seamless(sound: Sound) -> Sound:
    """The first LOOP seconds, their start cross-faded with what came after their end."""
    length = count(LOOP)
    out = sound[:length]
    for i in range(len(sound) - length):
        share = i / (len(sound) - length)
        out[i] = sound[i] * math.sqrt(share) + sound[length + i] * math.sqrt(1 - share)
    return out


def wind(rng: random.Random, freq: float, q: float, gusts: int, sweep: float = 0.0) -> Sound:
    """gusts: how many times it swells in a loop; sweep: how far its pitch wanders, in Hz."""
    pitch = freq if not sweep else lambda t: freq + sweep * math.sin(math.tau * gusts * t * (LOOP + 1) / LOOP)
    bed = seamless(filtered(noise(rng, LOOP + 1), "band", pitch, q))
    turn = math.tau / len(bed)
    return norm([v * (0.55 + 0.3 * math.sin(turn * gusts * i) + 0.15 * math.sin(turn * (gusts * 2 + 1) * i + 1))
                 for i, v in enumerate(bed)])


def hum(*partials: tuple[float, float]) -> Sound:
    """(Hz, level) pairs; whole numbers of Hz make whole cycles in a loop."""
    return mix(*(gain(tone(LOOP, freq), level) for freq, level in partials))


def distant(sound: Sound, tail: float = 1.6, dull: float = 1500.0) -> Sound:
    return reverb(filtered(sound, "low", dull), tail, 0.55)


def moan(rng: random.Random) -> Sound:
    return distant(voice(rng, 1.6, (82, 58), ("uh", "o"), rattle=27, grit=0.6), 2.0, 900)


def amb_menu(rng: random.Random) -> Sound:
    """Home: a dark drone, a slow heart, wind at the door."""
    drone = seamless(filtered(mix(*(tone(LOOP + 1, f, "saw") for f in (55, 55.25, 82.5, 110.25))), "low", 190))
    turn = math.tau / len(drone)
    bed = [v * (0.75 + 0.25 * math.sin(turn * 2 * i)) for i, v in enumerate(norm(drone, 0.55))]
    for beat in range(10):
        lay(bed, beat * 2.4, boom(rng, 0.45, 75, 38, 0.07), 0.5)
        lay(bed, beat * 2.4 + 0.27, boom(rng, 0.4, 68, 36, 0.06), 0.35)
    bed = mix(bed, gain(wind(rng, 420, 1.4, 2, 120), 0.2))
    lay(bed, 7.0, norm(moan(rng)), 0.16)
    lay(bed, 18.5, norm(distant(bell(220, 3.0, 1.1), 2.0)), 0.14)
    return bed


def amb_forest(rng: random.Random) -> Sound:
    """Night in the woods: leaves, crickets, an owl."""
    bed = gain(wind(rng, 620, 0.6, 3), 0.4)
    for every, freq, pulses, level, late in ((1.2, 4300, 4, 0.13, 0.0), (1.5, 4850, 3, 0.09, 0.55),
                                             (2.0, 3900, 5, 0.07, 1.1)):
        pulse = ends(tone(0.022, freq), 0.005, 0.008)
        chirp = mix(*(after(i * 0.034, pulse) for i in range(pulses)))
        for turn in range(round(LOOP / every)):
            lay(bed, turn * every + late + rng.uniform(0, 0.06), chirp, level * rng.uniform(0.7, 1.0))

    def hoot(length: float) -> Sound:
        return ends(tone(length, lambda t: 390 - 40 * t + 6 * math.sin(math.tau * 6 * t)), 0.09, 0.14)

    for at in (4.5, 16.0):
        lay(bed, at, norm(distant(mix(hoot(0.42), after(0.7, hoot(0.22)), after(1.0, hoot(0.55))), 1.4)), 0.22)
    for at in (9.3, 20.7):
        twig = mix(*(after(rng.uniform(0, 0.25), click(rng, rng.uniform(900, 2000), 0.008)) for _ in range(5)))
        lay(bed, at, norm(distant(twig, 0.8, 2500)), 0.2)
    lay(bed, 12.4, norm(moan(rng)), 0.14)
    return bed


def amb_highway(rng: random.Random) -> Sound:
    """An open road: hard wind, burning wrecks, loose metal, an alarm nobody stops."""
    bed = mix(gain(wind(rng, 260, 0.6, 2), 0.6), gain(wind(rng, 900, 5.0, 3, 220), 0.22))
    for _ in range(260):
        spark = fall(filtered(noise(rng, 0.008), "high", rng.uniform(1500, 4000)), 0.0016)
        lay(bed, rng.uniform(0, LOOP), spark, rng.uniform(0.02, 0.2))
    for at, freq in ((3.6, 310), (15.2, 262)):
        creak = tone(1.1, lambda t, f=freq: f - 60 * t + 25 * math.sin(math.tau * 9 * t), "saw")
        lay(bed, at, norm(distant(ends(filtered(creak, "band", 900, 6.0), 0.3, 0.4), 1.2, 2500)), 0.2)
    horn = ends(mix(tone(0.3, 466), tone(0.3, 370)), 0.02, 0.05)
    lay(bed, 9.0, norm(distant(mix(*(after(i * 0.6, horn) for i in range(4))), 2.0, 800)), 0.11)
    for at in (19.4, 19.95, 20.3):
        lay(bed, at, norm(distant(bell(520, 0.8, 0.15), 1.0, 3000)), 0.13)
    return bed


def amb_hospital(rng: random.Random) -> Sound:
    """Dead wards: failing lights, the vents, drips, a monitor still counting."""
    lights = hum((60, 0.5), (120, 1.0), (240, 0.35), (480, 0.12))
    flicker, level = [], 1.0
    for i, value in enumerate(lights):
        if i % 1500 == 0 and i < len(lights) - 3000:
            level = rng.choice((1.0, 1.0, 1.0, 1.0, 1.0, 0.35, 0.7))
        flicker.append(value * level)
    bed = mix(gain(norm(flicker), 0.16), gain(wind(rng, 320, 0.7, 1), 0.28))
    beep = ends(tone(0.12, 988), 0.005, 0.02)
    for turn in range(12):
        lay(bed, turn * 2.0 + 0.3, norm(distant(beep, 1.0, 3000)), 0.075)
    for at in (1.7, 4.9, 7.2, 11.8, 14.1, 17.5, 22.4):
        freq = rng.uniform(900, 1500)
        drip = ends(tone(0.05, glide(freq, freq * 1.7, 0.04)), 0.003, 0.015)
        lay(bed, at, norm(distant(drip, 1.3, 5000)), rng.uniform(0.14, 0.26))
    door = tone(1.4, lambda t: 190 + 90 * t + 18 * math.sin(math.tau * 13 * t), "saw")
    lay(bed, 13.0, norm(distant(ends(filtered(door, "band", 700, 8.0), 0.4, 0.5), 1.6, 2000)), 0.13)
    lay(bed, 19.6, norm(moan(rng)), 0.15)
    return bed


def amb_graveyard(rng: random.Random) -> Sound:
    """Among the stones: a howling wind, a far bell, crows."""
    bed = mix(gain(wind(rng, 480, 6.0, 2, 170), 0.55), gain(wind(rng, 760, 9.0, 3, 230), 0.28),
              gain(hum((41, 1.0), (62, 0.4)), 0.09))
    for at, level in ((2.0, 0.24), (5.2, 0.17), (8.4, 0.11)):
        lay(bed, at, norm(distant(bell(196, 3.5, 1.3), 2.0, 2200)), level)
    for at in (11.3, 20.4):
        caw = voice(rng, 0.24, (620, 520), ("a", "a"), size=1.45, rattle=85, grit=0.6, breath=0.4)
        lay(bed, at, norm(distant(mix(caw, after(0.36, caw), after(0.7, gain(caw, 0.7))), 1.2, 4000)), 0.13)
    lay(bed, 15.6, norm(moan(rng)), 0.14)
    return bed


def amb_warehouse(rng: random.Random) -> Sound:
    """A plant left running: the hum, a fan, steam, bubbling barrels, chains."""
    fan = wind(rng, 210, 1.2, 1)
    turn = math.tau * 4 / RATE  # four beats of the blades a second
    bed = mix(gain(hum((50, 1.0), (100, 0.7), (150, 0.3), (300, 0.08)), 0.11),
              [0.3 * v * (0.8 + 0.2 * math.sin(turn * i)) for i, v in enumerate(fan)])
    for at in (3.1, 14.8):
        steam = ends(filtered(noise(rng, 1.6), "high", 2600), 0.08, 1.1)
        lay(bed, at, norm(distant(steam, 0.9, 7000)), 0.16)
    for at, freq in ((6.8, 330), (11.6, 247), (18.9, 415)):
        lay(bed, at, norm(distant(bell(freq, 0.9, 0.16), 2.2, 3500)), 0.2)
    for at in (1.2, 8.9, 16.3, 21.1):
        lay(bed, at, norm(distant(bubbles(rng, 0.9, 9), 0.6, 2000)), 0.11)
    links = mix(*(after(rng.uniform(0, 0.8), click(rng, rng.uniform(2200, 4200), 0.01)) for _ in range(14)))
    lay(bed, 22.6, norm(distant(links, 1.4, 5000)), 0.14)
    return bed


LOOPS: dict[str, Callable[[random.Random], Sound]] = {
    "amb_menu": amb_menu, "amb_forest": amb_forest, "amb_highway": amb_highway, "amb_hospital": amb_hospital,
    "amb_graveyard": amb_graveyard, "amb_warehouse": amb_warehouse,
}
LOOP_RMS = 0.075  # every place as loud as the next, and well under the effects
LOOP_PEAK = 0.6


def level_loop(sound: Sound) -> Sound:
    """To a set average loudness; the odd loud moment is rounded off, not allowed to set the level."""
    rms = math.sqrt(sum(v * v for v in sound) / len(sound))
    return [LOOP_PEAK * math.tanh(v * LOOP_RMS / rms / LOOP_PEAK) for v in sound]


def trim(sound: Sound, floor: float = 0.005) -> Sound:
    """Drop the end of an echo that nobody would hear: it is most of the size."""
    last = next((i for i in range(len(sound) - 1, -1, -1) if abs(sound[i]) > floor), 0)
    return ends(sound[:last + 1], 0.0005, 0.03)


def write(name: str, sound: Sound) -> None:
    samples = array("h", (round(max(-1.0, min(1.0, v)) * 32000) for v in sound))
    with wave.open(str(OUT / f"{name}.wav"), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(samples.tobytes())


def main(wanted: list[str]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    unknown = set(wanted) - CUES.keys() - LOOPS.keys()
    if unknown:
        sys.exit(f"no such cue: {', '.join(sorted(unknown))}")
    for cue, (takes, peak, make) in CUES.items():
        if wanted and cue not in wanted:
            continue
        for take in range(1, takes + 1):  # seeded by name: the same sounds every time
            sound = trim(norm(make(random.Random(f"{cue} {take}")), peak))
            write(cue if takes == 1 else f"{cue}_{take}", sound)
    for name, make in LOOPS.items():
        if not wanted or name in wanted:
            write(name, level_loop(make(random.Random(name))))


if __name__ == "__main__":
    main(sys.argv[1:])
