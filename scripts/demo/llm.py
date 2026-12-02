"""`llm-pretrain-study`: language models pretrained on fineweb-edu, in five studies: a learning
rate sweep (two seeds; the highest diverges), scale and architecture (GPT-2, LLaMA-style up to
1.1B over six days, Mamba, a mixture of experts), optimizer and weight decay, schedules, batch
size; and what goes wrong (out of memory, an NCCL timeout, a stop, a bug). Losses follow a
scaling law; checkpoints along the way (real JSON files, placeholder weights).
"""

import json
import math
import os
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

PROJECT = "llm-pretrain-study"
PERCENT = {"unit": {"preset": "percent"}, "bounds": [0, 100]}
DEFINITIONS = [
    {
        "name": "val/loss",
        "kind": "describe",
        "spec": {
            "important": True,
            "direction": "min",
            "summary": "best",
            "description": "Next-token cross-entropy on held-out fineweb-edu, nats",
        },
    },
    {
        "name": "eval/hellaswag",
        "kind": "describe",
        "spec": {"important": True, "direction": "max", **PERCENT, "description": "0-shot"},
    },
    {"name": "train/loss", "kind": "describe", "spec": {"direction": "min"}},
    {
        "name": "val/ppl",
        "kind": "describe",
        "spec": {"direction": "min", "label": "val/perplexity"},
    },
    {"name": "val/loss_ctx-*", "kind": "describe", "spec": {"direction": "min"}},
    {"name": "eval/*", "kind": "describe", "spec": {"direction": "max", **PERCENT}},
    {
        "name": "train/mfu",
        "kind": "describe",
        "spec": {"direction": "max", **PERCENT, "description": "Model FLOPs utilization"},
    },
    {
        "name": "train/tokens_per_sec",
        "kind": "describe",
        "spec": {"unit": {"preset": "custom", "suffix": "tok/s", "prefixes": "large"}},
    },
    {
        "name": "train/tokens",
        "kind": "describe",
        "spec": {"unit": {"preset": "custom", "suffix": "B tokens"}},
    },
    {
        "name": "train/step_time_ms",
        "kind": "describe",
        "spec": {"unit": {"preset": "custom", "suffix": "ms"}},
    },
    {"name": "val/loss_ctx-{k}", "kind": "family", "spec": {"charts": "both"}},
]
#: The leaderboard by validation loss; Explore against the learning rate.
BOARD = {
    "query": "",
    "sort": {"id": "summary.val/loss", "desc": False},
    "limit": 15,
    "explore": "optim.lr",
}
#: Each run's best checkpoint by validation loss; the last and the best kept.
RETENTION = {
    "days": None,
    "keep_last": True,
    "keep_best": True,
    "best": {"metric": "val/loss", "goal": "min"},
}
PACKAGES = [
    "torch==2.5.1+cu124",
    "flash-attn==2.7.0.post2",
    "mamba-ssm==2.2.4",
    "causal-conv1d==1.5.0",
    "transformers==4.47.0",
    "datasets==3.2.0",
    "tokenizers==0.21.0",
    "numpy==2.1.3",
    "losscape-sdk==0.3.0",
    "lm-eval==0.4.7",
    "triton==3.1.0",
]

rng = np.random.default_rng(11)


# ---- Models: module trees with their real parameter counts ---------------------------------


def embedding(name, n, d):
    return leaf(name, "Embedding", n * d, f"{n}, {d}", tensors=[weight([n, d])])


def rms(name, d):
    return leaf(name, "RMSNorm", d, f"({d},), eps=1e-05")


def proj(name, i, o, bias=False):
    return linear(name, i, o, bias=bias)


def gpt2(d, layers, vocab=50257, ctx=1024):
    def block(i):
        attention = [
            leaf("c_attn", "Conv1D", d * 3 * d + 3 * d, f"nf={3 * d}, nx={d}"),
            leaf("c_proj", "Conv1D", d * d + d, f"nf={d}, nx={d}"),
            leaf("attn_dropout", "Dropout", 0, "p=0.0"),
        ]
        mlp = [
            leaf("c_fc", "Conv1D", d * 4 * d + 4 * d, f"nf={4 * d}, nx={d}"),
            leaf("c_proj", "Conv1D", 4 * d * d + d, f"nf={d}, nx={4 * d}"),
            leaf("act", "NewGELUActivation", 0),
        ]
        return group(
            str(i),
            "GPT2Block",
            [
                layer_norm("ln_1", d),
                group("attn", "GPT2Attention", attention),
                layer_norm("ln_2", d),
                group("mlp", "GPT2MLP", mlp),
            ],
        )

    body = [
        embedding("wte", vocab, d),
        embedding("wpe", ctx, d),
        leaf("drop", "Dropout", 0, "p=0.0"),
        group("h", "ModuleList", folded([block(i) for i in range(layers)])),
        layer_norm("ln_f", d),
    ]
    head = f"in_features={d}, out_features={vocab}, bias=False (tied to wte)"
    tree = group(
        "",
        "GPT2LMHeadModel",
        [group("transformer", "GPT2Model", body), leaf("lm_head", "Linear", 0, head)],
    )
    return tree, tree["params"]


