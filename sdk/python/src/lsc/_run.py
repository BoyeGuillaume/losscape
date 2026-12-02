"""Runs: ``init``, ``Run.log``, ``Run.finish`` and friends."""

from __future__ import annotations

import _thread
import atexit
import json
import math
import os
import platform
import re
import shutil
import signal
import sys
import threading
import time
import warnings
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from lsc import _credentials, _model, _model_jax, _native
from lsc.utils import random_name

_PROJECT_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_MODES = ("online", "offline", "disabled")
# An aborted script gets this long to stop by itself after its interrupt.
ABORT_GRACE_SECONDS = 60


class _Process:
    """Updated after fork, so a run created in the parent knows it can't log in a child."""

    pid = os.getpid()


def _after_fork_in_child() -> None:
    _Process.pid = os.getpid()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork_in_child)


def _say(message: str) -> None:
    if not os.environ.get("LOSSCAPE_SILENT"):
        print(f"losscape: {message}", file=sys.stderr, flush=True)


def _jsonable(value: Any) -> Any:
    """Plain JSON types; numpy/torch scalars and arrays via .item()/.tolist(); NaN/Inf
    become None; anything else becomes its str()."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_jsonable(v) for v in value]
    if isinstance(value, Path):
        return str(value)
    for method in ("item", "tolist"):  # numpy / torch
        convert = getattr(value, method, None)
        if callable(convert):
            try:
                return _jsonable(convert())
            except (TypeError, ValueError):
                pass
    return str(value)


def _to_json(update: Mapping[str, Any]) -> str:
    return json.dumps(_jsonable(update))


class _SyncedDict(dict):
    """A dict whose changes are sent to the run; keys are also readable as attributes."""

    def __init__(self, run: Run, initial: Mapping[str, Any], send) -> None:
        super().__init__(initial)
        object.__setattr__(self, "_run", run)
        object.__setattr__(self, "_send", send)

    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None

    def __setattr__(self, name: str, value: Any) -> None:
        self[name] = value

    def __setitem__(self, key: str, value: Any) -> None:
        super().__setitem__(key, value)
        self._send({key: value})

    def update(self, other: Mapping[str, Any] | None = None, **kwargs: Any) -> None:
        changes = {**(dict(other) if other else {}), **kwargs}
        super().update(changes)
        self._send(changes)

    def setdefault(self, key: str, default: Any = None) -> Any:
        if key not in self:
            self[key] = default
        return self[key]


class Config(_SyncedDict):
    """Hyperparameters of a run: ``run.config.lr`` or ``run.config["lr"]``."""


class Summary(_SyncedDict):
    """Final values of a run. Every logged metric's last value is added automatically on
    the server; set extra values here (``run.summary["best_acc"] = 0.93``)."""


class Run:
    """A training run. Create it with :func:`lsc.init`."""

    def __init__(
        self,
        native: Any,
        *,
        project: str,
        name: str,
        config: Mapping[str, Any],
        mode: str,
        start_step: int = 0,
        server_args: Mapping[str, str] | None = None,
    ) -> None:
        self._native = native
        self._mode = mode
        self._server_args = dict(server_args or {})
        self._pid = os.getpid()
        self._step = start_step
        self._finished = False
        self._aborted = False
        self._warned_fork = False
        self.id: str = native.id if native is not None else _native.new_run_id()
        self.name = name
        self.project = project
        self.config = Config(self, config, self._send_config)
        self.summary = Summary(self, {}, self._send_summary)

    def _watch_abort(self) -> None:
        """Runs in a thread: turns an abort asked for in the UI into an interrupt, like
        Ctrl-C, so the script stops the way it normally does and what it logged is kept."""
        while not self._finished:
            time.sleep(0.5)
            if self._finished or self._pid != os.getpid():
                return
            if self._native.abort_requested:
                break
        else:
            return
        self._aborted = True
        _say(f"run {self.name} was aborted from the UI: interrupting the script")
        _interrupt_main()
        # A script that ignores interrupts still stops, with its run ended properly.
        deadline = time.monotonic() + ABORT_GRACE_SECONDS
        while time.monotonic() < deadline:
            if self._finished:
                return
            time.sleep(0.5)
        _say(f"run {self.name} didn't stop within {ABORT_GRACE_SECONDS} s: terminating")
        self.finish(exit_code=130, state="killed")
        os.kill(os.getpid(), signal.SIGTERM)

    def __repr__(self) -> str:
        return f"<lsc.Run {self.name} ({self.id}) project={self.project} mode={self._mode}>"

    @property
    def step(self) -> int:
        """Step the next ``log()`` without an explicit ``step`` will use."""
        return self._step

    @property
    def dir(self) -> Path | None:
        """Local log of this run, until it is uploaded."""
        return Path(self._native.dir) if self._native is not None else None

    def log(
        self, data: Mapping[str, Any], step: int | None = None, commit: bool | None = None
    ) -> None:
        """Log numbers at a step. Nested dicts are flattened with ``/``.

        Without ``step``, uses :attr:`step` and then advances it, unless ``commit=False``
        (more values for the same step follow). With ``step``, logs there and continues
        after it. Never blocks on the network.
        """
        native = self._native
        if native is None or self._finished:
            return
        if self._pid != _Process.pid:
            self._warn_fork()
            return
        if step is None:
            step = self._step
            after = step if commit is False else step + 1
        else:
            if step < 0:
                raise ValueError("step must be >= 0")
            after = step if commit is False else step + 1
        if type(data) is not dict:
            if not isinstance(data, Mapping):
                raise TypeError(f"log() takes a dict of metrics, got {type(data).__name__}")
            data = dict(data)
        # Only once logged: a refused call (a value that isn't a number) keeps nothing, step
        # included.
        native.log(data, step)
        self._step = after

    def log_checkpoint(
        self, path: str | os.PathLike[str], step: int | None = None, *, move: bool = False
    ) -> None:
        """Upload a checkpoint: the folder (or single file) ``path``, as saved at ``step``
        (default: the step last logged).

        Copied into the run's local folder before returning, so the script can save over it
        straight away (on btrfs or XFS the copy is instant); ``move=True`` hands it over
        instead. Then uploaded in the background, beside metrics, which never wait for it;
        ``finish()`` waits as long as it progresses. What isn't uploaded by then stays for
        ``losscape sync``. One checkpoint per step: delete one on the server to upload
        another at its step.
        """
        native = self._native
        if native is None:
            return
        if self._finished:
            raise RuntimeError(f"run {self.name} is finished")
        if self._pid != _Process.pid:
            self._warn_fork()
            return
        if step is None:
            step = max(self._step - 1, 0)
        elif step < 0:
            raise ValueError("step must be >= 0")
        native.log_checkpoint(Path(path), step, move)

    def latest_checkpoint(self) -> Path | None:
        """The run's last checkpoint as a local folder, or None if it has none. For
        resuming: after ``lsc.init(id=..., resume=True)``, load from it.

        A checkpoint still on this machine is used as is (linked, not copied); others are
        downloaded (online). Both go to ``checkpoint-cache/<run id>/<step>`` in the local
        logs folder (``LOSSCAPE_DIR``), kept until deleted.
        """
        return self._checkpoint(None)

    def checkpoint(self, step: int) -> Path:
        """The checkpoint at ``step`` as a local folder, like :meth:`latest_checkpoint`.
        Raises ``KeyError`` if there's none."""
        path = self._checkpoint(step)
        if path is None:
            raise KeyError(f"run {self.name} has no checkpoint at step {step}")
        return path

    def _checkpoint(self, step: int | None) -> Path | None:
        native = self._native
        if native is None:
            return None
        # Listed before asking the server: one uploaded meanwhile is then on the server.
        local = dict(native.local_checkpoints())
        remote = self._remote_checkpoints()
        steps = local.keys() | remote.keys()
        if step is None:
            if not steps:
                return None
            step = max(steps)
        elif step not in steps:
            return None
        cache = Path(native.dir).parent.parent / "checkpoint-cache" / self.id / str(step)
        if cache.exists():
            return cache
        partial = cache.with_name(f".{step}.partial")
        shutil.rmtree(partial, ignore_errors=True)
        try:
            if step in local:
                _link_tree(Path(local[step]), partial)
            else:
                remote[step].download(partial)
        except FileNotFoundError:
            # Uploaded (and deleted here) while linking: from the server, then.
            shutil.rmtree(partial, ignore_errors=True)
            remote = self._remote_checkpoints()
            if step not in remote:
                raise
            remote[step].download(partial)
        os.replace(partial, cache)
        return cache

    def _remote_checkpoints(self) -> dict[int, Any]:
        if not self._server_args:
            return {}
        from lsc.api import Api, ApiError

        api = Api(self._server_args["server"], self._server_args["api_key"])
        try:
            return {c.step: c for c in api.run(self.id).checkpoints}
        except ApiError as err:
            if err.status == 404:  # not on the server yet
                return {}
            raise

    def describe_model(
        self,
        model: Any,
        *,
        args: Any = None,
        kwargs: Mapping[str, Any] | None = None,
        name: str = "model",
        path: str | None = None,
        variables: Any = None,
        fn: Callable[..., Any] | None = None,
    ) -> None:
        """Record what a model is made of: for its page on the run's Model tab, and as
        metrics (``model/params``, ``model/trainable_params``, ``model/size_bytes``,
        ``model/flops``; ``model/<name>/...`` for a model with its own name).

        Takes a ``torch.nn.Module``, or a JAX model: a Flax NNX module, a Flax Linen module
        (with its ``variables``, or without: their shapes are worked out), an Equinox module,
        or any pytree of arrays (Haiku's parameters, say: with ``fn``, the function that
        applies them, called as ``fn(model, *args, **kwargs)``).

        With ``args`` and/or ``kwargs``, also runs it once for input and output shapes and
        FLOPs, each module's and in total (of a forward pass, for that input). PyTorch: as
        ``model(*args, **kwargs)``, in eval mode, without gradients, with its modes and random
        state put back. JAX: FLOPs are XLA's, from the lowered computation (nothing is
        compiled); NNX state is put back, a Linen module is traced, not run. A single value
        for ``args`` is one argument. Inputs are not moved to the model's device or uploaded;
        nor are its weights.

        Call it again when the model changes (say, after unfreezing layers): the metrics
        get a new point at the current step, without advancing it, and this description
        replaces the last one. ``path`` records where it is kept, such as a checkpoint.

        Problems with the model become warnings, so they never stop a training.
        """
        torch = _model.is_module(model)
        if not torch and not _model_jax.is_jax_model(model):
            raise TypeError(
                "describe_model() takes a torch.nn.Module, a Flax or Equinox module, or a "
                f"pytree of arrays, got {type(model).__name__}"
            )
        if not name or not isinstance(name, str):
            raise ValueError("name must be a non-empty string")
        native = self._native
        if native is None or self._finished:
            return
        if self._pid != _Process.pid:
            self._warn_fork()
            return
        try:
            if torch:
                description = _model.describe(model, args=args, kwargs=kwargs, path=path)
            else:
                description = _model_jax.describe(
                    model, args=args, kwargs=kwargs, variables=variables, fn=fn, path=path
                )
            if description.get("forward_error"):
                _say(f"model {name}: no shapes: {description['forward_error']}")
            description["step"] = self._step
            native.update_models(_to_json({name: description}))
            native.log(_model.metrics(description, name), self._step)
        except Exception as err:  # noqa: BLE001 - describing a model must not stop a training
            warnings.warn(
                f"losscape: couldn't describe model {name}: {err}", RuntimeWarning, stacklevel=2
            )

    def finish(
        self, exit_code: int = 0, *, state: str | None = None, timeout: float | None = None
    ) -> str:
        """End the run: flush everything, wait for the upload (up to ``timeout`` seconds,
        default ``LOSSCAPE_FINISH_TIMEOUT`` or 60). Whatever isn't uploaded by then stays
        in the local log for ``losscape sync``. Returns "uploaded", "saved_locally",
        "failed" or "disabled"."""
        if self._finished:
            return "finished"
        self._finished = True
        _active_runs.discard(self)
        if self._native is None:
            return "disabled"
        if self._pid != _Process.pid:
            return "failed"
        if state is None:
            state = "killed" if self._aborted else "finished" if exit_code == 0 else "failed"
        if timeout is None:
            timeout = float(os.environ.get("LOSSCAPE_FINISH_TIMEOUT", "60"))
        # Output still in Python's buffers goes into the captured console.
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.flush()
            except (AttributeError, OSError, ValueError):
                pass

        outcome, message, pending = self._native.finish(state, exit_code, timeout)
        if outcome == "uploaded":
            _say(f"run {self.name} uploaded")
        elif outcome == "saved_locally":
            if pending and message != "offline mode":
                message = f"{pending} batch(es) not uploaded yet ({message})"
            _say(f"run {self.name}: {message}; saved in {self._native.dir}.")
            _say("upload it with `losscape sync`")
        else:
            _say(f"run {self.name}: upload failed: {message}. Data kept in {self._native.dir}.")
        return outcome

    def __enter__(self) -> Run:
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is None:
            self.finish()
        elif issubclass(exc_type, KeyboardInterrupt):
            self.finish(exit_code=130, state="killed")
        else:
            self.finish(exit_code=1)
        return False

    def _send_config(self, update: Mapping[str, Any]) -> None:
        if self._native is not None and not self._finished and self._pid == _Process.pid:
            self._native.update_config(_to_json(update))

    def _send_summary(self, update: Mapping[str, Any]) -> None:
        if self._native is not None and not self._finished and self._pid == _Process.pid:
            self._native.update_summary(_to_json(update))

    def _warn_fork(self) -> None:
        if not self._warned_fork:
            self._warned_fork = True
            _say(
                f"run {self.name} was created in process {self._pid}; logging from a forked "
                f"child ({_Process.pid}) is ignored. Log from the parent, or call "
                "lsc.init() in the child."
            )


