"""In-app updates from the game's GitHub releases. Nothing about the player is sent."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

import version
from systems.tasks import LIMIT


@dataclass(frozen=True)
class Update:
    version: str
    notes: str
    page: str  # the release page, for the browser
    download: str  # the zip release.ps1 uploaded, "" if there is none


def number(tag: str) -> tuple[int, ...]:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", tag)
    return tuple(map(int, match.groups())) if match else ()


def newer(release: dict, repo: str, current: str = version.VERSION) -> Update | None:
    """The update a GitHub "latest release" reply describes, if it is one."""
    ours = f"https://github.com/{repo}/"  # nothing else is opened or downloaded
    tag, page = str(release.get("tag_name", "")), str(release.get("html_url", ""))
    if number(tag) <= number(current) or not page.startswith(ours):
        return None
    urls = (str(asset.get("browser_download_url", "")) for asset in release.get("assets", ()))
    download = next((url for url in urls if url.startswith(ours) and url.endswith(".zip")), "")
    return Update(tag.removeprefix("v"), str(release.get("body") or ""), page, download)


def _open(url: str):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Z-Siege"}), timeout=15)


def can_install(update: Update) -> bool:
    """Only the built game can replace itself; run from source, the browser is used."""
    return bool(update.download) and getattr(sys, "frozen", False)


def stage(archive: Path) -> Path:
    """Unpack a release zip and return the folder holding the new game."""
    folder = archive.parent / "new"
    with zipfile.ZipFile(archive) as zipped:
        zipped.extractall(folder)
    new = folder / "Z-Siege"
    if not (new / "Z-Siege.exe").is_file():
        raise ValueError("the release zip holds no game")
    return new


def swap_command(new: Path, app: Path, pid: int) -> str:
    """PowerShell that waits for the game to close, copies the new one over it and starts it."""
    def quoted(path: Path) -> str:
        return "'" + str(path).replace("'", "''") + "'"

    return (f"Wait-Process -Id {pid} -ErrorAction SilentlyContinue; "
            f"Copy-Item -Path (Join-Path {quoted(new)} '*') -Destination {quoted(app)} -Recurse -Force; "
            # an install from before the rename still has shortcuts to the old exe name
            f"if (Test-Path {quoted(app / 'Guntroller.exe')}) "
            f"{{ Copy-Item {quoted(app / 'Z-Siege.exe')} {quoted(app / 'Guntroller.exe')} -Force }}; "
            f"Start-Process {quoted(app / 'Z-Siege.exe')}")


class Updater:
    offer: Update | None = None
    state = "asking"  # asking, downloading, restart, failed or dismissed
    checking = False
    progress = 0.0
    notice = ""  # something the title screen should say
    deadline = 0.0

    def check(self, repo: str = version.REPO) -> None:
        """In the background: a slow or missing network must not hold up the game."""
        if repo:
            self.checking, self.deadline = True, time.monotonic() + LIMIT
            threading.Thread(target=self._check, args=(repo,), daemon=True).start()

    def _check(self, repo: str) -> None:
        try:
            with _open(f"https://api.github.com/repos/{repo}/releases/latest") as reply:
                found = newer(json.load(reply), repo)
            if self.checking:  # not given up on
                self.offer = found
        except (OSError, ValueError):  # offline, no release yet, rate limited
            pass
        self.checking = False

    @property
    def busy(self) -> bool:
        return self.checking or self.state == "downloading"

    def watch(self) -> None:
        """Stop whatever has been running for too long."""
        if not self.busy or time.monotonic() < self.deadline:
            return
        if self.state == "downloading":
            self.state = "dismissed"  # the download thread sees this and stops
            self.notice = "The update took more than a minute, so it was stopped. Try again later."
        self.checking = False

    @property
    def pending(self) -> bool:
        return self.offer is not None and self.state != "dismissed"

    def install(self) -> None:
        self.state, self.progress, self.deadline = "downloading", 0.0, time.monotonic() + LIMIT
        threading.Thread(target=self._install, daemon=True).start()

    def _install(self) -> None:
        try:
            archive = Path(tempfile.mkdtemp(prefix="z-siege-update-")) / "update.zip"
            with _open(self.offer.download) as reply, archive.open("wb") as out:
                total = int(reply.headers.get("Content-Length") or 0)
                while chunk := reply.read(65_536):
                    if self.state != "downloading":
                        return
                    out.write(chunk)
                    self.progress = out.tell() / total if total else 0.0
            command = swap_command(stage(archive), Path(sys.executable).parent, os.getpid())
            if self.state != "downloading":
                return
            subprocess.Popen(["powershell", "-NoProfile", "-Command", command],
                             creationflags=subprocess.CREATE_NO_WINDOW)
            self.state = "restart"
        except (OSError, ValueError, zipfile.BadZipFile) as error:
            print(f"update failed: {error}")
            if self.state == "downloading":
                self.state = "failed"


current = Updater()
