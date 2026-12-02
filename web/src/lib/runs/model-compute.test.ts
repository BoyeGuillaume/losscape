import { describe, expect, it } from 'vitest';

import type { ModelNode } from '#lib/api/types.js';
import { byClass, icicle, inOrder, nodeAt } from './model-compute.js';

const node = (
	name: string,
	cls: string,
	params: number,
	flops: number | undefined,
	children: ModelNode[] = [],
	extra: Partial<ModelNode> = {}
): ModelNode => ({ name, class: cls, params, trainable: params, flops, children, ...extra });

// A small GPT: embeddings, 2 identical blocks (folded), a final norm and a head.
const attn = node('attn', 'CausalSelfAttention', 400, 3000, [
	node('c_attn', 'Conv1D', 300, 1200),
	node('c_proj', 'Conv1D', 100, 400)
]);
const mlp = node('mlp', 'MLP', 800, 1600, [
	node('fc', 'Linear', 400, 800),
	node('act', 'GELU', 0, undefined),
	node('proj', 'Linear', 400, 800)
]);
const block = node(
	'0',
	'Block',
	1220,
	4620,
	[node('ln_1', 'LayerNorm', 10, 10), attn, node('ln_2', 'LayerNorm', 10, 10), mlp],
	{ repeat: 2, order: 1 }
);
const gpt = node('', 'GPT', 3200, 10000, [
	node('lm_head', 'Linear', 450, 750, [], { order: 4 }),
	node('transformer', 'ModuleDict', 2750, 9250, [
		node('wte', 'Embedding', 300, 0, [], { order: 0 }),
		node('h', 'ModuleList', 2440, 9240, [block]),
		node('ln_f', 'LayerNorm', 10, 10, [], { order: 3 })
	])
]);

describe('by class', () => {
	const shares = Object.fromEntries(byClass(gpt).map((s) => [s.name, s]));

	it('counts what each module does itself, repeated blocks as many times', () => {
		// Attention's own matmuls (1400 not in its layers), in both blocks.
		expect(shares.CausalSelfAttention).toMatchObject({ params: 0, flops: 2800, modules: 2 });
		expect(shares.Conv1D).toMatchObject({ params: 800, flops: 3200, modules: 4 });
		expect(shares.Linear).toMatchObject({ params: 2050, flops: 3950, modules: 5 });
		expect(shares.LayerNorm).toMatchObject({ params: 50, flops: 50, modules: 5 });
		expect(shares.GPT).toBeUndefined(); // nothing of its own
	});

	it('adds up to the model', () => {
		const all = byClass(gpt);
		expect(all.reduce((n, s) => n + s.params, 0)).toBe(gpt.params);
		expect(all.reduce((n, s) => n + s.flops, 0)).toBe(gpt.flops);
		expect(all[0].name).toBe('Linear'); // the most compute first
	});

	it('names a pytree part by its name', () => {
		const tree = node('', '', 10, undefined, [node('encoder', '', 10, undefined)]);
		expect(byClass(tree).map((s) => s.name)).toEqual(['encoder']);
	});
});

describe('the order', () => {
	it('lists modules in the order they ran', () => {
		expect(inOrder(gpt.children![1]).map((c) => c.name)).toEqual(['wte', 'h', 'ln_f']);
		// A container not called itself (a dict) runs when its first module does.
		expect(inOrder(gpt).map((c) => c.name)).toEqual(['transformer', 'lm_head']);
	});
});

describe('the icicle', () => {
	it('spans each module by its share, children below it in order', () => {
		const cells = icicle(gpt, 'flops');
		const at = (key: string) => cells.find((c) => c.key === key)!;
		expect(at('')).toMatchObject({ x0: 0, x1: 1, depth: 0 });
		expect(at('transformer.h.0')).toMatchObject({ depth: 3, copies: 2, value: 9240 });
		expect(at('transformer').x0).toBe(0);
		expect(at('lm_head').x0).toBeCloseTo(0.925);
		expect(icicle(gpt, 'params').find((c) => c.key === 'lm_head')!.value).toBe(450);
	});

	it('finds a module by its key', () => {
		expect(nodeAt(gpt, 'transformer.h.0.attn')?.class).toBe('CausalSelfAttention');
		expect(nodeAt(gpt, 'nope')).toBeNull();
	});
});
