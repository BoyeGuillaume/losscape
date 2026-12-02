// A model's computation as a graph to look at (the Model tab): what the SDK recorded of its
// forward pass, with modules open or closed, chains of identical blocks as one, laid out.

import dagre from '@dagrejs/dagre';

import type { ModelGraph } from '#lib/api/types.js';

/** What's drawn: a recorded node, a closed module, a chain of identical ones, or an open
 * module (a box around what's in it). */
export type ViewNode = {
	id: string;
	kind: 'input' | 'output' | 'op' | 'module' | 'group' | 'chain' | 'cluster' | 'ref';
	/** Module path (for modules, groups, chains and clusters). */
	path?: string;
	/** Class of the module, or the operation's name. */
	label: string;
	shape?: string;
	flops?: number | null;
	/** In a chain: its modules' paths. */
	members?: string[];
	/** The open module it's drawn in. */
	parent?: string;
	/** Recorded nodes in it (for groups and chains). */
	size?: number;
	/** A reference's source: what it stands for, drawn elsewhere. */
	source?: string;
};
export type ViewEdge = { id: string; source: string; target: string; shape?: string };
export type View = { nodes: ViewNode[]; edges: ViewEdge[] };

const parentOf = (path: string) => (path.includes('.') ? path.slice(0, path.lastIndexOf('.')) : '');
/** A path and the modules it's in, outermost first, the model ('') left out. */
function ancestry(path: string): string[] {
	if (!path) return [];
	const parts = path.split('.');
	return parts.map((_, i) => parts.slice(0, i + 1).join('.'));
}

const name = (path: string) => path.slice(path.lastIndexOf('.') + 1);

/**
 * What's drawn with these modules open (`expanded`, by path; the model always is), and
 * chains of identical closed blocks shown as one except in modules listed in `unfolded`.
 */
