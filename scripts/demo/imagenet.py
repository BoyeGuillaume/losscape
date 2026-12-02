"""`imagenet-long-run`: image classifiers on ImageNet-1k, from a 310-step debug run to a
3.5M-step one over 17 days: ResNets, ViTs, ConvNeXt; a noisy run, a diverged one, a crash,
a stopped one, preemptions and loss spikes. No checkpoints.
"""

import math
import random

import numpy as np

from .common import (
    DAY,
    HOUR,
    Run,
    add_flops,
    environment,
    folded,
    group,
    layer_norm,
    leaf,
    linear,
    real_model,
    stamp,
    system,
    traceback,
    weight,
)

PROJECT = "imagenet-long-run"
DEFINITIONS = [
    {"name": "val/acc1", "kind": "describe", "spec": {"important": True, "direction": "max"}},
    {"name": "val/acc5", "kind": "describe", "spec": {"direction": "max"}},
    {"name": "val/loss", "kind": "describe", "spec": {"direction": "min"}},
    {"name": "train/loss", "kind": "describe", "spec": {"direction": "min"}},
]
PACKAGES = [
    "numpy==2.1.3",
    "pillow==11.0.0",
    "pyyaml==6.0.2",
    "timm==1.0.12",
    "torch==2.5.1+cu124",
    "torchvision==0.20.1+cu124",
    "nvidia-dali-cuda120==1.44.0",
    "losscape-sdk==0.3.0",
    "einops==0.8.0",
    "tqdm==4.67.1",
]

rng = np.random.default_rng(7)


# ---- Models ---------------------------------------------------------------------------------


def conv(name, cin, cout, k, stride=1, bias=False):
    pad = k // 2
    extra = (
        f"{cin}, {cout}, kernel_size=({k}, {k}), stride=({stride}, {stride})"
        + (f", padding=({pad}, {pad})" if pad else "")
        + ("" if bias else ", bias=False")
    )
    params = cin * cout * k * k + (cout if bias else 0)
    return leaf(name, "Conv2d", params, extra, tensors=[weight([cout, cin, k, k])])


def bn(name, c):
    return leaf(
        name,
        "BatchNorm2d",
        2 * c,
        f"{c}, eps=1e-05, momentum=0.1, affine=True, track_running_stats=True",
        tensors=[
            weight([c]),
            {"name": "bias", "shape": [c], "trainable": True},
            {"name": "running_mean", "shape": [c], "buffer": True},
            {"name": "running_var", "shape": [c], "buffer": True},
        ],
    )


def describe(tree, batch, gflops, cls, key=None):
    params = tree["params"]
    estimated = add_flops(
        {
            "class": cls,
            "params": params,
            "trainable_params": tree["trainable"],
            "buffers": 0 if cls != "ResNet" else 53_120,
            "size_bytes": params * 4,
            "dtypes": ["float32"],
            "devices": ["cuda:0"],
            "wrappers": ["DistributedDataParallel"],
            "input": f"[{batch}, 3, 224, 224]",
            "output": f"[{batch}, 1000]",
            "flops": int(gflops * 1e9 * batch),
            "step": 0,
            "tree": tree,
        }
    )
    return real_model(estimated, key) if key else estimated


