# Logging runs

A run is one execution of your training script: its settings, the numbers it logs, its console
output and what it ran on. This page covers starting one, logging to it and ending it. To install
the SDK and get an API key, see the [Quickstart](../getting-started/quickstart.md).

```python
import lsc

with lsc.init(project="mnist", config={"lr": 1e-3, "batch_size": 64}) as run:
    for step in range(10_000):
        loss = train_step()
        run.log({"train/loss": loss})
        if step % 1000 == 0:
            run.log({"val": {"loss": val_loss, "acc": val_acc}}, step=step)
    run.summary["best_acc"] = best_acc
```

The API follows Weights & Biases: `init`, `log` with `step` and `commit`, `config`, `summary`,
`finish`, and `with`.

## Starting a run

`lsc.init()` starts a run and returns it straight away: the server is contacted in the background,
so a slow or unreachable server never holds up your script.

```python
run = lsc.init(
    project="mnist",          # must exist on the server
    name="baseline",          # default: a random name like brave-falcon-42
    config={"lr": 1e-3},      # what this run tries
    tags=["baseline"],
    group="sweep-1",
    notes="First try with Adam",
)
```

The project must already exist: create it in the web interface (New project), as its owner or an
editor. The SDK can't create projects. A run sent to a project that doesn't exist is refused, but
its data stays on your machine, so `losscape sync` uploads it once the project is there
([Offline runs and sync](offline.md)).

### Options

