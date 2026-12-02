"""Real descriptions of the demo projects' models, made once and kept in scripts/demo/models/:
what the SDK records of each architecture (its modules, FLOPs, the graph of its computation),
built on PyTorch's meta device, so without memory or weights.

    uv run --with torch --with transformers --with torchvision python -m scripts.demo.make_models

They're described with a batch of 5 (`BATCH`): the demo puts each run's own in the shapes and
scales the FLOPs.
"""

from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent / "models"
BATCH = 5


def llms():
    from transformers import (
        GPT2Config,
        GPT2LMHeadModel,
        LlamaConfig,
        LlamaForCausalLM,
        MambaConfig,
        MambaForCausalLM,
        MixtralConfig,
        MixtralForCausalLM,
    )

    def llama(d, layers, heads, kv, ffn):
        return LlamaForCausalLM(
            LlamaConfig(
                hidden_size=d, num_hidden_layers=layers, num_attention_heads=heads,
                num_key_value_heads=kv, intermediate_size=ffn, vocab_size=32000,
                max_position_embeddings=2048, use_cache=False,
            )
        )  # fmt: skip

    def gpt2(d, layers, heads):
        return GPT2LMHeadModel(
            GPT2Config(n_embd=d, n_layer=layers, n_head=heads, vocab_size=50257, use_cache=False)
        )

    return {
        "gpt2-124m": (lambda: gpt2(768, 12, 12), 1024),
        "gpt2-355m": (lambda: gpt2(1024, 24, 16), 1024),
        "llama-134m": (lambda: llama(768, 12, 12, 12, 2048), 2048),
        "llama-374m": (lambda: llama(1024, 24, 16, 16, 2816), 2048),
        "llama-1.1b": (lambda: llama(2048, 22, 32, 4, 5632), 2048),
        "mamba-129m": (
            lambda: MambaForCausalLM(
                MambaConfig(
                    hidden_size=768,
                    num_hidden_layers=24,
                    state_size=16,
                    expand=2,
                    vocab_size=50280,
                    use_cache=False,
                )
            ),
            2048,
        ),
        "moe-8x134m": (
            lambda: MixtralForCausalLM(
                MixtralConfig(
                    hidden_size=768,
                    num_hidden_layers=12,
                    num_attention_heads=12,
                    num_key_value_heads=12,
                    intermediate_size=2048,
                    num_local_experts=8,
                    num_experts_per_tok=2,
                    vocab_size=32000,
                    use_cache=False,
                )
            ),
            2048,
        ),
    }


def vision():
    from torchvision import models
    from torchvision.models.vision_transformer import VisionTransformer

    def vit(dim, depth, heads):
        return VisionTransformer(224, 16, depth, heads, dim, dim * 4)

    return {
        "resnet18": models.resnet18,
        "resnet50": models.resnet50,
        "resnet152": models.resnet152,
        "vit-384": lambda: vit(384, 12, 6),
        "vit-768": lambda: vit(768, 12, 12),
        "vit-1024": lambda: vit(1024, 24, 16),
        "convnext-t": models.convnext_tiny,
    }


def main() -> None:
    import torch
    import transformers.masking_utils

    from lsc import _model

    # Whether attention can skip its mask looks at the mask's values, which meta tensors don't
    # have: for these causal models, with every token attended to, it always can.
    transformers.masking_utils._ignore_causal_mask_sdpa = lambda *a, **k: True

    HERE.mkdir(exist_ok=True)
    only = set(sys.argv[1:])
    made = []
    for key, (build, seq) in llms().items():
        ids = torch.zeros(BATCH, seq, dtype=torch.long, device="meta")
        made.append((key, build, ids, {"attention_mask": torch.ones_like(ids)}))
    for key, build in vision().items():
        made.append((key, build, torch.zeros(BATCH, 3, 224, 224, device="meta"), {}))
    for key, build, x, kwargs in made:
        if only and key not in only:
            continue
        with torch.device("meta"):
            model = build()
        description = _model.describe(model, args=x, kwargs=kwargs)
        if description.get("forward_error"):
            print(f"{key}: {description['forward_error']}", file=sys.stderr)
            continue
        if description.get("graph", {}).get("truncated"):
            # Mamba without its kernels scans token by token: a graph of the first few
            # thousand steps says less than none.
            del description["graph"]
        path = HERE / f"{key}.json.gz"
        path.write_bytes(gzip.compress(json.dumps(description).encode(), mtime=0))
        graph = description.get("graph", {})
        print(f"{key}: {len(graph.get('nodes', []))} nodes, {path.stat().st_size // 1024} KiB")


if __name__ == "__main__":
    main()
