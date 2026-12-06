<!-- A family as small multiples: a small chart per member (a layer, a head…), every run in each,
     sharing the page's zoom and cursor. Which run differs, and where. A big family shows its
     first ones, the others on asking. -->
<script lang="ts">
	import type { ComponentProps } from 'svelte';

	import { Button } from '#lib/components/ui/button/index.js';
	import MetricChart from './MetricChart.svelte';

	type ChartProps = ComponentProps<typeof MetricChart>;
	let {
		name,
		title,
		href,
		labelOf,
		param,
		members,
		view = $bindable(null),
		...chart
	}: {
		/** The family's name, and how it's shown. */
		name: string;
		title?: string;
		/** Its page. */
		href?: string;
		/** What a member is called here (`3` for `layers/3/grad_norm`). */
		labelOf: (key: string) => string;
		/** What varies across members. */
		param: string;
		/** Its metrics here, in order. */
		members: string[];
		view?: [number, number] | null;
	} & Omit<ChartProps, 'metric' | 'title' | 'view' | 'members' | 'compact' | 'href'> = $props();

	/** Members shown before asking: a page of 96 small charts says less than 12. */
	const FIRST = 12;
	let all = $state(false);
	const shown = $derived(all ? members : members.slice(0, FIRST));
</script>

<section
	class="col-span-full flex min-w-0 flex-col gap-2 rounded-xl border bg-card p-3 text-card-foreground shadow-xs"
	aria-label={`${name}, a chart per ${param}`}
>
	<header class="flex min-h-7 items-center gap-2">
		{#if href}
			<!-- eslint-disable svelte/no-navigation-without-resolve -- metricHref resolves it -->
			<a
				class="truncate font-mono text-sm font-medium hover:underline"
				{href}
				title={`${name}: its page`}>{title ?? name}</a
			>
			<!-- eslint-enable svelte/no-navigation-without-resolve -->
		{:else}
			<h3 class="truncate font-mono text-sm font-medium" title={name}>{title ?? name}</h3>
		{/if}
		<span class="text-xs text-muted-foreground">a chart per {param}</span>
		{#if members.length > FIRST}
			<Button variant="ghost" size="sm" class="ml-auto h-7" onclick={() => (all = !all)}>
				{all ? `The first ${FIRST}` : `Show all ${members.length}`}
			</Button>
		{/if}
	</header>
	<div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
		{#each shown as key (key)}
			<MetricChart
				{...chart}
				metric={key}
				title={param === 'member' ? labelOf(key) : `${param} = ${labelOf(key)}`}
				compact
				bind:view
			/>
		{/each}
	</div>
</section>