export function buildView(
	graph: ModelGraph,
	expanded: ReadonlySet<string>,
	unfolded: ReadonlySet<string> = new Set()
): View {
	const classOf = (path: string) => graph.modules[path]?.[0] ?? '';
	const flopsOf = (path: string) => graph.modules[path]?.[1] ?? null;

	// Each recorded node: drawn as itself, or inside the outermost closed module around it.
	const shown: string[] = [];
	const nodes = new Map<string, ViewNode>();
	const groupFirst = new Map<string, number>();
	graph.nodes.forEach((n, i) => {
		const home = n.kind === 'module' ? parentOf(n.path ?? '') : (n.scope ?? '');
		const closed = ancestry(home).find((p) => !expanded.has(p));
		if (closed !== undefined) {
			const id = `g:${closed}`;
			shown.push(id);
			const group = nodes.get(id);
			if (group) group.size! += 1;
			else {
				groupFirst.set(closed, i);
				nodes.set(id, {
					id,
					kind: 'group',
					path: closed,
					label: classOf(closed),
					flops: flopsOf(closed),
					size: 1,
					shape: undefined
				});
			}
			return;
		}
		const id = `n:${i}`;
		shown.push(id);
		nodes.set(id, {
			id,
			kind: n.kind,
			path: n.kind === 'module' ? n.path : undefined,
			label:
				n.kind === 'module'
					? classOf(n.path ?? '')
					: n.kind === 'op'
						? (n.op ?? 'op')
						: n.kind === 'input'
							? (n.label ?? 'input')
							: 'output',
			shape: n.shape,
			flops: n.kind === 'module' ? flopsOf(n.path ?? '') : undefined
		});
	});
	// A group's shape: what its last recorded node gave.
	graph.nodes.forEach((n, i) => {
		const node = nodes.get(shown[i]);
		if (node?.kind === 'group') node.shape = n.shape ?? node.shape;
	});

	const edgeKey = (a: string, b: string) => `${a}->${b}`;
	const linked = new Set(graph.edges.map(([a, b]) => edgeKey(shown[a], shown[b])));

	// Closed identical blocks one after the other, each feeding the next: one chain.
	const chainOf = new Map<string, string>();
	const siblings = new Map<string, string[]>();
	for (const path of groupFirst.keys()) {
		const parent = parentOf(path);
		if (unfolded.has(parent) || !/^\d+$/.test(name(path))) continue;
		siblings.set(parent, [...(siblings.get(parent) ?? []), path]);
	}
	for (const [parent, paths] of siblings) {
		paths.sort((a, b) => groupFirst.get(a)! - groupFirst.get(b)!);
		let run: string[] = [];
		const close = () => {
			if (run.length > 1) {
				const id = `c:${parent}:${run[0]}`;
				const members = run.map((p) => nodes.get(`g:${p}`)!);
				nodes.set(id, {
					id,
					kind: 'chain',
					path: parent,
					label: classOf(run[0]),
					flops: members.every((m) => m.flops != null)
						? members.reduce((n, m) => n + (m.flops ?? 0), 0)
						: null,
					members: run,
					size: members.reduce((n, m) => n + (m.size ?? 0), 0),
					shape: members[members.length - 1].shape
				});
				for (const p of run) {
					nodes.delete(`g:${p}`);
					chainOf.set(`g:${p}`, id);
				}
			}
			run = [];
		};
		for (const path of paths) {
			const last = run[run.length - 1];
			if (last && classOf(last) === classOf(path) && linked.has(edgeKey(`g:${last}`, `g:${path}`)))
				run.push(path);
			else {
				close();
				run = [path];
			}
		}
		close();
	}
	const visible = (id: string) => chainOf.get(id) ?? id;

	// Open modules (but the model) as boxes, each in the one around it.
	const clusters = new Set<string>();
	const placeIn = (path: string) => {
		const at = path;
		if (!at) return undefined;
		for (const p of ancestry(at)) clusters.add(p);
		return `k:${at}`;
	};
	for (const node of nodes.values()) {
		if (node.kind === 'group') node.parent = placeIn(parentOf(node.path!));
		else if (node.kind === 'chain') node.parent = placeIn(node.path!);
		else if (node.kind === 'module') node.parent = placeIn(parentOf(node.path!));
		else if (node.kind === 'op') {
			const raw = graph.nodes[Number(node.id.slice(2))];
			node.parent = placeIn(raw.scope ?? '');
		}
	}
	const boxes: ViewNode[] = [...clusters]
		.sort((a, b) => a.split('.').length - b.split('.').length)
		.map((path) => ({
			id: `k:${path}`,
			kind: 'cluster',
			path,
			label: classOf(path),
			flops: flopsOf(path),
			parent: parentOf(path) ? `k:${parentOf(path)}` : undefined
		}));

	const edges = new Map<string, ViewEdge>();
	for (const [a, b] of graph.edges) {
		const source = visible(shown[a]);
		const target = visible(shown[b]);
		if (source === target) continue;
		const id = edgeKey(source, target);
		if (!edges.has(id)) edges.set(id, { id, source, target, shape: graph.nodes[a].shape });
	}
	return { nodes: [...boxes, ...nodes.values()], edges: [...edges.values()] };
}

/** Drawn at first: modules opened, the biggest first, while it stays readable. */
export function initialExpanded(graph: ModelGraph, limit = 60): Set<string> {
	const expanded = new Set<string>(['']);
	const tried = new Set<string>();
	const opened = new Set<string>();
	for (let round = 0; round < 200; round++) {
		const view = buildView(graph, expanded);
		// A closed module, or a chain's first block (the others stay a chain after it).
		const closed = view.nodes
			.filter((n) => n.kind === 'group' || n.kind === 'chain')
			.map((n) => ({
				path: n.kind === 'chain' ? n.members![0] : n.path!,
				size: (n.size ?? 0) / (n.members?.length ?? 1),
				label: n.label
			}))
			// One block of a kind is enough to see what they are.
			.filter((n) => !opened.has(`${parentOf(n.path)}|${n.label}`))
			.filter((n) => !tried.has(n.path))
			.sort((a, b) => b.size - a.size);
		if (!closed.length) break;
		const next = new Set(expanded).add(closed[0].path);
		tried.add(closed[0].path);
		if (buildView(graph, next).nodes.length <= limit) {
			expanded.add(closed[0].path);
			if (/^\d+$/.test(name(closed[0].path)))
				opened.add(`${parentOf(closed[0].path)}|${closed[0].label}`);
		}
	}
	return expanded;
}