def llama(d, layers, heads, kv, ffn, vocab=32000, experts=0, top_k=2):
    hd = d // heads

    def mlp(name):
        parts = [
            proj("gate_proj", d, ffn),
            proj("up_proj", d, ffn),
            proj("down_proj", ffn, d),
            leaf("act_fn", "SiLU", 0),
        ]
        return group(name, "LlamaMLP", parts)

    def block(i):
        if experts:
            ff = group(
                "block_sparse_moe",
                "SparseMoeBlock",
                [
                    proj("gate", d, experts),
                    group("experts", "ModuleList", folded([mlp(str(e)) for e in range(experts)])),
                ],
            )
        else:
            ff = mlp("mlp")
        attention = [
            proj("q_proj", d, heads * hd),
            proj("k_proj", d, kv * hd),
            proj("v_proj", d, kv * hd),
            proj("o_proj", heads * hd, d),
            leaf("rotary_emb", "LlamaRotaryEmbedding", 0, "theta=10000.0"),
        ]
        return group(
            str(i),
            "LlamaDecoderLayer",
            [
                rms("input_layernorm", d),
                group("self_attn", "LlamaAttention", attention),
                rms("post_attention_layernorm", d),
                ff,
            ],
        )

    body = [
        embedding("embed_tokens", vocab, d),
        group("layers", "ModuleList", folded([block(i) for i in range(layers)])),
        rms("norm", d),
    ]
    cls = "MixtralForCausalLM" if experts else "LlamaForCausalLM"
    tree = group("", cls, [group("model", "LlamaModel", body), proj("lm_head", d, vocab)])
    total = tree["params"]
    # Each token goes through top_k experts only.
    active = total - layers * max(0, experts - top_k) * 3 * d * ffn
    return tree, active


def mamba(d, layers, vocab=50280, d_state=16, expand=2, d_conv=4):
    di, dt = expand * d, math.ceil(d / 16)

    def block(i):
        conv = leaf(
            "conv1d",
            "Conv1d",
            di * d_conv + di,
            f"{di}, {di}, kernel_size=({d_conv},), groups={di}",
        )
        mixer = [
            proj("in_proj", d, 2 * di),
            conv,
            proj("x_proj", di, dt + 2 * d_state),
            proj("dt_proj", dt, di, bias=True),
            leaf("A_log", "Parameter", di * d_state),
            leaf("D", "Parameter", di),
            proj("out_proj", di, d),
        ]
        return group(str(i), "Block", [group("mixer", "Mamba", mixer), rms("norm", d)])

    body = [
        embedding("embedding", vocab, d),
        group("layers", "ModuleList", folded([block(i) for i in range(layers)])),
        rms("norm_f", d),
    ]
    head = f"in_features={d}, out_features={vocab}, bias=False (tied to embedding)"
    tree = group(
        "",
        "MambaLMHeadModel",
        [group("backbone", "MixerModel", body), leaf("lm_head", "Linear", 0, head)],
    )
    return tree, tree["params"]


def description(tree, active, micro_batch, seq, vocab, wrapper, arch=None):
    params = tree["params"]
    experts = tree["class"] == "MixtralForCausalLM"
    estimated = add_flops(
        {
            "class": tree["class"],
            "params": params,
            "trainable_params": tree["trainable"],
            "buffers": 0,
            "size_bytes": params * 2,
            "dtypes": ["bfloat16"],
            "devices": ["cuda:0"],
            "wrappers": [wrapper, "OptimizedModule"],
            "input": f"[{micro_batch}, {seq}]",
            "output": f"[{micro_batch}, {seq}, {vocab}]",
            "flops": int(2 * active * micro_batch * seq),
            "step": 0,
            "tree": tree,
        },
        experts_active=2 / 8 if experts else 1.0,
    )
    return real_model(estimated, arch) if arch else estimated


