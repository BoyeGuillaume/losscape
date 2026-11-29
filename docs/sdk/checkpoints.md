# Checkpoints

A checkpoint is what your script saves at a step, a folder or a single file, uploaded to the
server with its run: to resume a run from it, or to download its weights later. Starting and
logging a run are in [Logging runs](logging.md).

The server must have checkpoint storage set up. Without it, checkpoints stay in the local log.

## Logging a checkpoint

Save it however you like, then log the folder:

```python
torch.save(model.state_dict(), "ckpt/model.pt")
torch.save(optimizer.state_dict(), "ckpt/optim.pt")
run.log_checkpoint("ckpt/")              # at the step last logged
run.log_checkpoint("ckpt/", step=step)   # or at a step you choose
```

- **It's copied before `log_checkpoint()` returns**, into the run's local log, so your script can
  save over `ckpt/` straight away. On btrfs and XFS the copy is instant and takes no space.
  `move=True` hands the folder over instead: it's moved, and gone from where it was.
- **A single file works too**: `run.log_checkpoint("model.pt")` is a checkpoint with one file,
  `model.pt`.
- **It uploads in the background**, beside the metrics, which never wait for it. Files go in
  parts of 16 MiB, compressed with zstd when that saves at least 5% (configs, mostly-zero
  tensors), each part checked on arrival.
- **An interrupted upload resumes** where it stopped, with the run (resumed) or with `losscape
  sync`. The local copy is deleted once the server has all of it.
- **`finish()` waits for checkpoints** as long as they make progress, printing how far along they
  are. What isn't uploaded by then stays in the local log for `losscape sync`.
- **One checkpoint per step.** Logging a second one at a step whose first is still waiting to
  upload raises `FileExistsError`. If the server already has one at that step, it refuses the new
  one, which stays in the local log, with why, and isn't sent again. To replace a checkpoint,
  delete it on the server first ([Deleting](#deleting)), then log the new one.
- Links to folders inside the folder are left out; links to files are followed. An empty folder
  raises an error.

Without `step`, the checkpoint goes at the step of the last `log()`: `run.step - 1`.

## Resuming from a checkpoint

After a preempted or crashed job, continue the same run and load its last checkpoint:

```python
import lsc
import torch

run = lsc.init(project="mnist", id=run_id, resume=True)
start = 0
if (ckpt := run.latest_checkpoint()) is not None:
    state = torch.load(ckpt / "model.pt")
    model.load_state_dict(state)
    start = run.step

for step in range(start, 10_000):
    ...
```

- `run.latest_checkpoint()` gives the run's last checkpoint as a local folder, or `None` if it has
  none. `run.checkpoint(step)` gives the one at `step`, or raises `KeyError`.
- A checkpoint still on this machine (not uploaded yet) is used as it is, linked rather than
  copied. Others are downloaded, which needs an online run.
- Both go to `checkpoint-cache/<run id>/<step>` in the local log folder (`./.losscape`, or
  `LOSSCAPE_DIR`), and are kept there until you delete them: asking again costs nothing.

Where to get `run_id`, and what resuming does to steps and the config:
[Resuming a run](offline.md#resuming-a-run).

## Links

Each checkpoint has a link through the server, whatever the storage behind it. Copy it from the
run's Checkpoints tab ([Runs](../ui/runs.md)):

```text
https://losscape.example.com/ckpt/mnist/brave-falcon-42:3000
```

The part after `/ckpt/` is `<project>/<run>:<which>`:

- **The run** is its name, if no other run of the project has it (otherwise the link says so, and
  lists their ids); `@<alias>`, an alias given to it on its page; or its id.
- **Which checkpoint** is a step (`3000`, or `3_000`), `latest` for the run's last one, or `best`
  for its best one by the metric chosen in the project's settings
  ([Projects](../ui/projects.md#checkpoint-retention)). `latest` and `best` can name another
  checkpoint later; a step can, if its checkpoint is deleted and another uploaded.
- **`/ckpt/<checkpoint id>`** names one checkpoint for good.

A link alone gives the whole checkpoint, as a tar archive; `<link>/<path>` gives one file. Both
take an API key, and support HTTP ranges, so an interrupted download can resume:

```sh
curl -H "Authorization: Bearer $LOSSCAPE_API_KEY" \
  https://losscape.example.com/ckpt/mnist/@baseline:latest | tar -x
curl -H "Authorization: Bearer $LOSSCAPE_API_KEY" -O \
  https://losscape.example.com/ckpt/mnist/@baseline:best/model.pt
```

Who can download: the project's owner, editors and viewers. Guests see runs and charts, not
checkpoints.

## Downloading with the SDK

`lsc.Api().checkpoint()` takes a link, the part after `/ckpt/`, or a checkpoint id:

```python
import lsc

api = lsc.Api()
ckpt = api.checkpoint("https://losscape.example.com/ckpt/mnist/brave-falcon-42:latest")
folder = ckpt.download()                    # checkpoints/<run id>/<step>
folder = ckpt.download("weights/", files="model.pt")
```

- `download(to, files)` downloads into the folder `to` (default `checkpoints/<run id>/<step>`), all
  files or only `files` (a path, or several, as in `ckpt.files`), and returns the folder. A path
  that isn't in the checkpoint raises `KeyError`.
- Each file is checked against its BLAKE3 as it downloads; a mismatch raises `lsc.api.ApiError`
  and leaves nothing behind. An interrupted download keeps what it got, as `<file>.part`, and the
  next one asks for the rest.

By run, rather than by link:

```python
run = api.run("01a2272071f676b7bcb82a7e0688a893")
run.checkpoints              # all of them, by step
run.checkpoint(3000)         # one; KeyError if there's none
```

Each checkpoint has `step`, `size` and `stored_size` (bytes, before and after compression),
`file_count`, `files`, `created_at`, `url` and `permanent_url` (its links by name and by id),
`important`, `best`, `expires_at`, `digest` and `corrupt`. All of them:
[Python SDK reference](../reference/sdk.md#lscapicheckpoint).

## Hashes

Checkpoints are hashed with BLAKE3, by the server, as each upload goes through it:

- **Each file** has its BLAKE3, as `b3sum` gives it: `ckpt.files` lists `path`, `size` and
  `blake3`. Downloads with the SDK are checked against it.
- **The checkpoint** has a `digest`: the BLAKE3 of its files listed as `b3sum` lists them
  (`<hash>  <path>`, a line each, by path). It changes if any file's content, path or presence
  does.

The server checks what storage gives back against these on every read. If it ever changed,
downloads fail rather than give it out, and `ckpt.corrupt` says what happened.

## Important checkpoints

An important checkpoint is never deleted by the project's retention:

```python
ckpt.set_important()          # set_important(False) to undo
```

It needs edit rights on the project. You can also mark checkpoints important on the run's
Checkpoints tab.

## Retention

By default, a project keeps checkpoints until someone deletes them. Its owner can choose to delete
them a number of days after their upload instead, except:

- the ones marked important;
- if chosen, each run's last checkpoint;
- if chosen, each run's best checkpoint by a metric: the one where the metric's value, as last
  logged by its step, is lowest or highest.

`ckpt.expires_at` says when retention will delete a checkpoint (`None` if it won't), and
`ckpt.best` whether it's its run's best. Owners set retention in the web interface:
[Checkpoint retention](../ui/projects.md#checkpoint-retention).

## Deleting

```python
ckpt.delete()
```

This deletes it from the server, for good. It needs edit rights on the project. Deleting a
checkpoint frees its step for another one.
