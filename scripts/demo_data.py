#!/usr/bin/env python3
"""Two realistic demo projects on a development server, dated over the past weeks:

  imagenet-long-run    image classifiers, from a 310-step debug run to 3.5M steps over 17 days
  llm-pretrain-study   language-model pretraining studies, 39 runs with 306 checkpoints

    make demo-data                    # both, on http://localhost:8080
    make demo-data ONLY=llm           # one of them (imagenet, llm)
    make demo-data PREFIX=demo-       # under other names

Signs in as an administrator (LOSSCAPE_USERNAME, default admin; LOSSCAPE_PASSWORD, or asked)
and uploads through an API key made for it and revoked after. The server stamps what it
receives with the time it got it: the runs are then dated in the database itself
(DATABASE_URL, or the repository's .env), so this is for development servers only. An existing
project is left alone unless --replace (which deletes it first, its runs with it).
"""

import argparse
import getpass
import http.cookiejar
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from demo import common, imagenet, llm  # noqa: E402

PROJECTS = {"imagenet": imagenet, "llm": llm}


class Session:
    """Signed in, with a cookie: what creating keys and projects takes."""

    def __init__(self, url: str) -> None:
        self.url = url.rstrip("/")
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )

    def call(self, method: str, path: str, body=None):
        req = urllib.request.Request(
            f"{self.url}/api/v1/{path}",
            data=json.dumps(body).encode() if body is not None else None,
            method=method,
            # Changes from a session need the page's origin (CSRF).
            headers={"Content-Type": "application/json", "Origin": self.url},
        )
        with self.opener.open(req, timeout=60) as res:
            text = res.read()
            return json.loads(text) if text else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--server", default=os.environ.get("LOSSCAPE_SERVER", "http://localhost:8080")
    )
    parser.add_argument("--only", help="imagenet, llm, or both comma-separated (default: both)")
    parser.add_argument(
        "--replace", action="store_true", help="delete existing demo projects first"
    )
    parser.add_argument("--prefix", default="", help="before the projects' names (demo-, say)")
    args = parser.parse_args()
    chosen = (args.only or "imagenet,llm").split(",")
    if unknown := [c for c in chosen if c not in PROJECTS]:
        sys.exit(f"--only: {', '.join(unknown)}? One of {', '.join(PROJECTS)}")

    for name in chosen:
        PROJECTS[name].PROJECT = args.prefix + PROJECTS[name].PROJECT
    session = Session(args.server)
    username = os.environ.get("LOSSCAPE_USERNAME", "admin")
    password = os.environ.get("LOSSCAPE_PASSWORD") or getpass.getpass(f"Password of {username}: ")
    try:
        session.call("POST", "auth/login", {"username": username, "password": password})
    except urllib.error.HTTPError as err:
        sys.exit(f"Couldn't sign in to {args.server} as {username}: {err.code}")
    common.load_protocol()

    existing = {p["name"] for p in session.call("GET", "projects")}
    for name in chosen:
        project = PROJECTS[name].PROJECT
        if project in existing:
            if not args.replace:
                sys.exit(f"{project} exists: --replace deletes it (and its runs) first")
            session.call("DELETE", f"projects/{project}")
            print(f"{project}: deleted")

    key = session.call("POST", "me/api-keys", {"name": "demo-data"})
    server = common.Server(args.server, key["secret"])
    try:
        for name in chosen:
            module = PROJECTS[name]
            project = module.PROJECT
            session.call("POST", "projects", {"name": project})
            version = session.call("GET", f"projects/{project}/metric-definitions")["version"]
            session.call(
                "PUT",
                f"projects/{project}/metric-definitions",
                {"version": version, "definitions": module.DEFINITIONS},
            )
            board = session.call("GET", f"projects/{project}/board")
            session.call(
                "PUT",
                f"projects/{project}/board",
                {**board, "baseline": None, "explore": None, "columns": None, **module.BOARD},
            )
            if retention := getattr(module, "RETENTION", None):
                session.call("PATCH", f"projects/{project}", {"checkpoint_retention": retention})

            made = []
            for spec in module.specs(int(time.time() * 1000)):
                started = time.time()
                made.append(module.make(server, spec))
                print(
                    f"{project}: {spec['name']:<28} {spec['state']:<9} "
                    f"({time.time() - started:.1f}s)",
                    flush=True,
                )
            common.backdate(made)
            print(f"{project}: {len(made)} runs, dated over the past weeks")
    finally:
        session.call("DELETE", f"me/api-keys/{key['id']}")


if __name__ == "__main__":
    main()