| Argument | Environment variable | Default |
|---|---|---|
| `project` | `LOSSCAPE_PROJECT` | `uncategorized`. 1 to 100 characters from `A-Z a-z 0-9 . _ -` |
| `name` | | a random name, such as `brave-falcon-42` |
| `config` | | empty: see [Config](#config) |
| `tags` | | none |
| `group` | | none: runs of one group are shown together |
| `notes` | | empty |
| `id` | | a new id: see [Resuming a run](offline.md#resuming-a-run) |
| `resume` | | `False`: continue the run `id` where it stopped |
| `mode` | `LOSSCAPE_MODE` | `online`: see [Modes](#modes) |
| `dir` | `LOSSCAPE_DIR` | `./.losscape`: the local log |
| `server` | `LOSSCAPE_SERVER` | the one `losscape login` saved, else `http://localhost:8080` |
| `api_key` | `LOSSCAPE_API_KEY` | the one `losscape login` saved for that server |
| `console` | `LOSSCAPE_CONSOLE` | on, except on Windows and in Jupyter: see [Console output](#console-output) |
| `system_metrics` | `LOSSCAPE_SYSTEM_METRICS` | on: see [System metrics](#system-metrics) |
| `git_diff` | `LOSSCAPE_GIT_DIFF` | on: see [Git and code](#git-and-code) |
| `code_dir` | `LOSSCAPE_CODE_DIR` | where git is read: see [Git and code](#git-and-code) |

An argument wins over its environment variable. For the server and the key, the order is: the
argument, then the environment variable, then what `losscape login` saved
([The command line](cli.md#where-the-server-and-key-come-from)). Keep the key out of your code:
`losscape login` or `LOSSCAPE_API_KEY`.

On/off variables take `1`, `true`, `on` or `yes`, and `0`, `false`, `off` or `no`; anything else
leaves the default. Three more variables are read:

- `LOSSCAPE_SYSTEM_INTERVAL`: seconds between system metric samples, 5 by default.
- `LOSSCAPE_FINISH_TIMEOUT`: how long `finish()` waits for the upload, 60 seconds by default.
- `LOSSCAPE_SILENT`: set to anything, the run's start and end messages (`losscape: run ...`)
  aren't printed. Warnings still are.

Online, without an API key, `init()` raises `ValueError`. When it starts, it prints where the run
goes:

```text
losscape: run brave-falcon-42 (01a2272071f676b7bcb82a7e0688a893) in project mnist -> https://losscape.example.com
```

The run's id is `run.id`, its name `run.name`, its project `run.project`. The run started last is
also `lsc.run`.

## Logging metrics

`run.log()` takes a dict of numbers, logged at one step:

```python
run.log({"train/loss": 0.42, "lr": 1e-3})
```

- **Numbers only**: `int`, `float`, `bool`, and anything with `__float__`, such as numpy scalars
  and one-element torch tensors. Anything else raises `TypeError`, and nothing from that call is
  logged.
- **Nested dicts** are flattened with `/`: `{"val": {"loss": 0.3, "acc": 0.9}}` logs `val/loss`
  and `val/acc`.
- **Names** are strings of 1 to 256 bytes. A `/` groups metrics in the web interface
  ([Charts](../ui/charts.md)). Names starting with `system/` are for [system
  metrics](#system-metrics).
- **It never waits for the network.** It adds to a buffer in memory (about a microsecond for 20
  metrics), which a background thread writes to the local log every 100 ms and uploads from
  there.

`lsc.log(...)` does the same on `lsc.run`, from anywhere in your code; before `lsc.init()`, it
raises `RuntimeError`.

### Steps

Each call is one step, counted from 0. `run.step` is the step the next call will use.

```python
run.log({"loss": 0.5})            # step 0
run.log({"loss": 0.4})            # step 1
run.log({"acc": 0.9}, step=10)    # step 10; the next call without step is at 11
```

With `step`, values are logged there and counting goes on after it. Steps are whole numbers, 0 or
more; a negative one raises `ValueError`.

### Several calls at one step

`commit=False` says more values for the same step follow: the step doesn't advance.

```python
run.log({"train/loss": loss}, commit=False)
run.log({"train/acc": acc})       # same step as the loss; then the step advances
```

With both `step` and `commit=False`, the next call without `step` is at that same step.

## Config

The config is what the run tries: hyperparameters and settings. Runs can be filtered, grouped
and compared on it.

```python
run = lsc.init(project="mnist", config={"lr": 1e-3, "optimizer": {"name": "adam"}})
run.config["batch_size"] = 64     # added later
run.config.update({"epochs": 10})
print(run.config.lr)              # keys read as attributes too
```

`run.config` is a dict: every change is sent to the run. Values are kept as JSON: numpy and torch
values become numbers or lists, `Path` a string, NaN and infinity `null`, and anything else its
`str()`.

## Summary

The summary holds a run's headline figures, shown in the runs table. Each metric's last logged
value is in it already; add your own:

```python
run.summary["best_acc"] = 0.93
```

It works like `run.config`. Locally, `run.summary` only holds what you set: the last values are
added on the server.

## Secrets

Everyone with access to a project can read what its runs record. So before anything is written to
the local log or uploaded, what looks like a secret is replaced by `***`:

- strings under names like `api_key`, `hf_token` or `password` in the config, summary and
  environment variables, and everything inside an object with such a name;
- anywhere, the console output and git diff included: well-known kinds of credentials (GitHub,
  OpenAI, Hugging Face, AWS, Slack, GitLab, PyPI and losscape keys, JSON web tokens), passwords in
  URLs, `Bearer` tokens, and assignments like `password=...`.

This only catches what can be recognized: **a password printed on its own looks like any other
word**. If it matters for a run, turn off what you don't want recorded: `git_diff=False`,
`console=False`. Metric names aren't checked.

## Console output

What the process prints to stdout and stderr is recorded, for the run's Logs tab
([Runs](../ui/runs.md)): output of C extensions, CUDA and subprocesses too, since the file
descriptors themselves are captured. It still reaches your terminal as before. A terminal stays a
terminal for your script, so progress bars keep animating, and a tqdm bar is kept as one line
rather than thousands.

- Up to 100 MB is kept per run; past it, output still reaches the terminal.
- It's off by default on Windows and in Jupyter, where it can't work well. The Logs tab says why
  it's off.
- Turn it off with `console=False` or `LOSSCAPE_CONSOLE=0`.

## System metrics

Every 5 seconds, a background thread samples the machine and logs it as metrics under `system/`:

| Metric | What |
|---|---|
| `system/cpu/util`, `system/cpu/process` | CPU use of the machine, and of this process (percent) |
| `system/memory/usage`, `system/memory/process` | memory used on the machine (percent), and by this process (bytes) |
| `system/disk/read`, `system/disk/write` | this process's disk reads and writes (bytes per second) |
| `system/disk/usage` | how full the disk of the working directory is (percent) |
| `system/network/recv`, `system/network/sent` | network traffic, loopback aside (bits per second) |
| `system/gpu0/util`, `system/gpu0/memory_usage` | each NVIDIA GPU's use and memory use (percent) |
| `system/gpu0/memory`, `system/gpu0/power`, `system/gpu0/temp` | its memory used (bytes), power (watts) and temperature (°C) |

GPU metrics need the NVIDIA driver; without it there are none. Their step is the time (seconds
since 1970), so they line up with wall time, also across a resume.

Change the interval with `LOSSCAPE_SYSTEM_INTERVAL` (seconds, at least 1), or turn them off with
`system_metrics=False` or `LOSSCAPE_SYSTEM_METRICS=0`.

## Git and code

Each run records what it ran: the command line (secret-looking arguments hidden), the hostname,
Python and package versions, OS, CPU, GPUs and driver, Slurm job, container, and environment
variables of common ML tools (`CUDA_*`, `NCCL_*`, `HF_*`, `TORCH_*`, `RANK`, `WORLD_SIZE`...). In
a git repository, also:

- the commit, the branch and the `origin` remote (without credentials in its URL);
- the names of untracked files (up to 200);
- the uncommitted changes, as a diff against the commit (up to 2 MB). With `git_diff=False` or
  `LOSSCAPE_GIT_DIFF=0`, the diff is left out; whether there are changes is still recorded.

Git is read where the code is:

1. `code_dir`, or `LOSSCAPE_CODE_DIR`, if set. If that isn't in a repository, a warning says so
   and no git details are recorded.
2. Else the working directory, if it's in a repository.
3. Else the main script's folder: for `python ~/code/train.py` run from elsewhere.

```python
run = lsc.init(project="mnist", code_dir="/home/me/code/mnist")
```

## Model descriptions

`run.describe_model()` records what a model is made of, for the run's Model tab: its layers,
parameters, dtypes and devices, and with an input, each layer's shapes and FLOPs.

```python
run.describe_model(model, args=(torch.zeros(1, 1, 28, 28),))
```

It takes a PyTorch module or a JAX model:

| Model | How |
|---|---|
| `torch.nn.Module` | `run.describe_model(model, args=x)` |
| Flax NNX module | `run.describe_model(model, args=x)` |
| Flax Linen module | `run.describe_model(module, args=x, variables=variables)`; without `variables`, their shapes are worked out from `x` |
| Equinox module | `run.describe_model(model, args=x)` |
| Any pytree of arrays (Haiku, plain JAX) | `run.describe_model(params, args=x, fn=apply)`, run as `fn(params, *args, **kwargs)`; its dicts and lists are the "modules" |

- With `args` and/or `kwargs`, it also runs the model once as `model(*args, **kwargs)`, for each
  layer's input and output shapes and FLOPs, each module's and in total. A tuple is several
  arguments; any other value is one. Inputs aren't moved to the model's device: put them there
  yourself.
  - PyTorch: in eval mode, without gradients, with its modes and random state put back. FLOPs
    are PyTorch's counter's.
  - JAX: FLOPs are XLA's estimate for the lowered computation; nothing is compiled. An NNX model
    runs in eval mode and its state (batch statistics, say) is put back; a Linen module is
    traced, not run.
- FLOPs are those of one forward pass for that input, a multiply-add counting 2. A training step
  costs about three times that.
- That forward pass also records the graph of its computation, for the Model tab: each call of
  an innermost module, the operations between modules (additions, products, concatenations...)
  and what fed what. PyTorch's are followed tensor by tensor; JAX's come from the traced
  program, an operation like `jax.nn.gelu` as one node.
- It's also logged as metrics at the current step, without advancing it: `model/params`,
  `model/trainable_params`, `model/size_bytes` and, with a forward pass, `model/flops`.
- `name` tells several models apart (default `model`): `name="encoder"` logs
  `model/encoder/params`...
- `path` records where the model is kept, such as a checkpoint's link.
- Call it again when the model changes, say after unfreezing layers: the description of that name
  is replaced, and the metrics get a new point.
- Models wrapped in `DistributedDataParallel`, `DataParallel` or `torch.compile` are described as
  the model inside.

Only names, shapes and counts are recorded: never weights or inputs. Anything other than a model
raises `TypeError`; a problem with the model itself only becomes a warning, so it never stops a
training.

## Modes

| `mode` | What happens |
|---|---|
| `online` | The default: logged to the local log and uploaded as it goes. Needs an API key. |
| `offline` | Only the local log. Upload it later with `losscape sync`: see [Offline runs](offline.md). |
| `disabled` | Nothing is recorded or written. `log()` and the rest do nothing, so the script runs unchanged. |

```sh
LOSSCAPE_MODE=disabled python train.py   # a quick test, not worth keeping
```

## Ending a run

```python
outcome = run.finish()
```

`finish()` stops console capture and system metrics, writes what's left to the local log, then
waits for the upload: up to 60 seconds (`timeout=`, or `LOSSCAPE_FINISH_TIMEOUT`), and longer
while checkpoints are uploading and making progress. It returns what happened:

| Returns | Meaning |
|---|---|
| `"uploaded"` | Everything is on the server; the local log was deleted. |
| `"saved_locally"` | Offline mode, or not all of it got through in time: it's in the local log, for `losscape sync`. |
| `"failed"` | The server refused the run (an unknown project, a revoked key...), or the local log couldn't be written. The data is kept: fix the cause, then `losscape sync`. |
| `"disabled"` | The run was in `disabled` mode. |
| `"finished"` | It was already finished: nothing more was done. |

What happened is also printed:

```text
losscape: run brave-falcon-42 uploaded
```

`finish(exit_code=1)` marks the run failed; `state=` sets the state directly (`"finished"`,
`"failed"` or `"killed"`). `lsc.finish()` finishes `lsc.run`, and returns `None` if there is none.

A run you don't finish is finished when Python exits: as finished, failed (after an uncaught
exception, exit code 1) or killed (after Ctrl-C, exit code 130).

### The `with` form

```python
with lsc.init(project="mnist") as run:
    train(run)
```

The block finishes the run on the way out: finished if it ends normally, killed (exit code 130) on
Ctrl-C, failed (exit code 1) on any other exception. The exception still goes on up.

### Interrupts and aborts

- **Ctrl-C** ends the run as killed, with everything logged until then kept.
- **Abort**, from the web interface ([Runs](../ui/runs.md)), reaches an online run within about 5
  seconds and interrupts the script like Ctrl-C, so it stops the way it normally does. If it hasn't
  stopped 60 seconds later, the run is ended as killed and the process terminated. This also works
  for a script started in the background (`python train.py &`), which ignores Ctrl-C otherwise.
- **A process killed outright** (`kill -9`, out of memory, a preempted job) loses at most the last
  100 ms of logging; the rest is in the local log. See [Offline runs and
  sync](offline.md#when-the-process-is-killed).

### Forked processes

A run belongs to the process that started it. Its forked children, such as `DataLoader` workers,
can't log to it: their calls are ignored, with one warning. Log from the parent, or call
`lsc.init()` in the child for a run of its own.

## See also

- [Checkpoints](checkpoints.md): saving and resuming from checkpoints.
- [Offline runs, resuming and sync](offline.md).
- [Python SDK reference](../reference/sdk.md): every function and argument.
