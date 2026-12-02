import { describe, expect, it } from 'vitest';

import type { ModelGraph, ModelGraphNode } from '#lib/api/types.js';
import {
	buildView,
	collapse,
	initialExpanded,
	layout,
	straighten,
	wirePath
} from './model-graph.js';

// A small transformer: embedding, 3 blocks (norm, attention, residual add), a head.
function transformer(): ModelGraph {
	const nodes: ModelGraphNode[] = [{ kind: 'input', label: '0', shape: '[2, 8]' }];
	const edges: [number, number][] = [];
	const add = (node: ModelGraphNode, ...from: number[]) => {
		nodes.push(node);
		for (const f of from) edges.push([f, nodes.length - 1]);
		return nodes.length - 1;
	};
	let x = add({ kind: 'module', path: 'embed', shape: '[2, 8, 16]' }, 0);
	const modules: ModelGraph['modules'] = {
		'': ['Net', 1000],
		embed: ['Embedding', 0],
		blocks: ['ModuleList', null],
		head: ['Linear', 100]
	};
	for (let i = 0; i < 3; i++) {
		const b = `blocks.${i}`;
		Object.assign(modules, {
			[b]: ['Block', 300],
			[`${b}.norm`]: ['LayerNorm', 10],
			[`${b}.attn`]: ['Attention', 290],
			[`${b}.attn.q`]: ['Linear', 100]
		});
		const n = add({ kind: 'module', path: `${b}.norm`, shape: '[2, 8, 16]' }, x);
		const q = add({ kind: 'module', path: `${b}.attn.q`, shape: '[2, 8, 16]' }, n);
		const sm = add({ kind: 'op', op: 'softmax', scope: `${b}.attn`, shape: '[2, 8, 8]' }, q);
		x = add({ kind: 'op', op: 'add', scope: b, shape: '[2, 8, 16]' }, x, sm);
	}
	const h = add({ kind: 'module', path: 'head', shape: '[2, 8, 5]' }, x);
	add({ kind: 'output', shape: '[2, 8, 5]' }, h);
	return { nodes, edges, modules };
}

const ids = (v: ReturnType<typeof buildView>) => v.nodes.map((n) => n.id);