def _link_tree(src: Path, dst: Path) -> None:
    """Hard links where possible (instant, no space), copies otherwise."""
    for path in src.rglob("*"):
        if path.is_dir():
            continue
        target = dst / path.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(path, target)
        except OSError:
            shutil.copy2(path, target)


_active_runs: set[Run] = set()
_lock = threading.Lock()


class _Exit:
    """How the interpreter is exiting, recorded by the excepthook for the atexit handler."""

    exit_code = 0
    state = "finished"


def _excepthook(exc_type, exc, tb) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        _Exit.exit_code, _Exit.state = 130, "killed"
    else:
        _Exit.exit_code, _Exit.state = 1, "failed"
    _previous_excepthook(exc_type, exc, tb)


_previous_excepthook = sys.excepthook
sys.excepthook = _excepthook


@atexit.register
def _finish_at_exit() -> None:
    for run in list(_active_runs):
        if run._pid == _Process.pid:
            run.finish(exit_code=_Exit.exit_code, state=_Exit.state)


def _flag(value: bool | None, env: str, default: bool) -> bool:
    if value is not None:
        return value
    raw = os.environ.get(env, "").strip().lower()
    if raw in ("0", "false", "off", "no"):
        return False
    if raw in ("1", "true", "on", "yes"):
        return True
    return default


