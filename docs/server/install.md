# Install with Docker

The quickest way to a server of your own: three containers, started with Docker Compose. You
need Docker with Compose v2, and a few minutes for the first build. For a server without Docker,
or with databases elsewhere, see [Setting it up by hand](manual.md).

```sh
git clone https://github.com/BoyeGuillaume/losscape && cd losscape
docker compose up -d --build --wait
```

Open <http://localhost:8080> and create an account: **the first one becomes administrator**. It
needs the setup token the server printed when it started:

```sh
docker compose logs losscape | grep -A2 "setup token"
```

Then create a project, and log a first run: [Quickstart](../getting-started/quickstart.md).

This runs three containers: `losscape` (server and web UI, stateless), `postgres` (accounts,
projects, runs) and `clickhouse` (metrics and console output). The databases aren't reachable
from outside them. A small team fits on 4 vCPU and 8 GB of memory.

It listens on this machine only, in plain HTTP. Before others use it, read
[Before opening it to others](security.md), then set up [HTTPS](https.md).

## Using a published image

Instead of building, you can run the [image from Docker Hub](https://hub.docker.com/r/madproton/losscape).
In `.env`, next to `compose.yaml`, with the version you want:

```sh
LOSSCAPE_IMAGE=madproton/losscape:0.5.0
```

```sh
docker compose up -d --wait --no-build
```

Images exist for Intel and ARM Linux, as `<version>`, `<major>.<minor>` and `latest`. To upgrade,
change the version and run the same command (after a [backup](backups.md)). The databases are
started the same way, so everything else in these pages applies.
