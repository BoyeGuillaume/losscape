import math
import os
import random
import re
import stat
import subprocess
import sys
import threading

import pytest

import lsc
from lsc.utils import random_name


def test_version_and_ids():
    assert lsc.__version__
    assert lsc.PROTOCOL_VERSION == 1
    ids = [lsc.new_run_id() for _ in range(100)]
    assert len(set(ids)) == 100
    assert ids == sorted(ids), "UUIDv7 ids sort by creation time"


def test_random_name():
    assert re.fullmatch(r"[a-z]+-[a-z]+-\d{1,2}", random_name())
    assert random_name(seed=1) == random_name(seed=1)
    random.seed(0)
    first = random_name()
    random.seed(0)
    assert random_name() != first or random_name() != first, "not tied to the global seed"


def test_steps_follow_wandb_semantics(offline):
    run = lsc.init(project="t")
    run.log({"a": 1})
    run.log({"a": 2})
    assert run.step == 2
    run.log({"b": 1}, commit=False)
    run.log({"c": 1})
    assert run.step == 3, "commit=False keeps the step open"
    run.log({"a": 3}, step=10)
    assert run.step == 11
    run.log({"a": 4})
    assert run.step == 12
    with pytest.raises(ValueError):
        run.log({"a": 1}, step=-1)
    assert run.finish() == "saved_locally"


def test_logs_numbers_of_any_kind(offline):
    class Scalar:  # like numpy / torch scalars
        def __float__(self):
            return 0.5

    run = lsc.init(project="t")
    run.log({"int": 3, "float": 0.1, "bool": True, "nan": math.nan, "custom": Scalar()})
    run.log({"train": {"loss": 0.1, "inner": {"x": 1}}})
    with pytest.raises(TypeError, match="not a number"):
        run.log({"ok": 1.0, "text": "hello"})
    with pytest.raises(TypeError, match="metric names must be str"):
        run.log({1: 1.0})
    with pytest.raises(TypeError, match="dict of metrics"):
        run.log([1, 2])
    run.finish()


def test_config_and_summary(offline):
    run = lsc.init(project="t", config={"lr": 1e-3, "layers": [64, 64]})
    assert run.config.lr == 1e-3
    run.config.batch_size = 32
    run.config.update({"optimizer": "adam"}, dropout=0.1)
    assert run.config["batch_size"] == 32 and run.config.dropout == 0.1
    run.summary["best"] = math.inf  # not valid JSON: sent as null
    run.summary.update(epoch=3)
    with pytest.raises(AttributeError):
        run.config.missing  # noqa: B018
    run.finish()


def test_offline_files_and_module_api(offline):
    run = lsc.init(project="t")
    assert lsc.run is run
    lsc.log({"loss": 1.0})
    assert run.dir is not None and run.dir.parent.parent == offline
    assert lsc.finish() == "saved_locally"
    files = sorted(p.name for p in run.dir.iterdir())
    assert "init.pb" in files and "finish.pb" in files
    assert any(f.startswith("seg-") for f in files)
    assert run.finish() == "finished", "second finish is a no-op"


def test_disabled_mode_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("LOSSCAPE_DIR", str(tmp_path))
    run = lsc.init(project="t", mode="disabled")
    run.log({"loss": 1.0})
    assert run.finish() == "disabled"
    assert list(tmp_path.iterdir()) == []


def test_invalid_settings(offline):
    with pytest.raises(ValueError, match="project"):
        lsc.init(project="has space")
    with pytest.raises(ValueError, match="mode"):
        lsc.init(project="t", mode="sometimes")


def test_online_needs_api_key(monkeypatch):
    monkeypatch.delenv("LOSSCAPE_API_KEY", raising=False)
    with pytest.raises(ValueError, match="API key"):
        lsc.init(project="t", mode="online")


def test_context_manager_records_failure(offline):
    with pytest.raises(RuntimeError):
        with lsc.init(project="t") as run:
            run.log({"loss": 1.0})
            raise RuntimeError("boom")
    assert run._finished


