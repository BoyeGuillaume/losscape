# Python SDK reference

Everything the `lsc` package offers, grouped by what it's for. Install it with
`pip install losscape-sdk`, import it as `lsc`. How to use it, with examples:
[Logging runs](../sdk/logging.md), [Checkpoints](../sdk/checkpoints.md),
[Offline runs](../sdk/offline.md), [Reading runs back](../sdk/reading.md) and
[The command line](../sdk/cli.md).

## Starting a run

### lsc.init

```python
lsc.init(
    project=None, *, name=None, config=None, tags=None, group=None, notes=None,
    id=None, resume=False, mode=None, dir=None, server=None, api_key=None,
    console=None, system_metrics=None, git_diff=None, code_dir=None,
) -> lsc.Run
```

Starts a run, and makes it `lsc.run`. Returns at once: the server is contacted in the background,
except to resume a run online.

| Parameter | Type | Default | What |
|---|---|---|---|
| `project` | `str` | `LOSSCAPE_PROJECT`, else `"uncategorized"` | An existing project: 1 to 100 characters from `A-Z a-z 0-9 . _ -` |
| `name` | `str` | a random name, `brave-falcon-42` | The run's name |
| `config` | `dict` | `{}` | Its settings: becomes `run.config` |
| `tags` | `list[str]` | none | |
| `group` | `str` | none | |
| `notes` | `str` | empty | |
| `id` | `str` | a new id | The run's id: from `lsc.new_run_id()`, or an existing run's |
| `resume` | `bool` | `False` | Continue the run `id` where it stopped |
| `mode` | `str` | `LOSSCAPE_MODE`, else `"online"` | `"online"`, `"offline"` or `"disabled"` |
| `dir` | path | `LOSSCAPE_DIR`, else `./.losscape` | The local log |
| `server` | `str` | `LOSSCAPE_SERVER`, else `losscape login`'s, else `http://localhost:8080` | |
| `api_key` | `str` | `LOSSCAPE_API_KEY`, else `losscape login`'s for that server | Required online |
| `console` | `bool` | `LOSSCAPE_CONSOLE`, else on (off on Windows and in Jupyter) | Record stdout and stderr |
| `system_metrics` | `bool` | `LOSSCAPE_SYSTEM_METRICS`, else on | Record CPU, memory, disk, network and GPUs |
| `git_diff` | `bool` | `LOSSCAPE_GIT_DIFF`, else on | Record uncommitted changes |
| `code_dir` | path | `LOSSCAPE_CODE_DIR`, else the working directory or the script's folder | Where git is read |

Raises `ValueError` for an invalid project name, mode or id, or no API key online;
`RuntimeError` when the run is already open in another process, or can't be resumed.

```python
run = lsc.init(project="mnist", config={"lr": 1e-3}, tags=["baseline"])
```

### lsc.Run

What `lsc.init()` returns.

| Attribute | Type | What |
|---|---|---|
| `id` | `str` | Its id, 32 hex characters |
| `name` | `str` | Its name |
| `project` | `str` | Its project |
| `config` | `lsc.Config` | Its settings |
| `summary` | `lsc.Summary` | Its headline figures |
| `step` | `int` | The step the next `log()` without `step` uses (read-only) |
| `dir` | `Path` or `None` | Its folder in the local log, until uploaded; `None` when disabled |

### lsc.Config and lsc.Summary

`run.config` and `run.summary`: dicts that send each change to the run. Keys read as attributes
too (`run.config.lr`).

```python
run.config["batch_size"] = 64
run.config.update({"epochs": 10}, warmup=500)
run.summary["best_acc"] = 0.93
```

Setting a key, `update()` and `setdefault()` are sent. Removing a key, or changing a value inside
one (`run.config["opt"]["lr"] = 0.1`), isn't: set the key again. Values are stored as JSON: numpy
and torch values become numbers or lists, NaN and infinity `null`, other objects their `str()`.
Each logged metric's last value is added to the summary on the server.

