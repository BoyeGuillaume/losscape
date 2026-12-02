"""What a model is made of, for the Model tab of its run.

Works on anything shaped like a ``torch.nn.Module``, without importing PyTorch until a
forward pass needs it; JAX models (Flax NNX and Linen, Equinox, pytrees) are in
``_model_jax``, described the same way. Only names, shapes, counts and short descriptions leave
this file: never weights or inputs.
"""

from __future__ import annotations

import dataclasses
import weakref
from collections.abc import Mapping
from typing import Any

from . import _graph

MAX_MODULES = 5000
MAX_TEXT = 200
MAX_ITEMS = 8
MAX_DEPTH = 4
MAX_TENSORS_PER_MODULE = 32
_WRAPPERS = {"DistributedDataParallel", "DataParallel"}


def is_module(model: Any) -> bool:
    return all(
        callable(getattr(model, attr, None))
        for attr in ("named_children", "named_parameters", "named_buffers", "modules")
    )


def _unwrap(model: Any) -> tuple[Any, list[str]]:
    """The model inside DDP, DataParallel and ``torch.compile``, and what wrapped it."""
    wrappers: list[str] = []
    while True:
        cls = type(model).__name__
        if cls in _WRAPPERS and is_module(getattr(model, "module", None)):
            wrappers.append(cls)
            model = model.module
        elif is_module(getattr(model, "_orig_mod", None)):
            wrappers.append(cls)
            model = model._orig_mod
        else:
            return model, wrappers


def _text(value: str) -> str:
    return value if len(value) <= MAX_TEXT else value[: MAX_TEXT - 1] + "…"


def _is_lazy(tensor: Any) -> bool:
    """Not created yet: ``nn.LazyLinear`` before the first forward pass."""
    return type(tensor).__name__.startswith("Uninitialized")


def _size(tensor: Any) -> int:
    return 0 if _is_lazy(tensor) else int(tensor.numel())


def _dims(tensor: Any) -> list[int] | None:
    return None if _is_lazy(tensor) else [int(n) for n in tensor.shape]


def _bytes(tensor: Any) -> int:
    return 0 if _is_lazy(tensor) else _size(tensor) * int(tensor.element_size())


def _describe_value(value: Any, depth: int = 0) -> str:
    """A tensor as its shape, and containers of them, in a line."""
    shape = getattr(value, "shape", None)
    if shape is not None and not callable(shape):
        try:
            return str([int(n) for n in shape])
        except (TypeError, ValueError):
            return type(value).__name__
    if value is None:
        return "None"
    if depth >= MAX_DEPTH:
        return "…"

    def items(pairs: list[str], total: int) -> str:
        return ", ".join(pairs + (["…"] if total > len(pairs) else []))

    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        value = {f.name: getattr(value, f.name) for f in dataclasses.fields(value)}
        value = {k: v for k, v in value.items() if v is not None}
    if isinstance(value, Mapping):
        pairs = [
            f"{k}: {_describe_value(v, depth + 1)}" for k, v in list(value.items())[:MAX_ITEMS]
        ]
        return "{" + items(pairs, len(value)) + "}"
    if isinstance(value, list | tuple):
        return (
            "("
            + items([_describe_value(v, depth + 1) for v in value[:MAX_ITEMS]], len(value))
            + ")"
        )
    return type(value).__name__


def _describe_call(args: tuple[Any, ...], kwargs: Mapping[str, Any]) -> str:
    parts = [_describe_value(a) for a in args]
    parts += [f"{k}={_describe_value(v)}" for k, v in kwargs.items()]
    return _text(", ".join(parts))


