<!-- An edge of a computation graph along the way the layout found for it: around what's in
     between, in and out of open modules through their sides. -->
<script lang="ts">
	import { BaseEdge, type EdgeProps } from '@xyflow/svelte';

	import { wirePath, type Point } from '#lib/runs/model-graph.js';

	let { data, label, style }: EdgeProps = $props();
	const points = $derived((data?.points ?? []) as Point[]);
	const path = $derived(wirePath(points));
	/** The label halfway along. */
	const middle = $derived(points[Math.floor(points.length / 2)] ?? { x: 0, y: 0 });
</script>

<BaseEdge {path} {label} {style} labelX={middle.x} labelY={middle.y} />