def _honor_abort_when_ignoring_interrupts(run: Run) -> None:
    """A script started in the background (`python train.py &`) inherits an ignored SIGINT,
    so an abort's interrupt would do nothing. Such a script still ignores interrupts, except
    the one meant for it."""
    if threading.current_thread() is not threading.main_thread():
        return
    if signal.getsignal(signal.SIGINT) != signal.SIG_IGN:
        return

    def on_interrupt(_signum: int, _frame: object) -> None:
        if run._aborted:
            raise KeyboardInterrupt

    signal.signal(signal.SIGINT, on_interrupt)


def _interrupt_main() -> None:
    """KeyboardInterrupt in the main thread, also if it's blocked in a system call."""
    if os.name == "nt":
        _thread.interrupt_main()
    else:
        os.kill(os.getpid(), signal.SIGINT)


def _console_setting(console: bool | None) -> tuple[bool, str | None]:
    """Whether to capture the console, and why not. Off by default where it can't work
    well: Windows (no file-descriptor capture yet) and Jupyter (the kernel captures the
    descriptors itself)."""
    default_off = None
    if os.name == "nt":
        default_off = "windows"
    elif "ipykernel" in sys.modules:
        default_off = "notebook"
    on = _flag(console, "LOSSCAPE_CONSOLE", default_off is None)
    if on:
        return True, None
    if console is False:
        return False, "console=False"
    if not _flag(None, "LOSSCAPE_CONSOLE", True):
        return False, "LOSSCAPE_CONSOLE"
    return False, default_off


