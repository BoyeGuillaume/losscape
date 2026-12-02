"""What a JAX model is made of: Flax NNX and Linen modules, Equinox modules, and pytrees of
arrays (Haiku's parameters, or any). Described like a PyTorch model (``_model``): the same tree
of modules, with their parameters, shapes and FLOPs, for the same Model tab.

FLOPs are XLA's estimate of a forward pass for the example input (a multiply-add counts 2,
as PyTorch's counter does), from the lowered computation: nothing is compiled. Each module's
are its own call's, its children's included.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Mapping
from typing import Any

from . import _graph as _graph_mod
from ._model import _describe_call, _describe_value, _limit, _text

#: Collections of variables that are trained (others, like batch statistics, are buffers).
_TRAINED = {"params"}


def _module_of(value: Any) -> str | None:
    """Which kind of JAX model this is: "nnx", "linen", "equinox", "pytree", or None."""
    mro = [f"{c.__module__}.{c.__name__}" for c in type(value).__mro__]
    if any(m.startswith("flax.nnx.") and m.endswith(".Module") for m in mro):
        return "nnx"
    if any(m.startswith("flax.linen.") and m.endswith(".Module") for m in mro):
        return "linen"
    if any(m.startswith("equinox.") and m.endswith(".Module") for m in mro):
        return "equinox"
    try:
        import jax
    except ImportError:
        return None
    leaves = jax.tree_util.tree_leaves(value)
    if leaves and all(hasattr(leaf, "shape") and hasattr(leaf, "dtype") for leaf in leaves):
        return "pytree"
    return None


def is_jax_model(value: Any) -> bool:
    return _module_of(value) is not None


def _flops(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> int | None:
    """XLA's FLOPs for a call, from the lowered computation (not compiled)."""
    try:
        import jax

        cost = jax.jit(fn).lower(*args, **kwargs).cost_analysis()
        if isinstance(cost, list):  # older JAX: one per device
            cost = cost[0] if cost else None
        flops = (cost or {}).get("flops")
        return int(flops) if flops is not None and flops >= 0 else None
    except Exception:  # noqa: BLE001 - shapes and parameters are worth having without this
        return None


def _abstract(tree: Any) -> Any:
    """Arrays as shapes and dtypes: what lowering needs, no data."""
    import jax

    def spec(x: Any) -> Any:
        return jax.ShapeDtypeStruct(x.shape, x.dtype) if hasattr(x, "shape") else x

    return jax.tree_util.tree_map(spec, tree)


def _tensor(name: str, array: Any, trainable: bool) -> tuple[dict[str, Any], int, int]:
    """A tensor's entry, its element count and its bytes."""
    shape = [int(n) for n in getattr(array, "shape", ())]
    size = 1
    for n in shape:
        size *= n
    entry: dict[str, Any] = {"name": name, "shape": shape}
    if trainable:
        entry["trainable"] = True
    else:
        entry["buffer"] = True
    itemsize = getattr(getattr(array, "dtype", None), "itemsize", 0) or 0
    return entry, size, size * int(itemsize)


