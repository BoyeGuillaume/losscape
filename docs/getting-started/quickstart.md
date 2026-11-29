# Quickstart

From nothing to a run on the server, in a few minutes. You need Python 3.10 or newer, and an
account on a losscape server: if there's none yet, [install one](../server/install.md) first.

## 1. Install the SDK

Where your training runs:

```sh
pip install losscape-sdk
```

The package is `losscape-sdk`, imported as `lsc`. The package named plain `losscape` on PyPI is
an unrelated project. Wheels exist for Linux (x86-64 and ARM, glibc 2.28 or newer), macOS on
Apple silicon and Windows on x86-64; elsewhere, see [Other systems](#other-systems).

## 2. Log in

Create an API key in the web interface, under **Settings**, **API keys**, then:

```sh
losscape login https://losscape.example.com
```

and paste the key when asked. It's checked, then saved for your user only: every script on this
machine uses it from then on. For batch jobs and CI, environment variables work too, and win
over the saved login:

```sh
export LOSSCAPE_SERVER=https://losscape.example.com
export LOSSCAPE_API_KEY=df_...
```

More in [The command line](../sdk/cli.md).

## 3. Create a project

In the web interface, **New project** in the sidebar. The SDK logs to existing projects only. If
the server asks an administrator to approve new projects, ask for one there, and wait for the
answer.

## 4. Log a run

```python
import lsc

with lsc.init(project="my-project", config={"lr": 1e-3, "batch_size": 64}) as run:
    for step in range(1000):
        loss = 1 / (step + 1)
        run.log({"train/loss": loss, "val": {"acc": 1 - loss}})
    run.summary["best_loss"] = loss
```

Use the name of your project. The run shows up in the web interface while it runs, with its
charts updating live. `lsc.init()` and everything it records: [Logging runs](../sdk/logging.md).

## Other systems

For a system without a wheel, or to run unreleased code, build one from the repository. It needs
Rust and [uv](https://docs.astral.sh/uv/):

```sh
make wheel
pip install target/dist/losscape_sdk-*.whl
```

A wheel only works on systems like the one that built it: same operating system and processor,
and at least the same glibc version on Linux. For a cluster, build on the oldest system you need
to support, or install from source there: `pip install ./sdk/python`.

## If the server's certificate is from your own CA

The SDK trusts what the system trusts. See [Training machines and your
CA](../server/https.md#training-machines-and-your-ca).
