"""ZeroTier, which lets one player's PC serve a room to friends behind other routers.

Rooms use an "ad-hoc" ZeroTier network: no account and no controller. Its ID names the only port
it lets through, and each PC's address in it follows from its ZeroTier node ID, so a join code
is enough to find the host.
"""

import ctypes
import ipaddress
import json
import os
import sys
import tempfile
import threading
import time
import urllib.request
import winreg
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path

from systems.coop import PORT

NETWORK = f"ff{PORT:04x}{PORT:04x}000000"
INSTALLER = "https://download.zerotier.com/dist/ZeroTier%20One.msi"
RULE = "Guntroller co-op"
_membership = threading.Lock()
_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # the token never goes to a proxy


def host_address(node: str) -> str:
    """The IPv6 address a node has in our network (ZeroTier's "6PLANE" scheme)."""
    network = int(NETWORK, 16)
    low = (network ^ (network >> 32)) & 0xFFFFFFFF
    return str(ipaddress.IPv6Address(
        b"\xfc" + low.to_bytes(4, "big") + int(node, 16).to_bytes(5, "big") + bytes(5) + b"\x01"))


def user_token() -> Path:
    """Our copy of the key to the local ZeroTier service, made by the set-up."""
    return Path(os.environ.get("APPDATA") or Path.home()) / "Guntroller" / "zerotier.token"


def _service_folder() -> Path:
    return Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "ZeroTier" / "One"


def api(method: str, path: str, patience: float = 5.0) -> dict:
    """Talk to the ZeroTier service on this PC. Raises OSError when it cannot."""
    try:
        port = int((_service_folder() / "zerotier-one.port").read_text())
    except (OSError, ValueError):
        port = 9993
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "ZeroTier" / "authtoken.secret"
    failure: OSError = OSError("ZeroTier is not set up")
    for token in (user_token(), local, _service_folder() / "authtoken.secret"):
        try:
            key = token.read_text().strip()
        except OSError:
            continue  # not there, or for administrators only: that must not hide a real failure
        try:
            request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                             headers={"X-ZT1-Auth": key},
                                             data=b"{}" if method == "POST" else None)
            with _direct.open(request, timeout=patience) as reply:
                return json.loads(reply.read() or b"{}")
        except (OSError, ValueError) as error:  # no token there, or a stale one
            failure = error if isinstance(error, OSError) else OSError(str(error))
    raise failure


def ready() -> bool:
    try:
        return bool(api("GET", "/status").get("address"))
    except OSError:
        return False


def join(patience: float = 90.0, cancel: threading.Event | None = None) -> str:
    """Join our network and return this PC's node ID once it has an address there.

    The first join makes a network adapter, and the service may not answer while it does.
    """
    cancel = cancel or threading.Event()
    deadline = time.monotonic() + patience
    with _membership:  # a leave still under way must finish first, or it would undo this
        while True:
            try:
                api("POST", f"/network/{NETWORK}")
                if api("GET", f"/network/{NETWORK}").get("assignedAddresses"):
                    return api("GET", "/status")["address"]
                failure = OSError("ZeroTier did not give this PC an address")
            except OSError as error:
                failure = error
            if time.monotonic() > deadline or cancel.wait(0.5):
                raise OSError(f"ZeroTier is not ready: {failure}")


def leave() -> None:
    with _membership:
        try:
            api("DELETE", f"/network/{NETWORK}", 20)  # removing the adapter is slow
        except OSError:
            pass


def installed() -> bool:
    try:
        winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\ZeroTierOneService").Close()
        return True
    except OSError:
        return False