class _Node:
    """A module being described: its tensors, its children, what its calls showed."""

    def __init__(self, name: str, cls: str) -> None:
        self.name = name
        self.cls = cls
        self.tensors: list[dict[str, Any]] = []
        self.own: list[tuple[int, bool]] = []  # (elements, trainable) of its tensors
        self.children: dict[str, _Node] = {}
        self.input: str | None = None
        self.output: str | None = None
        self.calls = 0
        self.order: int | None = None
        self.flops: int | None = None

    def child(self, name: str, cls: str) -> _Node:
        node = self.children.get(name)
        if node is None:
            node = self.children[name] = _Node(name, cls)
        elif cls and not node.cls:
            node.cls = cls
        return node

    def at(self, path: tuple[Any, ...]) -> _Node:
        node = self
        for part in path:
            node = node.child(str(part), "")
        return node

    def to_dict(self) -> tuple[dict[str, Any], int, int, str]:
        """Its description, parameters, trainable ones, and what identical neighbours share."""
        out: dict[str, Any] = {"name": self.name, "class": self.cls}
        if self.input is not None:
            out["input"] = self.input
        if self.output is not None:
            out["output"] = self.output
        if self.calls > 1:
            out["calls"] = self.calls
        if self.order is not None:
            out["order"] = self.order
        if self.flops is not None:
            out["flops"] = self.flops
        if self.tensors:
            out["tensors"] = self.tensors[:32]
        params = sum(n for n, _ in self.own)
        trainable = sum(n for n, t in self.own if t)
        signature = [self.cls, out.get("input", ""), out.get("output", "")]
        signature += [f"{t['name']}:{t['shape']}" for t in self.tensors]
        children: list[tuple[dict[str, Any], str]] = []
        for name, child in self.children.items():
            node, p, t, child_signature = child.to_dict()
            params, trainable = params + p, trainable + t
            signature.append(f"({'' if name.isdigit() else name}={child_signature})")
            # Identical numbered neighbours, such as the blocks of a transformer, show as one.
            if children and name.isdigit() and children[-1][1] == child_signature:
                first = children[-1][0]
                first["repeat"] = first.get("repeat", 1) + 1
                first["last"] = name
                first.setdefault("names", [first["name"]]).append(name)
            else:
                children.append((node, child_signature))
        if children:
            out["children"] = [c[0] for c in children]
        out["params"], out["trainable"] = params, trainable
        return out, params, trainable, "|".join(signature)


@contextlib.contextmanager
def _recording(classes: set[type], record: Callable[..., None]):
    """Each call of these classes' instances, recorded (with its inputs and output)."""
    originals: dict[type, Any] = {}
    for cls in classes:
        original = cls.__dict__.get("__call__")
        if original is None:
            continue

        def call(self: Any, *args: Any, _original: Any = original, **kwargs: Any) -> Any:
            out = _original(self, *args, **kwargs)
            record(self, args, kwargs, out)
            return out

        call.__wrapped__ = original  # type: ignore[attr-defined]
        originals[cls] = original
        type.__setattr__(cls, "__call__", call)
    try:
        yield
    finally:
        for cls, original in originals.items():
            type.__setattr__(cls, "__call__", original)


class _Recorder:
    """What each module instance's first call took and gave, in the order they ran."""

    def __init__(self) -> None:
        self.calls: dict[int, tuple[Any, tuple[Any, ...], dict[str, Any], Any]] = {}
        self.counts: dict[int, int] = {}
        self.order: dict[int, int] = {}
        self.started: dict[int, int] = {}
        self.clock = 0

    def __call__(self, module: Any, args: tuple[Any, ...], kwargs: dict[str, Any], out: Any):
        key = id(module)
        self.counts[key] = self.counts.get(key, 0) + 1
        if key not in self.calls:
            self.calls[key] = (module, _abstract(args), _abstract(kwargs), _abstract(out))


# ---- Flax NNX -------------------------------------------------------------------------------


#: What NNX's eval() and train() change.
_MODES = ("deterministic", "use_running_average")


def _value(variable: Any) -> Any:
    """A variable's array (``get_value()`` where ``.value`` is on its way out)."""
    get = getattr(variable, "get_value", None)
    return get() if callable(get) else variable.value


