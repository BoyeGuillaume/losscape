# Operating it

## Health and logs

| | |
|---|---|
| `GET /healthz` | The process is up |
| `GET /readyz` | Both databases answer; what the container health check uses |
| `docker compose logs -f losscape` | Logs (`RUST_LOG=debug` for more) |
| `docker compose ps` | What runs, healthy or not, and which ports are open |

## Stopping and restarting

| | |
|---|---|
| `docker compose restart losscape` | Restarts the server only |
| `docker compose down` | Stops everything, keeps the data |
| `docker compose down -v` | **Deletes all data** |

Stopping is safe at any time. The server writes what's queued, then exits. SDKs keep everything
in a local log until the server confirms it's stored, and retry for as long as it takes, so runs
in progress lose nothing while it's down, whether it's restarting or being upgraded.

## Checkpoint storage

What runs upload with `run.log_checkpoint()` goes to `LOSSCAPE_STORAGE`: the `checkpoints`
volume of `compose.yaml` by default, or an S3-compatible store (`s3://bucket/prefix`, with the
`AWS_*` settings in `.env`). Either way, everything goes through the server, which checks who
asks: clients never reach the storage or its credentials.

Plan the disk or the bucket for them: checkpoints are large, and kept until deleted. With Adam, a
checkpoint of weights and optimizer state is about three times the weights (12 bytes per
parameter in fp32: 1.2 GB for 100M parameters), stored a little smaller (zstd saves about 7% on
fp32, more on bf16). The runs table's Checkpoints column shows what each run keeps.

Project owners can have old checkpoints deleted by themselves, after so many days, except the
important ones and each run's last and best: see
[Checkpoint retention](../ui/projects.md#checkpoint-retention). Files are deleted from storage
shortly after their checkpoint, run or project is.

Checkpoint links (`/ckpt/…`) are served by the server like the API. A proxy in front passes them
through, with large bodies and no buffering.

## Licenses of what's inside

The About page (`/about`, for anyone who can reach the server, signed in or not) lists the
versions and licenses of the server's and web interface's libraries, with the full texts at
`/THIRD-PARTY-NOTICES-SERVER.txt` and `/THIRD-PARTY-NOTICES.txt`. Running from source rather than
the image, `make server-notices` adds the server's after building the web interface. The SDK's
wheel has its own inside its package. Builds fail on a dependency whose license isn't allowed:
see `scripts/third_party_notices.py` and `web/third-party-notices.ts`.