/** A module closed again, with everything open inside it. */
export function collapse(expanded: ReadonlySet<string>, path: string): Set<string> {
	return new Set([...expanded].filter((p) => p !== path && !p.startsWith(`${path}.`)));
}

// ---- Layout ----------------------------------------------------------------------------------

export const SIZES = {
	module: { width: 200, height: 54 },
	io: { width: 150, height: 34 },
	symbol: { width: 34, height: 34 },
	/** An open module's title, above what's in it. */
	header: 26
};

/** Operations shown as a symbol in a circle; the others by name. */
export const SYMBOLS: Record<string, string> = {
	add: '+',
	sub: '−',
	subtract: '−',
	mul: '×',
	multiply: '×',
	div: '÷',
	truediv: '÷',
	divide: '÷',
	matmul: '@',
	mm: '@',
	bmm: '@',
	dot_general: '@',
	neg: '−'
};

/** A new object each time: dagre writes where it goes into it. */
export function sizeOf(node: ViewNode): { width: number; height: number } {
	if (node.kind === 'input' || node.kind === 'output') return { ...SIZES.io };
	if (node.kind === 'ref')
		return { width: Math.min(200, 36 + node.label.length * 6.5), height: 22 };
	if (node.kind === 'op') {
		if (SYMBOLS[node.label]) return { ...SIZES.symbol };
		return { width: Math.min(220, 28 + node.label.length * 7), height: 28 };
	}
	return { ...SIZES.module };
}

export type Placed = ViewNode & {
	/** Top left, relative to the box it's in (or the graph). */
	x: number;
	y: number;
	width: number;
	height: number;
};

/** Space inside an open module's box, around what's in it. */
const PAD = 14;
/** How far an edge goes straight out of what it leaves, and into what it meets. */
const LEAD = 12;
/** Something feeding this many things at least this many columns away is drawn, next to each,
 * as a reference to it: a broadcast (a rotary embedding into every layer) as long wires is a
 * tangle. */
const BROADCAST = { targets: 3, span: 3 };

/** A node's short name, for a reference to it. */
export function shortName(node: ViewNode): string {
	const last = (path: string) => path.slice(path.lastIndexOf('.') + 1);
	if (node.kind === 'chain') return `${last(node.members![0])}–${last(node.members!.at(-1)!)}`;
	if (node.path) return last(node.path) || node.label;
	return node.kind === 'input' ? 'input' : node.label;
}

/** Each node's column: the longest way to it (ignoring any loop back). */
function columnsOf(nodes: string[], edges: [string, string][]): Map<string, number> {
	const into = new Map<string, string[]>(nodes.map((n) => [n, []]));
	for (const [a, b] of edges) into.get(b)?.push(a);
	const rank = new Map<string, number>();
	const visiting = new Set<string>();
	const visit = (n: string): number => {
		const known = rank.get(n);
		if (known !== undefined) return known;
		if (visiting.has(n)) return 0;
		visiting.add(n);
		const r = Math.max(-1, ...(into.get(n) ?? []).map(visit)) + 1;
		visiting.delete(n);
		rank.set(n, r);
		return r;
	};
	for (const n of nodes) visit(n);
	return rank;
}

export type Point = { x: number; y: number };
export type Layout = {
	nodes: Placed[];
	/** Each edge's way, on the whole graph: around what's in between, in and out of boxes. */
	routes: Map<string, Point[]>;
};

/**
 * Where everything goes, left to right in the order it ran. Each open module is laid out on
 * its own, what's open inside it as boxes of their size, edges between what's in them as
 * edges between the boxes; then it's a box itself, one level up. Edges in and out of a box go
 * through its ports: one at its left for each thing outside that feeds what's in it, one at
 * its right for each thing in it that feeds what's outside. An edge's way is then its ways
 * at each level, end to end.
 */
