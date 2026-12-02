"""What the demo projects share: the SDK's protocol, spoken directly so runs can be dated in
the past (the SDK stamps "now"), checkpoints, system metrics, module trees, and putting the
runs at their real times afterwards (in the database: a development server's only).
"""

import gzip
import json
import math
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path

import blake3

ROOT = Path(__file__).resolve().parents[2]
DAY = 86_400_000
HOUR = 3_600_000

pb = None  # the protocol's messages, from load_protocol()


def load_protocol():
    """Compiles proto/losscape/v1/*.proto (with grpcio-tools) and imports its messages."""
    global pb
    out = Path(tempfile.mkdtemp(prefix="losscape-demo-proto-"))
    subprocess.run(
        [sys.executable, "-m", "grpc_tools.protoc", f"-I{ROOT / 'proto'}", f"--python_out={out}"]
        + [str(p) for p in (ROOT / "proto/losscape/v1").glob("*.proto")],
        check=True,
    )
    for d in (out / "losscape", out / "losscape/v1"):
        (d / "__init__.py").touch()
    sys.path.insert(0, str(out))
    from losscape.v1 import ingest_pb2

    pb = ingest_pb2
    return pb


class Server:
    """A server, with an API key: protobuf for runs, JSON for the rest."""

    def __init__(self, url: str, key: str) -> None:
        self.url = url.rstrip("/")
        self.key = key

    def send(self, path: str, message) -> bytes:
        req = urllib.request.Request(
            f"{self.url}/api/v1/{path}",
            data=message.SerializeToString(),
            method="POST",
            headers={
                "Authorization": f"Bearer {self.key}",
                "Content-Type": "application/x-protobuf",
                "x-losscape-protocol": "1",
            },
        )
        with urllib.request.urlopen(req, timeout=120) as res:
            return res.read()

    def api(self, method: str, path: str, body=None, raw: bytes | None = None, headers=None):
        data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
        all_headers = {"Authorization": f"Bearer {self.key}", **(headers or {})}
        if raw is None and body is not None:
            all_headers["Content-Type"] = "application/json"
        req = urllib.request.Request(
            f"{self.url}/api/v1/{path}", data=data, method=method, headers=all_headers
        )
        with urllib.request.urlopen(req, timeout=120) as res:
            text = res.read()
            return json.loads(text) if text else None


def uuid7(ms: int) -> uuid.UUID:
    """A UUIDv7 for a time in the past: a run's id carries its start."""
    rand = random.getrandbits(74)
    value = (ms & ((1 << 48) - 1)) << 80
    value |= 0x7 << 76
    value |= (rand >> 62) << 64
    value |= 0b10 << 62
    value |= rand & ((1 << 62) - 1)
    return uuid.UUID(int=value)


def stamp(ms: float) -> str:
    """A time as logs print it (UTC)."""
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(ms / 1000))