def _describe_nnx(model: Any, args: tuple[Any, ...], kwargs: dict[str, Any], ran: bool):
    import jax
    from flax import nnx

    root = _Node("", type(model).__name__)
    modules: dict[int, _Node] = {id(model): root}
    owners: list[tuple[tuple[Any, ...], Any]] = []
    for path, value in nnx.iter_graph(model):
        if isinstance(value, nnx.Module):
            node = root.at(path) if path else root
            node.cls = type(value).__name__
            modules.setdefault(id(value), node)
        elif (
            isinstance(value, nnx.Variable)
            and not isinstance(value, nnx.RngState)  # random state: not part of the model
            and hasattr(_value(value), "shape")
        ):
            owners.append((path, value))
    arrays: list[tuple[Any, bool]] = []
    for path, variable in owners:
        trainable = isinstance(variable, nnx.Param)
        array = _value(variable)
        entry, size, _ = _tensor(str(path[-1]), array, trainable)
        node = root.at(path[:-1]) if len(path) > 1 else root
        node.tensors.append(entry)
        node.own.append((size, trainable))
        arrays.append((array, trainable))

    flops = error = output = graph = None
    if ran:
        recorder = _Recorder()
        classes = {type(v) for _, v in nnx.iter_graph(model) if isinstance(v, nnx.Module)}
        paths = {
            id(v): ".".join(str(k) for k in p)
            for p, v in nnx.iter_graph(model)
            if isinstance(v, nnx.Module)
        }
        # A copy (the state holds the model's own variables), and the modes, put back after.
        state = jax.tree_util.tree_map(lambda a: a, nnx.state(model))
        modes = [
            (m, {a: getattr(m, a) for a in _MODES if hasattr(m, a)})
            for _, m in nnx.iter_graph(model)
            if isinstance(m, nnx.Module)
        ]

        def cost() -> None:
            """Each module's call, costed while the model is in eval mode (as it ran)."""
            costs: dict[str, int | None] = {}
            for key, (module, a, k, out) in recorder.calls.items():
                node = modules.get(key)
                if node is None:
                    continue
                node.input = _describe_call(a, k)
                node.output = _text(_describe_value(out))
                node.calls = recorder.counts.get(key, 0)
                graph, module_state = nnx.split(module)
                signature = f"{type(module).__name__}|{a}|{k}|{_abstract(module_state)}"
                if signature not in costs:

                    def call(s: Any, *a2: Any, _graph: Any = graph, **k2: Any) -> Any:
                        return nnx.merge(_graph, s)(*a2, **k2)

                    costs[signature] = _flops(call, _abstract(module_state), *a, **k)
                node.flops = costs[signature]

        try:
            model.eval()  # as for inference: no dropout, batch statistics as they are
            with _recording(classes, _order(recorder, modules)):
                out = model(*args, **kwargs)
            output = _text(_describe_value(out))
            cost()
            graph = _traced_graph(model, args, kwargs, root, _our_scope(paths), classes, paths)
        except Exception as err:  # noqa: BLE001 - whatever the model raises is reported
            error = _text(f"{type(err).__name__}: {err}")
        finally:
            nnx.update(model, state)  # batch statistics and random state as they were
            for module, values in modes:
                for attribute, value in values.items():
                    object.__setattr__(module, attribute, value)
        if error is None:
            flops = root.flops
    return root, arrays, flops, error, output, graph


def _order(recorder: _Recorder, modules: dict[int, _Node]):
    """Records calls, and the order modules started in (by when they're first seen)."""

    def record(module: Any, args: tuple[Any, ...], kwargs: dict[str, Any], out: Any) -> None:
        recorder(module, args, kwargs, out)
        node = modules.get(id(module))
        if node is not None and node.order is None:
            node.order = recorder.clock
            recorder.clock += 1

    return record


# ---- Flax Linen -----------------------------------------------------------------------------