export function layout(view: View): Layout {
	const members = new Map<string | undefined, ViewNode[]>();
	for (const node of view.nodes)
		members.set(node.parent, [...(members.get(node.parent) ?? []), node]);
	const parentOf = new Map(view.nodes.map((n) => [n.id, n.parent]));
	const placed = new Map<string, { x: number; y: number; width: number; height: number }>();
	/** The ways found in each box, by box ('' the graph) and then `from->to`, in the box. */
	const ways = new Map<string, Map<string, Point[]>>();
	const portIn = (box: string, source: string) => `in:${box}:${source}`;
	const portOut = (box: string, source: string) => `out:${box}:${source}`;
	const byId = new Map(view.nodes.map((n) => [n.id, n]));
	/** References drawn in each box ('' the graph), by the `from->to` they stand for. */
	const references = new Map<string, Map<string, string>>();
	const refNodes: ViewNode[] = [];

	/** What's at the level of `box`'s contents that holds `nodeId`, if anything does. */
	function liftTo(box: string | undefined, nodeId: string, here: Set<string>) {
		let at: string | undefined = nodeId;
		while (at !== undefined && !here.has(at)) at = parentOf.get(at);
		return at;
	}

	function box(id: string | undefined, depth: number): { width: number; height: number } {
		const inside = members.get(id) ?? [];
		const here = new Set(inside.map((n) => n.id));
		const g = new dagre.graphlib.Graph();
		g.setGraph({ rankdir: 'LR', nodesep: 18, ranksep: 40, edgesep: 10, marginx: 0, marginy: 0 });
		g.setDefaultEdgeLabel(() => ({}));
		for (const node of inside) {
			g.setNode(
				node.id,
				node.kind === 'cluster' && depth < 64 ? box(node.id, depth + 1) : sizeOf(node)
			);
		}
		const ins = new Set<string>();
		const outs = new Set<string>();
		/** This level's edges (what's in it, and its ports), and what each comes from. */
		const level = new Map<string, { a: string; b: string; source: string }>();
		for (const edge of view.edges) {
			const a = liftTo(id, edge.source, here);
			const b = liftTo(id, edge.target, here);
			let pair: [string, string] | null = null;
			if (a !== undefined && b !== undefined) {
				if (a !== b) pair = [a, b];
			} else if (id !== undefined && b !== undefined) {
				const port = portIn(id, edge.source);
				if (!ins.has(port)) g.setNode(port, { width: 1, height: 1 });
				ins.add(port);
				pair = [port, b];
			} else if (id !== undefined && a !== undefined) {
				const port = portOut(id, edge.source);
				if (!outs.has(port)) g.setNode(port, { width: 1, height: 1 });
				outs.add(port);
				pair = [a, port];
			}
			if (pair && !level.has(`${pair[0]}->${pair[1]}`)) {
				const source = pair[0].startsWith('in:') ? edge.source : pair[0];
				level.set(`${pair[0]}->${pair[1]}`, { a: pair[0], b: pair[1], source });
			}
		}
		// What feeds several things far away: references next to each of them instead.
		const column = columnsOf(
			[...here, ...ins, ...outs],
			[...level.values()].map((e) => [e.a, e.b])
		);
		const far = new Map<string, number>();
		for (const e of level.values()) {
			if (outs.has(e.b)) continue;
			if (column.get(e.b)! - column.get(e.a)! > BROADCAST.span)
				far.set(e.a, (far.get(e.a) ?? 0) + 1);
		}
		const referenced = new Map<string, string>();
		const real = new Set<string>();
		const drawn = inside.map((n) => n.id);
		for (const [key, e] of level) {
			const broadcast = (far.get(e.a) ?? 0) >= BROADCAST.targets;
			if (broadcast && !outs.has(e.b) && column.get(e.b)! - column.get(e.a)! > 1) {
				const ref = `ref:${id ?? ''}:${key}`;
				const source = byId.get(e.source);
				const node: ViewNode = {
					id: ref,
					kind: 'ref',
					label: source ? shortName(source) : e.source,
					source: e.source,
					parent: id
				};
				refNodes.push(node);
				g.setNode(ref, sizeOf(node));
				g.setEdge(ref, e.b);
				real.add(`${ref}->${e.b}`);
				referenced.set(key, ref);
				drawn.push(ref);
			} else {
				g.setEdge(e.a, e.b);
				real.add(key);
			}
		}
		references.set(id ?? '', referenced);
		// Ports before all that's in the box, and after it: what's outside comes in at the left.
		for (const node of inside) {
			for (const port of ins)
				if (!g.hasEdge(port, node.id)) g.setEdge(port, node.id, { weight: 0, minlen: 1 });
			for (const port of outs)
				if (!g.hasEdge(node.id, port)) g.setEdge(node.id, port, { weight: 0, minlen: 1 });
		}
		dagre.layout(g);

		let [left, top, right, bottom] = [Infinity, Infinity, -Infinity, -Infinity];
		for (const nodeId of drawn) {
			const at = g.node(nodeId);
			left = Math.min(left, at.x - at.width / 2);
			top = Math.min(top, at.y - at.height / 2);
			right = Math.max(right, at.x + at.width / 2);
			bottom = Math.max(bottom, at.y + at.height / 2);
		}
		if (!drawn.length) [left, top, right, bottom] = [0, 0, 0, 0];
		const [padX, padTop, padBottom] = id === undefined ? [0, 0, 0] : [PAD, SIZES.header + 6, PAD];
		const shift = (p: Point): Point => ({ x: p.x - left + padX, y: p.y - top + padTop });
		for (const nodeId of drawn) {
			const at = g.node(nodeId);
			placed.set(nodeId, {
				x: at.x - at.width / 2 - left + padX,
				y: at.y - at.height / 2 - top + padTop,
				width: at.width,
				height: at.height
			});
		}
		const height = bottom - top + padTop + padBottom;
		const title =
			id === undefined ? 0 : 80 + (view.nodes.find((n) => n.id === id)?.label.length ?? 0) * 7;
		const width = Math.max(title, right - left + 2 * padX);
		// Each rank's column (dagre puts a rank's nodes at one x): its half width.
		const columns = new Map<number, number>();
		for (const nodeId of drawn) {
			const at = g.node(nodeId);
			const x = Math.round(at.x);
			columns.set(x, Math.max(columns.get(x) ?? 0, at.width / 2));
		}
		/** A bend through a column, straight across it: an edge between columns doesn't cut
		 * through what's in them. Others (dagre's, between columns, for labels we don't have)
		 * would only make it go up and down: left out. */
		const across = (p: Point): Point[] => {
			const half = columns.get(Math.round(p.x));
			if (half === undefined) return [];
			return [
				{ x: p.x - half - 6, y: p.y },
				{ x: p.x + half + 6, y: p.y }
			];
		};
		const found = new Map<string, Point[]>();
		for (const e of g.edges()) {
			const key = `${e.v}->${e.w}`;
			if (!real.has(key)) continue;
			// Its bends only: where it leaves and meets what it joins is set below, or by the
			// next level's way.
			const points = (g.edge(e).points ?? []).slice(1, -1).flatMap(across).map(shift);
			// In through the box's left side at the height it goes on at (its first bend, or what
			// it meets), and out of its right side at the height it comes from: nothing else is in
			// the ports' columns, so it goes straight.
			const centre = (id: string) => shift(g.node(id)).y;
			if (ins.has(e.v)) {
				const y = points[0]?.y ?? centre(e.w);
				points.unshift({ x: -LEAD, y }, { x: 0, y });
			}
			if (outs.has(e.w)) {
				const y = points.at(-1)?.y ?? centre(e.v);
				points.push({ x: width, y }, { x: width + LEAD, y });
			}
			found.set(key, points);
		}
		ways.set(id ?? '', found);
		return { width, height };
	}
	box(undefined, 0);

	const nodes = [...view.nodes, ...refNodes].map((node) => ({
		...node,
		...placed.get(node.id)!
	}));
	for (const ref of refNodes) parentOf.set(ref.id, ref.parent);
	// Where each box's contents start on the whole graph.
	const origin = new Map<string, Point>([['', { x: 0, y: 0 }]]);
	const originOf = (id: string | undefined): Point => {
		const key = id ?? '';
		const known = origin.get(key);
		if (known) return known;
		const at = placed.get(key)!;
		const base = originOf(parentOf.get(key));
		const here = { x: base.x + at.x, y: base.y + at.y };
		origin.set(key, here);
		return here;
	};
	/** The boxes around a node, innermost first ('' the graph, last). */
	const boxesOf = (id: string) => {
		const found: string[] = [];
		for (let at = parentOf.get(id); at !== undefined; at = parentOf.get(at)) found.push(at);
		return [...found, ''];
	};
	const routes = new Map<string, Point[]>();
	for (const edge of view.edges) {
		const from = boxesOf(edge.source);
		const to = boxesOf(edge.target);
		const common = from.find((b) => to.includes(b))!;
		const lift = (b: string, nodeId: string) =>
			liftTo(
				b || undefined,
				nodeId,
				new Set((members.get(b || undefined) ?? []).map((n) => n.id))
			)!;
		// Its ways at each level, from its source's box out to the common one, then in.
		const levels: [string, string][] = [];
		for (const b of from.slice(0, from.indexOf(common)))
			levels.push([b, `${lift(b, edge.source)}->${portOut(b, edge.source)}`]);
		levels.push([common, `${lift(common, edge.source)}->${lift(common, edge.target)}`]);
		for (const b of to.slice(0, to.indexOf(common)).reverse())
			levels.push([b, `${portIn(b, edge.source)}->${lift(b, edge.target)}`]);
		// Drawn from a reference, if it's one at some level: from there on only.
		let first = 0;
		let ref: string | undefined;
		levels.forEach(([b, key], i) => {
			const found = references.get(b)?.get(key);
			if (found) [first, ref] = [i, found];
		});
		const pieces = levels.slice(first).map(([b, key], i) => {
			const o = originOf(b || undefined);
			const way = i === 0 && ref ? `${ref}->${key.slice(key.indexOf('->') + 2)}` : key;
			return (ways.get(b)?.get(way) ?? []).map((p) => ({ x: p.x + o.x, y: p.y + o.y }));
		});
		// Out of the right of its source, into the left of its target (dagre's ends are where
		// the edge crosses their borders, at the top or bottom too).
		const ends = (id: string, out: boolean): Point => {
			const at = placed.get(id)!;
			const o = originOf(parentOf.get(id));
			return { x: o.x + at.x + (out ? at.width : 0), y: o.y + at.y + at.height / 2 };
		};
		const [start, end] = [ends(ref ?? edge.source, true), ends(edge.target, false)];
		routes.set(edge.id, [
			start,
			{ x: start.x + LEAD, y: start.y },
			...pieces.flat(),
			{ x: end.x - LEAD, y: end.y },
			end
		]);
	}
	// Wires straightened, around what's drawn (boxes aside: wires go in and out of them).
	const obstacles: Rect[] = nodes
		.filter((n) => n.kind !== 'cluster')
		.map((n) => {
			const o = originOf(n.parent);
			return { x: o.x + n.x, y: o.y + n.y, width: n.width, height: n.height };
		});
	for (const [id, points] of routes) routes.set(id, straighten(points, obstacles));
	return { nodes, routes };
}

