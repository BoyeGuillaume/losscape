<!-- System metrics (CPU, memory, disk, network, GPUs) of several runs, side by side, along
     their relative time: a section of its own, closed until asked for, since GPU metrics
     alone can make dozens of charts. -->
<script lang="ts">
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import Cpu from '@lucide/svelte/icons/cpu';

	import {
		DEFAULT_SETTINGS,
		type ChartOverride,
		type ChartSeries,
		type ChartSettings
	} from '#lib/charts/settings.js';
	import type { Renames } from '#lib/metrics/registry.js';
	import ChartsPanel from './ChartsPanel.svelte';

	let {
		project,
		series,
		running,
		renames,
		open = $bindable(false)
	}: {
		project: string;
		series: ChartSeries[];
		running: string[];
		renames?: (run: string) => Renames | undefined;
		open?: boolean;
	} = $props();

	// Their own settings: system metrics are sampled by the clock, so steps mean nothing.
	let settings = $state<ChartSettings>({ ...DEFAULT_SETTINGS, x: 'relative' });
	let metricFilter = $state('');
	let view = $state<[number, number] | null>(null);
	let overrides = $state<Record<string, ChartOverride>>({});
</script>

<section class="grid gap-3">
	<button
		class="group flex w-fit items-center gap-1.5 text-lg font-semibold"
		aria-expanded={open}
		onclick={() => (open = !open)}
	>
		<ChevronRight
			class="size-4 text-muted-foreground transition-transform {open ? 'rotate-90' : ''}"
		/>
		System
		<span class="text-sm font-normal text-muted-foreground"
			>CPU, memory, disk, network and GPUs, along each run's time</span
		>
	</button>
	{#if open}
		<ChartsPanel
			{project}
			prefix="system/"
			{series}
			{running}
			bind:settings
			bind:metricFilter
			bind:view
			bind:overrides
			{renames}
			empty={{
				icon: Cpu,
				title: 'No system metrics',
				text: 'These runs recorded none: they ran with `system_metrics=False` (or `LOSSCAPE_SYSTEM_METRICS=0`), or ended before the first sample.'
			}}
		/>
	{/if}
</section>