def _describe_linen(
    module: Any,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    variables: Any,
    ran: bool,
):
    import jax

    root = _Node("", type(module).__name__)
    arrays: list[tuple[Any, bool]] = []
    flops = error = output = graph = None

    def add_variables(tree: Mapping[str, Any]) -> None:
        for collection, values in tree.items():
            trainable = collection in _TRAINED
            for path, array in jax.tree_util.tree_flatten_with_path(values)[0]:
                keys = [getattr(p, "key", getattr(p, "idx", p)) for p in path]
                node = root.at(tuple(keys[:-1]))
                entry, size, _ = _tensor(str(keys[-1]), array, trainable)
                node.tensors.append(entry)
                node.own.append((size, trainable))
                arrays.append((array, trainable))

    rows = None
    if ran:
        try:
            from flax.linen import summary

            table = summary._get_module_table(  # noqa: SLF001 - what Module.tabulate uses
                module, depth=None, show_repeated=True, compute_flops=True, compute_vjp_flops=False
            )
            rngs = {"params": jax.random.key(0), "dropout": jax.random.key(1)}
            rows = table(rngs, *args, **kwargs)
        except Exception as err:  # noqa: BLE001 - whatever the model raises is reported
            error = _text(f"{type(err).__name__}: {err}")
    if variables is not None:
        add_variables(variables)
    for i, row in enumerate(rows or []):
        node = root.at(tuple(row.path)) if row.path else root
        node.cls = type(row.module_copy).__name__
        node.input = _text(_describe_value(row.inputs))
        node.output = _text(_describe_value(row.outputs))
        node.order = i
        if row.flops is not None and row.flops >= 0:
            node.flops = int(row.flops)
        if variables is None:
            # Without the variables, their shapes as the table saw them: each module's own.
            for collection, values in row.module_variables.items():
                trainable = collection in _TRAINED
                for name, array in values.items():
                    if hasattr(array, "shape"):
                        entry, size, _ = _tensor(str(name), array, trainable)
                        node.tensors.append(entry)
                        node.own.append((size, trainable))
                        arrays.append((array, trainable))
    if rows:
        flops = root.flops
        output = root.output
        rngs = {"params": jax.random.key(0), "dropout": jax.random.key(1)}
        try:
            given = variables
            if given is None:
                given = jax.eval_shape(lambda: module.init(rngs, *args, **kwargs))
        except Exception:  # noqa: BLE001 - no graph, then
            given = None
        if given is not None:
            graph = _traced_graph(
                lambda v, *a, **k: module.apply(v, *a, rngs={"dropout": rngs["dropout"]}, **k),
                args,
                kwargs,
                root,
                _linen_scope,
                params=given,
            )
    return root, arrays, flops, error, output, graph


# ---- Equinox and pytrees --------------------------------------------------------------------


def _describe_pytree(
    tree: Any,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    fn: Callable[..., Any] | None,
    ran: bool,
):
    """Any pytree: Equinox modules keep their classes (and get per-module FLOPs); dicts,
    lists and other containers are nodes named by their keys."""
    import jax

    root = _Node("", type(tree).__name__ if _module_of(tree) == "equinox" else "")
    modules: dict[int, _Node] = {}
    paths: dict[int, str] = {}
    classes: set[type] = set()
    arrays: list[tuple[Any, bool]] = []

    def branch(value: Any) -> bool:
        """A module or a container, with arrays in it: a node of the tree."""
        container = _module_of(value) == "equinox" or isinstance(value, Mapping | list | tuple)
        return container and any(
            hasattr(leaf, "shape") for leaf in jax.tree_util.tree_leaves(value)
        )

    def visit(value: Any, node: _Node, path: str = "") -> None:
        if _module_of(value) == "equinox":
            modules[id(value)] = node
            paths[id(value)] = path
            classes.add(type(value))
            node.cls = type(value).__name__
            items = [(k, v) for k, v in vars(value).items() if not k.startswith("_")]
        elif isinstance(value, Mapping):
            items = list(value.items())
        elif isinstance(value, list | tuple):
            items = list(enumerate(value))
        elif hasattr(value, "shape") and hasattr(value, "dtype"):
            return
        else:
            return
        for key, child in items:
            if hasattr(child, "shape") and hasattr(child, "dtype"):
                trainable = bool(jax.numpy.issubdtype(child.dtype, jax.numpy.inexact))
                entry, size, _ = _tensor(str(key), child, trainable)
                node.tensors.append(entry)
                node.own.append((size, trainable))
                arrays.append((child, trainable))
            elif branch(child):
                visit(child, node.child(str(key), ""), f"{path}.{key}" if path else str(key))

    visit(tree, root)
    flops = error = output = graph = None
    if ran:
        call = fn if fn is not None else (tree if callable(tree) else None)
        if call is None:
            error = "a forward pass takes fn, or a callable model (an Equinox module)"
        else:
            recorder = _Recorder()
            whole = (tree, *args) if fn is not None else args
            try:
                with _recording(classes, _order(recorder, modules)):
                    out = call(*whole, **kwargs)
                output = _text(_describe_value(out))
            except Exception as err:  # noqa: BLE001 - whatever the model raises is reported
                error = _text(f"{type(err).__name__}: {err}")
            if error is None:
                for key, (module, a, k, out) in recorder.calls.items():
                    node = modules[key] if key in modules else None
                    if node is None:
                        continue
                    node.input = _describe_call(a, k)
                    node.output = _text(_describe_value(out))
                    node.calls = recorder.counts.get(key, 0)
                    node.flops = _module_flops(module, *a, **k)
                if fn is not None:
                    flops = _flops(fn, tree, *_abstract(args), **_abstract(kwargs))
                else:
                    flops = _module_flops(tree, *_abstract(args), **_abstract(kwargs))
                root.flops = root.flops if root.flops is not None else flops
                graph = _traced_graph(
                    call,
                    args,
                    kwargs,
                    root,
                    _our_scope(paths),
                    classes,
                    paths,
                    params=tree if fn is not None else None,
                )
    return root, arrays, flops, error, output, graph