/** The corners of a wire through the points: across, then up or down halfway to the next. */
export function orthogonal(points: Point[]): Point[] {
	const near = (a: Point, b: Point) => Math.abs(a.x - b.x) < 0.5 && Math.abs(a.y - b.y) < 0.5;
	const corners: Point[] = [];
	for (const p of points) {
		const last = corners.at(-1);
		if (!last) corners.push(p);
		else if (near(last, p)) continue;
		else if (Math.abs(last.y - p.y) < 0.5 || Math.abs(last.x - p.x) < 0.5) corners.push(p);
		else {
			const x = (last.x + p.x) / 2;
			corners.push({ x, y: last.y }, { x, y: p.y }, p);
		}
	}
	// Corners on a straight line aren't corners.
	return corners.filter((p, i) => {
		const [a, b] = [corners[i - 1], corners[i + 1]];
		if (!a || !b) return true;
		return !(
			(Math.abs(a.y - p.y) < 0.5 && Math.abs(p.y - b.y) < 0.5) ||
			(Math.abs(a.x - p.x) < 0.5 && Math.abs(p.x - b.x) < 0.5)
		);
	});
}

type Rect = { x: number; y: number; width: number; height: number };
/** Runs across shorter than this between two steps make the wire stutter. */
const SHORT_RUN = 40;