def archs():
    """name: ((tree, active parameters), config, vocabulary, sequence length, MFU)."""
    return {
        "gpt2-124m": (
            gpt2(768, 12),
            {"arch": "gpt2", "d_model": 768, "n_layers": 12, "n_heads": 12, "vocab_size": 50257},
            50257,
            1024,
            0.31,
        ),
        "gpt2-355m": (
            gpt2(1024, 24),
            {"arch": "gpt2", "d_model": 1024, "n_layers": 24, "n_heads": 16, "vocab_size": 50257},
            50257,
            1024,
            0.38,
        ),
        "llama-134m": (
            llama(768, 12, 12, 12, 2048),
            {"arch": "llama", "d_model": 768, "n_layers": 12, "n_heads": 12, "n_kv_heads": 12,
             "ffn_dim": 2048, "vocab_size": 32000},
            32000,
            2048,
            0.33,
        ),
        "llama-374m": (
            llama(1024, 24, 16, 16, 2816),
            {"arch": "llama", "d_model": 1024, "n_layers": 24, "n_heads": 16, "n_kv_heads": 16,
             "ffn_dim": 2816, "vocab_size": 32000},
            32000,
            2048,
            0.42,
        ),
        "llama-1.1b": (
            llama(2048, 22, 32, 4, 5632),
            {"arch": "llama", "d_model": 2048, "n_layers": 22, "n_heads": 32, "n_kv_heads": 4,
             "ffn_dim": 5632, "vocab_size": 32000},
            32000,
            2048,
            0.52,
        ),
        "mamba-129m": (
            mamba(768, 24),
            {"arch": "mamba", "d_model": 768, "n_layers": 24, "d_state": 16, "expand": 2,
             "vocab_size": 50280},
            50280,
            2048,
            0.27,
        ),
        "moe-8x134m": (
            llama(768, 12, 12, 12, 2048, experts=8),
            {"arch": "moe", "d_model": 768, "n_layers": 12, "n_heads": 12, "n_experts": 8,
             "top_k": 2, "ffn_dim": 2048, "vocab_size": 32000},
            32000,
            2048,
            0.24,
        ),
    }  # fmt: skip


#: How well each architecture uses its parameters (llama: 1).
ARCH_GAIN = {"gpt2": 0.72, "llama": 1.0, "mamba": 1.08, "moe": 1.0}


# ---- Training dynamics ---------------------------------------------------------------------


def lr_at(step, total, s):
    base, warmup = s["lr"], s["warmup"]
    if step < warmup:
        return base * (step + 1) / warmup
    progress = (step - warmup) / max(1, total - warmup)
    floor = base * 0.1
    if s["schedule"] == "cosine":
        return floor + (base - floor) * 0.5 * (1 + math.cos(math.pi * min(1.0, progress)))
    if s["schedule"] == "wsd":  # warmup, stable, then a linear decay over the last 20%
        return base if progress < 0.8 else base - (base - floor) * (progress - 0.8) / 0.2
    return base  # constant


def make_curve(s):
    """The loss a run reaches at each step, before noise: a scaling law in parameters and
    tokens, plus what the learning rate, optimizer, weight decay, batch size and seed do."""
    n_eff = s["active"] * ARCH_GAIN[s["arch_kind"]] * (1.8 if s["arch_kind"] == "moe" else 1.0)
    lr_opt = (1e-3 if s["optimizer"] != "lion" else 2e-4) * (s["active"] / 1.34e8) ** -0.3
    lr_pen = 0.12 * math.log10(s["lr"] / lr_opt) ** 2
    opt_gain = {"adamw": 0.0, "lion": -0.012, "sophia": -0.02}[s["optimizer"]]
    wd_gain = -0.015 if s["wd"] >= 0.05 else 0.0
    batch_pen = 0.02 * max(0.0, math.log2(s["batch_tokens"] / 5.24e5))
    seed_shift = 0.008 * rng.standard_normal()
    ln_v = math.log(s["vocab"])

    def loss(step):
        if step == 0:
            return ln_v + 0.25  # uniform guessing
        tokens = step * s["batch_tokens"]
        law = 1.69 + 406.4 / n_eff**0.34 + 410.7 / tokens**0.28
        # A high learning rate keeps the loss up: it falls as the rate anneals.
        anneal = 0.13 * lr_at(step, s["steps"], s) / s["lr"]
        return min(ln_v + 0.25, law + anneal + lr_pen + opt_gain + wd_gain + batch_pen + seed_shift)

    return loss


def evals(loss):
    """Downstream accuracies (%) from the loss, about as published for these sizes."""

    def sig(z):
        return 1 / (1 + math.exp(-z))

    return {
        "eval/hellaswag": 25 + 40 * sig((2.55 - loss) * 3.0),
        "eval/arc_easy": 25 + 50 * sig((2.7 - loss) * 2.6),
        "eval/piqa": 50 + 30 * sig((2.9 - loss) * 2.8),
        "eval/lambada": 1 + 60 * sig((2.95 - loss) * 3.2),
    }


