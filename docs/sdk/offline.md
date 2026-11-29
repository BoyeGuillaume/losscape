# Offline runs, resuming and sync

Training never waits for the server, and a server that's down loses nothing: every run is written
to a local log first, and uploaded from there. This page says what happens when the upload can't
keep up, how to upload later with `losscape sync`, and how to continue a run that stopped.

## The local log

Each run is written to `./.losscape/runs/<run id>/`, in the working directory, as it logs: its
metrics, config, summary and console output in batches of 100 ms, then its checkpoints. The
upload reads from there, and the run's folder is deleted once the server has everything.

- Choose the folder with `dir=` or `LOSSCAPE_DIR`. `losscape sync` must be pointed at the same one.
- On Linux and macOS, it's readable only by you.
- It's worth adding `.losscape/` to your `.gitignore`.
- `run.dir` is the run's own folder.

## When the server can't be reached

While the run goes on, the upload retries, waiting a little longer each time (up to 10 seconds
between tries), for as long as the run lasts. Logging carries on meanwhile, into the local log.

When the run finishes, `finish()` waits up to 60 seconds for the rest (`timeout=`, or
`LOSSCAPE_FINISH_TIMEOUT`). What isn't through by then stays in the local log, and it says so:

```text
losscape: run brave-falcon-42: 12 batch(es) not uploaded yet (...Connection refused...); saved in .losscape/runs/01a2272071f676b7bcb82a7e0688a893.
losscape: upload it with `losscape sync`
```

`finish()` then returns `"saved_locally"`. Upload it with [`losscape sync`](#uploading-with-losscape-sync)
once the server is back.

### When the server refuses

A refusal isn't retried: a project that doesn't exist (or that you aren't an editor of), a
revoked key, a run id already used. The upload stops, logging carries on into the local log, and
`finish()` returns `"failed"`:

```text
losscape: upload stopped: server rejected runs/init: unknown_project: project "mnist" does not exist; create it in the web UI first. Logging continues to .losscape/runs/01a2272071f676b7bcb82a7e0688a893; upload it later with `losscape sync`.
```

Nothing is lost: fix the cause (create the project, `losscape login` with a new key), then run
`losscape sync`.

## When the process is killed

A process killed outright, by `kill -9`, the out-of-memory killer or a preempted job, loses at most
the last 100 ms of logging. The rest is in the local log, with any checkpoint already logged.

On the server, the run shows as crashed after 2 minutes without news. `losscape sync` uploads what
was left and ends it as killed. To continue it instead, [resume it](#resuming-a-run): the run
picks up where its local log stops, and uploads that too.

## Offline mode

On a machine with no connection at all, write runs to the local log only:

```sh
LOSSCAPE_MODE=offline python train.py
```

or `lsc.init(..., mode="offline")`. No API key is needed, nothing is sent, and `finish()` returns
`"saved_locally"`. Then upload from a machine that reaches the server, with the `.losscape` folder
copied there if needed:

```sh
losscape sync
```

Offline, an abort from the web interface can't reach the run, and `latest_checkpoint()` only
finds checkpoints still on this machine.

## Uploading with losscape sync

`losscape sync` uploads every run left in the local log of the current folder, whatever left it
there: offline mode, a server that was down, a killed process, a refusal since fixed.

```sh
losscape sync
losscape sync --dir /scratch/me/.losscape --server https://losscape.example.com
```

```text
01a2272071f676b7bcb82a7e0688a893  uploaded
01a22720721f71f1ae96f2607dfd32bc  in_use: still open in another process
01a22720732a7d0a91b3c4e5f6a7b8c9  failed: server unreachable: ...
```

- It takes the server and key like `lsc.init()` does: `--server` and `--api-key`, then
  `LOSSCAPE_SERVER` and `LOSSCAPE_API_KEY`, then `losscape login`'s
  ([The command line](cli.md#where-the-server-and-key-come-from)). The folder is `--dir`, else
  `LOSSCAPE_DIR`, else `./.losscape`.
- An uploaded run's folder is deleted. A run still running is left to its own process
  (`in_use`). A run the server can't be reached for, within 30 seconds, is left for next time.
- It resumes where an earlier upload stopped, and running it again never stores anything twice.
- A run whose process died without finishing is ended as killed.
- A checkpoint the server refused (one already at its step, say) is kept, with the run's folder,
  until you delete it: the run is listed as `failed`, with the folder its files are in.
- It exits with 0 when every run is uploaded (or still in use), 1 if one failed, 2 without an API
  key.

## Resuming a run

To continue a run that stopped, a job preempted or a script that crashed, start it again with its
id and `resume=True`:

```python
run = lsc.init(project="mnist", id="01a2272071f676b7bcb82a7e0688a893", resume=True)
```

```text
losscape: run brave-falcon-42 (01a2272071f676b7bcb82a7e0688a893) in project mnist -> https://losscape.example.com, resuming at step 5000
```

- **Steps** continue after the highest step logged, on the server or in the local log:
  `run.step` is where to start your loop.
- **The config** you pass is merged into the run's.
- **The console** output continues after what was already recorded.
- **The name**, tags, group and notes stay those of the run's first start.
- The run is running again, and no longer archived if it was.

The id is `run.id`, shown on the run's page and printed by `lsc.init()`. It's an id from
`lsc.new_run_id()`, with or without dashes: anything else raises `ValueError`, or is refused by
the server. Use the same project as before.

Online, `init()` asks the server where the run stopped before returning: it raises
`RuntimeError` if the server can't be reached within 15 seconds, or refuses. Offline, resuming
needs the run's local log on this machine.

Without `resume=True`, an id the server already has is refused, and the data stays in the local
log. A run can only be open in one process at a time: a second `init()` with its id raises
`RuntimeError`.

### A job that may be restarted

For a job a scheduler can preempt and requeue, choose the id at the first start and keep it, next
to the checkpoints:

```python
from pathlib import Path

import lsc

id_file = Path("run_id.txt")
resume = id_file.exists()
run_id = id_file.read_text().strip() if resume else lsc.new_run_id()
id_file.write_text(run_id)

run = lsc.init(project="mnist", id=run_id, resume=resume)
if (ckpt := run.latest_checkpoint()) is not None:
    load(ckpt)
for step in range(run.step, 10_000):
    ...
```

Loading from a checkpoint: [Resuming from a checkpoint](checkpoints.md#resuming-from-a-checkpoint).