def _module_flops(module: Any, *args: Any, **kwargs: Any) -> int | None:
    """An Equinox module's call: its arrays an argument, its other fields (sizes, activation
    functions) held fixed, as Equinox's own filter_jit does."""
    try:
        import equinox as eqx
    except ImportError:
        return None
    arrays, static = eqx.partition(module, eqx.is_array)
    return _flops(lambda p, *a, **k: eqx.combine(p, static)(*a, **k), arrays, *args, **kwargs)


# ---- The graph of its computation -----------------------------------------------------------

#: Primitives that only reshape, broadcast or cast what they're given: they pass it on.
_PASSING = {
    "reshape", "broadcast_in_dim", "squeeze", "expand_dims", "transpose",
    "convert_element_type", "copy", "copy_p",
}  # fmt: skip


@contextlib.contextmanager
def _scoped(classes: set[type], paths: Mapping[int, str]):
    """Each call of these classes' instances inside a ``jax.named_scope`` of its path: the
    traced operations then say which module they ran in."""
    import jax

    originals: dict[type, Any] = {}
    for cls in classes:
        original = cls.__dict__.get("__call__")
        if original is None:
            continue

        def call(self: Any, *args: Any, _original: Any = original, **kwargs: Any) -> Any:
            path = paths.get(id(self))
            if not path:
                return _original(self, *args, **kwargs)
            with jax.named_scope(path):
                return _original(self, *args, **kwargs)

        call.__wrapped__ = original  # type: ignore[attr-defined]
        originals[cls] = original
        type.__setattr__(cls, "__call__", call)
    try:
        yield
    finally:
        for cls, original in originals.items():
            type.__setattr__(cls, "__call__", original)


def _trace(call: Callable[..., Any], args: tuple[Any, ...], kwargs: dict[str, Any], params=None):
    """The program ``call`` makes, with ``params`` (if any) as its first argument: its arrays
    traced, everything else held fixed. Returns it, and its inputs' names and variables."""
    import jax

    found, treedef = jax.tree_util.tree_flatten_with_path((args, kwargs))
    leaves = [leaf for _, leaf in found]
    dynamic = [i for i, leaf in enumerate(leaves) if hasattr(leaf, "shape")]

    def run(p: Any, *arrays: Any) -> Any:
        full = list(leaves)
        for i, array in zip(dynamic, arrays, strict=True):
            full[i] = array
        a, k = jax.tree_util.tree_unflatten(treedef, full)
        return call(p, *a, **k) if params is not None else call(*a, **k)

    closed = jax.make_jaxpr(run)(params, *[leaves[i] for i in dynamic])
    skip = len(jax.tree_util.tree_leaves(params))
    names = [
        jax.tree_util.keystr(found[i][0][1:]).strip("[]'\"") or str(n)
        for n, i in enumerate(dynamic)
    ]
    return closed.jaxpr, list(zip(names, closed.jaxpr.invars[skip:], strict=True))


def _called(eqn: Any) -> tuple[str, str]:
    """Where in the user's code an operation comes from (file and line), and the library
    function it called there (``gelu``, ``mean``), if any: what makes it one operation."""
    try:
        from jax._src import source_info_util

        traceback = eqn.source_info.traceback
        frames = traceback.frames if traceback is not None else []
        user = next(
            (i for i, f in enumerate(frames) if source_info_util.is_user_filename(f.file_name)),
            None,
        )
    except Exception:  # noqa: BLE001 - an internal API: without it, an operation each
        return "", ""
    if user is None:
        return "", ""
    where = f"{frames[user].file_name}:{frames[user].line_num}"
    # Between the user's code and where the primitive is made: JAX's own machinery is past it.
    bound = max((i for i in range(user) if frames[i].function_name.endswith("bind")), default=-1)
    for frame in reversed(frames[max(bound + 1, user - 16) : user]):
        name = frame.function_name
        if name.isidentifier() and not name.startswith("_"):
            return where, name
    return where, ""