def train(run, checkpoints):
    """Its points and console lines; fills `checkpoints` (step: what it was there)."""
    s = run.spec
    normal = rng.standard_normal
    total, stop, every = s["steps"], s.get("stop_at", s["steps"]), s["log_every"]
    t0 = s["start_ms"]
    tps = s["gpus"] * s["gpu_flops"] * s["mfu"] / (6 * s["active"])
    step_ms = s["batch_tokens"] / tps * 1000
    pauses = sorted(s.get("pauses", []))

    def t_of(step):
        gap = sum(h * HOUR for at, h in pauses if step >= at)
        return t0 + 120_000 + step * step_ms * (1 + 0.015 * math.sin(step / 3000)) + gap

    def say(t, text, stderr=False):
        run.say(t, f"[{stamp(t)}] {text}", stderr)

    curve = make_curve(s)
    noise = 0.055 * math.sqrt(5.24e5 / s["batch_tokens"])
    diverge, bumps = s.get("diverge_at"), s.get("bumps", [])
    gpu = s["gpu"].replace("NVIDIA ", "")
    say(t0 + 2_000, f"INFO  lmtrain: {s['gpus']} ranks on {s['node']} ({gpu}), NCCL 2.21.5")
    say(t0 + 4_000, f"INFO  config: {s['config_file']}")
    say(
        t0 + 30_000,
        f"INFO  data: fineweb-edu (sample-100BT), {s['seq']} tokens per sequence, "
        f"{s['batch_tokens'] / 1e6:.2f}M tokens per step",
    )
    active = f" ({s['active'] / 1e6:,.0f}M active)" if s["active"] != s["params"] else ""
    say(
        t0 + 70_000,
        f"INFO  model: {s['arch']} · {s['params'] / 1e6:,.1f}M parameters{active}, "
        "torch.compile on",
    )
    say(
        t0 + 72_000,
        f"INFO  optimizer: {s['optimizer']} lr={s['lr']:g} wd={s['wd']:g}, {s['schedule']} "
        f"schedule, {s['warmup']} warmup steps, {total:,} steps "
        f"({total * s['batch_tokens'] / 1e9:,.1f}B tokens)",
    )
    run.say(
        t0 + 110_000,
        f"\x1b[33m[{stamp(t0 + 110_000)}] WARN  torch._dynamo: recompiling forward (seq_len "
        "changed): expect a slower first step\x1b[0m",
        stderr=True,
    )

    best_val, last, smooth = math.inf, {}, None
    pending = list(pauses)
    step = 0
    for step in range(0, stop, every):
        if pending and step >= pending[0][0]:
            at, _ = pending.pop(0)
            before, after = t_of(at - every) + 30_000, t_of(step) - 90_000
            run.say(
                before,
                f"slurmstepd: error: *** JOB {s['slurm_job']} ON {s['node']} CANCELLED AT "
                f"{stamp(before).replace(' ', 'T')} DUE TO PREEMPTION ***",
                stderr=True,
            )
            ck = max([c for c in checkpoints if c <= at] or [0])
            say(
                after,
                f"INFO  requeued: resuming from checkpoints/{s['name']}/step_{ck:07d} "
                f"({at - ck:,} steps to redo)",
            )
        t = int(t_of(step))
        lr = lr_at(step, total, s)
        base = curve(step)
        for at, height, width in bumps:
            if step >= at:
                base += height * math.exp(-(step - at) / width)
        exploding = diverge is not None and step >= diverge
        if exploding:
            base += 0.04 * 1.45 ** ((step - diverge) / every)
        value = base * (1 + noise * normal() / 4) + noise * 0.4 * normal()
        if rng.random() < 0.003:
            value += rng.random() * 0.6  # a hard batch
        nan = exploding and base > 25
        grad = (0.25 + 4.0 * math.exp(-step / (0.03 * total + 300))) * (1 + 0.2 * abs(normal()))
        grad *= 1 + 2.5 * max(0.0, math.log10(s["lr"] / 1e-3))
        if exploding:
            grad *= 1.7 ** ((step - diverge) / every)
        mfu = s["mfu"] * (1 + 0.012 * normal())
        if rng.random() < 0.004:
            mfu *= 0.4 + 0.4 * rng.random()  # the data loader, or a checkpoint being saved
        run.log("train/loss", step, t, float("nan") if nan else value)
        run.log("train/lr", step, t, lr)
        run.log("train/grad_norm", step, t, float("inf") if nan else grad)
        run.log("train/mfu", step, t, 100 * mfu)
        run.log("train/tokens_per_sec", step, t, tps * mfu / s["mfu"])
        run.log("train/step_time_ms", step, t, step_ms * s["mfu"] / mfu)
        run.log("train/tokens", step, t, step * s["batch_tokens"] / 1e9)
        smooth = value if smooth is None else 0.95 * smooth + 0.05 * value
        last.update({"train/loss": smooth, "train/tokens": step * s["batch_tokens"] / 1e9})
        if nan:
            say(t, f"ERROR non-finite loss at step {step:,} (lr {lr:.2e}): stopping", True)
            break
        if exploding and grad > 20:
            run.say(
                t,
                f"\x1b[33m[{stamp(t)}] WARN  grad norm {grad:,.1f} at step {step:,}: clipped "
                "to 1.0\x1b[0m",
                stderr=True,
            )

        if step % s["print_every"] == 0 and step:
            say(
                t,
                f"step {step:>7,}/{total:,} | loss {smooth:.4f} | lr {lr:.2e} | grad {grad:.3f}"
                f" | {tps * mfu / s['mfu'] / 1e3:,.0f}k tok/s | mfu {100 * mfu:.1f}%",
            )
        if step % s["eval_every"] == 0 and step:
            te = t + 45_000
            v = base + 0.012 + 0.004 * normal()
            run.log("val/loss", step, te, v)
            run.log("val/ppl", step, te, math.exp(v))
            for ctx, extra in [(512, 0.11), (1024, 0.045), (2048, 0.0)]:
                if ctx <= s["seq"]:
                    at_ctx = v + extra * (0.7 if s["arch_kind"] == "mamba" else 1)
                    run.log(f"val/loss_ctx-{ctx}", step, te, at_ctx)
                    last[f"val/loss_ctx-{ctx}"] = at_ctx
            best_val = min(best_val, v)
            last.update({"val/loss": v, "val/ppl": math.exp(v), "best/val_loss": best_val})
            say(
                te,
                f"eval  step {step:>7,} | val/loss {v:.4f} | ppl {math.exp(v):.2f} | "
                f"best {best_val:.4f}",
            )
            if step % (s["eval_every"] * 5) == 0:
                accs = {k: x + 0.6 * normal() for k, x in evals(v).items()}
                for k, x in accs.items():
                    run.log(k, step, te + 240_000, x)
                last.update(accs)
                scores = ", ".join(f"{k.split('/')[1]} {x:.1f}" for k, x in accs.items())
                say(te + 240_000, f"lm-eval step {step:,}: {scores}")
            if step in checkpoints:
                checkpoints[step] = {"t": te + 20_000, "val": v, "loss": smooth, "lr": lr}
                say(
                    te + 20_000,
                    f"saved checkpoints/{s['name']}/step_{step:07d} "
                    f"({s['params'] * 2 * 3 / 1e9:.1f} GB with optimizer state)",
                )
    return int(t_of(step)) + 3_000, last, step