/**
 * A wire's runs across moved to the height of the run before or after it, where that takes
 * it nowhere near anything (`obstacles`): no going up and back down for nothing, nor two steps
 * where one does. Its first and last runs, out of its source and into its target, stay.
 */
export function straighten(points: Point[], obstacles: Rect[]): Point[] {
	const corners = orthogonal(points);
	// Runs across: [from x, to x, y]; between two, a step up or down at the x they meet.
	const runs: [number, number, number][] = [];
	for (let i = 0; i + 1 < corners.length; i++) {
		const [a, b] = [corners[i], corners[i + 1]];
		if (Math.abs(a.y - b.y) < 0.5) runs.push([Math.min(a.x, b.x), Math.max(a.x, b.x), a.y]);
	}
	// Only wires that go left to right, run after run (others are left as they are).
	for (let i = 1; i < runs.length; i++) if (runs[i][0] < runs[i - 1][1] - 0.5) return corners;
	if (runs.length < 3) return corners;
	const M = 4;
	const free = (x0: number, x1: number, y0: number, y1: number) =>
		!obstacles.some(
			(r) =>
				Math.min(x0, x1) < r.x + r.width + M &&
				Math.max(x0, x1) > r.x - M &&
				Math.min(y0, y1) < r.y + r.height + M &&
				Math.max(y0, y1) > r.y - M
		);
	for (let round = 0; round < 8; round++) {
		let moved = false;
		for (let i = 1; i < runs.length - 1; i++) {
			const [x0, x1, y] = runs[i];
			const [before, after] = [runs[i - 1][2], runs[i + 1][2]];
			// Up and back down (or down and back up), or two steps one right after the other.
			const detour = y > Math.max(before, after) + 0.5 || y < Math.min(before, after) - 0.5;
			if (!detour && x1 - x0 >= SHORT_RUN) continue;
			const to = [before, after].sort((a, b) => Math.abs(a - y) - Math.abs(b - y));
			for (const cand of to) {
				if (free(x0, x1, cand, cand) && free(x0, x0, before, cand) && free(x1, x1, cand, after)) {
					runs[i][2] = cand;
					moved = true;
					break;
				}
			}
		}
		// Runs at one height, one after the other, are one.
		for (let i = runs.length - 1; i > 0; i--) {
			if (Math.abs(runs[i][2] - runs[i - 1][2]) < 0.5) {
				runs[i - 1][1] = runs[i][1];
				runs.splice(i, 1);
			}
		}
		if (!moved || runs.length < 3) break;
	}
	const out: Point[] = [];
	for (const [x0, x1, y] of runs) out.push({ x: x0, y }, { x: x1, y });
	return orthogonal(out);
}