### lsc.run

The run started last by `lsc.init()`, or `None` before.

## Logging

### Run.log

```python
run.log(data, step=None, commit=None) -> None
```

Logs numbers at a step. Never waits for the network.

| Parameter | Type | What |
|---|---|---|
| `data` | `dict` | Metric names to numbers (`int`, `float`, `bool`, or anything with `__float__`). Nested dicts are flattened with `/` |
| `step` | `int` | Where to log (0 or more). Default: `run.step`, which then advances |
| `commit` | `bool` | `False`: more values for this step follow, so the step doesn't advance |

Raises `TypeError` for a value that isn't a number, or a name that isn't a string (nothing from
that call is logged), and `ValueError` for a negative step. Does nothing after `finish()`, in
disabled mode, or in a forked child.

```python
run.log({"train": {"loss": 0.42}, "lr": 1e-3})   # train/loss and lr
```

### lsc.log

```python
lsc.log(data, step=None, commit=None) -> None
```

`run.log()` on `lsc.run`. Raises `RuntimeError` before `lsc.init()`.

### Run.describe_model

```python
run.describe_model(model, *, args=None, kwargs=None, name="model", path=None, variables=None, fn=None) -> None
```

Records what a model is made of, for the run's Model tab, and logs `model/params`,
`model/trainable_params`, `model/size_bytes` and `model/flops` at the current step.

| Parameter | What |
|---|---|
| `model` | A `torch.nn.Module`, also inside `DistributedDataParallel`, `DataParallel` or `torch.compile`; a Flax NNX or Linen module; an Equinox module; or a pytree of arrays |
| `args`, `kwargs` | Inputs to run it once with, for shapes and FLOPs, by module and in total. A tuple is several arguments, any other value one |
| `variables` | A Flax Linen module's variables. Without them, their shapes are worked out from `args` |
| `fn` | For a pytree: the function applying it, called as `fn(model, *args, **kwargs)`, for its FLOPs and output |
| `name` | Which model, when there are several: its metrics are `model/<name>/...` |
| `path` | Where it's kept, such as a checkpoint's link |

Raises `TypeError` if `model` isn't one of these, `ValueError` for an empty `name`. Problems with the
model only give a warning.

```python
run.describe_model(model, args=(torch.zeros(1, 3, 224, 224),))
```

## Checkpoints

### Run.log_checkpoint

```python
run.log_checkpoint(path, step=None, *, move=False) -> None
```

Logs the folder, or single file, `path` as the run's checkpoint at `step` (default: the step last
logged, `run.step - 1`). It's copied into the local log before returning, or moved with
`move=True`, then uploaded in the background.

Raises `RuntimeError` after `finish()`, `FileExistsError` if a checkpoint at that step is still
waiting to upload, `ValueError` for a negative step. Does nothing in disabled mode.

```python
run.log_checkpoint("ckpt/", step=step)
```

### Run.latest_checkpoint

```python
run.latest_checkpoint() -> Path | None
```

The run's last checkpoint as a local folder, or `None` if it has none: still on this machine, or
downloaded (online) to `checkpoint-cache/<run id>/<step>` in the local log folder.

### Run.checkpoint

```python
run.checkpoint(step) -> Path
```

The checkpoint at `step`, like `latest_checkpoint()`. Raises `KeyError` if there's none.

## Finishing

### Run.finish

```python
run.finish(exit_code=0, *, state=None, timeout=None) -> str
```

Ends the run: writes what's left to the local log and waits for the upload.

| Parameter | What |
|---|---|
| `exit_code` | The script's exit code; not 0, the run is failed |
| `state` | `"finished"`, `"failed"` or `"killed"`, instead of the one `exit_code` gives |
| `timeout` | Seconds to wait for the upload: `LOSSCAPE_FINISH_TIMEOUT`, else 60. Longer while checkpoints upload and progress |