class Run:
    """A run being made: its points and console lines, sent in batches."""

    def __init__(self, server: Server, spec: dict) -> None:
        self.server = server
        self.spec = spec
        self.id = uuid7(spec["start_ms"])
        self.seq = 0
        self.points: list[tuple[str, int, int, float]] = []
        self.console: list[tuple[int, int, str]] = []
        self.line = 0

    def init(self, project: str, environment) -> None:
        s = self.spec
        self.server.send(
            "runs/init",
            pb.RunInit(
                run_id=self.id.bytes,
                project=project,
                name=s["name"],
                group=s.get("group", ""),
                tags=s["tags"],
                notes=s.get("notes", ""),
                config_json=json.dumps(s["config"]),
                client_time_ms=s["start_ms"],
                environment=environment,
            ),
        )

    def log(self, key: str, step: int, t: float, value: float) -> None:
        self.points.append((key, int(step), int(t), float(value)))
        if len(self.points) > 150_000:
            self.flush()

    def say(self, t: float, text: str, stderr: bool = False) -> None:
        self.console.append((int(t), 2 if stderr else 1, text))

    def describe_model(self, description: dict, t: float) -> None:
        """As `run.describe_model(model, args=...)` does: the description, and its figures as
        metrics at step 0 (in the run's summary too, as their last values)."""
        self.model_metrics = model_metrics(description)
        for key, value in self.model_metrics.items():
            self.log(key, 0, t, value)
        self.flush(models={"model": description})

    def flush(self, summary=None, models=None) -> None:
        if summary is not None:
            summary = {**getattr(self, "model_metrics", {}), **summary}
        while self.points or self.console or summary or models:
            chunk, self.points = self.points[:200_000], self.points[200_000:]
            lines, self.console = self.console[:20_000], self.console[20_000:]
            keys = sorted({p[0] for p in chunk})
            index = {k: i for i, k in enumerate(keys)}
            console = []
            for t, stream, text in lines:
                console.append(pb.ConsoleLine(line=self.line, time_ms=t, stream=stream, text=text))
                self.line += 1
            self.server.send(
                "ingest",
                pb.LogBatch(
                    run_id=self.id.bytes,
                    seq=self.seq,
                    scalars=pb.ScalarColumns(
                        keys=keys,
                        key_idx=[index[p[0]] for p in chunk],
                        step=[p[1] for p in chunk],
                        time_ms=[p[2] for p in chunk],
                        value=[p[3] for p in chunk],
                    ),
                    console=console,
                    confirmed_below=self.seq,
                    summary_json=json.dumps(summary) if summary else "",
                    models_json=json.dumps(models) if models else "",
                ),
            )
            self.seq += 1
            summary = models = None

    def finish(self, state: str, end_ms: int) -> None:
        """Ends it as `finished`, `failed` or `killed`; a crashed run just stops."""
        if state == "crashed":
            return
        self.server.send(
            "runs/finish",
            pb.RunFinish(
                run_id=self.id.bytes,
                state={"finished": 1, "failed": 2, "killed": 3}[state],
                exit_code={"finished": 0, "failed": 1, "killed": 130}[state],
                client_time_ms=end_ms,
                last_seq=self.seq - 1,
            ),
        )

    def checkpoint(self, step: int, files: dict[str, bytes]) -> str:
        """Uploads files as a checkpoint at `step` (each under 16 MiB: one part); its id."""
        created = self.server.api(
            "POST",
            f"runs/{self.id}/checkpoints",
            {
                "step": step,
                "files": [
                    {
                        "path": path,
                        "size": len(data),
                        "blake3": blake3.blake3(data).hexdigest(),
                        "compression": "none",
                        "parts": 1,
                    }
                    for path, data in files.items()
                ],
            },
        )
        for i, data in enumerate(files.values()):
            self.server.api(
                "PUT",
                f"checkpoints/{created['id']}/files/{i}/parts/0",
                raw=data,
                headers={
                    "x-losscape-blake3": blake3.blake3(data).hexdigest(),
                    "Content-Type": "application/octet-stream",
                },
            )
        self.server.api("POST", f"checkpoints/{created['id']}/commit")
        return created["id"]


def traceback(lines: list[str]):
    """A run's last lines, on stderr, `{step}` and `{time}` filled in: for `ending`."""
    return lambda end, step: [
        (end + 200 * i, line.format(step=step, time=stamp(end + 200 * i)), True)
        for i, line in enumerate(lines)
    ]


def system(run: Run, rng, start: int, end: int, gpus: int, util: float) -> None:
    """CPU, memory, network, disk and each GPU, every minute, stepped by Unix time."""
    normal = rng.standard_normal
    t = start + 30_000
    while t < end:
        sec = t // 1000
        busy = 1.0 if t > start + 90_000 else 0.15
        run.log("system/cpu/util", sec, t, max(0, 38 * busy + 4 * normal()))
        run.log("system/cpu/process", sec, t, max(0, 610 * busy + 30 * normal()))
        run.log("system/memory/usage", sec, t, 31 + 6 * busy + normal())
        run.log("system/memory/process", sec, t, (58 + 9 * busy) * 2**30 + 2**28 * normal())
        run.log("system/network/recv", sec, t, max(0, 2.1e9 * busy * (1 + 0.1 * normal())))
        run.log("system/network/sent", sec, t, max(0, 1.9e9 * busy * (1 + 0.1 * normal())))
        run.log("system/disk/read", sec, t, max(0, 9.5e8 * busy * (1 + 0.2 * normal())))
        for g in range(gpus):
            u = max(0, min(100, util * busy + 3 * normal()))
            run.log(f"system/gpu{g}/util", sec, t, u)
            run.log(f"system/gpu{g}/memory", sec, t, (61 + 4 * busy + 0.3 * normal()) * 2**30)
            run.log(f"system/gpu{g}/memory_usage", sec, t, 77 + 4 * busy + 0.4 * normal())
            run.log(f"system/gpu{g}/power", sec, t, 80 + 300 * busy * u / 100 + 6 * normal())
            run.log(f"system/gpu{g}/temp", sec, t, 34 + 30 * busy * u / 100 + normal())
        t += 60_000


