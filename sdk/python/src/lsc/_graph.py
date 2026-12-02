"""A model's computation as a graph, for the Model tab: what ran in its forward pass and what
fed what. Nodes are the model's inputs and outputs, its innermost modules (each call one
node), and the operations between them (an addition, a concatenation, a matrix product...),
each with the module it ran in. Recorded by ``_model`` for PyTorch and ``_model_jax`` for JAX.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

#: Nodes recorded at most: past it, the graph is marked truncated.
MAX_NODES = 20_000


class Graph:
    def __init__(self) -> None:
        self.nodes: list[dict[str, Any]] = []
        self.edges: dict[tuple[int, int], None] = {}
        self.truncated = False

    def add(
        self, kind: str, inputs: Iterable[int], *, shape: str | None = None, **fields: Any
    ) -> int | None:
        """A node fed by ``inputs`` (node ids); None once there are too many."""
        if len(self.nodes) >= MAX_NODES:
            self.truncated = True
            return None
        node = {"kind": kind, **{k: v for k, v in fields.items() if v is not None}}
        if shape is not None:
            node["shape"] = shape
        self.nodes.append(node)
        i = len(self.nodes) - 1
        for source in inputs:
            if source != i:
                self.edges[(source, i)] = None
        return i

    def to_dict(self, modules: Mapping[str, tuple[str, int | None]]) -> dict[str, Any]:
        """With the class and FLOPs of each module the nodes are in, by path."""
        used = {""}
        for node in self.nodes:
            path = node.get("path", node.get("scope"))
            while path:
                used.add(path)
                path = path.rpartition(".")[0]
        # Inputs nothing used (a mask the model ignored, say) left out.
        fed = {a for a, _ in self.edges}
        keep = [i for i, n in enumerate(self.nodes) if n["kind"] != "input" or i in fed]
        index = {old: new for new, old in enumerate(keep)}
        return {
            "nodes": [self.nodes[i] for i in keep],
            "edges": [[index[a], index[b]] for a, b in self.edges],
            "modules": {
                path: [cls, flops] for path, (cls, flops) in modules.items() if path in used
            },
            **({"truncated": True} if self.truncated else {}),
        }


def op_name(name: str) -> str:
    """``__radd__``, ``__iadd__`` and ``add_`` are all an addition."""
    if name.startswith("__") and name.endswith("__"):
        name = name[2:-2]
        if name[:1] in "ri" and name[1:] in _BINARY:
            name = name[1:]
    return name.rstrip("_") or name


def is_inplace(name: str) -> bool:
    return (name.endswith("_") and not name.endswith("__")) or (
        name.startswith("__i") and name[3:-2] in _BINARY
    )


_BINARY = {
    "add", "sub", "mul", "truediv", "floordiv", "matmul", "pow", "mod", "and", "or", "xor",
    "lshift", "rshift",
}  # fmt: skip
