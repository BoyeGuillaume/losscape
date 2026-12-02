<!-- A model's computation, as the graph of its forward pass: its modules (closed ones open
     when clicked, identical blocks one after another as a chain), the operations between them,
     the shapes passed along. Scroll or drag to move, Ctrl + scroll or pinch to zoom; fullscreen
     from the controls. -->
<script lang="ts">
	import Maximize from '@lucide/svelte/icons/maximize';
	import Minimize from '@lucide/svelte/icons/minimize';
	import {
		Background,
		BackgroundVariant,
		ControlButton,
		Controls,
		MiniMap,
		Panel,
		SvelteFlow,
		type Edge,
		type Node
	} from '@xyflow/svelte';
	import '@xyflow/svelte/dist/style.css';
	import { mode } from 'mode-watcher';
	import { onMount } from 'svelte';

	import type { ModelDescription } from '#lib/api/types.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Toggle } from '#lib/components/ui/toggle/index.js';
	import { byClass, classColors } from '#lib/runs/model-compute.js';
	import {
		buildView,
		collapse,
		initialExpanded,
		layout,
		type ViewNode
	} from '#lib/runs/model-graph.js';
	import FitOnChange from './model-graph/FitOnChange.svelte';
	import GraphCluster from './model-graph/GraphCluster.svelte';
	import GraphNode from './model-graph/GraphNode.svelte';
	import RoutedEdge from './model-graph/RoutedEdge.svelte';

	let { model }: { model: ModelDescription } = $props();
	const graph = $derived(model.graph!);

	const nodeTypes = { item: GraphNode, cluster: GraphCluster };
	const edgeTypes = { routed: RoutedEdge };
	const perModule = $derived((model.tree.children ?? []).some((c) => c.flops !== undefined));
	const colors = $derived(classColors(byClass(model.tree), perModule));
	const NEUTRAL = 'var(--border)';
	const colorOf = (node: ViewNode): string => {
		if (node.kind === 'ref') {
			const source = view.nodes.find((n) => n.id === node.source);
			return source ? colorOf(source) : NEUTRAL;
		}
		return colors.get(node.label) ?? NEUTRAL;
	};

	// What's open: as much as stays readable at first.
	let expanded = $state.raw<Set<string>>(new Set(['']));
	let unfolded = $state.raw<Set<string>>(new Set());
	let shapes = $state(false);
	let openedFor: unknown = null;
	$effect(() => {
		if (openedFor === graph) return;
		openedFor = graph;
		looking = null;
		expanded = initialExpanded(graph);
		unfolded = new Set();
	});

	const view = $derived(buildView(graph, expanded, unfolded));
	const laidOut = $derived(layout(view));
	const placed = $derived(laidOut.nodes);
	/** Where each is on the whole graph (layout places each in its box). */
	const absolute = $derived.by(() => {
		const byId = new Map(placed.map((p) => [p.id, p]));
		// eslint-disable-next-line svelte/prefer-svelte-reactivity -- local to this computation
		const at = new Map<string, { x: number; y: number; width: number; height: number }>();
		const find = (id: string): { x: number; y: number } => {
			const known = at.get(id);
			if (known) return known;
			const p = byId.get(id)!;
			const base = p.parent ? find(p.parent) : { x: 0, y: 0 };
			const here = { x: base.x + p.x, y: base.y + p.y, width: p.width, height: p.height };
			at.set(id, here);
			return here;
		};
		for (const p of placed) find(p.id);
		return at;
	});
	const graphWidth = $derived(
		Math.max(1, ...placed.filter((p) => !p.parent).map((p) => p.x + p.width))
	);
	const graphHeight = $derived(
		Math.max(1, ...placed.filter((p) => !p.parent).map((p) => p.y + p.height))
	);
	/** The module last opened or closed (by path), to look at after; or, after `#`, a node
	 * gone to from a reference. */
	let looking = $state<string | null>(null);
	let jumps = $state(0);
	const focus = $derived.by(() => {
		if (looking === null) return null;
		if (looking.startsWith('#')) {
			const at = absolute.get(looking.slice(1));
			return at ? { x: at.x + at.width / 2, y: at.y + at.height / 2 } : null;
		}
		const node =
			placed.find((p) => p.kind === 'cluster' && p.path === looking) ??
			placed.find((p) => (p.kind === 'group' || p.kind === 'chain') && p.path === looking) ??
			placed.find((p) => p.members?.includes(looking!));
		const at = node && absolute.get(node.id);
		return at ? { x: at.x + Math.min(at.width / 2, 500), y: at.y + at.height / 2 } : null;
	});

	function close(path: string) {
		looking = path;
		expanded = collapse(expanded, path);
		unfolded = new Set([...unfolded].filter((p) => p !== path && !p.startsWith(`${path}.`)));
	}
	function unfold(path: string) {
		looking = path;
		// eslint-disable-next-line svelte/prefer-svelte-reactivity -- replaced as a whole
		unfolded = new Set(unfolded).add(path);
	}
	function open(node: ViewNode) {
		if (node.kind === 'ref') {
			looking = `#${node.source}`;
			jumps += 1;
			return;
		}
		looking = node.kind === 'chain' ? node.members![0] : (node.path ?? null);
		// eslint-disable-next-line svelte/prefer-svelte-reactivity -- replaced as a whole
		if (node.kind === 'group') expanded = new Set(expanded).add(node.path!);
		// A chain: its first block opened, the others still a chain after it.
		// eslint-disable-next-line svelte/prefer-svelte-reactivity -- replaced as a whole
		else if (node.kind === 'chain') expanded = new Set(expanded).add(node.members![0]);
	}
	function openAll() {
		looking = null;
		const all = new Set(Object.keys(graph.modules));
		expanded = all;
		unfolded = all;
	}
	function reset() {
		looking = null;
		expanded = initialExpanded(graph);
		unfolded = new Set();
	}

	const nodes = $derived<Node[]>(
		placed.map((p) => ({
			id: p.id,
			type: p.kind === 'cluster' ? 'cluster' : 'item',
			position: { x: p.x, y: p.y },
			width: p.width,
			height: p.height,
			parentId: p.parent,
			draggable: false,
			selectable: false,
			connectable: false,
			zIndex: p.kind === 'cluster' ? -1 : 1,
			data: { node: p, color: colorOf(p), onClose: close, onUnfold: unfold }
		}))
	);
	const edges = $derived<Edge[]>(
		view.edges.map((e) => ({
			id: e.id,
			source: e.source,
			target: e.target,
			type: 'routed',
			data: { points: laidOut.routes.get(e.id) ?? [] },
			label: shapes ? e.shape : undefined,
			selectable: false,
			// Behind the modules, over the boxes around them.
			zIndex: 0
		}))
	);
	/** Changes when what's drawn does: the view is fitted to it again. */
	const shownKey = $derived(view.nodes.map((n) => n.id).join(','));

	// Fullscreen: the graph alone, filling the screen.
	let frame = $state<HTMLElement>();
	let fullscreen = $state(false);
	onMount(() => {
		const change = () => (fullscreen = document.fullscreenElement === frame);
		document.addEventListener('fullscreenchange', change);
		return () => document.removeEventListener('fullscreenchange', change);
	});
	function toggleFullscreen() {
		if (document.fullscreenElement) void document.exitFullscreen();
		else void frame?.requestFullscreen();
	}