def _subprogram_name(eqn: Any) -> str | None:
    """A call's name: ``jit``'s, or the function a ``custom_jvp`` wraps (``relu``)."""
    name = eqn.params.get("name")
    if isinstance(name, str):
        return name
    for key in ("call_jaxpr", "jaxpr", "fun_jaxpr"):
        sub = eqn.params.get(key)
        info = getattr(getattr(sub, "jaxpr", sub), "debug_info", None)
        name = getattr(info, "func_name", None)
        if not name:
            name = str(getattr(info, "func_src_info", "") or "").split(" ")[0]
        if name:
            return name
    return None


def _graph(
    jaxpr: Any,
    inputs: list[tuple[str, Any]],
    modules: Mapping[str, tuple[str, int | None]],
    scope_of: Callable[[str], str],
) -> _graph_mod.Graph:
    """A traced program as a graph: the operations of each innermost module as one node, and
    those between modules grouped by the call in the user's code they come from."""
    graph = _graph_mod.Graph()
    producers: dict[Any, int] = {}

    def shape(var: Any) -> str:
        return str([int(n) for n in getattr(var.aval, "shape", ())])

    def known(var: Any) -> int | None:
        return None if _literal(var) else producers.get(var)

    for name, var in inputs:
        node = graph.add("input", [], label=name, shape=shape(var))
        if node is not None:
            producers[var] = node

    parents = {p.rpartition(".")[0] for p in modules if p}
    leaves = {p for p in modules if p and p not in parents}

    def leaf_of(path: str) -> str | None:
        while path:
            if path in leaves:
                return path
            path = path.rpartition(".")[0]
        return None

    def flush(key: tuple[Any, ...], eqns: list[Any]) -> None:
        made = {o for e in eqns for o in e.outvars}
        found = (known(v) for e in eqns for v in e.invars if not _literal(v) and v not in made)
        sources = list(dict.fromkeys(n for n in found if n is not None))
        outs = [o for e in eqns for o in e.outvars]
        if key[0] == "module":
            node = graph.add("module", sources, path=key[1], shape=shape(eqns[-1].outvars[0]))
        elif not sources:
            return  # computed from constants alone
        elif all(e.primitive.name in _PASSING for e in eqns):
            for o in outs:
                producers[o] = sources[0]
            return
        else:
            first = eqns[0]
            single = len(eqns) == 1 and not any(
                k in first.params for k in ("call_jaxpr", "jaxpr", "fun_jaxpr")
            )
            op = (
                (
                    first.primitive.name
                    if single
                    else _subprogram_name(first)
                    if len(eqns) == 1
                    else None
                )
                or key[3]
                or first.primitive.name
            )
            node = graph.add("op", sources, op=op, scope=key[1], shape=shape(eqns[-1].outvars[0]))
        if node is not None:
            for o in outs:
                producers[o] = node

    group: list[Any] = []
    current: tuple[Any, ...] | None = None
    for eqn in jaxpr.eqns:
        path = scope_of(str(eqn.source_info.name_stack))
        leaf = leaf_of(path)
        if leaf:
            key: tuple[Any, ...] = ("module", leaf)
        else:
            where, function = _called(eqn)
            # A library function's operations together (gelu's); others one by one.
            key = ("op", path, where, function) if function else ("op", path, "", "", id(eqn))
        if key != current and group:
            flush(current, group)  # type: ignore[arg-type]
            group = []
        current = key
        group.append(eqn)
    if group:
        flush(current, group)  # type: ignore[arg-type]
    sources = list(dict.fromkeys(n for v in jaxpr.outvars if (n := known(v)) is not None))
    if sources:
        out = jaxpr.outvars[0]
        graph.add("output", sources, shape=shape(out) if len(jaxpr.outvars) == 1 else None)
    return graph


