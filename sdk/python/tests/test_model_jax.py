"""JAX models described like PyTorch ones: Flax NNX and Linen, Equinox, and pytrees."""

from __future__ import annotations

import pytest

from lsc import _model_jax

jax = pytest.importorskip("jax")
jnp = jax.numpy


def child(node, name):
    return next(c for c in node["children"] if c["name"] == name)


def walk(node):
    yield node
    for c in node.get("children", []):
        yield from walk(c)


def test_flax_nnx():
    nnx = pytest.importorskip("flax.nnx")

    class Block(nnx.Module):
        def __init__(self, d, rngs):
            self.fc = nnx.Linear(d, d, rngs=rngs)
            self.bn = nnx.BatchNorm(d, rngs=rngs)
            self.drop = nnx.Dropout(0.5, rngs=rngs)

        def __call__(self, x):
            return self.drop(nnx.relu(self.bn(self.fc(x))))

    class Net(nnx.Module):
        def __init__(self, rngs):
            self.embed = nnx.Linear(8, 16, rngs=rngs)
            self.blocks = nnx.List([Block(16, rngs) for _ in range(3)])
            self.head = nnx.Linear(16, 4, rngs=rngs)

        def __call__(self, x):
            x = self.embed(x)
            for b in self.blocks:
                x = b(x)
            return self.head(x)

    net = Net(nnx.Rngs(0))
    stats = jax.tree.map(lambda a: a, nnx.state(net, nnx.BatchStat))
    d = _model_jax.describe(net, args=jnp.ones((4, 8)))
    assert d["framework"] == "flax.nnx" and "forward_error" not in d
    # Parameters (random state left out), batch statistics as buffers.
    params = sum(a.size for a in jax.tree.leaves(nnx.state(net, nnx.Param)))
    assert (d["params"] - d["buffers"], d["trainable_params"]) == (params, params)
    blocks = child(d["tree"], "blocks")["children"]
    assert [(b["class"], b.get("repeat")) for b in blocks] == [("Block", 3)]
    # Each module's FLOPs, in eval mode (dropout off): the whole is the sum of its parts.
    embed, head, block = child(d["tree"], "embed"), child(d["tree"], "head"), blocks[0]
    assert embed["flops"] == 2 * 4 * 8 * 16 + 4 * 16
    assert d["flops"] == embed["flops"] + 3 * block["flops"] + head["flops"]
    assert (embed["input"], head["output"]) == ("[4, 8]", "[4, 4]")
    assert embed["order"] < block["order"] < head["order"]
    # Its state and modes as they were.
    after = nnx.state(net, nnx.BatchStat)
    assert all(
        bool((a == b).all())
        for a, b in zip(jax.tree.leaves(stats), jax.tree.leaves(after), strict=True)
    )
    assert net.blocks[0].drop.deterministic is False


def test_flax_linen_with_and_without_variables():
    linen = pytest.importorskip("flax.linen")

    class Net(linen.Module):
        @linen.compact
        def __call__(self, x):
            x = linen.Dense(16)(x)
            return linen.Dense(4, name="head")(x)

    x = jnp.ones((2, 8))
    abstract = _model_jax.describe(Net(), args=x)
    given = _model_jax.describe(Net(), args=x, variables=Net().init(jax.random.key(0), x))
    for d in (abstract, given):
        assert d["framework"] == "flax.linen" and d["params"] == 8 * 16 + 16 + 16 * 4 + 4
        assert child(d["tree"], "head")["flops"] == 2 * 2 * 16 * 4 + 2 * 4
        assert d["flops"] == sum(c["flops"] for c in d["tree"]["children"])
        assert d["output"] == "[2, 4]"


def test_equinox():
    eqx = pytest.importorskip("equinox")
    mlp = eqx.nn.MLP(8, 4, 16, 2, key=jax.random.key(0))
    d = _model_jax.describe(mlp, args=jnp.ones((8,)))
    assert d["framework"] == "equinox" and d["class"] == "MLP"
    layers = child(d["tree"], "layers")["children"]
    assert [layer["class"] for layer in layers] == ["Linear"] * 3
    # Only modules and containers of arrays are nodes: not sizes or activation functions.
    assert all(n["class"] or n.get("children") for n in walk(d["tree"]))
    assert [layer["order"] for layer in layers] == [0, 1, 2]
    assert d["flops"] >= sum(layer["flops"] for layer in layers) > 0


def test_a_pytree_with_its_function():
    params = {"encoder": {"w": jnp.ones((8, 16)), "b": jnp.zeros(16)}, "head": [jnp.ones((16, 4))]}

    def apply(p, x):
        return jax.nn.relu(x @ p["encoder"]["w"] + p["encoder"]["b"]) @ p["head"][0]

    d = _model_jax.describe(params, args=jnp.ones((2, 8)), fn=apply)
    assert d["framework"] == "pytree" and d["params"] == 8 * 16 + 16 + 16 * 4
    assert [c["name"] for c in d["tree"]["children"]] == ["encoder", "head"]
    assert d["flops"] > 2 * 2 * 8 * 16
    # Without the function, the parameters only.
    assert "flops" not in _model_jax.describe(params)
    assert _model_jax.describe(params, args=jnp.ones((2, 8)))["forward_error"]


def test_what_is_a_jax_model():
    assert _model_jax.is_jax_model({"w": jnp.ones(3)})
    assert not _model_jax.is_jax_model({"w": [1, 2]})
    assert not _model_jax.is_jax_model("model")


def graph_names(d):
    return [n.get("op") or n.get("path") or n["kind"] for n in d["graph"]["nodes"]]


def test_the_graph_of_a_flax_model():
    nnx = pytest.importorskip("flax.nnx")

    class Gated(nnx.Module):
        def __init__(self, rngs):
            self.fc = nnx.Linear(8, 8, rngs=rngs)
            self.gate = nnx.Linear(8, 8, rngs=rngs)

        def __call__(self, x):
            return x + self.fc(x) * jax.nn.gelu(self.gate(x))

    class Net(nnx.Module):
        def __init__(self, rngs):
            self.block = Gated(rngs)
            self.head = nnx.Linear(16, 2, rngs=rngs)

        def __call__(self, x):
            x = self.block(x)
            return self.head(jnp.concatenate([x, x.mean(0, keepdims=True).repeat(3, 0)], -1))

    d = _model_jax.describe(Net(nnx.Rngs(0)), args=jnp.ones((3, 8)))
    names = graph_names(d)
    # gelu's few operations as one; the rest as they are written.
    assert names[:6] == ["input", "block.fc", "block.gate", "gelu", "mul", "add"]
    assert names[-3:] == ["concatenate", "head", "output"]
    edges = {(names[a], names[b]) for a, b in d["graph"]["edges"]}
    assert {("input", "add"), ("mul", "add")} <= edges
    assert d["graph"]["modules"]["block"][0] == "Gated"


def test_the_graph_of_an_equinox_model_and_a_pytree():
    eqx = pytest.importorskip("equinox")
    mlp = eqx.nn.MLP(4, 2, 8, 1, key=jax.random.key(0))
    # Equinox's own scopes (and vmap's) don't stand for modules: ours do.
    assert graph_names(_model_jax.describe(mlp, args=jnp.ones(4))) == [
        "input", "layers.0", "relu", "layers.1", "output"
    ]  # fmt: skip
    params = {"w": jnp.ones((8, 4)), "b": jnp.zeros(4)}
    d = _model_jax.describe(params, args=jnp.ones((2, 8)), fn=lambda p, x: x @ p["w"] + p["b"])
    assert graph_names(d) == ["input", "dot_general", "add", "output"]