def resnet(depth, batch):
    layers = {18: [2, 2, 2, 2], 50: [3, 4, 6, 3], 152: [3, 8, 36, 3]}[depth]
    bottleneck = depth >= 50
    expansion = 4 if bottleneck else 1
    relu = leaf("relu", "ReLU", 0, "inplace=True")
    children = [
        {**conv("conv1", 3, 64, 7, 2), "output": f"[{batch}, 64, 112, 112]"},
        bn("bn1", 64),
        relu,
        leaf("maxpool", "MaxPool2d", 0, "kernel_size=3, stride=2, padding=1"),
    ]
    cin, size = 64, 56
    for i, (n, width) in enumerate(zip(layers, [64, 128, 256, 512], strict=True)):
        blocks = []
        for b in range(n):
            stride = 2 if (b == 0 and i > 0) else 1
            out = width * expansion
            if bottleneck:
                parts = [
                    conv("conv1", cin, width, 1),
                    bn("bn1", width),
                    conv("conv2", width, width, 3, stride),
                    bn("bn2", width),
                    conv("conv3", width, out, 1),
                    bn("bn3", out),
                    relu,
                ]
            else:
                parts = [
                    conv("conv1", cin, width, 3, stride),
                    bn("bn1", width),
                    relu,
                    conv("conv2", width, width, 3),
                    bn("bn2", width),
                ]
            if b == 0 and (stride != 1 or cin != out):
                down = [conv("0", cin, out, 1, stride), bn("1", out)]
                parts.append(group("downsample", "Sequential", down))
            blocks.append(group(str(b), "Bottleneck" if bottleneck else "BasicBlock", parts))
            cin = out
        size = size // (2 if i > 0 else 1)
        children.append(
            group(
                f"layer{i + 1}",
                "Sequential",
                folded(blocks),
                out=f"[{batch}, {cin}, {size}, {size}]",
            )
        )
    children += [
        leaf("avgpool", "AdaptiveAvgPool2d", 0, "output_size=(1, 1)"),
        {**linear("fc", cin, 1000), "output": f"[{batch}, 1000]"},
    ]
    tree = group("", "ResNet", children, inp=f"[{batch}, 3, 224, 224]", out=f"[{batch}, 1000]")
    return describe(
        tree, batch, {18: 1.82, 50: 4.11, 152: 11.58}[depth], "ResNet", f"resnet{depth}"
    )


def vit(dim, depth, batch):
    def block(i):
        attention = [
            linear("qkv", dim, dim * 3),
            leaf("attn_drop", "Dropout", 0, "p=0.0"),
            linear("proj", dim, dim),
            leaf("proj_drop", "Dropout", 0, "p=0.0"),
        ]
        mlp = [
            linear("fc1", dim, 4 * dim),
            leaf("act", "GELU", 0, "approximate='none'"),
            linear("fc2", 4 * dim, dim),
        ]
        return group(
            str(i),
            "Block",
            [
                layer_norm("norm1", dim),
                group("attn", "Attention", attention),
                leaf("drop_path", "DropPath", 0, "drop_prob=0.100"),
                layer_norm("norm2", dim),
                group("mlp", "Mlp", mlp),
            ],
        )

    patch = leaf(
        "proj",
        "Conv2d",
        dim * 3 * 16 * 16 + dim,
        f"3, {dim}, kernel_size=(16, 16), stride=(16, 16)",
    )
    children = [
        group("patch_embed", "PatchEmbed", [patch], out=f"[{batch}, 196, {dim}]"),
        leaf("cls_token", "Parameter", dim),
        leaf("pos_embed", "Parameter", 197 * dim),
        leaf("pos_drop", "Dropout", 0, "p=0.0"),
        group(
            "blocks",
            "Sequential",
            folded([block(i) for i in range(depth)]),
            out=f"[{batch}, 197, {dim}]",
        ),
        layer_norm("norm", dim),
        {**linear("head", dim, 1000), "output": f"[{batch}, 1000]"},
    ]
    tree = group(
        "", "VisionTransformer", children, inp=f"[{batch}, 3, 224, 224]", out=f"[{batch}, 1000]"
    )
    return describe(
        tree, batch, {384: 4.6, 768: 17.6, 1024: 61.6}[dim], "VisionTransformer", f"vit-{dim}"
    )


