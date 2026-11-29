"""Where the server and API key come from: arguments, then ``LOSSCAPE_SERVER`` and
``LOSSCAPE_API_KEY``, then what ``losscape login`` saved.

Saved in ``credentials.json`` in ``LOSSCAPE_CONFIG_DIR``, else ``$XDG_CONFIG_HOME/losscape``
(``~/.config/losscape``; ``%APPDATA%\\losscape`` on Windows), readable by you only: one key per
server, and the server to use when none is named.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_SERVER = "http://localhost:8080"
FILE_NAME = "credentials.json"


def config_dir() -> Path:
    if named := os.environ.get("LOSSCAPE_CONFIG_DIR"):
        return Path(named)
    if sys.platform == "win32" and (appdata := os.environ.get("APPDATA")):
        return Path(appdata) / "losscape"
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "losscape"


def path() -> Path:
    return config_dir() / FILE_NAME


def normalize(server: str) -> str:
    server = server.strip().rstrip("/")
    if "://" not in server:
        # A bare name is most likely a server on this network, without TLS only if local.
        local = server.startswith(("localhost", "127.", "[::1]"))
        server = f"{'http' if local else 'https'}://{server}"
    return server


def read() -> dict[str, Any]:
    """What's saved; empty if nothing is, or the file can't be read as such."""
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("servers"), dict):
        return {}
    return data


def _write(data: dict[str, Any]) -> None:
    folder = config_dir()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Written whole, then put in place: never half a file, never readable by others.
    fd, temp = tempfile.mkstemp(dir=folder, prefix=".credentials-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=2)
            file.write("\n")
        os.chmod(temp, 0o600)
        os.replace(temp, path())
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def save(server: str, api_key: str, user: str) -> None:
    """Saves the key for ``server``, which becomes the one used when none is named."""
    data = read() or {"servers": {}}
    data["servers"][server] = {"api_key": api_key, "user": user}
    data["default"] = server
    _write(data)


def forget(server: str) -> bool:
    """Removes the key saved for ``server``. Whether there was one."""
    data = read()
    if server not in data.get("servers", {}):
        return False
    del data["servers"][server]
    if data.get("default") == server:
        others = list(data["servers"])
        data["default"] = others[0] if others else None
    _write(data)
    return True


@dataclass
class Resolved:
    server: str
    api_key: str | None
    # Where each came from, for `losscape status`: argument, environment, login or default.
    server_from: str
    api_key_from: str | None
    user: str | None = None


def resolve(server: str | None = None, api_key: str | None = None) -> Resolved:
    saved = read()
    if server:
        server_from = "argument"
    elif server := os.environ.get("LOSSCAPE_SERVER"):
        server_from = "LOSSCAPE_SERVER"
    elif server := saved.get("default"):
        server_from = f"losscape login ({path()})"
    else:
        server, server_from = DEFAULT_SERVER, "default"
    server = normalize(server)
    entry = saved.get("servers", {}).get(server) or {}
    if api_key:
        api_key_from: str | None = "argument"
    elif api_key := os.environ.get("LOSSCAPE_API_KEY"):
        api_key_from = "LOSSCAPE_API_KEY"
    elif api_key := entry.get("api_key"):
        api_key_from = f"losscape login ({path()})"
    else:
        api_key_from = None
    return Resolved(server, api_key, server_from, api_key_from, entry.get("user"))


NO_KEY = "no API key: run `losscape login`, set LOSSCAPE_API_KEY, or pass api_key=..."
