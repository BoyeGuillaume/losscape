<!-- An open module in a computation graph: a box around what's in it, its title closing it. -->
<script lang="ts">
	import Minus from '@lucide/svelte/icons/minus';
	import type { NodeProps } from '@xyflow/svelte';

	import type { ViewNode } from '#lib/runs/model-graph.js';
	import { FLOPS, formatUnit } from '#lib/units.js';

	type Data = { node: ViewNode; color: string; onClose: (path: string) => void };
	let { data }: NodeProps & { data: Data } = $props();
	const node = $derived(data.node);
	const short = $derived((node.path ?? '').slice((node.path ?? '').lastIndexOf('.') + 1));
</script>

<div
	class="size-full rounded-lg border border-dashed bg-muted/25"
	style:border-color={`color-mix(in oklab, ${data.color} 60%, var(--border))`}
>
	<button
		class="nodrag flex max-w-full items-center gap-1.5 rounded-tl-lg rounded-br-md px-2 py-1 text-left text-[11px] hover:bg-muted"
		title={`Close ${node.path}`}
		onclick={() => data.onClose(node.path ?? '')}
	>
		<Minus class="size-3 shrink-0 text-muted-foreground" />
		<span class="shrink-0 font-mono">{short}</span>
		<span class="truncate text-muted-foreground">{node.label}</span>
		{#if node.flops}
			<span class="shrink-0 font-mono text-[10px] text-muted-foreground"
				>{formatUnit(node.flops, FLOPS)}</span
			>
		{/if}
	</button>
</div>
