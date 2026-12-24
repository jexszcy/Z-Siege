"""What survives between runs: dog tags, and the survivors bought with them."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from systems.characters import BY_NAME, Character


NAME_LENGTH = 14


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

    @classmethod
    def load(cls) -> "Profile":
        """A missing or mangled file means a fresh start, never a crash."""
        try:
            data = json.loads(path().read_text(encoding="utf-8"))
            owned = {key for key in data["owned"] if key in BY_NAME} | {"survivor"}
            chosen = data["chosen"] if data["chosen"] in owned else "survivor"
            name = clean_name(data.get("name", "")) or cls.name
            return cls(max(0, int(data["tags"])), owned, chosen, name)
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError, KeyError, TypeError):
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
                                         "name": self.name}),
                             encoding="utf-8")
            draft.replace(target)  # a crash mid-write must not eat the tags
        except OSError as error:
            print(f"could not save progress to {target}: {error}")

    def pick(self, character: Character) -> bool:
        """Select a survivor, buying it first if need be. False when the tags are short."""
        if character.key not in self.owned:
            if self.tags < character.price:
                return False
            self.tags -= character.price
            self.owned.add(character.key)
        self.chosen = character.key
        self.save()
        return True

    def rename(self, text: str) -> None:
        self.name = clean_name(text) or self.name
        self.save()

    def bank(self, tags: int) -> None:
        self.tags += tags
        self.save()