@pytest.mark.skipif(not hasattr(os, "fork"), reason="needs fork")
@pytest.mark.filterwarnings("ignore:This process .* is multi-threaded")
def test_forked_child_does_not_touch_the_parent_run(offline):
    run = lsc.init(project="t")
    run.log({"before": 1})
    pid = os.fork()
    if pid == 0:  # child: logging is ignored, nothing hangs
        run.log({"in_child": 1})
        os._exit(0 if run.finish() == "failed" else 1)
    _, status = os.waitpid(pid, 0)
    assert os.WEXITSTATUS(status) == 0
    run.log({"after": 1})
    assert run.finish() == "saved_locally"


def test_unfinished_run_is_finished_at_exit(tmp_path):
    script = (
        "import lsc\n"
        f"run = lsc.init(project='t', mode='offline', dir=r'{tmp_path}')\n"
        "run.log({'loss': 1.0})\n"
        "print(run.dir)\n"
    )
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=True)
    run_dir = out.stdout.strip()
    assert os.path.exists(os.path.join(run_dir, "finish.pb"))


def test_sync_cli_with_nothing_to_sync(tmp_path):
    from lsc.cli import main

    assert main(["sync", "--dir", str(tmp_path), "--api-key", "x"]) == 0


def test_console_setting_says_why_capture_is_off(monkeypatch):
    from lsc._run import _console_setting

    monkeypatch.delenv("LOSSCAPE_CONSOLE", raising=False)
    monkeypatch.delitem(sys.modules, "ipykernel", raising=False)
    assert _console_setting(None) == (os.name != "nt", "windows" if os.name == "nt" else None)
    assert _console_setting(False) == (False, "console=False")
    monkeypatch.setenv("LOSSCAPE_CONSOLE", "0")
    assert _console_setting(None) == (False, "LOSSCAPE_CONSOLE")
    assert _console_setting(True) == (True, None)
    monkeypatch.delenv("LOSSCAPE_CONSOLE")
    monkeypatch.setitem(sys.modules, "ipykernel", object())
    if os.name != "nt":
        assert _console_setting(None) == (False, "notebook")


def test_abort_from_the_ui_interrupts_the_script(monkeypatch):
    from lsc import _run

    class Native:
        abort_requested = True

    interrupts = []
    monkeypatch.setattr(_run, "_interrupt_main", lambda: interrupts.append(True))
    run = _run.Run.__new__(_run.Run)
    run._native, run._pid, run._finished, run._aborted, run.name = (
        Native(),
        os.getpid(),
        False,
        False,
        "r",
    )
    finished = threading.Event()

    def stop(*_args, **_kwargs):
        run._finished = True
        finished.set()

    monkeypatch.setattr(_run, "ABORT_GRACE_SECONDS", 0)
    monkeypatch.setattr(_run.Run, "finish", stop)
    monkeypatch.setattr(_run.os, "kill", lambda *_: None)
    _run.Run._watch_abort(run)
    assert interrupts == [True]
    assert run._aborted
    assert finished.is_set(), "still running after the grace period: ended anyway"


def test_background_script_ignores_interrupts_but_honors_an_abort():
    script = """
import signal, time
from lsc import _run

signal.signal(signal.SIGINT, signal.SIG_IGN)  # as inherited by `python train.py &`
class R: _aborted = False
_run._honor_abort_when_ignoring_interrupts(R)
_run._interrupt_main()
time.sleep(0.05)
print("still running")
R._aborted = True
try:
    _run._interrupt_main()
    time.sleep(5)
except KeyboardInterrupt:
    print("interrupted")
"""
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=True)
    assert out.stdout.split("\n")[:2] == ["still running", "interrupted"]


def test_describe_model_does_not_advance_the_step(tmp_path):
    from test_model import Linear

    run = lsc.init(project="p", mode="offline", dir=tmp_path, console=False)
    run.log({"loss": 1.0})
    assert run.step == 1
    run.describe_model(Linear(3))
    run.describe_model(Linear(3), name="head", path="ckpt/best.pt")
    assert run.step == 1
    with pytest.raises(TypeError, match="torch.nn.Module"):
        run.describe_model("a model")
    with pytest.raises(ValueError, match="name"):
        run.describe_model(Linear(3), name="")
    assert run.finish() in ("saved_locally", "uploaded")