</script>

<div
	bind:this={frame}
	class={[
		'model-graph relative overflow-hidden bg-background',
		fullscreen ? 'h-screen w-screen' : 'h-[40rem] rounded-md border'
	]}
	role="figure"
	aria-label="Computation graph"
>
	<SvelteFlow
		{nodes}
		{edges}
		{nodeTypes}
		{edgeTypes}
		forceColorMode={mode.current === 'dark' ? 'dark' : 'light'}
		nodesDraggable={false}
		nodesConnectable={false}
		elementsSelectable={false}
		panOnScroll
		minZoom={0.05}
		maxZoom={2.5}
		onnodeclick={({ node }) => open((node.data as { node: ViewNode }).node)}
		proOptions={{ hideAttribution: true }}
	>
		<FitOnChange
			key={`${shownKey}|${fullscreen}|${jumps}`}
			width={graphWidth}
			height={graphHeight}
			{focus}
			jump={looking?.startsWith('#') ?? false}
		/>
		<Background variant={BackgroundVariant.Dots} gap={18} size={1} />
		<Controls showLock={false} position="bottom-left">
			<ControlButton
				onclick={toggleFullscreen}
				title={fullscreen ? 'Leave fullscreen' : 'Fullscreen'}
				aria-label={fullscreen ? 'Leave fullscreen' : 'Fullscreen'}
			>
				{#if fullscreen}<Minimize />{:else}<Maximize />{/if}
			</ControlButton>
		</Controls>
		<MiniMap
			position="bottom-right"
			width={140}
			height={100}
			pannable
			zoomable
			nodeColor={(n) =>
				n.type === 'cluster' ? 'transparent' : (n.data as { color: string }).color}
		/>
		<Panel position="top-left">
			<div class="flex flex-wrap items-center gap-1.5">
				<Button variant="outline" size="sm" class="h-7 bg-background" onclick={reset}
					>Reset</Button
				>
				<Button variant="outline" size="sm" class="h-7 bg-background" onclick={openAll}
					>Open all</Button
				>
				<Toggle
					size="sm"
					variant="outline"
					class="h-7 bg-background"
					bind:pressed={shapes}
					title="Shapes passed along the edges">Shapes</Toggle
				>
			</div>
		</Panel>
		<Panel position="top-right">
			<p class="rounded bg-background/80 px-2 py-1 text-[11px] text-muted-foreground">
				Scroll to move, Ctrl (⌘) + scroll to zoom · click a module to open it, its title to
				close it ·
				{view.nodes.filter((n) => n.kind !== 'cluster').length} shown, {graph.nodes.length} in
				all{#if graph.truncated}&nbsp;(the first ones: this model is very large){/if}
			</p>
		</Panel>
	</SvelteFlow>
</div>

<style>
	.model-graph :global(.svelte-flow) {
		--xy-background-color: transparent;
		--xy-edge-stroke: color-mix(in oklab, var(--muted-foreground) 55%, transparent);
		--xy-edge-label-background-color: var(--background);
		--xy-edge-label-color: var(--muted-foreground);
		--xy-controls-button-background-color: var(--background);
		--xy-controls-button-color: var(--foreground);
		--xy-controls-button-border-color: var(--border);
		--xy-minimap-background-color: var(--background);
		--xy-node-border-radius: 0.375rem;
	}
	.model-graph :global(.svelte-flow__edge-label),
	.model-graph :global(.svelte-flow__edge-text) {
		font-family: var(--font-mono, ui-monospace, monospace);
		font-size: 10px;
	}
	.model-graph :global(.svelte-flow__node) {
		background: transparent;
		border: none;
		padding: 0;
		box-shadow: none;
		cursor: default;
	}
	.model-graph :global(.graph-handle) {
		opacity: 0;
		pointer-events: none;
		min-width: 1px;
		min-height: 1px;
	}
</style>