def _python_details() -> dict[str, Any]:
    """Details only Python knows. Frameworks are described only if already imported:
    importing (or initializing CUDA) here would slow down init and break fork safety."""
    details: dict[str, Any] = {
        "python": {
            "executable": sys.executable,
            "implementation": platform.python_implementation(),
        }
    }
    torch = sys.modules.get("torch")
    if torch is not None:
        version = getattr(torch, "version", None)
        details["torch"] = {
            "version": getattr(torch, "__version__", None),
            "cuda": getattr(version, "cuda", None),
        }
    return details


def _script_dir() -> str | None:
    """The main script's folder, if there is one (not in a notebook or the REPL)."""
    main = sys.modules.get("__main__")
    path = getattr(main, "__file__", None)
    return str(Path(path).resolve().parent) if path else None


def init(
    project: str | None = None,
    *,
    name: str | None = None,
    config: Mapping[str, Any] | None = None,
    tags: list[str] | None = None,
    group: str | None = None,
    notes: str | None = None,
    id: str | None = None,  # noqa: A002 - matches the W&B API
    resume: bool = False,
    mode: str | None = None,
    dir: str | os.PathLike[str] | None = None,  # noqa: A002
    server: str | None = None,
    api_key: str | None = None,
    console: bool | None = None,
    system_metrics: bool | None = None,
    git_diff: bool | None = None,
    code_dir: str | os.PathLike[str] | None = None,
) -> Run:
    """Start a run. Returns immediately; the server is contacted in the background.

    Settings fall back to environment variables: ``LOSSCAPE_PROJECT``,
    ``LOSSCAPE_MODE`` (online | offline | disabled), ``LOSSCAPE_DIR`` (local logs,
    default ``./.losscape``), ``LOSSCAPE_SERVER`` and ``LOSSCAPE_API_KEY`` (else what
    ``losscape login`` saved; else http://localhost:8080), ``LOSSCAPE_CONSOLE`` (capture
    stdout/stderr; default on, except on Windows and in Jupyter), ``LOSSCAPE_SYSTEM_METRICS``
    (CPU, memory, disk, network, NVIDIA GPUs; default on), ``LOSSCAPE_SYSTEM_INTERVAL``
    (seconds, 5) and
    ``LOSSCAPE_GIT_DIFF`` (record uncommitted changes; default on).

    Git's commit, remote and diff are read where the code is: ``code_dir`` (or
    ``LOSSCAPE_CODE_DIR``) when set; otherwise the working directory, or, if that isn't in a git
    repository, the main script's folder.
    """
    import lsc

    project = project or os.environ.get("LOSSCAPE_PROJECT") or "uncategorized"
    if not _PROJECT_RE.match(project):
        raise ValueError(f"project {project!r}: use 1-100 characters from [A-Za-z0-9._-]")
    mode = mode or os.environ.get("LOSSCAPE_MODE") or "online"
    if mode not in _MODES:
        raise ValueError(f"mode must be one of {', '.join(_MODES)}, got {mode!r}")
    # Resuming, a run keeps the name it has (the server doesn't rename on resume): `name`, or a
    # random one, only for a run that turns out to be new.
    keep_existing_name = resume
    name = name or random_name()
    config = dict(config or {})

    if mode == "disabled":
        run = Run(None, project=project, name=name, config=config, mode=mode)
        lsc.run = run
        return run

    server_args: dict[str, str] = {}
    if mode == "online":
        found = _credentials.resolve(server, api_key)
        if not found.api_key:
            raise ValueError(
                f"{_credentials.NO_KEY}, or use mode='offline' and upload later with "
                "`losscape sync`"
            )
        server_args = {"server": found.server, "api_key": found.api_key}

    interval = float(os.environ.get("LOSSCAPE_SYSTEM_INTERVAL") or 5)
    capture_console, console_off = _console_setting(console)
    details = _python_details()
    if console_off:
        # Shown on the run's Logs tab; the core adds whether capture started.
        details["console"] = {"off": console_off}
    native = _native.start_run(
        project=project,
        root=Path(dir or os.environ.get("LOSSCAPE_DIR") or ".losscape"),
        run_id=id,
        resume=resume,
        name=name,
        group=group or "",
        tags=list(tags or []),
        notes=notes or "",
        config_json=_to_json(config) if config else "",
        python_version=platform.python_version(),
        sdk_version=_native.__version__,
        console=capture_console,
        system_interval=interval
        if _flag(system_metrics, "LOSSCAPE_SYSTEM_METRICS", True)
        else None,
        python_path=[p for p in sys.path if p],
        details_json=json.dumps(_jsonable(details)),
        git_diff=_flag(git_diff, "LOSSCAPE_GIT_DIFF", True),
        code_dir=code_dir or os.environ.get("LOSSCAPE_CODE_DIR") or None,
        script_dir=_script_dir(),
        keep_existing_name=keep_existing_name,
        **server_args,
    )
    name = native.name
    start_step = native.next_step or 0
    run = Run(
        native,
        project=project,
        name=name,
        config=config,
        mode=mode,
        start_step=start_step,
        server_args=server_args,
    )
    with _lock:
        _active_runs.add(run)
    lsc.run = run
    if mode != "offline":
        _honor_abort_when_ignoring_interrupts(run)
        threading.Thread(target=run._watch_abort, name="losscape-abort", daemon=True).start()
    where = f"offline, saving to {native.dir}" if mode == "offline" else server_args["server"]
    resumed = f", resuming at step {start_step}" if resume else ""
    _say(f"run {name} ({run.id}) in project {project} -> {where}{resumed}")
    return run
