<!-- Compare's Effects: what a metric goes with among the settings that differ between the
     compared runs (lib/runs/effects.ts), the one chosen plotted, and all of them at once. -->
<script lang="ts">
	import ArrowDown from '@lucide/svelte/icons/arrow-down';
	import ArrowUp from '@lucide/svelte/icons/arrow-up';
	import Link2 from '@lucide/svelte/icons/link-2';
	import Sigma from '@lucide/svelte/icons/sigma';

	import type { RunSummary } from '#lib/api/types.js';
	import * as Select from '#lib/components/ui/select/index.js';
	import { formatCompact } from '#lib/format.js';
	import { formatMetric } from '#lib/metric-units.js';
	import { metricHref } from '#lib/metrics/href.js';
	import { currentRegistry } from '#lib/metrics/store.svelte.js';
	import { explorePlot } from '#lib/runs/board.js';
	import { availableKeys } from '#lib/runs/columns.js';
	import { analyzeEffects, type Effect } from '#lib/runs/effects.js';
	import DotChart from './DotChart.svelte';
	import EmptyCard from './EmptyCard.svelte';
	import ParallelCoords from './ParallelCoords.svelte';

	let {
		project,
		runs,
		colors,
		metric = $bindable(null),
		onOpen,
		onKeep
	}: {
		project: string;
		/** The compared runs, their metrics as shown. */
		runs: RunSummary[];
		colors: ReadonlyMap<string, string>;
		/** The metric looked at (null: the first important one). */
		metric?: string | null;
		onOpen: (run: string) => void;
		/** Narrows the picked runs to these. */
		onKeep: (runs: string[]) => void;
	} = $props();

	/** Settings on the parallel coordinates at most, strongest first. */
	const MAX_AXES = 7;

	const registry = $derived(currentRegistry());
	const describe = (key: string) => registry.describe(key);
	/** Metrics with a value in two runs or more: the important ones first. */
	const choices = $derived(
		availableKeys(runs)
			.summary.filter((k) => !describe(k).hidden)
			.filter((k) => runs.filter((r) => typeof r.summary[k] === 'number').length > 1)
			.sort((a, b) => Number(describe(b).important) - Number(describe(a).important))
	);
	const chosen = $derived(metric && choices.includes(metric) ? metric : (choices[0] ?? null));
	const label = (key: string) => describe(key).label || key;

	const analysis = $derived(chosen ? analyzeEffects(runs, chosen) : null);
	let picked = $state<string | null>(null);
	const effect = $derived(
		analysis?.effects.find((e) => e.keys[0] === picked) ?? analysis?.effects[0] ?? null
	);
	const better = $derived(chosen ? describe(chosen).direction : null);

	function strength(e: Effect): string {
		if (e.groups < 4) return 'few runs';
		return e.score >= 0.7 ? 'strong' : e.score >= 0.4 ? 'moderate' : 'weak';
	}
	/** Where the metric is lowest and highest, and which of them is best (with a direction
	 * set for it: without, nothing says which). */
	function extremes(e: Effect) {
		const sorted = [...e.levels].sort((a, b) => a.mean - b.mean);
		const [lowest, highest] = [sorted[0], sorted[sorted.length - 1]];
		return {
			lowest,
			highest,
			best: better === 'min' ? lowest : better === 'max' ? highest : null
		};
	}
	/** Whether the metric going `up` is good news (null: no direction set). */
	const goodWhen = (up: boolean) => (better ? (better === 'max') === up : null);
	const name = (e: Effect) => e.keys.join(' + ');
	/** What's looked at: runs, settings, combinations, repeats and seeds. */
	const summaryLine = $derived.by(() => {
		const a = analysis;
		if (!a || !chosen) return '';
		const parts = [
			`${a.runs} runs with ${label(chosen)}`,
			`${a.settings} ${a.settings === 1 ? 'setting differs' : 'settings differ'}`,
			`${a.groups} combinations tried${a.repeated ? `, ${a.repeated} of them more than once` : ''}`
		];
		if (a.seeds.length) parts.push(`seeds: ${a.seeds.join(', ')}`);
		return `${parts.join(' · ')}.`;
	});
	const fmt = (v: unknown) => (typeof v === 'number' ? formatCompact(v) : String(v));

	const plot = $derived(
		effect && chosen
			? explorePlot(runs, chosen, { key: effect.keys[0], kind: effect.kind })
			: null
	);
	/** The mean at each value, through the dots. */
	const meanLine = $derived.by(() => {
		if (!effect || !plot) return [];
		return effect.levels.map((l) => ({
			x: plot.categories ? plot.categories.indexOf(String(l.value)) : (l.value as number),
			y: l.mean
		}));
	});
	const axes = $derived(
		(analysis?.effects ?? []).slice(0, MAX_AXES).map((e) => ({
			key: e.keys[0],
			label: e.keys.length > 1 ? `${e.keys[0]} +${e.keys.length - 1}` : e.keys[0],
			kind: e.kind
		}))
	);