Returns `"uploaded"`, `"saved_locally"` (for `losscape sync`), `"failed"` (refused by the server,
or the local log couldn't be written), `"disabled"`, or `"finished"` if it already was.

### lsc.finish

```python
lsc.finish(exit_code=0) -> str | None
```

`run.finish()` on `lsc.run`; `None` if there's no run.

### with

```python
with lsc.init(project="mnist") as run:
    ...
```

Finishes the run at the end of the block: `finish()`, or killed with exit code 130 on Ctrl-C,
or exit code 1 on any other exception, which goes on up. Runs not finished are finished when
Python exits.

## Reading runs back

`lsc.Api`, and the classes of `lsc.api`. They need only the standard library, except
`Run.history()` and `Runs.to_pandas()`, which need pandas
(`pip install 'losscape-sdk[pandas]'`).

### lsc.Api

```python
lsc.Api(server=None, api_key=None, *, timeout=60)
```

A connection to a server. `server` and `api_key` are found like `lsc.init()`'s. `timeout` is in
seconds per request. Raises `ValueError` without a key. Attributes: `server`, `timeout`.

| Method | Returns |
|---|---|
| `projects()` | `list[str]`: the projects you can read |
| `runs(project, *, archived=False)` | `Runs`: the project's runs, newest first; the archived ones instead with `archived=True` |
| `run(run_id)` | `Run`: one run, by id |
| `checkpoint(link)` | `Checkpoint`: by its link (`https://…/ckpt/…`), the part after `/ckpt/`, or its id |

```python
api = lsc.Api()
run = api.run("01a2272071f676b7bcb82a7e0688a893")
```

### lsc.api.Run

A run as stored on the server.

| Attribute | Type | What |
|---|---|---|
| `id` | `str` | 32 hex characters, as `lsc.init()` gives it |
| `name`, `project` | `str` | |
| `state` | `str` | `running`, `finished`, `failed`, `killed` or `crashed` |
| `config`, `summary` | `dict` | |
| `group` | `str` or `None` | |
| `tags` | `list[str]` | |
| `last_step` | `int` or `None` | The highest step logged |
| `created_at`, `finished_at` | `datetime` (UTC) | `finished_at` is `None` while it runs |
| `notes` | `str` | |
| `metrics` | `dict[str, int]` | Its metrics, with their number of points |
| `checkpoints` | `list[Checkpoint]` | Uploaded checkpoints, by step |

| Method | Returns |
|---|---|
| `checkpoint(step)` | `Checkpoint` at `step`; `KeyError` if there's none |
| `scan_history(keys=None, *, min_step=None, max_step=None, system=False)` | An iterator of `Point`s, by metric then step, as they download |
| `history(keys=None, *, min_step=None, max_step=None, system=False, wide=True)` | A pandas DataFrame: `step` and a column per metric, or with `wide=False` a row per point (`metric`, `step`, `time`, `value`) |

`keys` is a metric name or several; by default all of the run's metrics, system metrics only
with `system=True`. `min_step` and `max_step` are both included.

```python
df = run.history(["train/loss", "val/acc"], min_step=1000)
```

### lsc.api.Runs

A `list` of `Run`s, with one more method:

`to_pandas()`: a DataFrame, a row per run, with `id`, `name`, `state`, `group`, `tags`,
`created_at`, `finished_at`, `last_step`, then `config.*` and `summary.*` columns (nested
settings flattened: `config.optimizer.lr`).

### lsc.api.Point

A named tuple: one logged value.

| Field | Type |
|---|---|
| `metric` | `str` |
| `step` | `int` |
| `time` | `datetime` (UTC, the logging machine's clock) |
| `value` | `float` |

### lsc.api.Checkpoint

A checkpoint of a run.

| Attribute | Type | What |
|---|---|---|
| `id` | `str` | |
| `run_id` | `str` | Its run's id |
| `step` | `int` | |
| `size`, `stored_size` | `int` | Bytes, as logged and as stored (compressed) |
| `file_count` | `int` | |
| `files` | `list[CheckpointFile]` | Its files |
| `created_at` | `datetime` (UTC) | |
| `url` | `str` | Its link by name, `…/ckpt/<project>/<run>:<step>`; by id for one got by id |
| `permanent_url` | `str` | Its link by id, `…/ckpt/<id>`, which never changes |
| `important` | `bool` | Never deleted by retention |
| `best` | `bool` | Its run's best, by the project's metric |
| `expires_at` | `datetime` or `None` | When retention deletes it, if it does |
| `digest` | `str` or `None` | BLAKE3 of its files listed as `b3sum` lists them |
| `corrupt` | `str` or `None` | What changed in storage, if anything ever did: downloads then fail |

| Method | What |
|---|---|
| `download(to=None, files=None)` | Downloads all its files, or only `files` (a path or several), into the folder `to` (default `checkpoints/<run id>/<step>`), checking each one's BLAKE3 and resuming a cut download. Returns the folder. `KeyError` for a path it doesn't have |
| `set_important(important=True)` | Marks it important, or not. Needs edit rights |
| `delete()` | Deletes it from the server. Needs edit rights |

```python
ckpt = lsc.Api().checkpoint("https://losscape.example.com/ckpt/mnist/brave-falcon-42:latest")
ckpt.download("weights/", files="model.pt")
```

### lsc.api.CheckpointFile

A named tuple: `path` (in the checkpoint's folder), `size` (bytes) and `blake3` (hex, as `b3sum`
gives it).

### lsc.api.ApiError

Raised when the server refuses a request or can't be reached. Attributes: `status` (the HTTP
status, or `None` if it couldn't be reached) and `code` (the server's error code, such as
`unknown_run`, or `None`).

## Utilities

| Name | What |
|---|---|
| `lsc.new_run_id()` | A new run id (`str`, 32 hex characters), for choosing it before `lsc.init(id=...)` |
| `lsc.utils.random_name(seed=None)` | A name like `brave-falcon-42`. Not affected by `random.seed()`; the same `seed` (an `int` or `str`) gives the same name |
| `lsc.__version__` | The SDK's version, such as `"0.2.2"` |
| `lsc.PROTOCOL_VERSION` | The version of the protocol it speaks to servers (`int`) |

```python
lsc.utils.random_name("my-sweep-3")   # always the same name
```

## Environment variables

Read by `lsc.init()`, `lsc.Api()` and the `losscape` command. An argument always wins over its
variable. On/off variables take `1`, `true`, `on`, `yes` or `0`, `false`, `off`, `no`.

| Variable | Default | What |
|---|---|---|
| `LOSSCAPE_SERVER` | `losscape login`'s, else `http://localhost:8080` | The server |
| `LOSSCAPE_API_KEY` | `losscape login`'s for that server | The API key |
| `LOSSCAPE_PROJECT` | `uncategorized` | The project of `lsc.init()` |
| `LOSSCAPE_MODE` | `online` | `online`, `offline` or `disabled` |
| `LOSSCAPE_DIR` | `./.losscape` | The local log, also for `losscape sync` |
| `LOSSCAPE_CONSOLE` | on (off on Windows and in Jupyter) | Record stdout and stderr |
| `LOSSCAPE_SYSTEM_METRICS` | on | Record system metrics |
| `LOSSCAPE_SYSTEM_INTERVAL` | `5` | Seconds between system metric samples (at least 1; `0` turns them off) |
| `LOSSCAPE_GIT_DIFF` | on | Record uncommitted changes |
| `LOSSCAPE_CODE_DIR` | the working directory, or the script's folder | Where git is read |
| `LOSSCAPE_FINISH_TIMEOUT` | `60` | Seconds `finish()` waits for the upload |
| `LOSSCAPE_SILENT` | unset | Set to anything: the run's start and end messages (`losscape: run ...`) aren't printed; warnings still are |
| `LOSSCAPE_CONFIG_DIR` | `~/.config/losscape` | Where `losscape login` saves credentials ([The command line](../sdk/cli.md#where-credentials-are-saved)) |
