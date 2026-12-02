<!-- One thing in a model's computation graph: an input or output, an operation (a symbol in a
     circle, or its name), an innermost module, a closed module, a chain of identical ones, or a
     reference to what feeds it from far away. -->
<script lang="ts">
	import CornerDownRight from '@lucide/svelte/icons/corner-down-right';
	import Plus from '@lucide/svelte/icons/plus';
	import { Handle, Position, type NodeProps } from '@xyflow/svelte';

	import { SYMBOLS, type ViewNode } from '#lib/runs/model-graph.js';
	import { FLOPS, formatUnit } from '#lib/units.js';

	type Data = { node: ViewNode; color: string; onUnfold: (path: string) => void };
	let { data }: NodeProps & { data: Data } = $props();
	const node = $derived(data.node);

	const short = (path: string) => path.slice(path.lastIndexOf('.') + 1);
	/** A chain's name: `layers.1–21`. */
	const chainName = $derived(
		node.members ? `${short(node.members[0])}–${short(node.members.at(-1)!)}` : ''
	);
	const flops = $derived(node.flops ? formatUnit(node.flops, FLOPS) : '');
	const title = $derived(
		[
			node.path ?? node.label,
			node.kind === 'op' ? `${node.label}` : node.label,
			node.shape && `→ ${node.shape}`,
			flops
		]
			.filter(Boolean)
			.join(' · ')
	);
</script>

<Handle type="target" position={Position.Left} isConnectable={false} class="graph-handle" />
{#if node.kind === 'input' || node.kind === 'output'}
	<div
		class="flex size-full items-center justify-center gap-1.5 rounded-full border border-dashed bg-background px-3 font-mono text-[11px] text-muted-foreground"
		{title}
	>
		<span class="font-sans font-medium text-foreground"
			>{node.kind === 'input'
				? `input ${/^\d+$/.test(node.label) ? '' : node.label}`
				: 'output'}</span
		>
		<span class="truncate">{node.shape}</span>
	</div>
{:else if node.kind === 'ref'}
	<!-- What feeds many things far away, drawn next to each: click to go to it. -->
	<div
		class="flex size-full cursor-pointer items-center gap-1 rounded-full border border-dashed bg-background px-2 font-mono text-[10px] text-muted-foreground hover:text-foreground"
		style:border-color={data.color}
		title={`From ${node.label}: click to go to it`}
	>
		<CornerDownRight class="size-3 shrink-0" />
		<span class="truncate">{node.label}</span>
	</div>
{:else if node.kind === 'op'}
	{#if SYMBOLS[node.label]}
		<div
			class="flex size-full items-center justify-center rounded-full border-2 bg-background text-base leading-none font-semibold"
			{title}
		>
			{SYMBOLS[node.label]}
		</div>
	{:else}
		<div
			class="flex size-full items-center justify-center rounded-md border bg-muted px-2 font-mono text-[11px]"
			{title}
		>
			<span class="truncate">{node.label}</span>
		</div>
	{/if}
{:else}
	<!-- A module: closed ones and chains open when clicked. -->
	<div
		class={[
			'relative flex size-full flex-col justify-center rounded-md border border-l-4 bg-card px-2.5 text-left',
			node.kind !== 'module' && 'cursor-pointer hover:bg-muted',
			node.kind === 'chain' && 'shadow-[4px_4px_0_-1px_var(--card),4px_4px_0_0_var(--border)]'
		]}
		style:border-left-color={data.color}
		{title}
	>
		<span class="flex min-w-0 items-center gap-1.5 text-xs">
			<span class="shrink-0 font-mono"
				>{node.kind === 'chain' ? chainName : short(node.path ?? '')}</span
			>
			<span class="truncate text-muted-foreground">{node.label}</span>
			{#if node.kind === 'chain'}
				<span class="ml-auto shrink-0 rounded bg-secondary px-1 text-[10px] tabular-nums"
					>× {node.members?.length}</span
				>
			{:else if node.kind === 'group'}
				<Plus class="ml-auto size-3.5 shrink-0 text-muted-foreground" />
			{/if}
		</span>
		<span class="flex min-w-0 items-center gap-2 font-mono text-[10px] text-muted-foreground">
			<span class="truncate">{node.shape ?? ''}</span>
			{#if flops}<span class="ml-auto shrink-0">{flops}</span>{/if}
		</span>
		{#if node.kind === 'chain'}
			<button
				class="nodrag absolute -bottom-2.5 left-1/2 -translate-x-1/2 rounded-full border bg-background px-2 text-[10px] text-muted-foreground hover:text-foreground"
				onclick={(e) => {
					e.stopPropagation();
					data.onUnfold(node.path ?? '');
				}}>each of them</button
			>
		{/if}
	</div>
{/if}
<Handle type="source" position={Position.Right} isConnectable={false} class="graph-handle" />