def environment(spec: dict, *, gpu: str, cpu: dict, packages: list[str], details: dict):
    """What the SDK records about where a run ran."""
    node = spec["node"]
    return pb.RunEnvironment(
        hostname=node,
        command=spec["command"],
        python_version="3.11.10",
        sdk_version="0.3.0",
        git_remote=spec["remote"],
        git_commit=spec["commit"],
        git_dirty=spec.get("dirty", False),
        git_diff=spec.get("diff", ""),
        details_json=json.dumps(
            {
                "hostname": node,
                "os": {
                    "name": "Ubuntu",
                    "version": "Linux (Ubuntu 22.04.5 LTS)",
                    "kernel": "5.15.0-126-generic",
                    "arch": "x86_64",
                },
                "cpu": cpu,
                "gpu": {
                    "driver": "550.127.05",
                    "cuda_driver": "12.4",
                    "devices": [{"name": gpu, "memory_gb": 80.0}] * spec["gpus"],
                },
                "python_version": "3.11.10",
                "sdk_version": "0.3.0",
                "packages": packages,
                "git_branch": spec.get("branch", "main"),
                "console": {"captured": True},
                **details,
            }
        ),
    )


# ---- Module trees (what run.describe_model() records) --------------------------------------


def leaf(name, cls, params, extra=None, inp=None, out=None, tensors=None):
    node = {"name": name, "class": cls, "params": params, "trainable": params}
    for key, value in (("extra", extra), ("input", inp), ("output", out), ("tensors", tensors)):
        if value:
            node[key] = value
    return node


def group(name, cls, children, inp=None, out=None):
    node = {
        "name": name,
        "class": cls,
        "params": sum(c["params"] * c.get("repeat", 1) for c in children),
        "trainable": sum(c["trainable"] * c.get("repeat", 1) for c in children),
        "children": children,
    }
    if inp:
        node["input"] = inp
    if out:
        node["output"] = out
    return node


def folded(blocks):
    """Identical numbered blocks after the first shown as one, as the SDK folds them."""
    first, rest = blocks[0], blocks[1:]
    out = [first]
    if rest:
        second = dict(rest[0])
        second["repeat"] = len(rest)
        second["last"] = rest[-1]["name"]
        second["names"] = [b["name"] for b in rest]
        out.append(second)
    return out


def weight(shape, trainable=True):
    return {"name": "weight", "shape": shape, "trainable": trainable}


def linear(name, i, o, bias=True):
    return leaf(
        name,
        "Linear",
        i * o + (o if bias else 0),
        f"in_features={i}, out_features={o}, bias={bias}",
        tensors=[weight([o, i])],
    )


def layer_norm(name, d):
    return leaf(name, "LayerNorm", 2 * d, f"({d},), eps=1e-06, elementwise_affine=True")


# ---- After the upload: real times ----------------------------------------------------------


def database_url() -> str:
    """DATABASE_URL, from the environment or the repository's .env."""
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    env = ROOT / ".env"
    for line in env.read_text().splitlines() if env.exists() else []:
        if line.startswith("DATABASE_URL="):
            return line.split("=", 1)[1].strip().strip('"')
    sys.exit("DATABASE_URL: set it, or have it in .env (a development server's database)")


def backdate(runs: list[dict]) -> None:
    """Puts runs (and their checkpoints) at their times: the server stamps when it received
    them. Removes the notifications they caused: seeding isn't news."""
    import psycopg

    with psycopg.connect(database_url()) as db:
        for run in runs:
            start, end = run["start_ms"] / 1000, run["end_ms"] / 1000
            db.execute(
                """UPDATE runs SET
                       created_at = to_timestamp(%s), client_created_at = to_timestamp(%s),
                       heartbeat_at = to_timestamp(%s), updated_at = to_timestamp(%s),
                       finished_at = CASE WHEN state = 'running' THEN NULL
                                          ELSE to_timestamp(%s) END,
                       crash_notified_at = CASE WHEN state = 'running' THEN now() END
                   WHERE id = %s""",
                (start, start, end, end, end, run["id"]),
            )
            for step, at_ms in run.get("checkpoints", []):
                db.execute(
                    """UPDATE checkpoints SET created_at = to_timestamp(%s),
                           committed_at = to_timestamp(%s)
                       WHERE run_id = %s AND step = %s""",
                    (at_ms / 1000 - 60, at_ms / 1000, run["id"], step),
                )
        db.execute("DELETE FROM notifications WHERE run_id = ANY(%s)", ([r["id"] for r in runs],))


# ---- FLOPs of a described model (what the SDK counts in a forward pass) ---------------------