def download(cancel: threading.Event, progress: Callable[[float], None] = lambda fraction: None) -> Path:
    """Fetch ZeroTier's installer. Its signature is checked by the set-up, with administrator rights."""
    target = Path(tempfile.mkdtemp(prefix="guntroller-zerotier-")) / "zerotier.msi"
    request = urllib.request.Request(INSTALLER, headers={"User-Agent": "Guntroller"})
    with urllib.request.urlopen(request, timeout=15) as reply, target.open("wb") as out:
        total, got = int(reply.headers.get("Content-Length") or 0), 0
        while chunk := reply.read(65_536):
            if cancel.is_set():
                raise OSError("Stopped")
            out.write(chunk)
            got += len(chunk)
            if total:
                progress(got / total)
    return target


def setup_script(token_copy: Path, game: Path | None, installer: Path | None = None) -> str:
    """The PowerShell run as administrator, once. It goes on a command line: no double quotes."""
    def quoted(text) -> str:
        return "'" + str(text).replace("'", "''") + "'"

    program = f" -Program {quoted(game)}" if game else ""
    fetch = f"Copy-Item {quoted(installer)} $msi" if installer else "throw 'there is no installer'"
    return "; ".join((
        "$ErrorActionPreference = 'Stop'",
        "if (-not (Get-Service ZeroTierOneService -ErrorAction SilentlyContinue)) {"
        " $msi = Join-Path $env:SystemRoot ('Temp\\zerotier-' + [guid]::NewGuid() + '.msi')",
        fetch,  # checked and run from a folder only administrators can change
        "$signed = Get-AuthenticodeSignature $msi",
        "if ($signed.Status -ne 'Valid' -or $signed.SignerCertificate.Subject -notlike '*O=?ZEROTIER, INC.?*')"
        " { throw 'the installer is not signed by ZeroTier' }",
        "Start-Process msiexec -ArgumentList '/i', $msi, '/qn', '/norestart' -Wait",
        "Remove-Item $msi }",
        "Start-Service ZeroTierOneService",
        "$token = Join-Path $env:ProgramData 'ZeroTier\\One\\authtoken.secret'",
        "for ($i = 0; $i -lt 60 -and -not (Test-Path $token); $i++) { Start-Sleep 1 }",
        f"New-Item -ItemType Directory -Force {quoted(token_copy.parent)} | Out-Null",
        f"Copy-Item $token {quoted(token_copy)} -Force",
        f"Get-NetFirewallRule -DisplayName {quoted(RULE)} -ErrorAction SilentlyContinue | Remove-NetFirewallRule",
        f"New-NetFirewallRule -DisplayName {quoted(RULE)} -Direction Inbound -Action Allow -Protocol TCP"
        f" -LocalPort {PORT} -RemoteAddress 'fc00::/8'{program} | Out-Null",
    ))


class _Elevate(ctypes.Structure):  # SHELLEXECUTEINFOW
    _fields_ = [("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]


def run_setup(installer: Path | None = None) -> None:
    """Install ZeroTier if needed and give the game access. Windows asks the player's permission."""
    game = Path(sys.executable) if getattr(sys, "frozen", False) else None
    script = setup_script(user_token(), game, installer)
    info = _Elevate(cbSize=ctypes.sizeof(_Elevate), fMask=0x40, lpVerb="runas", lpFile="powershell.exe",
                    lpParameters=f'-NoProfile -WindowStyle Hidden -Command "{script}"', nShow=0)
    shell, kernel = ctypes.windll.shell32, ctypes.windll.kernel32
    if not shell.ShellExecuteExW(ctypes.byref(info)):
        raise OSError("Permission was not given, so ZeroTier was not set up")
    handle, code = wintypes.HANDLE(info.hProcess), wintypes.DWORD(1)
    kernel.WaitForSingleObject(handle, 600_000)
    kernel.GetExitCodeProcess(handle, ctypes.byref(code))
    kernel.CloseHandle(handle)
    if code.value:
        raise OSError("ZeroTier could not be set up. Try again.")
    deadline = time.monotonic() + 30  # the service takes a moment to answer
    while not ready():
        if time.monotonic() > deadline:
            raise OSError("ZeroTier is installed but not answering. Restart the PC and try again.")
        time.sleep(1)