/**
 * A wire through the points: straight across, stepping up or down halfway between (in the
 * gaps between columns, where nothing is), its corners rounded. Wires stepping in the same gap
 * run together.
 */
export function wirePath(points: Point[], radius = 8): string {
	const line = orthogonal(points);
	if (line.length < 2) return '';
	const f = (n: number) => Math.round(n * 10) / 10;
	let d = `M ${f(line[0].x)} ${f(line[0].y)}`;
	for (let i = 1; i < line.length - 1; i++) {
		const [a, p, b] = [line[i - 1], line[i], line[i + 1]];
		const into = Math.hypot(p.x - a.x, p.y - a.y);
		const out = Math.hypot(b.x - p.x, b.y - p.y);
		const r = Math.min(radius, into / 2, out / 2);
		const before = { x: p.x - ((p.x - a.x) / into) * r, y: p.y - ((p.y - a.y) / into) * r };
		const after = { x: p.x + ((b.x - p.x) / out) * r, y: p.y + ((b.y - p.y) / out) * r };
		d += ` L ${f(before.x)} ${f(before.y)} Q ${f(p.x)} ${f(p.y)} ${f(after.x)} ${f(after.y)}`;
	}
	const last = line.at(-1)!;
	return `${d} L ${f(last.x)} ${f(last.y)}`;
}