class _Calls:
    """Input and output shapes of each module during a forward pass, the order they first
    ran in, and the FLOPs of each (by path, from PyTorch's counter)."""

    def __init__(self) -> None:
        self.inputs: dict[int, str] = {}
        self.outputs: dict[int, str] = {}
        self.counts: dict[int, int] = {}
        self.order: dict[int, int] = {}
        self.flops: dict[str, int] = {}

    def attach(self, model: Any) -> list[Any]:
        handles = []

        def before(module: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> None:
            key = id(module)
            self.counts[key] = self.counts.get(key, 0) + 1
            self.order.setdefault(key, len(self.order))
            self.inputs.setdefault(key, _describe_call(args, kwargs))

        def after(module: Any, _args: Any, output: Any) -> None:
            self.outputs.setdefault(id(module), _text(_describe_value(output)))

        for module in model.modules():
            handles.append(module.register_forward_pre_hook(before, with_kwargs=True))
            handles.append(module.register_forward_hook(after))
        return handles


#: Operations that only change how a tensor is stored (its type, its layout): they pass it on,
#: like views do.
_PASSING = {
    "to", "type", "type_as", "float", "half", "bfloat16", "double", "contiguous", "clone",
    "detach", "reshape", "flatten", "unflatten", "permute", "transpose", "squeeze", "unsqueeze",
    "expand", "expand_as", "view", "view_as",
}  # fmt: skip


class _Dataflow:
    """What fed what in a forward pass, followed tensor by tensor: each call of an innermost
    module is a node, and so is each operation between them (outside any innermost module),
    like a residual addition or a concatenation. Operations that only view their input
    (reshaping, transposing...) or its type pass it on, and those on constants alone aren't
    recorded."""

    def __init__(self, model: Any) -> None:
        self.graph = _graph.Graph()
        self.paths = {id(m): path for path, m in model.named_modules(remove_duplicate=False)}
        self.leaves = {id(m) for m in model.modules() if next(m.children(), None) is None}
        self.stack: list[str] = []
        self.in_leaf = 0
        # id(tensor) -> (node, a weak reference to it): ids are reused once tensors are freed.
        self.producers: dict[int, tuple[int, Any]] = {}

    def _tensors(self, value: Any) -> list[Any]:
        import torch
        from torch.utils._pytree import tree_leaves

        return [v for v in tree_leaves(value) if isinstance(v, torch.Tensor)]

    def _producer(self, tensor: Any) -> int | None:
        found = self.producers.get(id(tensor))
        return found[0] if found and found[1]() is tensor else None

    def _sources(self, value: Any) -> list[int]:
        found = (self._producer(t) for t in self._tensors(value))
        return list(dict.fromkeys(n for n in found if n is not None))

    def _produced(self, value: Any, node: int | None) -> None:
        if node is None:
            return
        for tensor in self._tensors(value):
            self.producers[id(tensor)] = (node, weakref.ref(tensor))

    def start(self, args: tuple[Any, ...], kwargs: Mapping[str, Any]) -> None:
        named = [(str(i), a) for i, a in enumerate(args)] + list(kwargs.items())
        for name, value in named:
            if self._tensors(value):
                node = self.graph.add("input", [], label=name, shape=_describe_value(value))
                self._produced(value, node)

    def finish(self, output: Any) -> None:
        sources = self._sources(output)
        if sources:
            self.graph.add("output", sources, shape=_text(_describe_value(output)))

    def attach(self, model: Any) -> list[Any]:
        def before(module: Any, _args: Any, _kwargs: Any) -> None:
            self.stack.append(self.paths.get(id(module), ""))
            if id(module) in self.leaves:
                self.in_leaf += 1

        def after(module: Any, args: Any, kwargs: Any, output: Any) -> None:
            path = self.stack.pop() if self.stack else ""
            if id(module) not in self.leaves:
                return
            self.in_leaf -= 1
            if self.in_leaf == 0:
                node = self.graph.add(
                    "module",
                    self._sources((args, kwargs)),
                    path=path,
                    shape=_text(_describe_value(output)),
                )
                self._produced(output, node)

        handles = []
        for module in model.modules():
            handles.append(module.register_forward_pre_hook(before, with_kwargs=True))
            handles.append(module.register_forward_hook(after, with_kwargs=True))
        return handles

    def mode(self) -> Any:
        """A ``TorchFunctionMode`` recording operations while it's on."""
        from torch.overrides import TorchFunctionMode

        flow = self

        class Record(TorchFunctionMode):
            def __torch_function__(self, func, types, args=(), kwargs=None):  # noqa: ANN001
                kwargs = kwargs or {}
                out = func(*args, **kwargs)
                try:
                    flow.operation(func, args, kwargs, out)
                except Exception:  # noqa: BLE001 - a graph left incomplete, never a failure
                    pass
                return out

        return Record()

    def operation(self, func: Any, args: Any, kwargs: Any, out: Any) -> None:
        if self.in_leaf:
            return
        sources = self._sources((args, kwargs))
        outs = self._tensors(out)
        if not sources or not outs:
            return
        raw = getattr(func, "__name__", "") or str(func)
        inplace = _graph.is_inplace(raw)
        if not inplace and _graph.op_name(raw) in _PASSING:
            for o in outs:
                self._produced(o, sources[0])
            return
        if not inplace:
            # A view of an input passes that input's node on.
            ins = self._tensors((args, kwargs))
            viewed = [next((i for i in ins if _same_storage(o, i)), None) for o in outs]
            if all(v is not None for v in viewed):
                for o, i in zip(outs, viewed, strict=True):
                    self._produced(o, self._producer(i))
                return
        node = self.graph.add(
            "op",
            sources,
            op=_graph.op_name(raw),
            scope=self.stack[-1] if self.stack else "",
            shape=_text(_describe_value(out)),
        )
        self._produced(out, node)


def _same_storage(a: Any, b: Any) -> bool:
    """One is a view of the other (or they share what they view): on any device, meta too."""
    if a is b:
        return True
    base_a, base_b = getattr(a, "_base", None), getattr(b, "_base", None)
    if (a if base_a is None else base_a) is (b if base_b is None else base_b):
        return True
    try:
        return a.untyped_storage().data_ptr() == b.untyped_storage().data_ptr() != 0
    except Exception:  # noqa: BLE001 - meta and sparse tensors, say
        return False


def _forward(
    model: Any, args: tuple[Any, ...], kwargs: Mapping[str, Any]
) -> tuple[_Calls, int | None, str | None, _graph.Graph | None]:
    """Runs the model once, leaving it as it was. Returns shapes, FLOPs, the graph of its
    computation and any error."""
    calls = _Calls()
    try:
        import torch
    except ImportError:
        return calls, None, "running a model takes PyTorch", None

    modules = list(model.modules())
    modes = [getattr(m, "training", False) for m in modules]
    devices = sorted(
        {p.device.index for p in model.parameters() if p.device.type == "cuda" and not _is_lazy(p)}
    )
    handles: list[Any] = []
    flops = None
    error = None
    flow = _Dataflow(model)
    try:
        model.eval()
        with torch.no_grad(), torch.random.fork_rng(devices=devices):
            handles = calls.attach(model) + flow.attach(model)
            flow.start(args, kwargs)
            with flow.mode():
                output = model(*args, **kwargs)
            flow.finish(output)
            del output
            for handle in handles:
                handle.remove()
            handles = []
            flops = _count_flops(model, args, kwargs, calls)
    except Exception as err:  # noqa: BLE001 - whatever the model raises is reported
        error = _text(f"{type(err).__name__}: {err}")
    finally:
        for handle in handles:
            handle.remove()
        for module, mode in zip(modules, modes, strict=True):
            module.training = mode
    return calls, flops, error, None if error else flow.graph


def _count_flops(
    model: Any, args: tuple[Any, ...], kwargs: Mapping[str, Any], calls: _Calls
) -> int | None:
    """An estimate from PyTorch's own counter, when it can follow the model: in total, and
    each module's (its children's included) in ``calls.flops``, by path."""
    try:
        import torch
        from torch.utils.flop_counter import FlopCounterMode

        # With gradients on: PyTorch's fused fast paths (TransformerEncoderLayer in eval mode,
        # say) run without them, and their FLOPs can't be counted.
        with torch.enable_grad(), FlopCounterMode(display=False) as counter:
            model(*args, **kwargs)
        # Named by the model's class, then the path: "GPT.blocks.0.attn".
        root = type(model).__name__
        for name, ops in counter.get_flop_counts().items():
            if name == "Global":
                continue
            path = "" if name == root else name.removeprefix(root + ".")
            calls.flops[path] = int(sum(ops.values()))
        return int(counter.get_total_flops())
    except Exception:  # noqa: BLE001 - shapes are still worth having without this
        return None


def _tree(model: Any, calls: _Calls) -> tuple[dict[str, Any], dict[int, tuple[int, bool]]]:
    """The module tree, with parameter counts that count shared weights once."""
    module_paths: dict[int, str] = {}
    param_paths: dict[int, str] = {}

    def visit(
        name: str, module: Any, path: str
    ) -> tuple[dict[str, Any], dict[int, tuple[int, bool]], str]:
        key = id(module)
        cls = type(module).__name__
        if key in module_paths:
            node = {"name": name, "class": cls, "params": 0, "trainable": 0}
            node["shared_with"] = module_paths[key]
            return node, {}, f"{cls}:shared"
        module_paths[key] = path

        node = {"name": name, "class": cls}
        extra_repr = getattr(module, "extra_repr", None)
        extra = extra_repr() if callable(extra_repr) else ""
        if extra:
            node["extra"] = _text(str(extra).replace("\n", " "))
        if key in calls.inputs:
            node["input"] = calls.inputs[key]
        if key in calls.outputs:
            node["output"] = calls.outputs[key]
        if calls.counts.get(key, 0) > 1:
            node["calls"] = calls.counts[key]
        if key in calls.order:
            node["order"] = calls.order[key]
        if path in calls.flops:
            node["flops"] = calls.flops[path]

        counted: dict[int, tuple[int, bool]] = {}
        tensors = []
        signature = [cls, extra, node.get("input", ""), node.get("output", "")]
        for tensor_name, param in module.named_parameters(recurse=False):
            shared = param_paths.setdefault(id(param), f"{path}.{tensor_name}".lstrip("."))
            trainable = bool(param.requires_grad)
            entry: dict[str, Any] = {
                "name": tensor_name,
                "shape": _dims(param),
                "trainable": trainable,
            }
            if shared != f"{path}.{tensor_name}".lstrip("."):
                entry["shared_with"] = shared
            tensors.append(entry)
            counted[id(param)] = (_size(param), trainable)
            signature.append(f"{tensor_name}:{entry['shape']}:{trainable}")
        for tensor_name, buffer in module.named_buffers(recurse=False):
            tensors.append({"name": tensor_name, "shape": _dims(buffer), "buffer": True})
            signature.append(f"{tensor_name}:{_dims(buffer)}")
        if tensors:
            node["tensors"] = tensors[:MAX_TENSORS_PER_MODULE]

        children = []
        for child_name, child in module.named_children():
            child_node, child_counted, child_signature = visit(
                child_name, child, f"{path}.{child_name}".lstrip(".")
            )
            counted.update(child_counted)
            shown_name = "" if child_name.isdigit() else child_name
            signature.append(f"({shown_name}={child_signature})")
            # Identical numbered neighbours, such as the blocks of a transformer, show as one.
            if children and child_name.isdigit() and children[-1][1] == child_signature:
                first = children[-1][0]
                first["repeat"] = first.get("repeat", 1) + 1
                first["last"] = child_name
                first.setdefault("names", [first["name"]]).append(child_name)
            else:
                children.append((child_node, child_signature))
        if children:
            node["children"] = [c[0] for c in children]

        node["params"] = sum(n for n, _ in counted.values())
        node["trainable"] = sum(n for n, t in counted.values() if t)
        return node, counted, "|".join(signature)

    root, counted, _ = visit("", model, "")
    return root, counted


def _limit(root: dict[str, Any]) -> bool:
    """Keeps the modules nearest the top, within ``MAX_MODULES``. True if some had to go."""
    budget = MAX_MODULES
    queue = [root]
    cut = False
    for node in queue:
        children = node.get("children", [])
        if len(children) > budget:
            node["hidden_children"] = len(children)
            del node["children"]
            cut = True
            continue
        budget -= len(children)
        queue.extend(children)
    return cut


def describe(
    model: Any,
    *,
    args: Any = None,
    kwargs: Mapping[str, Any] | None = None,
    path: str | None = None,
) -> dict[str, Any]:
    inner, wrappers = _unwrap(model)
    call_args = () if args is None else args if isinstance(args, tuple) else (args,)
    call_kwargs = dict(kwargs or {})
    ran = args is not None or bool(call_kwargs)

    calls = _Calls()
    flops = error = graph = None
    if ran:
        calls, flops, error, graph = _forward(inner, call_args, call_kwargs)

    # After the forward pass: that's when lazy modules get their parameters.
    tree, counted = _tree(inner, calls)
    params = list(inner.named_parameters())
    buffers = list(inner.named_buffers())
    out: dict[str, Any] = {
        "class": type(inner).__name__,
        "params": sum(n for n, _ in counted.values()),
        "trainable_params": sum(n for n, t in counted.values() if t),
        "buffers": sum(_size(b) for _, b in buffers),
        "size_bytes": sum(_bytes(p) for _, p in params + buffers),
        "dtypes": sorted({str(p.dtype) for _, p in params if not _is_lazy(p)}),
        "devices": sorted({str(p.device) for _, p in params if not _is_lazy(p)}),
        "tree": tree,
        "framework": "torch",
    }
    lazy = sum(1 for _, p in params if _is_lazy(p))
    if lazy:
        out["uninitialized"] = lazy
    if wrappers:
        out["wrappers"] = wrappers
    if path is not None:
        out["path"] = _text(str(path))
    if ran:
        out["input"] = _describe_call(call_args, call_kwargs)
        if id(inner) in calls.outputs:
            out["output"] = calls.outputs[id(inner)]
    if flops is not None:
        out["flops"] = flops
    if graph is not None and graph.nodes:
        modules = {
            path: (type(m).__name__, calls.flops.get(path))
            for path, m in inner.named_modules(remove_duplicate=False)
        }
        out["graph"] = graph.to_dict(modules)
    if error:
        out["forward_error"] = error
    if _limit(tree):
        out["truncated"] = True
    return out


def metrics(description: Mapping[str, Any], name: str) -> dict[str, float]:
    prefix = "model/" if name == "model" else f"model/{name}/"
    keys = ["params", "trainable_params", "size_bytes", "flops"]
    return {f"{prefix}{key}": description[key] for key in keys if key in description}
