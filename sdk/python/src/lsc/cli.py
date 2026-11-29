"""``losscape`` command line."""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

from lsc import __version__, _credentials, _native


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="losscape")
    parser.add_argument("--version", action="version", version=f"losscape {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    login = commands.add_parser(
        "login", help="save a server and an API key, used from then on when none is given"
    )
    login.add_argument("server", nargs="?", help="its URL (default: asked)")
    login.add_argument(
        "--api-key", help="the key (default: read from standard input, or asked without echo)"
    )

    logout = commands.add_parser("logout", help="forget the API key saved for a server")
    logout.add_argument("server", nargs="?", help="its URL (default: the one in use)")

    commands.add_parser("status", help="which server and key are used, and whether they work")

    sync = commands.add_parser(
        "sync",
        help="upload runs left in the local log (offline mode, server down, killed process)",
    )
    sync.add_argument("--dir", default=os.environ.get("LOSSCAPE_DIR", ".losscape"))
    sync.add_argument("--server", help="default: as for lsc.init()")
    sync.add_argument("--api-key", help="default: as for lsc.init()")

    args = parser.parse_args(argv)
    try:
        if args.command == "login":
            return _login(args.server, args.api_key)
        if args.command == "logout":
            return _logout(args.server)
        if args.command == "status":
            return _status()
        if args.command == "sync":
            return _sync(Path(args.dir), args.server, args.api_key)
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130
    return 2


def _check(server: str, api_key: str) -> tuple[str | None, str | None]:
    """(username, None) if the key works on the server, else (None, why not)."""
    from lsc.api import Api, ApiError

    api = Api(server, api_key, timeout=15)
    try:
        version = api._json("/version")
        me = api._json("/auth/me")
    except ApiError as err:
        if err.status == 401:
            return None, "the server doesn't accept this key (revoked, or from another server?)"
        return None, str(err)
    protocol = version.get("protocol")
    if protocol != _native.PROTOCOL_VERSION:
        print(
            f"warning: the server speaks protocol {protocol}, this SDK {_native.PROTOCOL_VERSION}:"
            " runs won't upload until one is upgraded",
            file=sys.stderr,
        )
    return me["username"], None


def _login(server: str | None, api_key: str | None) -> int:
    if not server:
        current = _credentials.resolve().server
        server = input(f"Server [{current}]: ").strip() or current
    server = _credentials.normalize(server)
    if not api_key:
        if sys.stdin.isatty():
            print(f"Create a key at {server}/settings#api-keys, then paste it here.")
            api_key = getpass.getpass("API key: ")
        else:
            api_key = sys.stdin.readline()
    api_key = api_key.strip()
    if not api_key:
        print("losscape login: no API key given", file=sys.stderr)
        return 2
    user, problem = _check(server, api_key)
    if problem:
        print(f"losscape login: {server}: {problem}", file=sys.stderr)
        return 1
    _credentials.save(server, api_key, user or "")
    print(f"Logged in to {server} as {user}. Saved in {_credentials.path()}.")
    if os.environ.get("LOSSCAPE_SERVER") or os.environ.get("LOSSCAPE_API_KEY"):
        print(
            "note: LOSSCAPE_SERVER or LOSSCAPE_API_KEY is set in this shell, and wins over it",
            file=sys.stderr,
        )
    return 0


def _logout(server: str | None) -> int:
    server = _credentials.normalize(server) if server else _credentials.resolve().server
    if not _credentials.forget(server):
        print(f"no key saved for {server}")
        return 1
    print(f"Forgot the key for {server}. It still works until revoked: {server}/settings#api-keys")
    return 0


def _status() -> int:
    found = _credentials.resolve()
    print(f"server   {found.server}  ({found.server_from})")
    if not found.api_key:
        print("API key  none: run `losscape login`")
        return 1
    print(f"API key  {found.api_key[:7]}…  ({found.api_key_from})")
    print(f"SDK      {__version__}, protocol {_native.PROTOCOL_VERSION}")
    user, problem = _check(found.server, found.api_key)
    if problem:
        print(f"         {problem}")
        return 1
    print(f"user     {user}")
    return 0


def _sync(root: Path, server: str | None, api_key: str | None) -> int:
    found = _credentials.resolve(server, api_key)
    if not found.api_key:
        print(
            f"losscape sync: {_credentials.NO_KEY.replace('api_key=', '--api-key ')}",
            file=sys.stderr,
        )
        return 2
    results = _native.sync(root, found.server, found.api_key)
    if not results:
        print(f"nothing to sync in {root}")
        return 0
    failed = 0
    for run_id, status, message in results:
        suffix = f": {message}" if message else ""
        print(f"{run_id}  {status}{suffix}")
        failed += status == "failed"
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
