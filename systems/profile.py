"""What survives between runs: dog tags, and the survivors bought with them."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from systems.characters import BY_NAME, Character


def path() -> Path:
    if override := os.environ.get("GUNTROLLER_SAVE"):
        return Path(override)
    return Path(os.environ.get("APPDATA") or Path.home()) / "Guntroller" / "save.json"


@dataclass
class Profile:
    tags: int = 0
    owned: set[str] = field(default_factory=lambda: {"survivor"})
    chosen: str = "survivor"

    @classmethod
    def load(cls) -> "Profile":
        """A missing or mangled file means a fresh start, never a crash."""
        try:
            data = json.loads(path().read_text(encoding="utf-8"))
            owned = {key for key in data["owned"] if key in BY_NAME} | {"survivor"}
            chosen = data["chosen"] if data["chosen"] in owned else "survivor"
            return cls(max(0, int(data["tags"])), owned, chosen)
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
            draft.write_text(json.dumps({"tags": self.tags, "owned": sorted(self.owned), "chosen": self.chosen}),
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

    def bank(self, tags: int) -> None:
        self.tags += tags
        self.save()
