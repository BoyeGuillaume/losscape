import json
import os
import stat
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import lsc
from lsc import _credentials, _native, cli

KEY = "df_good"


class Server(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/api/v1/version":
            body = {"version": "9.9.9", "protocol": _native.PROTOCOL_VERSION}
        elif self.path == "/api/v1/auth/me":
            if self.headers.get("Authorization") != f"Bearer {KEY}":
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"code":"unauthorized","message":"no"}')
                return
            body = {"username": "ada"}
        else:
            self.send_response(404)
            self.end_headers()
            return
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture
def server(monkeypatch):
    monkeypatch.delenv("LOSSCAPE_SERVER", raising=False)
    monkeypatch.delenv("LOSSCAPE_API_KEY", raising=False)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def test_login_saves_a_working_key_only(server, capsys):
    assert cli.main(["login", server, "--api-key", "df_bad"]) == 1
    assert "doesn't accept this key" in capsys.readouterr().err
    assert not _credentials.path().exists()

    assert cli.main(["login", server + "/", "--api-key", KEY]) == 0
    assert "as ada" in capsys.readouterr().out
    saved = json.loads(_credentials.path().read_text())
    assert saved == {"servers": {server: {"api_key": KEY, "user": "ada"}}, "default": server}
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(_credentials.path()).st_mode) == 0o600

    # Used from then on, by the SDK as by the CLI.
    api = lsc.Api()
    assert (api.server, api._key) == (server, KEY)
    assert cli.main(["status"]) == 0
    assert "user     ada" in capsys.readouterr().out


def test_the_key_is_read_from_standard_input(server, monkeypatch):
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(KEY + "\n"))
    assert cli.main(["login", server]) == 0
    assert _credentials.resolve().api_key == KEY


def test_arguments_then_environment_then_login(server, monkeypatch):
    _credentials.save(server, KEY, "ada")
    _credentials.save("https://other.example", "df_other", "bob")
    # The last login is the default.
    found = _credentials.resolve()
    assert (found.server, found.api_key) == ("https://other.example", "df_other")
    # A server named, by argument or environment: its own saved key.
    assert _credentials.resolve(server).api_key == KEY
    monkeypatch.setenv("LOSSCAPE_SERVER", server)
    assert _credentials.resolve().api_key == KEY
    assert _credentials.resolve().server_from == "LOSSCAPE_SERVER"
    monkeypatch.setenv("LOSSCAPE_API_KEY", "df_env")
    assert _credentials.resolve().api_key == "df_env"
    assert _credentials.resolve(api_key="df_arg").api_key == "df_arg"
    # A server nobody logged in to: no key, rather than another server's.
    monkeypatch.delenv("LOSSCAPE_API_KEY")
    assert _credentials.resolve("https://third.example").api_key is None


def test_logout_forgets_one_server(server, capsys):
    _credentials.save(server, KEY, "ada")
    _credentials.save("https://other.example", "df_other", "bob")
    assert cli.main(["logout"]) == 0
    assert "still works until revoked" in capsys.readouterr().out
    assert _credentials.resolve().server == server
    assert cli.main(["logout", "https://other.example"]) == 1


def test_without_any_key_the_message_says_how(server):
    with pytest.raises(ValueError, match="losscape login"):
        lsc.Api()
    with pytest.raises(ValueError, match="losscape login"):
        lsc.init(project="p", mode="online")


def test_server_names_are_normalized():
    assert _credentials.normalize("losscape.corp.internal/") == "https://losscape.corp.internal"
    assert _credentials.normalize("localhost:8080") == "http://localhost:8080"
    assert _credentials.normalize("http://10.0.0.4:8080") == "http://10.0.0.4:8080"


def test_an_unreadable_file_counts_as_no_login():
    _credentials.config_dir().mkdir(parents=True, exist_ok=True)
    _credentials.path().write_text("not json")
    assert _credentials.resolve().api_key is None