def _literal(var: Any) -> bool:
    """A constant written into the program (not hashable, unlike its variables)."""
    return type(var).__name__ == "Literal"


def _module_paths(root: _Node) -> dict[str, tuple[str, int | None]]:
    """Every module's class and FLOPs, by path (names joined with dots)."""
    found: dict[str, tuple[str, int | None]] = {}

    def visit(node: _Node, path: str) -> None:
        found[path] = (node.cls, node.flops)
        for name, child in node.children.items():
            visit(child, f"{path}.{name}" if path else name)

    visit(root, "")
    return found


def _our_scope(paths: Mapping[int, str]) -> Callable[[str], str]:
    """Our own scopes are full paths: the innermost of them is where it ran (libraries and
    transforms add their own, like ``vmap()``)."""
    known = set(paths.values())

    def scope(stack: str) -> str:
        return next((p for p in reversed(stack.split("/")) if p in known), "")

    return scope


def _linen_scope(stack: str) -> str:
    """Linen names each module in turn, the model first: ``Net/blocks_0/Dense_0``."""
    return ".".join(p for p in stack.split("/")[1:] if "(" not in p) if stack else ""


def _traced_graph(
    call: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    root: _Node,
    scope_of: Callable[[str], str],
    classes: set[type] | None = None,
    paths: Mapping[int, str] | None = None,
    params: Any = None,
) -> _graph_mod.Graph | None:
    """The graph of what ``call`` computes; None if it can't be traced (it's only a picture)."""
    try:
        with _scoped(classes or set(), paths or {}):
            jaxpr, inputs = _trace(call, args, kwargs, params)
        return _graph(jaxpr, inputs, _module_paths(root), scope_of)
    except Exception:  # noqa: BLE001 - shapes and FLOPs are worth having without it
        import traceback

        traceback.print_exc()
        return None


# ---- Together -------------------------------------------------------------------------------


def describe(
    model: Any,
    *,
    args: Any = None,
    kwargs: Mapping[str, Any] | None = None,
    variables: Any = None,
    fn: Callable[..., Any] | None = None,
    path: str | None = None,
) -> dict[str, Any]:
    kind = _module_of(model)
    call_args = () if args is None else args if isinstance(args, tuple) else (args,)
    call_kwargs = dict(kwargs or {})
    ran = args is not None or bool(call_kwargs)
    if kind == "nnx":
        root, arrays, flops, error, output, graph = _describe_nnx(
            model, call_args, call_kwargs, ran
        )
    elif kind == "linen":
        root, arrays, flops, error, output, graph = _describe_linen(
            model, call_args, call_kwargs, variables, ran
        )
    else:
        root, arrays, flops, error, output, graph = _describe_pytree(
            model, call_args, call_kwargs, fn, ran
        )

    tree, params, trainable, _ = root.to_dict()
    out: dict[str, Any] = {
        "class": root.cls or type(model).__name__,
        "params": params,
        "trainable_params": trainable,
        "buffers": sum(_tensor("", a, t)[1] for a, t in arrays if not t),
        "size_bytes": sum(_tensor("", a, t)[2] for a, t in arrays),
        "dtypes": sorted({str(a.dtype) for a, _ in arrays}),
        "devices": sorted(_devices(arrays)),
        "tree": tree,
        "framework": {"nnx": "flax.nnx", "linen": "flax.linen"}.get(kind or "", kind or "jax"),
    }
    if path is not None:
        out["path"] = _text(str(path))
    if ran:
        out["input"] = _describe_call(call_args, call_kwargs)
        if output is not None:
            out["output"] = output
    if flops is not None:
        out["flops"] = flops
    if graph is not None and graph.nodes and not error:
        out["graph"] = graph.to_dict(_module_paths(root))
    if error:
        out["forward_error"] = error
    if _limit(tree):
        out["truncated"] = True
    return out


def _devices(arrays: list[tuple[Any, bool]]) -> set[str]:
    found: set[str] = set()
    for array, _ in arrays:
        devices = getattr(array, "devices", None)
        try:
            found |= {str(d) for d in devices()} if callable(devices) else set()
        except Exception:  # noqa: BLE001 - abstract arrays have none
            pass
    return found