def convnext_t(batch):
    dims, depths = [96, 192, 384, 768], [3, 3, 9, 3]

    def block(i, d):
        return group(
            str(i),
            "Block",
            [
                leaf(
                    "dwconv",
                    "Conv2d",
                    d * 49 + d,
                    f"{d}, {d}, kernel_size=(7, 7), stride=(1, 1), padding=(3, 3), groups={d}",
                ),
                layer_norm("norm", d),
                linear("pwconv1", d, 4 * d),
                leaf("act", "GELU", 0),
                linear("pwconv2", 4 * d, d),
                leaf("gamma", "Parameter", d),
                leaf("drop_path", "DropPath", 0, "drop_prob=0.100"),
            ],
        )

    stem = group(
        "0",
        "Sequential",
        [
            leaf("0", "Conv2d", 3 * 96 * 16 + 96, "3, 96, kernel_size=(4, 4), stride=(4, 4)"),
            layer_norm("1", 96),
        ],
    )
    downs = [
        group(
            str(i),
            "Sequential",
            [
                layer_norm("0", dims[i - 1]),
                leaf(
                    "1",
                    "Conv2d",
                    dims[i - 1] * dims[i] * 4 + dims[i],
                    f"{dims[i - 1]}, {dims[i]}, kernel_size=(2, 2), stride=(2, 2)",
                ),
            ],
        )
        for i in (1, 2, 3)
    ]
    stages = [
        group(
            str(s),
            "Sequential",
            folded([block(i, dims[s]) for i in range(depths[s])]),
            out=f"[{batch}, {dims[s]}, {56 >> s}, {56 >> s}]",
        )
        for s in range(4)
    ]
    children = [
        group("downsample_layers", "ModuleList", [stem, *downs]),
        group("stages", "ModuleList", stages),
        layer_norm("norm", 768),
        {**linear("head", 768, 1000), "output": f"[{batch}, 1000]"},
    ]
    tree = group("", "ConvNeXt", children, inp=f"[{batch}, 3, 224, 224]", out=f"[{batch}, 1000]")
    return describe(tree, batch, 4.47, "ConvNeXt", "convnext-t")


# ---- Training ------------------------------------------------------------------------------


def lr_at(step, total, base, warmup):
    if warmup and step < warmup:
        return base * (step + 1) / warmup
    progress = (step - warmup) / max(1, total - warmup)
    return base * 0.5 * (1 + math.cos(math.pi * min(1.0, progress)))