def checkpoint_files(s, step, info):
    """Real JSON files; the weights are placeholders (random kilobytes, not gigabytes)."""
    size = int(48_000 * math.sqrt(s["params"] / 1e8))
    state = {
        "step": step,
        "tokens": step * s["batch_tokens"],
        "train_loss": round(info["loss"], 4),
        "val_loss": round(info["val"], 4),
        "lr": info["lr"],
        "seed": s["config"]["seed"],
    }
    return {
        "config.json": json.dumps(s["config"], indent=2).encode(),
        "model.safetensors": os.urandom(size),
        "optimizer.pt": os.urandom(2 * size),
        "trainer_state.json": json.dumps(state, indent=2).encode(),
    }


def make(server, s):
    run = Run(server, s)
    h100 = "H100" in s["gpu"]
    cpu = {
        "model": "AMD EPYC 9454 48-Core Processor" if h100 else "AMD EPYC 7763 64-Core Processor",
        "cores": 96 if h100 else 128,
        "threads": 192 if h100 else 256,
        "memory_gb": 2015.6 if h100 else 1007.7,
    }
    details = {
        "python": {"implementation": "CPython", "executable": "/opt/conda/envs/lm/bin/python"},
        "torch": {"version": "2.5.1+cu124", "cuda": "12.4"},
        "slurm": {
            "id": str(s["slurm_job"]),
            "name": s["name"],
            "partition": "h100" if h100 else "a100",
            "account": "lm-research",
            "nodelist": s["node"],
            "ntasks": str(s["gpus"]),
            "cluster_name": "orion",
        },
        "env": {
            "CUDA_VISIBLE_DEVICES": ",".join(map(str, range(s["gpus"]))),
            "NCCL_DEBUG": "WARN",
            "HF_DATASETS_CACHE": "/scratch/hf",
            "TORCH_COMPILE": "1",
        },
    }
    run.init(PROJECT, environment(s, gpu=s["gpu"], cpu=cpu, packages=PACKAGES, details=details))
    run.describe_model(s["model"], s["start_ms"])
    every = s["ckpt_every"]
    checkpoints = {k: None for k in range(every, s["steps"] + 1, every)}
    end, last, last_step = train(run, checkpoints)
    for line in s.get("ending", lambda end, step: [])(end, last_step):
        run.say(*line)
    system(run, rng, s["start_ms"], end, s["gpus"], s["gpu_util"])
    summary = {k: round(v, 4) for k, v in last.items()}
    summary["params_M"] = round(s["params"] / 1e6, 1)
    run.flush(summary=summary)
    saved = []
    for step, info in checkpoints.items():
        if info:
            cid = run.checkpoint(step, checkpoint_files(s, step, info))
            saved.append((cid, step, info))
    if saved and s["state"] == "finished":
        best = min(saved, key=lambda c: c[2]["val"])
        server.api("PATCH", f"checkpoints/{best[0]}", {"important": True})
    run.finish(s["state"], end)
    return {
        "id": str(run.id),
        "name": s["name"],
        "start_ms": s["start_ms"],
        "end_ms": end,
        "checkpoints": [[step, info["t"]] for _, step, info in saved],
    }