def test_the_git_diff_setting(tmp_path, monkeypatch):
    # Accepted, as an argument and from the environment; what it does is tested in Rust.
    run = lsc.init(project="p", mode="offline", dir=tmp_path, console=False, git_diff=False)
    run.finish()
    monkeypatch.setenv("LOSSCAPE_GIT_DIFF", "0")
    run = lsc.init(project="p", mode="offline", dir=tmp_path, console=False)
    run.finish()


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
def test_the_local_log_is_private(tmp_path):
    run = lsc.init(project="p", mode="offline", dir=tmp_path / "log", console=False)
    run.log({"x": 1.0})
    run.finish()
    folder = tmp_path / "log" / "runs" / run.id
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    files = list(folder.iterdir())
    assert files
    for file in files:
        assert stat.S_IMODE(file.stat().st_mode) == 0o600, file


def test_checkpoints_are_copied_and_kept_offline(offline):
    src = offline / "ckpt"
    (src / "sub").mkdir(parents=True)
    (src / "model.pt").write_bytes(b"v1")
    (src / "sub" / "opt.pt").write_bytes(b"adam")
    run = lsc.init(project="p")
    assert run.latest_checkpoint() is None
    for _ in range(10):
        run.log({"loss": 1.0})
    run.log_checkpoint(src)  # at the step last logged: 9
    (src / "model.pt").write_bytes(b"v2")  # saved again: the logged copy keeps v1
    run.log_checkpoint(src / "model.pt", step=20)
    with pytest.raises(FileExistsError):
        run.log_checkpoint(src, step=20)
    with pytest.raises(FileNotFoundError):
        run.log_checkpoint(offline / "missing", step=30)

    assert (run.checkpoint(9) / "model.pt").read_bytes() == b"v1"
    assert (run.checkpoint(9) / "sub" / "opt.pt").read_bytes() == b"adam"
    latest = run.latest_checkpoint()
    assert latest.name == "20" and (latest / "model.pt").read_bytes() == b"v2"
    with pytest.raises(KeyError):
        run.checkpoint(5)

    run.log_checkpoint(src, step=40, move=True)
    assert not src.exists()
    assert run.finish() == "saved_locally"
    assert sorted(p.name for p in (run.dir / "checkpoints").iterdir()) == ["20", "40", "9"]
    with pytest.raises(RuntimeError, match="finished"):
        run.log_checkpoint(offline, step=50)


def test_checkpoints_in_disabled_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("LOSSCAPE_MODE", "disabled")
    run = lsc.init(project="p")
    run.log_checkpoint(tmp_path / "anything")
    assert run.latest_checkpoint() is None


def test_a_refused_log_doesnt_advance_the_step(offline):
    with lsc.init(project="p") as run:
        run.log({"loss": 1.0})
        with pytest.raises(TypeError):
            run.log({"loss": "not a number"})
        assert run.step == 1
        run.log({"loss": 0.5})
        assert run.step == 2


def test_a_resumed_run_keeps_its_name(offline):
    first = lsc.init(project="p", name="baseline-3", console=False)
    run_id = first.id
    first.finish()
    again = lsc.init(project="p", id=run_id, resume=True, console=False)
    assert again.name == "baseline-3"
    again.finish()
    # A name given while resuming doesn't rename it (the server wouldn't either).
    third = lsc.init(project="p", id=run_id, resume=True, name="other", console=False)
    assert third.name == "baseline-3"
    third.finish()


def test_run_ids_are_uuid7(offline):
    with pytest.raises(ValueError, match="UUIDv7"):
        lsc.init(project="p", id="0a9f6f9b4c3e4d2f8a1b2c3d4e5f6a7b")
    run = lsc.init(project="p", id=lsc.new_run_id(), console=False)
    run.finish()