def _positions(shape: str | None) -> tuple[int, int, int] | None:
    """(positions, sequence, width) a shape like "[256, 64, 56, 56]" or "[8, 2048, 768]" is:
    images by pixel, sequences by token, vectors once."""
    if not shape or not shape.startswith("["):
        return None
    try:
        dims = [int(d) for d in shape.strip("[]").split(",")]
    except ValueError:
        return None
    if len(dims) == 4:
        return dims[0] * dims[2] * dims[3], dims[2] * dims[3], dims[1]
    if len(dims) == 3:
        return dims[0] * dims[1], dims[1], dims[2]
    if len(dims) == 2:
        return dims[0], 1, dims[1]
    return None


def add_flops(description: dict, *, experts_active: float = 1.0) -> dict:
    """Each module's forward FLOPs and the order modules run in, estimated as PyTorch's counter
    would count them: a layer, 2 per weight per position it's applied at (pixels, tokens);
    attention, also its two matrix products; lookups and loose parameters, nothing. In a
    mixture of experts, experts run on `experts_active` of the tokens."""
    order = iter(range(1_000_000))

    def visit(node: dict, context: tuple[int, int, int], scale: float) -> int:
        node["order"] = next(order)
        context = _positions(node.get("output")) or context
        positions, sequence, _ = context
        if node["name"] == "experts":
            scale *= experts_active
        children = node.get("children", [])
        total = sum(visit(c, context, scale) * c.get("repeat", 1) for c in children)
        own = node["params"] - sum(c["params"] * c.get("repeat", 1) for c in children)
        if node["class"] not in ("Embedding", "Parameter") and own > 0:
            total += int(2 * own * positions * scale)
        elif node["class"] == "Linear" and not children:
            # A head tied to the embedding: no weights of its own, all of the compute.
            sizes = dict(
                part.strip().split("=", 1)
                for part in node.get("extra", "").split(",")
                if "_features=" in part
            )
            if sizes:
                total += int(
                    2 * int(sizes["in_features"]) * int(sizes["out_features"]) * positions * scale
                )
        if "Attention" in node["class"] and sequence > 1:
            # Scores and their weighted sum: 2 matmuls of tokens x tokens x width.
            width = next(
                (
                    t["shape"][1]
                    for c in children
                    for t in c.get("tensors", [])
                    if len(t["shape"]) == 2
                ),
                0,
            ) or int(math.sqrt(max(1, own)))
            total += int(2 * 2 * positions * sequence * width * scale)
        node["flops"] = total
        return total

    given = description.get("input", "")
    if given.count(",") == 1:
        # Token ids, "[batch, sequence]": positions are its tokens.
        batch, seq = (int(d) for d in given.strip("[]").split(","))
        context = (batch * seq, seq, 0)
    else:
        context = _positions(given) or (1, 1, 1)
    description["flops"] = visit(description["tree"], context, 1.0)
    return description


# ---- Real models (from make_models.py) -------------------------------------------------------

MODELS = Path(__file__).parent / "models"
#: The batch they were described with.
MODELS_BATCH = 5


def real_model(description: dict, key: str) -> dict:
    """The description with what the SDK recorded of the real architecture `key` (its modules,
    FLOPs and computation graph), for the description's own batch; as it was if there's none."""
    path = MODELS / f"{key}.json.gz"
    if not path.exists():
        return description
    real = json.loads(gzip.decompress(path.read_bytes()))
    batch = int(description["input"].strip("[").split(",")[0])
    scale = batch / MODELS_BATCH

    def shape(text):
        return re.sub(rf"\[{MODELS_BATCH}, ", f"[{batch}, ", text)

    def visit(node):
        for field in ("input", "output"):
            if field in node:
                node[field] = shape(node[field])
        if "flops" in node:
            node["flops"] = int(node["flops"] * scale)
        for child in node.get("children", []):
            visit(child)

    visit(real["tree"])
    out = dict(description)
    for field in ("tree", "params", "trainable_params", "buffers", "framework"):
        out[field] = real[field]
    out["input"] = shape(real["input"])
    out["output"] = shape(real.get("output", description["output"]))
    if "flops" in real:
        out["flops"] = int(real["flops"] * scale)
    if "graph" in real:
        graph = real["graph"]
        for node in graph["nodes"]:
            if "shape" in node:
                node["shape"] = shape(node["shape"])
        graph["modules"] = {
            p: [cls, None if f is None else int(f * scale)]
            for p, (cls, f) in graph["modules"].items()
        }
        out["graph"] = graph
    return out


def model_metrics(description: dict) -> dict:
    """What the SDK logs of a described model, named as it does for one called `model`."""
    keys = ["params", "trainable_params", "size_bytes", "flops"]
    return {f"model/{k}": description[k] for k in keys if k in description}