def train(run):
    """Its points and console lines: (end time, last validation, best top-1, loss, last step)."""
    s = run.spec
    normal = rng.standard_normal
    total, stop = s["steps"], s.get("stop_at", s["steps"])
    epoch_steps, every, t0, step_ms = s["epoch_steps"], s["log_every"], s["start_ms"], s["step_ms"]
    # Preempted, then resumed hours later from a checkpoint: a gap in time.
    pauses = sorted(s.get("pauses", []))

    def t_of(step):
        gap = sum(hours * HOUR for at_step, hours in pauses if step >= at_step)
        return t0 + 95_000 + step * step_ms * (1 + 0.02 * math.sin(step / 5000)) + gap

    def say(t, text, stderr=False):
        run.say(t, f"[{stamp(t)}] {text}", stderr)

    say(
        t0 + 1_000, f"INFO  torchrun: {s['gpus']} processes on {s['node']} (NCCL 2.21.5, CUDA 12.4)"
    )
    say(t0 + 3_000, f"INFO  config: {s['config_file']}")
    say(t0 + 40_000, "INFO  ImageNet-1k: 1,281,167 train / 50,000 val images (DALI)")
    gflops = s["model"]["flops"] / s["batch_per_gpu"] / 1e9
    say(
        t0 + 62_000,
        f"INFO  model: {s['arch']}, {s['model']['params'] / 1e6:.1f}M parameters, "
        f"{gflops:.2f} GFLOPs/image",
    )
    warmup = f"warmup {s['warmup']} steps, " if s["warmup"] else "no warmup, "
    say(
        t0 + 63_000,
        f"INFO  optimizer: {s['optimizer']}, lr {s['lr']} ({warmup}cosine), "
        f"global batch {s['batch_per_gpu'] * s['gpus']}",
    )
    for w in s.get("warnings", []):
        run.say(t0 + 64_000, f"\x1b[33m{w}\x1b[0m", stderr=True)

    floor, start = s["loss_floor"], 6.91
    noise, diverge_at = s["noise"], s.get("diverge_at")
    smooth, best_acc, last_val = start, 0.0, None

    def ideal_loss(step):
        # Fast at first, then the cosine tail.
        x = step / total
        loss = floor + (start - floor) * (math.exp(-x * s["speed"]) * 0.82 + 0.18 * (1 - x) ** 2)
        # Spikes it recovers from (a bad shard): up at once, back slowly.
        for at_step, height, width in s.get("bumps", []):
            if step >= at_step:
                loss += height * math.exp(-(step - at_step) / width)
        return loss

    pending = list(pauses)
    step = 0
    for step in range(0, stop, every):
        if pending and step >= pending[0][0]:
            at_step, _ = pending.pop(0)
            before, after = t_of(at_step - every) + 20_000, t_of(step) - 60_000
            run.say(
                before,
                f"slurmstepd: error: *** JOB {s['slurm_job']} ON {s['node']} CANCELLED AT "
                f"{stamp(before).replace(' ', 'T')} DUE TO PREEMPTION ***",
                stderr=True,
            )
            say(after, f"INFO  torchrun: {s['gpus']} processes on {s['node']} (requeued)")
            ckpt = (at_step // 5000) * 5000
            say(
                after + 30_000,
                f"INFO  resumed from checkpoints/{s['name']}/step_{ckpt:07d}.pt "
                f"(step {ckpt:,}); {at_step - ckpt:,} steps redone",
            )
        t = t_of(step)
        lr = lr_at(step, total, s["lr"], s["warmup"])
        base = ideal_loss(step)
        diverging = diverge_at is not None and step >= diverge_at
        if diverging:
            # Blows up: faster and faster, until it isn't a number any more.
            base += 0.05 * 1.35 ** ((step - diverge_at) / every)
        sample = base * (1 + noise * normal()) + 0.04 * normal()
        if rng.random() < s.get("spikes", 0.002):
            sample *= 1.0 + rng.random() * 1.5  # a bad batch
        nan = diverging and base > 40
        loss = float("nan") if nan else max(0.0, sample)
        smooth = 0.98 * smooth + 0.02 * (loss if math.isfinite(loss) else smooth)
        grad = (0.6 + 2.5 * math.exp(-step / (total * 0.05))) * (1 + 0.25 * abs(normal()))
        if diverging:
            grad *= 1.6 ** ((step - diverge_at) / every)
        throughput = s["throughput"] * (1 + 0.01 * normal())
        if rng.random() < 0.004:
            throughput *= 0.35 + 0.4 * rng.random()  # the data loader stalls
        run.log("train/loss", step, t, loss)
        run.log("train/lr", step, t, lr)
        run.log("train/grad_norm", step, t, float("inf") if nan else grad)
        run.log("train/images_per_sec", step, t, throughput)
        if nan:
            say(t, f"ERROR loss is nan at step {step:,} (lr {lr:.2e}, grad norm inf)", True)
            break
        if diverging and grad > 50 and rng.random() < 0.5:
            run.say(
                t,
                f"\x1b[33m[{stamp(t)}] WARN  grad norm {grad:.1f} at step {step:,}: "
                "clipped to 1.0\x1b[0m",
                stderr=True,
            )

        # Every epoch: a progress bar, then validation.
        if (step + every) % epoch_steps < every and step > 0:
            epoch = (step + every) // epoch_steps
            minutes = epoch_steps * step_ms / 60_000
            run.say(
                t,
                f"Epoch {epoch}/{s['epochs']}: 100%|{'█' * 10}| {epoch_steps}/{epoch_steps} "
                f"[{int(minutes)}:{int(minutes * 60) % 60:02d}<00:00, "
                f"{1000 / step_ms:.2f}it/s, loss={smooth:.3f}, lr={lr:.2e}]",
            )
            # How far training has come (0 to 1), from the loss; diverging, it goes back.
            p = max(0.0, min(1.0, (start - base) / (start - floor)))
            val_loss = 0.82 + (6.9 - 0.82) * (1 - p) ** 1.3 + 0.015 * normal()
            ceiling = s["acc_ceiling"]
            acc1 = max(0.1, min(ceiling, ceiling * p**1.7 + 0.2 * normal()))
            acc5 = min(99.4, acc1 + (100 - acc1) * 0.62 * (0.4 + 0.6 * p) + 0.15 * normal())
            tv = t + 38_000
            run.log("val/loss", step + every, tv, val_loss)
            run.log("val/acc1", step + every, tv, acc1)
            run.log("val/acc5", step + every, tv, acc5)
            run.log("train/epoch", step + every, tv, epoch)
            best_acc = max(best_acc, acc1)
            last_val = (val_loss, acc1, acc5)
            say(
                tv,
                f"INFO  epoch {epoch:>3}  train_loss {smooth:.4f}  val_loss {val_loss:.4f}  "
                f"val_acc1 {acc1:.2f}  val_acc5 {acc5:.2f}  best {best_acc:.2f}",
            )
            if epoch % 10 == 0:
                say(
                    tv + 4_000,
                    f"INFO  saved checkpoints/{s['name']}/epoch_{epoch:03d}.pt "
                    f"(best {best_acc:.2f})",
                )
    return int(t_of(step)) + 2_000, last_val, best_acc, smooth, step


def make(server, spec):
    run = Run(server, spec)
    cpu = {
        "model": "AMD EPYC 7763 64-Core Processor",
        "cores": 128,
        "threads": 256,
        "memory_gb": 1007.7,
    }
    gpus = spec["gpus"]
    details = {
        "python": {"implementation": "CPython", "executable": "/opt/conda/envs/train/bin/python"},
        "slurm": {
            "id": str(spec["slurm_job"]),
            "name": spec["name"],
            "partition": "a100",
            "account": "vision",
            "nodelist": spec["node"],
            "ntasks": str(gpus),
            "cluster_name": "orion",
        },
        "env": {"CUDA_VISIBLE_DEVICES": ",".join(map(str, range(gpus))), "NCCL_DEBUG": "WARN"},
    }
    env = environment(
        spec, gpu="NVIDIA A100-SXM4-80GB", cpu=cpu, packages=PACKAGES, details=details
    )
    run.init(PROJECT, env)
    run.describe_model(spec["model"], spec["start_ms"])
    end, last_val, best, train_loss, last_step = train(run)
    for line in spec.get("ending", lambda end, step: [])(end, last_step):
        run.say(*line)
    system(run, rng, spec["start_ms"], end, gpus, spec["gpu_util"])
    summary = {"train/loss": round(train_loss, 4), "best/val_acc1": round(best, 2)}
    if last_val:
        summary["val/loss"], summary["val/acc1"], summary["val/acc5"] = (
            round(last_val[0], 4),
            round(last_val[1], 2),
            round(last_val[2], 2),
        )
    summary["epochs_done"] = (last_step + spec["log_every"]) // spec["epoch_steps"]
    run.flush(summary=summary)
    run.finish(spec["state"], end)
    return {"id": str(run.id), "name": spec["name"], "start_ms": spec["start_ms"], "end_ms": end}


# ---- The runs ------------------------------------------------------------------------------


def cfg(arch, **kw):
    opt = kw.pop("opt", "sgd")
    optimizer = {"name": opt, "lr": kw.pop("lr"), "weight_decay": kw.pop("wd", 5e-5)}
    if opt == "sgd":
        optimizer.update({"momentum": 0.9, "nesterov": True})
    return {
        "model": {"arch": arch, "pretrained": False, "drop_path": kw.pop("drop_path", 0.0)},
        "data": {
            "dataset": "imagenet-1k",
            "image_size": 224,
            "workers_per_gpu": 16,
            "loader": "dali",
            "augment": kw.pop("augment", "randaugment-m9"),
            "mixup": kw.pop("mixup", 0.0),
            "cutmix": kw.pop("cutmix", 0.0),
        },
        "optimizer": optimizer,
        "schedule": {
            "name": "cosine",
            "warmup_steps": kw.pop("warmup", 0),
            "epochs": kw.pop("epochs"),
        },
        "batch_size": kw.pop("batch"),
        "label_smoothing": kw.pop("ls", 0.1),
        "amp": "bf16",
        "seed": kw.pop("seed", 0),
        "ema": kw.pop("ema", False),
    }


def spec(name, *, arch, model, steps, epochs, batch_per_gpu, gpus, step_ms, **kw):
    s = {
        "name": name,
        "arch": arch,
        "model": model,
        "steps": steps,
        "epochs": epochs,
        "epoch_steps": steps // epochs,
        "batch_per_gpu": batch_per_gpu,
        "gpus": gpus,
        "step_ms": step_ms,
        "speed": 4.0,
        "optimizer": "SGD (momentum 0.9, nesterov)",
        "log_every": 10,
        "throughput": batch_per_gpu * gpus * 1000 / step_ms,
        "gpu_util": 93,
        "node": f"orion-gpu-{random.randint(1, 64):03d}",
        "slurm_job": random.randint(4_100_000, 4_300_000),
        "commit": f"{random.getrandbits(160):040x}",
        "config_file": f"configs/imagenet/{name}.yaml",
        "remote": "git@github.com:acme-ml/vision-train.git",
    }
    s.update(kw)
    s["command"] = f"torchrun --nproc_per_node={gpus} train.py --config {s['config_file']}"
    return s


def specs(now_ms: int) -> list[dict]:
    random.seed(7)
    day0 = now_ms - 42 * DAY

    def at(days, hour):
        return int(day0 + days * DAY + hour * HOUR)

    adamw = "AdamW (betas 0.9, 0.999)"
    r50, vitb = resnet(50, 256), vit(768, 12, 128)
    vit_aug = {"opt": "adamw", "wd": 0.05, "mixup": 0.8, "cutmix": 1.0}
    return [
        spec(
            "resnet50-baseline-90ep",
            arch="resnet50",
            model=r50,
            steps=112_590,
            epochs=90,
            batch_per_gpu=128,
            gpus=8,
            step_ms=610,
            start_ms=at(0, 9.2),
            state="finished",
            lr=0.8,
            warmup=6255,
            loss_floor=1.62,
            acc_ceiling=76.4,
            noise=0.035,
            tags=["baseline", "resnet50"],
            group="resnet50",
            config=cfg("resnet50", lr=0.8, warmup=6255, epochs=90, batch=1024),
            notes="Reference run: torchvision recipe, 90 epochs, label smoothing 0.1.",
        ),
        spec(
            "resnet50-lr3.2-noisy",
            arch="resnet50",
            model=r50,
            steps=112_590,
            epochs=90,
            batch_per_gpu=128,
            gpus=8,
            step_ms=615,
            start_ms=at(3, 14.6),
            state="finished",
            lr=3.2,
            warmup=1250,
            loss_floor=1.83,
            acc_ceiling=73.9,
            noise=0.16,
            spikes=0.02,
            tags=["resnet50", "lr-sweep"],
            group="resnet50",
            config=cfg("resnet50", lr=3.2, warmup=1250, epochs=90, batch=1024, seed=1),
            notes="4x the baseline's learning rate with a short warmup: trains, but noisily.",
        ),
        spec(
            "vit-b16-no-warmup",
            arch="vit_base_patch16_224",
            model=vitb,
            steps=187_650,
            epochs=300,
            batch_per_gpu=64,
            gpus=8,
            step_ms=540,
            start_ms=at(8, 10.1),
            state="failed",
            lr=3e-3,
            warmup=0,
            loss_floor=1.35,
            acc_ceiling=81.0,
            noise=0.05,
            diverge_at=9_310,
            optimizer=adamw,
            tags=["vit-b16", "diverged"],
            group="vit-b16",
            config=cfg(
                "vit_base_patch16_224", lr=3e-3, epochs=300, batch=512, drop_path=0.1, **vit_aug
            ),
            warnings=["[W] lr 3e-3 with no warmup for a ViT: training may be unstable"],
            ending=traceback(
                [
                    "Traceback (most recent call last):",
                    '  File "/workspace/vision-train/train.py", line 412, in <module>',
                    "    main()",
                    '  File "/workspace/vision-train/train.py", line 388, in main',
                    "    train_one_epoch(model, loader, optimizer, scaler, epoch, cfg)",
                    '  File "/workspace/vision-train/engine.py", line 97, in train_one_epoch',
                    '    raise FloatingPointError(f"loss is {{loss.item()}} at step {{step}}")',
                    "\x1b[31mFloatingPointError: loss is nan at step {step}\x1b[0m",
                    "[{time},042] torch.distributed.elastic.multiprocessing.api: [ERROR] failed "
                    "(exitcode: 1) local_rank: 0",
                ]
            ),
        ),
        spec(
            "vit-b16-warmup10k",
            arch="vit_base_patch16_224",
            model=vitb,
            steps=150_120,
            epochs=300,
            batch_per_gpu=64,
            gpus=8,
            step_ms=545,
            start_ms=at(9, 8.4),
            state="finished",
            lr=1.5e-3,
            warmup=10_000,
            loss_floor=1.28,
            acc_ceiling=81.2,
            noise=0.045,
            speed=3.2,
            log_every=25,
            optimizer=adamw,
            tags=["vit-b16", "candidate"],
            group="vit-b16",
            config=cfg(
                "vit_base_patch16_224",
                lr=1.5e-3,
                warmup=10000,
                epochs=300,
                batch=512,
                drop_path=0.1,
                ema=True,
                **vit_aug,
            ),
            notes="Same as the diverged one, with 10k warmup steps and half the learning rate.",
        ),
        spec(
            "convnext-t-lion",
            arch="convnext_tiny",
            model=convnext_t(256),
            steps=125_100,
            epochs=100,
            batch_per_gpu=128,
            gpus=8,
            step_ms=700,
            start_ms=at(16, 18.0),
            state="crashed",
            stop_at=41_870,
            lr=4e-4,
            warmup=5000,
            loss_floor=1.45,
            acc_ceiling=82.0,
            noise=0.04,
            log_every=20,
            optimizer="Lion (betas 0.9, 0.99)",
            tags=["convnext", "lion"],
            config=cfg(
                "convnext_tiny",
                lr=4e-4,
                warmup=5000,
                epochs=100,
                batch=1024,
                opt="lion",
                wd=0.5,
                drop_path=0.1,
                mixup=0.8,
                cutmix=1.0,
            ),
            ending=lambda end, step: [
                (
                    end,
                    "[E ProcessGroupNCCL.cpp:607] [Rank 3] Watchdog caught collective operation "
                    "timeout: WorkNCCL(SeqNum=209331, OpType=ALLREDUCE, NumelIn=28589128) ran "
                    "for 1800042 milliseconds",
                    True,
                ),
                (
                    end + 1_000,
                    "[E ProcessGroupNCCL.cpp:1414] [Rank 3] NCCL watchdog thread terminated "
                    "with exception",
                    True,
                ),
            ],
        ),
        spec(
            "resnet50-bs4096-lars",
            arch="resnet50",
            model=r50,
            steps=28_140,
            epochs=90,
            batch_per_gpu=512,
            gpus=8,
            step_ms=2_350,
            start_ms=at(22, 11.0),
            state="killed",
            stop_at=8_120,
            lr=12.0,
            warmup=1560,
            loss_floor=1.75,
            acc_ceiling=75.0,
            noise=0.05,
            speed=4.5,
            log_every=5,
            optimizer="LARS (trust 0.001)",
            tags=["resnet50", "large-batch"],
            group="resnet50",
            config=cfg("resnet50", lr=12.0, warmup=1560, epochs=90, batch=4096, opt="lars"),
            ending=lambda end, step: [
                (end, "^C", False),
                (end + 300, "KeyboardInterrupt", True),
                (end + 600, f"[W] stopped at step {step:,}: last checkpoint is epoch_020.pt", True),
            ],
        ),
        *[
            spec(
                f"deit-s-sweep-seed{seed}",
                arch="deit_small_patch16_224",
                model=vit(384, 12, 256),
                steps=2_500,
                epochs=2,
                batch_per_gpu=128,
                gpus=4,
                step_ms=310,
                start_ms=at(30, 9.0 + 1.3 * seed),
                state="finished",
                lr=5e-4 * (1 + 0.5 * seed),
                warmup=500,
                loss_floor=4.9,
                acc_ceiling=18.0,
                noise=0.09 + 0.05 * seed,
                speed=1.6,
                log_every=1,
                optimizer=adamw,
                tags=["deit-s", "smoke-test"],
                group="deit-s-sweep",
                config=cfg(
                    "deit_small_patch16_224",
                    lr=5e-4 * (1 + 0.5 * seed),
                    warmup=500,
                    epochs=2,
                    batch=512,
                    drop_path=0.1,
                    seed=seed,
                    **vit_aug,
                ),
                notes="2-epoch smoke test of the sweep's learning rates.",
            )
            for seed in range(3)
        ],
        spec(
            "resnet18-debug",
            arch="resnet18",
            model=resnet(18, 256),
            steps=50_040,
            epochs=40,
            batch_per_gpu=256,
            gpus=1,
            step_ms=180,
            start_ms=at(38, 16.3),
            state="failed",
            stop_at=310,
            lr=0.4,
            warmup=0,
            loss_floor=2.1,
            acc_ceiling=70.0,
            noise=0.06,
            log_every=1,
            gpu_util=71,
            tags=["debug"],
            dirty=True,
            branch="feat/mixed-res",
            config=cfg("resnet18", lr=0.4, epochs=40, batch=256, augment="mixed-res"),
            diff=(
                "diff --git a/data/transforms.py b/data/transforms.py\n"
                "--- a/data/transforms.py\n+++ b/data/transforms.py\n"
                "@@ -41,7 +41,9 @@ def build_train_transforms(cfg):\n"
                "-    size = cfg.image_size\n+    # TODO: random resolution per batch\n"
                "+    size = random.choice([160, 192, 224])\n"
            ),
            ending=traceback(
                [
                    "Traceback (most recent call last):",
                    '  File "/workspace/vision-train/train.py", line 412, in <module>',
                    "    main()",
                    '  File "/workspace/vision-train/engine.py", line 81, in train_one_epoch',
                    "    output = model(images)",
                    '  File "/opt/conda/envs/train/lib/python3.11/site-packages/torch/nn/modules/'
                    'linear.py", line 125, in forward',
                    "    return F.linear(input, self.weight, self.bias)",
                    "\x1b[31mRuntimeError: mat1 and mat2 shapes cannot be multiplied "
                    "(256x2048 and 512x1000)\x1b[0m",
                ]
            ),
        ),
        # Long runs: weeks of training, preempted along the way.
        spec(
            "resnet152-500k",
            arch="resnet152",
            model=resnet(152, 256),
            steps=500_400,
            epochs=400,
            batch_per_gpu=128,
            gpus=8,
            step_ms=780,
            start_ms=at(28, 7.5),
            state="finished",
            lr=0.4,
            warmup=6255,
            loss_floor=1.41,
            acc_ceiling=80.1,
            noise=0.04,
            speed=5.0,
            pauses=[(230_000, 6.5)],
            bumps=[(310_000, 1.1, 9_000)],
            tags=["resnet152", "long-run"],
            group="resnet152",
            config=cfg("resnet152", lr=0.4, warmup=6255, epochs=400, batch=1024, seed=3, ema=True),
            notes="400 epochs. Preempted once (resumed 6.5 h later); a loss spike at 310k from "
            "a corrupted shard, re-downloaded.",
        ),
        spec(
            "vit-b16-1M",
            arch="vit_base_patch16_224",
            model=vitb,
            steps=1_000_800,
            epochs=800,
            batch_per_gpu=128,
            gpus=8,
            step_ms=600,
            start_ms=at(20, 6.0),
            state="finished",
            lr=1e-3,
            warmup=25_000,
            loss_floor=1.15,
            acc_ceiling=82.6,
            noise=0.05,
            speed=4.2,
            log_every=20,
            optimizer=adamw,
            pauses=[(410_000, 3.0), (720_000, 11.0)],
            bumps=[(530_000, 0.35, 20_000)],
            tags=["vit-b16", "long-run"],
            group="vit-b16",
            config=cfg(
                "vit_base_patch16_224",
                lr=1e-3,
                warmup=25000,
                epochs=800,
                batch=1024,
                drop_path=0.2,
                ema=True,
                **vit_aug,
            ),
        ),
        spec(
            "vit-l16-3.5M",
            arch="vit_large_patch16_224",
            model=vit(1024, 24, 64),
            steps=3_500_000,
            epochs=1000,
            batch_per_gpu=64,
            gpus=8,
            step_ms=420,
            start_ms=at(1, 9.0),
            state="finished",
            lr=4e-4,
            warmup=50_000,
            loss_floor=0.98,
            acc_ceiling=85.3,
            noise=0.03,
            speed=5.5,
            log_every=50,
            optimizer="AdamW (betas 0.9, 0.95)",
            pauses=[(900_000, 4.0), (2_050_000, 7.5)],
            bumps=[(1_420_000, 0.6, 30_000), (2_830_000, 0.25, 15_000)],
            tags=["vit-l16", "long-run", "candidate"],
            group="vit-l16",
            config=cfg(
                "vit_large_patch16_224",
                lr=4e-4,
                warmup=50000,
                epochs=1000,
                batch=512,
                opt="adamw",
                wd=0.1,
                drop_path=0.4,
                mixup=0.8,
                cutmix=1.0,
                ema=True,
            ),
            notes="Three and a half million steps, over 17 days: preempted twice, two recovered "
            "spikes.",
        ),
    ]


#: The Overview's leaderboard: the best top-1 first.
BOARD = {"query": "", "sort": {"id": "summary.val/acc1", "desc": True}, "limit": 10}
