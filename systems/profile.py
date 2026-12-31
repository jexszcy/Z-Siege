"""What survives between runs: dog tags, the survivors bought with them, and the next run's gear."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

import config
from systems.characters import BY_NAME, Character, room
from systems.throwables import THROWABLES
from systems.weapons import WEAPONS


NAME_LENGTH = 14
# what can be bought at home for one run, and its price in dog tags. The first gun is free anyway.
SUPPLIES = {thing.key: thing.price // config.SUPPLY_RATE for thing in (*WEAPONS[1:], *THROWABLES)}
PACKS = {thing.key: thing.pack for thing in THROWABLES}  # how many that price buys; a gun is one


def clean_name(text: object) -> str:
    """A player's name as it may be shown: also used on names that arrive over the network."""
    kept = "".join(c for c in str(text) if c.isascii() and (c.isalnum() or c in " -_."))
    return " ".join(kept.split())[:NAME_LENGTH].strip()


def home() -> Path:
    """Where the game keeps its files. The folder it had under its old name moves across once."""
    root = Path(os.environ.get("APPDATA") or Path.home())
    new, old = root / "Z-Siege", root / "Guntroller"
    if old.is_dir() and not new.exists():
        try:
            old.rename(new)
        except OSError:  # in use: carry on where the saves are, try again next time
            return old
    return new


def path() -> Path:
    if override := os.environ.get("ZSIEGE_SAVE"):
        return Path(override)
    return home() / "save.json"


@dataclass
class Profile:
    tags: int = 0
    owned: set[str] = field(default_factory=lambda: {"survivor"})
    chosen: str = "survivor"
    name: str = "Player"
    loadout: dict[str, int] = field(default_factory=dict)  # bought for the next run only

    @classmethod
    def load(cls) -> "Profile":
        """A missing or mangled file means a fresh start, never a crash."""
        try:
            data = json.loads(path().read_text(encoding="utf-8"))
            owned = {key for key in data["owned"] if key in BY_NAME} | {"survivor"}
            chosen = data["chosen"] if data["chosen"] in owned else "survivor"
            name = clean_name(data.get("name", "")) or cls.name
            packed = {key: min(int(count), room(BY_NAME[chosen], key))
                      for key, count in data.get("loadout", {}).items() if key in SUPPLIES}
            return cls(max(0, int(data["tags"])), owned, chosen, name,
                       {key: count for key, count in packed.items() if count > 0})
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            # keep the damaged file for the player to recover, do not write over it
            try:
                path().replace(path().with_suffix(".bad"))
            except OSError:
                pass
            return cls()

    def save(self) -> None:
        target = path()
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            draft = target.with_suffix(".tmp")
            draft.write_text(json.dumps({"tags": self.tags, "owned": sorted(self.owned), "chosen": self.chosen,
                                         "name": self.name, "loadout": self.loadout}),
                             encoding="utf-8")
            draft.replace(target)  # a crash mid-write must not eat the tags
        except OSError as error:
            print(f"could not save progress to {target}: {error}")

    def pick(self, character: Character) -> bool:
        """Select a survivor, buying it first if need be. False when the tags are short."""
        if character.key not in self.owned:
            if not self.spend(character.price):
                return False
            self.owned.add(character.key)
        self.chosen = character.key
        for key in list(self.loadout):  # give back what this one has no use for
            while self.loadout.get(key, 0) > room(character, key):
                self.unstock(key)
        self.save()
        return True

    def spend(self, tags: int) -> bool:
        """False when they are short."""
        if self.tags < tags:
            return False
        self.tags -= tags
        self.save()
        return True

    def stock(self, key: str) -> bool:
        """Buy one pack for the next run."""
        count, most = self.loadout.get(key, 0), room(BY_NAME[self.chosen], key)
        if count >= most or self.tags < SUPPLIES[key]:
            return False
        self.loadout[key] = min(most, count + PACKS.get(key, 1))
        return self.spend(SUPPLIES[key])

    def unstock(self, key: str) -> bool:
        """Sell the last pack back for what it cost: the run has not started."""
        count = self.loadout.pop(key, 0)
        if not count:
            return False
        if left := count - ((count - 1) % PACKS.get(key, 1) + 1):  # the last pack may be a short one
            self.loadout[key] = left
        self.bank(SUPPLIES[key])
        return True

    def use_loadout(self) -> None:
        """A run has started: what was packed is gone."""
        self.loadout = {}
        self.save()

    def rename(self, text: str) -> None:
        self.name = clean_name(text) or self.name
        self.save()

    def bank(self, tags: int) -> None:
        self.tags += tags
        self.save()
