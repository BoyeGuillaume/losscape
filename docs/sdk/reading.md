# Reading runs back

`lsc.Api` reads what the server stored, for analysis in scripts and notebooks: runs with their
config and summary, every logged point of their metrics, and their checkpoints.

```python
import lsc

api = lsc.Api()
runs = api.runs("mnist")
best = max(runs, key=lambda r: r.summary.get("val/acc", 0))
print(best.name, best.config["lr"], best.state)

df = best.history(["train/loss", "val/acc"])
```

It needs nothing beyond Python, except `history()` and `to_pandas()`, which need pandas:

```sh
pip install 'losscape-sdk[pandas]'
```

## Connecting

`lsc.Api()` finds the server and key like `lsc.init()` does: arguments, then `LOSSCAPE_SERVER`
and `LOSSCAPE_API_KEY`, then what `losscape login` saved
([The command line](cli.md#where-the-server-and-key-come-from)).

```python
api = lsc.Api("https://losscape.example.com", timeout=120)
```

`timeout` is in seconds per request, 60 by default. Without a key, it raises `ValueError`. When
the server refuses a request or can't be reached, a call raises `lsc.api.ApiError`, with the HTTP
`status` and the server's error `code` when there is one:

```python
from lsc.api import ApiError

try:
    run = api.run("01a2272071f676b7bcb82a7e0688a893")
except ApiError as err:
    if err.status == 404:
        print("no such run, or no access to it")
```

What you can read is what you can read in the web interface: the projects you're a member of.

## Runs

```python
api.projects()                      # ['mnist', 'cifar', ...]
runs = api.runs("mnist")            # newest first
old = api.runs("mnist", archived=True)
run = api.run("01a2272071f676b7bcb82a7e0688a893")
```

- `api.projects()` lists the names of the projects you can read.
- `api.runs(project)` lists a project's runs, newest first, archived ones left out;
  `archived=True` lists the archived ones instead.
- `api.run(id)` gets one run by its id: `run.id` from `lsc.init()`, or the one on its page.

Each run has:

| Attribute | What |
|---|---|
| `id` | its id, 32 hex characters, as `lsc.init()` gives it |
| `name`, `project` | its name, and its project's |
| `state` | `running`, `finished`, `failed`, `killed`, or `crashed` (running, but silent for 2 minutes) |
| `config`, `summary` | plain dicts |
| `group`, `tags` | its group (or `None`), and a list of tags |
| `last_step` | the highest step logged, or `None` |
| `created_at`, `finished_at` | `datetime`s in UTC; `finished_at` is `None` while it runs |
| `notes` | its notes |
| `metrics` | its metrics, with how many points each has: `{"train/loss": 10000, ...}` |
| `checkpoints` | its checkpoints, by step: see [Checkpoints](#checkpoints) |

`notes` and `metrics` take a request the first time, for a run from `api.runs()`.

### As a table

`api.runs()` gives a list, which becomes a pandas DataFrame with one row per run:

```python
table = api.runs("mnist").to_pandas()
table.sort_values("summary.val/acc", ascending=False).head()
```

Its columns are `id`, `name`, `state`, `group`, `tags`, `created_at`, `finished_at` and
`last_step`, then a `config.*` column per setting and a `summary.*` column per value, nested ones
flattened with `.`: `config.optimizer.lr`.

## History

`run.history()` gives every logged point as a pandas DataFrame: a `step` column, and one column per
metric.

```python
df = run.history(["train/loss", "val/acc"])
df = run.history("train/loss", min_step=1000, max_step=2000)
df = run.history(wide=False)        # one row per point: metric, step, time, value
```

- **`keys`**: a metric name, or several. By default, all of the run's metrics except system
  metrics; `system=True` adds them.
- **`min_step` and `max_step`** limit the steps, both included.
- **`wide=False`** gives one row per point, with `metric`, `step`, `time` and `value`, instead of a
  column per metric.
- Where a metric wasn't logged at a step, its value is NaN.

It's every point as logged, not the fewer points charts draw, and metrics as logged: renamed and
computed metrics of the web interface ([Charts](../ui/charts.md)) aren't applied. NaN and infinity
come back as logged.

### Streaming

For a long run, `run.scan_history()` gives the same points one at a time, as they download,
without pandas:

```python
for point in run.scan_history("train/loss"):
    print(point.step, point.value, point.time)
```

It takes the same `keys`, `min_step`, `max_step` and `system`. Each point is a `Point`, with
`metric`, `step`, `time` (a UTC `datetime`, from the clock of the machine that logged it) and
`value`, by metric then step.

System metrics' steps are times, in seconds since 1970: see [System
metrics](logging.md#system-metrics).

## Checkpoints

```python
run.checkpoints                     # all of them, by step
ckpt = run.checkpoint(3000)         # KeyError if there's none
ckpt = api.checkpoint("https://losscape.example.com/ckpt/mnist/brave-falcon-42:latest")

folder = ckpt.download(files="model.pt")
ckpt.set_important()
ckpt.delete()
```

`api.checkpoint()` takes a checkpoint's link, the part after `/ckpt/`, or its id. Downloading
checks every file's BLAKE3, and resumes a download that was cut. Links, hashes and retention are
in [Checkpoints](checkpoints.md).

## Examples

The best run of a sweep, by its final validation accuracy:

```python
runs = [r for r in api.runs("mnist") if r.group == "sweep-1" and r.state == "finished"]
best = max(runs, key=lambda r: r.summary.get("val/acc", float("-inf")))
print(best.name, best.config)
```

The loss curves of several runs, side by side:

```python
import pandas as pd

curves = pd.concat(
    {r.name: r.history("train/loss").set_index("step")["train/loss"] for r in runs}, axis=1
)
curves.plot(logy=True)
```

Every reference: [Python SDK reference](../reference/sdk.md#reading-runs-back).