</script>

<section class="section">
	<header class="section-head">
		<h2 class="section-title">Effect of settings</h2>
		<div class="section-description">
			Which settings {chosen ? label(chosen) : 'a metric'} goes with, among those that differ between
			these runs. Runs that differ only by their seed count once, as their mean. It shows what goes
			together, not what causes what: another setting changed at the same time may be the cause.
		</div>
		{#if choices.length}
			<div data-slot="section-action">
				<Select.Root
					type="single"
					value={chosen ?? undefined}
					onValueChange={(v) => v && (metric = v)}
				>
					<Select.Trigger size="sm" class="w-64" aria-label="Metric looked at">
						<span class="truncate font-mono text-xs">{chosen ? label(chosen) : ''}</span
						>
					</Select.Trigger>
					<Select.Content class="max-h-80">
						{#each choices as key (key)}
							<Select.Item
								value={key}
								label={`${describe(key).important ? '★ ' : ''}${label(key)}`}
							/>
						{/each}
					</Select.Content>
				</Select.Root>
			</div>
		{/if}
	</header>

	{#if !chosen || !analysis}
		<EmptyCard icon={Sigma} title="No metric to look at">
			{#snippet description()}
				These runs need a summary value in common, a final accuracy say, logged by two of
				them or more.
			{/snippet}
		</EmptyCard>
	{:else}
		<p class="mb-4 text-sm text-muted-foreground tabular-nums">
			{summaryLine}
		</p>

		{#if !analysis.effects.length}
			<EmptyCard icon={Sigma} title="Nothing to tell apart">
				{#snippet description()}
					{analysis.settings === 0
						? 'These runs have the same settings: only their seeds (or nothing) differ.'
						: 'Each setting that differs was tried in one combination only.'} Pick runs whose
					settings differ, a sweep say, to see what goes with {label(chosen)}.
				{/snippet}
			</EmptyCard>
		{:else}
			<!-- The settings, strongest first: a row each (or for those changed together). -->
			<ol
				class="grid divide-y border-y"
				aria-label="Settings by how closely {label(chosen)} follows them"
			>
				{#each analysis.effects as e (e.keys[0])}
					{@const selected = effect === e}
					<li>
						<button
							class={[
								'grid w-full grid-cols-[7rem_minmax(0,1fr)] items-center gap-x-4 gap-y-1 px-3 py-2.5 text-left text-sm transition-colors hover:bg-muted/50 md:grid-cols-[7rem_minmax(0,16rem)_minmax(0,1fr)_auto]',
								selected && 'bg-muted/60'
							]}
							aria-pressed={selected}
							onclick={() => (picked = e.keys[0])}
						>
							<span class="grid gap-1">
								<span class="h-1.5 overflow-hidden rounded-full bg-muted">
									<span
										class="block h-full rounded-full bg-primary"
										style:width={`${Math.round(e.score * 100)}%`}
									></span>
								</span>
								<span class="text-xs text-muted-foreground tabular-nums"
									>{strength(e)} · {e.score.toFixed(2)}</span
								>
							</span>
							<span class="flex min-w-0 items-center gap-1.5">
								<span class="truncate font-mono text-xs" title={name(e)}
									>{name(e)}</span
								>
								{#if e.keys.length > 1}
									<span
										class="inline-flex shrink-0 items-center gap-0.5 rounded bg-amber-500/15 px-1 text-[10px] text-amber-700 dark:text-amber-400"
										title="Always changed together in these runs: their effects can't be told apart"
										><Link2 class="size-3" /> together</span
									>
								{/if}
							</span>
							<span
								class="col-span-2 min-w-0 truncate text-muted-foreground md:col-span-1"
							>
								{#if e.kind === 'number' && e.direction}
									{@const good = goodWhen(e.direction === 1)}
									<span class="inline-flex items-center gap-0.5">
										higher <ArrowUp class="size-3" /> →
										<span
											class={[
												'inline-flex items-center gap-0.5',
												good === true &&
													'text-emerald-700 dark:text-emerald-400',
												good === false && 'text-destructive'
											]}
											>{#if e.direction === 1}<ArrowUp
													class="size-3"
												/>{:else}<ArrowDown class="size-3" />{/if}{label(
												chosen
											)}</span
										>
									</span>
									<span class="ml-2 text-xs tabular-nums">
										{fmt(e.levels[0].value)}: {formatMetric(
											chosen,
											e.levels[0].mean
										)} → {fmt(e.levels[e.levels.length - 1].value)}: {formatMetric(
											chosen,
											e.levels[e.levels.length - 1].mean
										)}
									</span>
								{:else}
									{@const { lowest, highest, best } = extremes(e)}
									{#if e.kind === 'number'}
										<!-- Not one way: where it's best says it; or, not knowing
										     which way is better, where it's lowest and highest. -->
										<span class="mr-2"
											>{best
												? `best at ${fmt(best.value)}`
												: `lowest at ${fmt(lowest.value)}, highest at ${fmt(highest.value)}`}
											→</span
										>
									{/if}
									<span class="text-xs tabular-nums">
										{#each e.levels.slice(0, 4) as l, i (String(l.value))}{i
												? ' · '
												: ''}<span
												class={l === best
													? 'font-medium text-foreground'
													: ''}
												>{fmt(l.value)} {formatMetric(chosen, l.mean)}</span
											>{/each}{e.levels.length > 4
											? ` · ${e.levels.length - 4} more`
											: ''}
									</span>
								{/if}
							</span>
							<span
								class="hidden text-xs text-muted-foreground tabular-nums md:block"
							>
								{e.runs} runs
							</span>
						</button>
					</li>
				{/each}
			</ol>

			{#if effect && plot}
				<div class="mt-4 grid gap-1">
					<DotChart
						metric={chosen}
						href={metricHref(project, chosen)}
						dots={plot.dots}
						line={meanLine}
						{colors}
						x={plot.categories
							? { kind: 'category', names: plot.categories }
							: { kind: 'number', log: plot.log }}
						xName={name(effect)}
						{onOpen}
						note={`against ${name(effect)}; the line is the mean at each value${plot.log ? ', log scale' : ''}`}
					/>
				</div>
			{/if}
		{/if}
	{/if}
</section>

{#if chosen && analysis && axes.length}
	<section class="section">
		<header class="section-head">
			<h2 class="section-title">All at once</h2>
			<div class="section-description">
				The {axes.length === 1 ? 'setting' : `${axes.length} settings`} that go most with {label(
					chosen
				)}, left to right, and {label(chosen)} last.
			</div>
		</header>
		<ParallelCoords
			{runs}
			{axes}
			metric={chosen}
			metricLabel={label(chosen)}
			direction={better}
			{onOpen}
			{onKeep}
		/>
	</section>
{/if}