describe('the graph to draw', () => {
	const graph = transformer();

	it('closes modules, and chains identical blocks as one', () => {
		const view = buildView(graph, new Set(['', 'blocks']));
		const chain = view.nodes.find((n) => n.kind === 'chain')!;
		expect(chain).toMatchObject({
			label: 'Block',
			members: ['blocks.0', 'blocks.1', 'blocks.2'],
			flops: 900,
			parent: 'k:blocks'
		});
		expect(view.edges.map((e) => [e.source, e.target])).toEqual([
			['n:0', 'n:1'],
			['n:1', chain.id],
			[chain.id, 'n:14'],
			['n:14', 'n:15']
		]);
		// With the model alone open: blocks as one module.
		expect(ids(buildView(graph, new Set(['']))).filter((i) => i.startsWith('g:'))).toEqual([
			'g:blocks'
		]);
	});

	it('shows each block when the chain is unfolded, and what is in an open one', () => {
		const unfolded = buildView(graph, new Set(['', 'blocks']), new Set(['blocks']));
		expect(unfolded.nodes.filter((n) => n.kind === 'group').map((n) => n.path)).toEqual([
			'blocks.0',
			'blocks.1',
			'blocks.2'
		]);
		const open = buildView(graph, new Set(['', 'blocks', 'blocks.1']));
		// Block 1's norm, its attention (closed), its residual add, in a box in the blocks' box.
		const inside = open.nodes.filter((n) => n.parent === 'k:blocks.1');
		expect(inside.map((n) => [n.kind, n.path ?? n.label])).toEqual([
			['module', 'blocks.1.norm'],
			['group', 'blocks.1.attn'],
			['op', 'add']
		]);
		expect(open.nodes.find((n) => n.id === 'k:blocks.1')?.parent).toBe('k:blocks');
		// The residual: block 0 into block 1's add, around its layers.
		const add = inside[2].id;
		expect(open.edges.filter((e) => e.target === add).map((e) => e.source)).toContain('g:blocks.0');
	});

	it('opens what it can at first, and closes a module with what is open in it', () => {
		expect([...initialExpanded(graph, 8)].sort()).toEqual(['', 'blocks']);
		// Then the first block opened, the others a chain after it, and inside it.
		expect([...initialExpanded(graph, 1000)].sort()).toEqual([
			'',
			'blocks',
			'blocks.0',
			'blocks.0.attn'
		]);
		const view = buildView(graph, initialExpanded(graph, 1000));
		expect(view.nodes.find((n) => n.kind === 'chain')?.members).toEqual(['blocks.1', 'blocks.2']);
		expect([...collapse(new Set(['', 'blocks', 'blocks.1', 'blocks.1.attn']), 'blocks.1')]).toEqual(
			['', 'blocks']
		);
	});

	it('lays it out left to right, each inside its box', () => {
		const view = buildView(graph, new Set(['', 'blocks', 'blocks.1']), new Set(['blocks']));
		const { nodes: placed, routes } = layout(view);
		const at = new Map(placed.map((p) => [p.id, p]));
		expect(at.get('n:1')!.x).toBeLessThan(at.get('n:14')!.x);
		for (const p of placed.filter((p) => p.parent)) {
			const box = at.get(p.parent!)!;
			expect(p.x).toBeGreaterThanOrEqual(0);
			expect(p.y).toBeGreaterThan(0); // below its title
			expect(p.x + p.width).toBeLessThanOrEqual(box.width + 0.5);
			expect(p.y + p.height).toBeLessThanOrEqual(box.height + 0.5);
		}
		// Every edge has a way, from its source to its target.
		const abs = (id: string): { x: number; y: number } => {
			const p = at.get(id)!;
			const o = p.parent ? abs(p.parent) : { x: 0, y: 0 };
			return { x: o.x + p.x, y: o.y + p.y };
		};
		for (const edge of view.edges) {
			const way = routes.get(edge.id)!;
			const [s, t] = [at.get(edge.source)!, at.get(edge.target)!];
			expect(way.length).toBeGreaterThan(1);
			expect(way[0].x).toBeCloseTo(abs(edge.source).x + s.width, 0);
			expect(way.at(-1)!.x).toBeCloseTo(abs(edge.target).x, 0);
			expect(way.at(-1)!.y).toBeCloseTo(abs(edge.target).y + t.height / 2, 0);
		}
		// The residual into block 1's add comes in through its box's left side.
		const add = view.nodes.find((n) => n.parent === 'k:blocks.1' && n.label === 'add')!;
		const residual = routes.get(`g:blocks.0->${add.id}`)!;
		const box = abs('k:blocks.1');
		const enters = residual.some((a, i) => {
			const b = residual[i + 1];
			return (
				b !== undefined &&
				Math.abs(a.y - b.y) < 0.5 &&
				a.x <= box.x &&
				b.x >= box.x &&
				a.y > box.y &&
				a.y < box.y + at.get('k:blocks.1')!.height
			);
		});
		expect(enters).toBe(true);
	});

	it('draws what feeds many things far away as a reference next to each', () => {
		// A chain of 8 layers, and positions fed to all but the first.
		const nodes: ModelGraphNode[] = [
			{ kind: 'input', label: '0' },
			{ kind: 'module', path: 'pos' }
		];
		const edges: [number, number][] = [[0, 1]];
		const modules: ModelGraph['modules'] = { '': ['Net', null], pos: ['Positions', null] };
		for (let i = 0; i < 8; i++) {
			nodes.push({ kind: 'module', path: `layer${i}` });
			modules[`layer${i}`] = ['Linear', null];
			edges.push([i === 0 ? 0 : nodes.length - 2, nodes.length - 1]);
			if (i > 0) edges.push([1, nodes.length - 1]);
		}
		const { nodes: placed, routes } = layout(buildView({ nodes, edges, modules }, new Set([''])));
		const refs = placed.filter((p) => p.kind === 'ref');
		// Next to the layers it doesn't feed directly: a wire to the nearest, references after.
		expect(refs.length).toBe(6);
		expect(refs.every((r) => r.label === 'pos' && r.source === 'n:1')).toBe(true);
		const fromRef = routes.get('n:1->n:9')!;
		const ref = placed.find((p) => p.id === refs.find((r) => r.id.endsWith('->n:9'))!.id)!;
		expect(fromRef[0]).toEqual({ x: ref.x + ref.width, y: ref.y + ref.height / 2 });
	});

	it('draws wires straight across, stepping between', () => {
		expect(
			wirePath([
				{ x: 0, y: 0 },
				{ x: 100, y: 0 }
			])
		).toBe('M 0 0 L 100 0');
		const step = wirePath([
			{ x: 0, y: 0 },
			{ x: 100, y: 60 }
		]);
		// Across to halfway, down (corners rounded), across again.
		expect(step.startsWith('M 0 0 L 42 0 Q 50 0 50 8')).toBe(true);
		expect(step.endsWith('L 100 60')).toBe(true);
	});

	it('goes straight unless something is in the way', () => {
		// At 100, up to 80 between x 50 and 150, back to 100.
		const detour = [
			{ x: 0, y: 100 },
			{ x: 50, y: 100 },
			{ x: 50, y: 80 },
			{ x: 150, y: 80 },
			{ x: 150, y: 100 },
			{ x: 200, y: 100 }
		];
		expect(straighten(detour, [])).toEqual([
			{ x: 0, y: 100 },
			{ x: 200, y: 100 }
		]);
		// Something at 100 in between: the way around stays.
		const block = { x: 90, y: 90, width: 20, height: 20 };
		expect(straighten(detour, [block]).map((p) => p.y)).toContain(80);
		// Two steps down one right after the other: one.
		const stutter = [
			{ x: 0, y: 0 },
			{ x: 50, y: 0 },
			{ x: 50, y: 10 },
			{ x: 60, y: 10 },
			{ x: 60, y: 50 },
			{ x: 200, y: 50 }
		];
		expect(straighten(stutter, []).filter((p) => p.y !== 0 && p.y !== 50)).toEqual([]);
	});
});
