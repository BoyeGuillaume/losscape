// Where a model's parameters and compute are: down its tree of modules, and by class of
// module (the Model tab). Only from what the description says: its classes,
// names, order and counts.

import type { ModelNode } from '#lib/api/types.js';

export type Measure = 'flops' | 'params';
export const valueOf = (node: ModelNode, measure: Measure) =>
	measure === 'flops' ? (node.flops ?? 0) : node.params;

/** What a module is called when grouped: its class, or for a pytree's parts, its name. */
export const classOf = (node: ModelNode) => node.class || node.name || '(root)';

export type ClassShare = {
	name: string;
	params: number;
	flops: number;
	/** Modules of it, repeated blocks' copies included. */
	modules: number;
};

/**
 * Parameters and FLOPs by class of module. Each module counts what it does itself (its own
 * tensors, compute none of its children account for, like attention's matmuls): what's in
 * its children counts for their classes, so all of them add up to the model.
 */
export function byClass(root: ModelNode): ClassShare[] {
	const shares = new Map<string, ClassShare>();
	function visit(node: ModelNode, copies: number, depth: number) {
		if (depth > 64) return;
		const children = node.children ?? [];
		const childParams = children.reduce((n, c) => n + c.params * (c.repeat ?? 1), 0);
		const childFlops = children.reduce((n, c) => n + (c.flops ?? 0) * (c.repeat ?? 1), 0);
		const name = classOf(node);
		const s = shares.get(name) ?? { name, params: 0, flops: 0, modules: 0 };
		s.params += Math.max(0, node.params - childParams) * copies;
		if (node.flops !== undefined) s.flops += Math.max(0, node.flops - childFlops) * copies;
		s.modules += copies;
		shares.set(name, s);
		for (const child of children) visit(child, copies * (child.repeat ?? 1), depth + 1);
	}
	visit(root, 1, 0);
	return [...shares.values()]
		.filter((s) => s.params > 0 || s.flops > 0)
		.sort((a, b) => b.flops - a.flops || b.params - a.params || a.name.localeCompare(b.name));
}

/** When a module ran: itself, or if it isn't called (a list of blocks), its first child. */
function firstRan(node: ModelNode, depth = 0): number {
	if (node.order !== undefined || depth > 64) return node.order ?? Infinity;
	return Math.min(Infinity, ...(node.children ?? []).map((c) => firstRan(c, depth + 1)));
}

/** Colours by class: the chart's, for the classes doing the most; grey for the rest. */
export function classColors(classes: ClassShare[], byFlops: boolean): Map<string, string> {
	const ranked = [...classes].sort(
		(a, b) => (byFlops ? b.flops - a.flops : 0) || b.params - a.params
	);
	return new Map(
		ranked.map((c, i) => [
			c.name,
			i < 8
				? `var(--chart-${i + 1})`
				: 'color-mix(in oklab, var(--muted-foreground) 35%, transparent)'
		])
	);
}

/** A module's children in the order they ran; those that didn't run after, as listed. */
export function inOrder(node: ModelNode): ModelNode[] {
	return (node.children ?? [])
		.map((child, i) => ({ child, i, ran: firstRan(child) }))
		.sort((a, b) => a.ran - b.ran || a.i - b.i)
		.map(({ child }) => child);
}

export type Cell = {
	key: string;
	node: ModelNode;
	depth: number;
	/** Where it starts and ends across, 0 to 1. */
	x0: number;
	x1: number;
	/** All its copies together. */
	value: number;
	copies: number;
};

/** Cells narrower than this (a share of the width) aren't drawn, nor what's below them. */
const MIN_WIDTH = 0.002;

/**
 * The module tree as nested spans (an icicle): each module as wide as its share of `measure`,
 * its children below it in the order they ran, from `focus` down `depth` levels.
 */
export function icicle(focus: ModelNode, measure: Measure, depth = 6, focusKey = ''): Cell[] {
	const total = valueOf(focus, measure) || 1;
	const cells: Cell[] = [];
	function place(node: ModelNode, key: string, level: number, x0: number, copies: number) {
		const value = valueOf(node, measure) * copies;
		if (value / total < MIN_WIDTH) return;
		cells.push({ key, node, depth: level, x0, x1: x0 + value / total, value, copies });
		if (level + 1 >= depth || cells.length > 4000) return;
		let x = x0;
		for (const child of inOrder(node)) {
			const n = copies * (child.repeat ?? 1);
			place(child, key ? `${key}.${child.name}` : child.name, level + 1, x, n);
			x += (valueOf(child, measure) * n) / total;
		}
	}
	place(focus, focusKey, 0, 0, 1);
	return cells;
}

/** A module by its key (names joined with dots), from the root. */
export function nodeAt(root: ModelNode, key: string): ModelNode | null {
	if (!key) return root;
	let node: ModelNode | undefined = root;
	for (const name of key.split('.')) {
		node = node?.children?.find((c) => c.name === name);
		if (!node) return null;
	}
	return node;
}