# ---- The study -----------------------------------------------------------------------------


def sci(x):
    """1e-4, 3e-4, ..."""
    mantissa, exponent = f"{x:.0e}".split("e")
    return f"{mantissa}e{int(exponent)}"


def specs(now_ms: int) -> list[dict]:
    random.seed(11)
    models = archs()
    day0 = now_ms - 64 * DAY
    nodes = iter([f"orion-gpu-{i:03d}" for i in random.sample(range(1, 65), 60)])

    def at(days, hour):
        return int(day0 + days * DAY + hour * HOUR)

    def spec(name, arch, *, steps, lr, start, group, tags, optimizer="adamw", wd=0.1,
             schedule="cosine", warmup=2000, batch_tokens=524_288, seed=0, state="finished",
             gpus=8, gpu="NVIDIA A100-SXM4-80GB", **kw):  # fmt: skip
        (tree, active), arch_cfg, vocab, seq, mfu = models[arch]
        big = tree["params"] > 3e8
        model = description(
            tree,
            active,
            max(1, batch_tokens // seq // gpus // 4),
            seq,
            vocab,
            "FullyShardedDataParallel" if big else "DistributedDataParallel",
            arch,
        )
        eval_every = 500 if steps <= 30_000 else 1000 if steps <= 80_000 else 2500
        # About 3,500 points a metric, on steps evaluations fall on.
        log_every = max(
            n for n in (10, 20, 25, 50) if eval_every % n == 0 and (n <= steps / 3500 or n == 10)
        )
        config_file = f"configs/{group}/{name}.yaml"
        s = {
            "name": name,
            "arch": arch,
            "arch_kind": arch_cfg["arch"],
            "model": model,
            "params": tree["params"],
            "active": active,
            "vocab": vocab,
            "seq": seq,
            "steps": steps,
            "lr": lr,
            "warmup": warmup,
            "optimizer": optimizer,
            "wd": wd,
            "schedule": schedule,
            "batch_tokens": batch_tokens,
            "gpus": gpus,
            "gpu": gpu,
            "gpu_flops": 989e12 if "H100" in gpu else 312e12,
            "mfu": mfu * (1.08 if "H100" in gpu else 1),
            "start_ms": start,
            "state": state,
            "group": group,
            "tags": tags,
            "log_every": log_every,
            "eval_every": eval_every,
            "print_every": eval_every // 5 if steps <= 30_000 else eval_every // 2,
            "ckpt_every": eval_every * (4 if steps <= 30_000 else 5),
            "gpu_util": 92 if mfu > 0.3 else 84,
            "node": next(nodes),
            "slurm_job": random.randint(5_100_000, 5_400_000),
            "commit": f"{random.getrandbits(160):040x}",
            "config_file": config_file,
            "remote": "git@github.com:acme-ml/lmtrain.git",
            "command": f"torchrun --nproc_per_node={gpus} -m lmtrain.train --config {config_file}",
            "config": {
                "model": {
                    **arch_cfg,
                    "seq_len": seq,
                    **({"rope_theta": 10000.0} if arch_cfg["arch"] in ("llama", "moe") else {}),
                    "dropout": 0.0,
                    "tie_embeddings": arch_cfg["arch"] in ("gpt2", "mamba"),
                },
                "optim": {
                    "name": optimizer,
                    "lr": lr,
                    "betas": [0.9, 0.95] if optimizer != "lion" else [0.9, 0.99],
                    "weight_decay": wd,
                    "eps": 1e-8,
                    "grad_clip": 1.0,
                },
                "schedule": {
                    "name": schedule,
                    "warmup_steps": warmup,
                    "min_lr_ratio": 0.1,
                    **({"decay_fraction": 0.2} if schedule == "wsd" else {}),
                },
                "data": {
                    "dataset": "fineweb-edu",
                    "subset": "sample-100BT",
                    "tokens_per_batch": batch_tokens,
                    "tokenizer": "gpt2" if vocab > 50000 else "llama",
                },
                "train": {
                    "steps": steps,
                    "precision": "bf16",
                    "compile": True,
                    "fsdp": big,
                    "activation_checkpointing": tree["params"] > 1e9,
                },
                "seed": seed,
            },
        }
        s.update(kw)
        return s

    diverged = traceback(
        [
            "Traceback (most recent call last):",
            '  File "/workspace/lmtrain/lmtrain/train.py", line 318, in <module>',
            "    main()",
            '  File "/workspace/lmtrain/lmtrain/train.py", line 241, in main',
            '    raise FloatingPointError(f"non-finite loss at step {{step}}")',
            "\x1b[31mFloatingPointError: non-finite loss at step {step}\x1b[0m",
        ]
    )
    out = []
    # 1. Learning rate, llama-134m, two seeds: 4e-3 diverges, 2e-3 spikes and recovers.
    for i, lr in enumerate([1e-4, 3e-4, 6e-4, 1e-3, 2e-3, 4e-3]):
        for seed in (0, 1):
            diverges = lr >= 4e-3
            out.append(
                spec(
                    f"llama-134m-lr{sci(lr)}-s{seed}",
                    "llama-134m",
                    steps=20_000,
                    lr=lr,
                    warmup=500,
                    seed=seed,
                    start=at(2 + i * 0.4 + seed * 0.15, 9 + 3 * seed),
                    group="lr-sweep",
                    tags=["llama", "lr-sweep"] + (["diverged"] if diverges else []),
                    state="failed" if diverges else "finished",
                    diverge_at=6_000 + 1_500 * seed if diverges else None,
                    bumps=[(7_400 + 900 * seed, 0.9, 400), (12_100, 0.5, 300)]
                    if lr == 2e-3
                    else [],
                    ending=diverged if diverges else (lambda end, step: []),
                )
            )
    # 2. Scale and architecture: long runs, the biggest for six days on H100s.
    out += [
        spec("gpt2-124m-baseline", "gpt2-124m", steps=40_000, lr=6e-4, start=at(8, 10),
             group="scaling", tags=["gpt2", "baseline", "scaling"],
             notes="nanoGPT-style baseline: learned positions, LayerNorm, GELU."),
        spec("gpt2-355m", "gpt2-355m", steps=60_000, lr=3e-4, start=at(9, 14), group="scaling",
             tags=["gpt2", "scaling"]),
        spec("llama-134m-20B", "llama-134m", steps=40_000, lr=1e-3, start=at(8, 11),
             group="scaling", tags=["llama", "scaling"]),
        spec("llama-374m-30B", "llama-374m", steps=60_000, lr=6e-4, start=at(11, 9),
             group="scaling", tags=["llama", "scaling"]),
        spec("llama-1.1b-300B", "llama-1.1b", steps=300_000, lr=4e-4, warmup=5000,
             batch_tokens=1_048_576, start=at(14, 8), group="scaling",
             tags=["llama", "scaling", "long-run", "candidate"], gpu="NVIDIA H100 80GB HBM3",
             pauses=[(82_000, 5.5), (195_000, 13.0)],
             bumps=[(126_000, 0.35, 5_000), (236_000, 0.18, 3_600)],
             notes="The main run: 315B tokens on 8 H100s, six days. Preempted twice; two loss "
             "spikes (bad data shards) it got over."),
        spec("mamba-129m", "mamba-129m", steps=40_000, lr=1.5e-3, start=at(13, 16),
             group="scaling", tags=["mamba", "ssm", "scaling"],
             notes="Mamba with the same tokens as llama-134m-20B."),
        spec("moe-8x134m-top2", "moe-8x134m", steps=40_000, lr=8e-4, start=at(18, 10),
             group="scaling", tags=["moe", "scaling"],
             notes="8 experts, top-2 routing, load-balancing loss 0.01."),
    ]  # fmt: skip
    # 3. Optimizer and weight decay, llama-134m.
    for opt, lr in [("adamw", 1e-3), ("lion", 2e-4), ("sophia", 1e-3)]:
        for wd in (0.0, 0.1):
            out.append(
                spec(f"llama-134m-{opt}-wd{wd:g}", "llama-134m", steps=20_000, lr=lr,
                     optimizer=opt, wd=wd, start=at(27 + 0.3 * len(out) % 3, 10),
                     group="optimizer", tags=["llama", "optimizer"])
            )  # fmt: skip
    # 4. Schedules: cosine, warmup-stable-decay, constant; a short or long warmup.
    for schedule in ("cosine", "wsd", "constant"):
        for warmup in (500, 2000):
            out.append(
                spec(f"llama-134m-{schedule}-wu{warmup}", "llama-134m", steps=20_000, lr=1e-3,
                     schedule=schedule, warmup=warmup, start=at(35 + 0.4 * (len(out) % 6), 9),
                     group="schedule",
                     tags=["llama", "schedule"] + (["wsd"] if schedule == "wsd" else []))
            )  # fmt: skip
    # 5. Batch size at the same 10B tokens: fewer steps for bigger batches, the rate scaled.
    for tokens, steps, lr in [
        (262_144, 40_000, 7e-4),
        (524_288, 20_000, 1e-3),
        (1_048_576, 10_000, 1.4e-3),
        (2_097_152, 5_000, 2e-3),
    ]:
        out.append(
            spec(f"llama-134m-bs{tokens // 1024}k", "llama-134m", steps=steps, lr=lr,
                 batch_tokens=tokens, start=at(42 + 0.5 * (len(out) % 4), 11),
                 group="batch-size", tags=["llama", "batch-size"])
        )  # fmt: skip
    # 6. What goes wrong.
    out += [
        spec(
            "llama-1.1b-bs2M-oom", "llama-1.1b", steps=75_000, lr=6e-4,
            batch_tokens=2_097_152, start=at(49, 15), group="scaling", tags=["llama", "oom"],
            state="failed", stop_at=40, gpu="NVIDIA H100 80GB HBM3",
            ending=traceback([
                "Traceback (most recent call last):",
                '  File "/workspace/lmtrain/lmtrain/train.py", line 196, in train_step',
                "    loss.backward()",
                "\x1b[31mtorch.OutOfMemoryError: CUDA out of memory. Tried to allocate 4.00 GiB. "
                "GPU 5 has a total capacity of 79.11 GiB of which 2.31 GiB is free. Including "
                "non-PyTorch memory, this process has 76.79 GiB memory in use.\x1b[0m",
            ]),
            notes="2M tokens per step without activation checkpointing: doesn't fit.",
        ),
        spec(
            "moe-8x134m-top1", "moe-8x134m", steps=40_000, lr=8e-4, start=at(52, 10),
            group="scaling", tags=["moe"], state="crashed", stop_at=23_480,
            ending=lambda end, step: [
                (end, "[E ProcessGroupNCCL.cpp:607] [Rank 6] Watchdog caught collective "
                 "operation timeout: WorkNCCL(SeqNum=48211, OpType=ALLTOALL, NumelIn=12582912) "
                 "ran for 600034 milliseconds", True),
                (end + 800, "[E ProcessGroupNCCL.cpp:1414] [Rank 6] NCCL watchdog thread "
                 "terminated with exception", True),
            ],
        ),
        spec(
            "llama-374m-wsd-try", "llama-374m", steps=60_000, lr=8e-4, schedule="wsd",
            start=at(55, 9), group="schedule", tags=["llama", "wsd"], state="killed",
            stop_at=18_230,
            ending=lambda end, step: [
                (end, "^C", False),
                (end + 300, "KeyboardInterrupt", True),
                (end + 600, f"[W] stopped at step {step:,}: last checkpoint step_0015000", True),
            ],
            notes="Stopped by hand: the cluster was needed for the 1.1B run's evals.",
        ),
        spec(
            "gpt2-124m-debug", "gpt2-124m", steps=40_000, lr=6e-4, start=at(58, 17),
            group="scaling", tags=["debug"], state="failed", stop_at=180, gpus=1, dirty=True,
            branch="feat/packing",
            diff="diff --git a/lmtrain/data.py b/lmtrain/data.py\n--- a/lmtrain/data.py\n"
            "+++ b/lmtrain/data.py\n@@ -88,6 +88,7 @@ def pack(sequences, seq_len):\n"
            "+    # TODO: keep document boundaries\n",
            ending=traceback([
                "Traceback (most recent call last):",
                '  File "/workspace/lmtrain/lmtrain/data.py", line 94, in pack',
                "    batch = torch.stack(chunks)",
                "\x1b[31mRuntimeError: stack expects each tensor to be equal size, but got "
                "[1024] at entry 0 and [977] at entry 3\x1b[0m",
            ]),
        ),
    ]  # fmt: skip
    return out
