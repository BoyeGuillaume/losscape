# Introduction

losscape keeps track of your machine learning experiments: what each training run tried (its
config), what it measured over time (losses, accuracies, anything you log), and what it saved
(checkpoints). It's a server you run yourself, free, with a Python SDK that works like the
Weights & Biases one, and a web interface to look at, compare and share runs.

## How it fits together

```text
your training code ──lsc──▶ losscape server ──▶ Postgres    (accounts, projects, runs)
                                     │          └▶ ClickHouse  (metrics, console output)
browsers ───────────────────────────┘          └▶ storage     (checkpoints: a folder or S3)
```

- **The SDK** (`pip install losscape-sdk`, imported as `lsc`) records runs from your scripts.
  Logging never waits for the network: everything goes to a local log first, then to the server
  in the background, so a slow or unreachable server never slows training down, and nothing is
  lost if it's down.
- **The server** stores runs, serves the web interface, and checks who may see what. One server
  is enough for a team.
- **The web interface** shows runs as they happen: tables you can filter, live charts, console
  output, checkpoints, comparisons.

## What's in a run

| | |
|---|---|
| Config | What the run tries: learning rate, model size, dataset... Filter and compare runs on it |
| Metrics | Numbers over steps: `train/loss`, `val/acc`... |
| Summary | The run's headline figures, such as its best accuracy |
| Console | What it printed, as it printed it |
| System | CPU, memory, disk, network and NVIDIA GPUs, every few seconds |
| Environment | Git commit and uncommitted changes, command line, packages, hardware |
| Checkpoints | Folders saved at a step, to resume from or download later |

Runs belong to projects. Who may see a project, log to it or change it is set per project, by
its owner.

## Where to go next

- To log a first run on a server someone already set up: [Quickstart](quickstart.md).
- To set up a server: [Install with Docker](../server/install.md).
