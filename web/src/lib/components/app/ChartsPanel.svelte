<script lang="ts">
	import type { ChartMarker } from '#lib/charts/markers.js';
	import ChartLine from '@lucide/svelte/icons/chart-line';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import RotateCcw from '@lucide/svelte/icons/rotate-ccw';
	import Search from '@lucide/svelte/icons/search';
	import Star from '@lucide/svelte/icons/star';
	import { untrack, type Component } from 'svelte';

	import { appearance, CHART_COLUMNS } from '#lib/appearance.svelte.js';
	import { apiJson } from '#lib/api/client.js';
	import { subscribeLive } from '#lib/api/live.js';
	import type { RunMetricInfo } from '#lib/api/types.js';
	import {
		xLabel,
		type ChartOverride,
		type ChartSeries,
		type ChartSettings,
		type XAxis
	} from '#lib/charts/settings.js';
	import { tileStore } from '#lib/charts/tiles.svelte.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import * as Select from '#lib/components/ui/select/index.js';
	import { Toggle } from '#lib/components/ui/toggle/index.js';
	import { MetricSource } from '#lib/charts/source.js';
	import {
		familyViews,
		type MetricDef,
		isModelMetric,
		STEP_VIEWS,
		type FamilyView,
		type Renames
	} from '#lib/metrics/registry.js';
	import { currentRegistry } from '#lib/metrics/store.svelte.js';
	import { onRestored } from '#lib/connection.svelte.js';
	import { groupBy } from '#lib/group.js';
	import { metricHref } from '#lib/metrics/href.js';
	import CodeBlock from './CodeBlock.svelte';
	import EmptyCard from './EmptyCard.svelte';
	import { familyMembers, familyParam } from '#lib/metrics/family.js';
	import { memberText } from '#lib/metrics/family-format.js';
	import FamilyChart from './FamilyChart.svelte';
	import FamilyHeatmap from './FamilyHeatmap.svelte';
	import FamilyMultiples from './FamilyMultiples.svelte';
	import MetricChart from './MetricChart.svelte';

	type Extent = { min: number; max: number };

	const SYSTEM_PREFIX = 'system/';

	let {
		project,
		series,
		running,
		settings = $bindable(),
		metricFilter = $bindable(''),
		view = $bindable(null),
		overrides = $bindable({}),
		onRunState,
		prefix,
		empty,
		renames,
		summaryOf,
		onRename,
		only,
		family,
		importantOnly = false,
		highlight = null,
		markers,
		selectedMarker = null,
		onMarker
	}: {
		project: string;
		/** Lines to draw (runs, or groups of runs), in legend order. */
		series: ChartSeries[];
		/** Ids of drawn runs that are still running (followed live). */
		running: string[];
		settings: ChartSettings;
		/** Regular expression (or plain text) on metric names. */
		metricFilter?: string;
		view?: [number, number] | null;
		/** Settings changed for single charts, by metric. */
		overrides?: Record<string, ChartOverride>;
		/** A followed run changed state. */
		onRunState?: (run: string) => void;
		/** Only metrics under this prefix (e.g. `system/`), sectioned by what follows it.
		 * Without it, system metrics are left out. */
		prefix?: string;
		/** Shown when the runs have no metrics (default: how to log some); code in backticks. */
		empty?: { icon: Component; title: string; text: string };
		/** A run's renamed metrics (logged name -> shown name). */
		renames?: (run: string) => Renames | undefined;
		/** A run's summary as shown, for family charts (none without it). */
		summaryOf?: (run: string) => Record<string, unknown> | undefined;
		/** Offers renaming a metric (the run page). */
		onRename?: (key: string) => void;
		/** Just this metric's chart, without the toolbar (a metric's page). */
		only?: string;
		/** Just this family's charts, in every view (a family's page): its pattern. */
		family?: string;
		/** Only metrics marked important. */
		importantOnly?: boolean;
		/** The series to pick out in the charts, fading the others. */
		highlight?: string | null;
		/** Steps to mark on the charts (a run's checkpoints), the one chosen, and a click on one. */
		markers?: ChartMarker[];
		selectedMarker?: number | null;
		onMarker?: (step: number) => void;
	} = $props();

	const sep = '\u0000';
	const ids = $derived([...new Set(series.flatMap((s) => s.runs.map((r) => r.id)))]);
	const grouped = $derived(series.some((s) => s.runs.length > 1));
	const idsKey = $derived(ids.join(','));
	const runningKey = $derived(running.join(','));

	// Metric step ranges per run, from the server; kept while a new list loads so charts
	// don't flash when a run is added.
	let stored = $state<Map<string, Extent>>(new Map());
	let loaded = $state(false);

	const logExample = $derived(
		[
			'import lsc',
			'',
			`run = lsc.init(project=${JSON.stringify(project)})`,
			'for step in range(100):',
			'    loss = 1 / (step + 1)',
			'    run.log({"train/loss": loss}, step=step)',
			'run.finish()'
		].join('\n')
	);
	let generation = 0;
	async function loadMetrics() {
		const gen = ++generation;
		const list = untrack(() => ids);
		const rows = list.length
			? await apiJson<RunMetricInfo[]>(`/projects/${encodeURIComponent(project)}/metrics`, {
					method: 'POST',
					headers: { 'Content-Type': 'application/json' },
					body: JSON.stringify({ runs: list })
				})
			: [];
		if (gen !== generation) return;
		stored = new Map(
			rows.map((m) => [m.run + sep + m.key, { min: m.min_step, max: m.max_step }])
		);
		loaded = true;
	}
	$effect(() => {
		void idsKey;
		void project;
		loadMetrics().catch((err) => console.warn('losscape: loading metrics failed', err));
	});
	// New metrics of running runs show up without a reload.
	$effect(() => {
		if (!runningKey) return;
		const timer = setInterval(() => void loadMetrics().catch(() => {}), 15_000);
		return () => clearInterval(timer);
	});
	$effect(() => onRestored(() => void loadMetrics().catch(() => {})));

	// Live points: folded into cached tiles, and extend the step ranges.
	let live = $state<Map<string, Extent>>(new Map());
	$effect(() => {
		if (!runningKey) return;
		const followed = runningKey.split(',');
		return subscribeLive(project, followed, {
			onPoints: (p) => {
				// eslint-disable-next-line svelte/prefer-svelte-reactivity -- copied, filled, then assigned once
				const next = new Map(live);
				for (let i = 0; i < p.step.length; i++) {
					const key = p.keys[p.key_idx[i]];
					const step = p.step[i];
					tileStore.addLivePoint(p.run, key, step, p.value[i] ?? NaN, p.time_ms[i]);
					const id = p.run + sep + key;
					const e = next.get(id);
					next.set(id, {
						min: Math.min(e?.min ?? step, step),
						max: Math.max(e?.max ?? step, step)
					});
				}
				live = next;
			},
			onState: (run) => onRunState?.(run),
			onReset: () => {
				for (const run of followed) tileStore.invalidate(run);
				void loadMetrics().catch(() => {});
			}
		});
	});

	function extentOf(run: string, key: string): Extent | undefined {
		const id = run + sep + key;
		const [a, b] = [stored.get(id), live.get(id)];
		if (!a || !b) return a ?? b;
		return { min: Math.min(a.min, b.min), max: Math.max(a.max, b.max) };
	}

	/** Metrics as shown: renamed, described, computed (the project's Metrics tab). */
	const registry = $derived(currentRegistry());
	const source = $derived.by(() => {
		// eslint-disable-next-line svelte/prefer-svelte-reactivity -- built once per change
		const rawByRun = new Map<string, Set<string>>();
		for (const id of [...stored.keys(), ...live.keys()]) {
			const at = id.indexOf(sep);
			const [run, key] = [id.slice(0, at), id.slice(at + 1)];
			if (!rawByRun.has(run)) rawByRun.set(run, new Set());
			rawByRun.get(run)!.add(key);
		}
		const runs = new Map(
			[...rawByRun].map(([run, raw]) => [run, registry.forRun(raw, renames?.(run))])
		);
		return new MetricSource(registry, runs, extentOf);
	});

	/** The family charted alone (its page): its definition, or a pattern not yet one. */
	const familyDef = $derived(
		family
			? (registry.family(family) ?? { name: family, kind: 'family' as const, spec: {} })
			: null
	);
	/** Families by name, for their members' labels. */
	const familyByName = $derived(
		new Map([
			...registry.allFamilies.map((d): [string, MetricDef] => [d.name, d]),
			...(familyDef ? [[familyDef.name, familyDef] as [string, MetricDef]] : [])
		])
	);
	const labelOf = (name: string) => (key: string) => {
		const def = familyByName.get(name);
		return def ? memberText(def, key) : key;
	};
	const paramOf = (name: string) => {
		const def = familyByName.get(name);
		return def ? familyParam(def) : 'member';
	};
	const titleOf = (name: string) => familyByName.get(name)?.spec.label?.trim() || name;

	/** Metrics that could be charted here, important or not. */
	const candidates = $derived(
		only
			? source.keys(true).filter((key) => key === only)
			: familyDef
				? familyMembers(familyDef, source.keys(true))
				: source
						.keys()
						// System metrics have their own panel, except on a board of important ones.
						.filter((key) =>
							prefix
								? key.startsWith(prefix)
								: importantOnly || !key.startsWith(SYSTEM_PREFIX)
						)
						// Flat lines, on every run: charted only if asked for.
						.filter((key) => !isModelMetric(key) || registry.describe(key).important)
	);
	const keys = $derived(
		candidates.filter((key) => !importantOnly || registry.describe(key).important)
	);

	/**
	 * Grouped families (`system/gpu{i}/util`) with at least two metrics here: one chart for
	 * them all, by their pattern, in place of theirs.
	 */
	const groups = $derived.by(() => {
		// eslint-disable-next-line svelte/prefer-svelte-reactivity -- built once per change
		const out = new Map<string, string[]>();
		if (only) return out;
		if (familyDef) {
			// Its page: as the run pages chart it (not together, if it isn't).
			const steps = familyViews(familyDef).some((v) => STEP_VIEWS.includes(v));
			if (steps && candidates.length >= 2) out.set(familyDef.name, candidates);
			return out;
		}
		// A metric in several families is in each of their charts.
		for (const def of registry.families) {
			if (!familyViews(def).some((v) => STEP_VIEWS.includes(v))) continue;
			const members = familyMembers(def, candidates);
			if (members.length >= 2) out.set(def.name, members);
		}
		return out;
	});
	/** A grouped family's views over steps (lines, heatmap, small multiples), by pattern. */
	const viewsOf = $derived(
		new Map(
			familyDef
				? [[familyDef.name, familyViews(familyDef).filter((v) => STEP_VIEWS.includes(v))]]
				: registry.families.map((def): [string, FamilyView[]] => [
						def.name,
						familyViews(def).filter((v) => STEP_VIEWS.includes(v))
					])
		)
	);
	/** A chart's metric's description; a family's is important when any of its members is. */
	const important = (entry: string) =>
		registry.describe(entry).important ||
		(groups.get(entry)?.some((key) => registry.describe(key).important) ?? false);
	/** What gets a chart: metrics, and grouped families where their first member was. */
	const entries = $derived.by(() => {
		// eslint-disable-next-line svelte/prefer-svelte-reactivity -- local to this computation
		const familiesOf = new Map<string, string[]>();
		for (const [name, members] of groups)
			for (const key of members) familiesOf.set(key, [...(familiesOf.get(key) ?? []), name]);
		const out: string[] = [];
		for (const key of candidates) {
			const families = familiesOf.get(key);
			if (families === undefined) {
				if (!importantOnly || important(key)) out.push(key);
				continue;
			}
			// Its families, where their first metric would be.
			for (const family of families)
				if (!out.includes(family) && (!importantOnly || important(family)))
					out.push(family);
		}
		return out;
	});

	/** Families (`val/pck-{k}`) with at least two members here: charted against `k`. */
	const families = $derived(
		prefix || !summaryOf
			? []
			: familyDef
				? [{ def: familyDef, members: candidates }].filter(
						(f) => f.members.length >= 2 && familyViews(f.def).includes('against')
					)
				: registry.families
						.filter((def) => familyViews(def).includes('against'))
						.map((def) => ({
							def,
							// Hidden metrics are still members of their family.
							members: familyMembers(def, source.keys(true))
						}))
						.filter((f) => f.members.length >= 2)
	);
	const ranked = $derived(keys.some((k) => registry.describe(k).direction));

	/** The filter as a case-insensitive regular expression, or plain text if it isn't one. */
	const metricMatch = $derived.by(() => {
		const q = metricFilter.trim();
		if (!q) return () => true;
		try {
			const re = new RegExp(q, 'i');
			return (key: string) => re.test(key);
		} catch {
			return (key: string) => key.toLowerCase().includes(q.toLowerCase());
		}
	});

	let collapsed = $state<Record<string, boolean>>({});

	/** A chart's own settings. System metrics among others go along each run's time unless
	 * told otherwise: their steps are clock seconds, which no other metric's steps match. */
	const overrideOf = (key: string): ChartOverride | undefined =>
		overrides[key] ??
		(!prefix && key.startsWith(SYSTEM_PREFIX) && settings.x === 'step'
			? { x: 'relative' }
			: undefined);

	/** Charts the filter keeps: a family's when it, or one of its members, matches. */
	const shownKeys = $derived(
		entries.filter((entry) =>
			[entry, ...(groups.get(entry) ?? [])].some((key) =>
				metricMatch(prefix ? key.slice(prefix.length) : key)
			)
		)
	);
	/** Metrics marked important: charted first, in a section of their own. */
	const starred = $derived(shownKeys.filter(important));
	/** The other charts, grouped by the metric name's prefix: `train/loss` goes to "train". */
	const sections = $derived.by(() => {
		const groups = groupBy(shownKeys, (key) => {
			if (important(key)) return null;
			const name = prefix ? key.slice(prefix.length) : key;
			return name.includes('/') ? name.slice(0, name.indexOf('/')) : '';
		});
		return groups.sort(([a], [b]) => (a === '' ? -1 : b === '' ? 1 : a.localeCompare(b)));
	});

	const xOptions = $derived<XAxis[]>([
		'step',
		'time',
		'relative',
		...keys.map((k): XAxis => `metric:${k}`)
	]);

	function setOverride(key: string, override: ChartOverride | null) {
		const next = { ...overrides };
		if (override) next[key] = override;
		else delete next[key];
		overrides = next;
	}

	function setX(x: string) {
		settings = { ...settings, x: x as XAxis };
		view = null;
	}
</script>

{#if only}
	{#if keys.length}
		<div>
			<MetricChart
				{highlight}
				{series}
				metric={only}
				title={only}
				{source}
				{settings}
				override={overrideOf(only)}
				onOverride={(o) => setOverride(only, o)}
				{xOptions}
				{markers}
				{selectedMarker}
				{onMarker}
				bind:view
			/>
		</div>
	{:else if loaded}
		<p class="text-sm text-muted-foreground">These runs have no points of it yet.</p>
	{/if}
{:else if series.length === 0}
	<EmptyCard icon={ChartLine} title="No runs charted">
		{#snippet description()}
			Pick the runs to chart with the checkboxes in the table above.
		{/snippet}
	</EmptyCard>
{:else if loaded && keys.length === 0 && empty}
	<EmptyCard icon={empty.icon} title={empty.title}>
		{#snippet description()}
			{#each empty.text.split('`') as part, i (i)}{#if i % 2}<code class="font-mono text-xs"
						>{part}</code
					>{:else}{part}{/if}{/each}
		{/snippet}
	</EmptyCard>
{:else if loaded && keys.length === 0}
	<EmptyCard icon={ChartLine} title="No metrics yet">
		{#snippet description()}
			Metrics logged with <code class="font-mono text-xs">run.log()</code> show here as
			charts, grouped by their prefix (<code class="font-mono text-xs">train/</code>,
			<code class="font-mono text-xs">val/</code>).
		{/snippet}
		<CodeBlock lang="python" title="train.py" code={logExample} />
	</EmptyCard>
{:else}
	<div class="mb-4 flex flex-wrap items-center gap-2">
		<div class="relative w-full sm:w-64">
			<Search
				class="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
			/>
			<Input
				class="pl-8"
				placeholder="Metrics (regex)"
				aria-label="Filter metrics"
				bind:value={metricFilter}
			/>
		</div>
		<Select.Root type="single" value={settings.x} onValueChange={setX}>
			<Select.Trigger size="sm" class="w-44" aria-label="X axis">
				<span class="truncate"
					><span class="text-muted-foreground">X</span> {xLabel(settings.x)}</span
				>
			</Select.Trigger>
			<Select.Content>
				{#each xOptions as x (x)}
					<Select.Item value={x} label={xLabel(x)} />
				{/each}
			</Select.Content>
		</Select.Root>
		<label class="flex h-8 items-center gap-2 rounded-md border px-2.5 text-sm">
			<span class="text-muted-foreground">Smoothing</span>
			<input
				type="range"
				min="0"
				max="0.99"
				step="0.01"
				class="w-24 accent-primary"
				value={settings.smoothing}
				oninput={(e) =>
					(settings = { ...settings, smoothing: Number(e.currentTarget.value) })}
			/>
			<span class="w-8 text-right font-mono text-xs tabular-nums"
				>{settings.smoothing.toFixed(2)}</span
			>
		</label>
		<Toggle
			size="sm"
			variant="outline"
			pressed={settings.logY}
			onPressedChange={(logY) => (settings = { ...settings, logY })}
		>
			Log y
		</Toggle>
		<Toggle
			size="sm"
			variant="outline"
			pressed={settings.band}
			onPressedChange={(band) => (settings = { ...settings, band })}
			title="Min/max of downsampled points"
		>
			Range band
		</Toggle>
		{#if ranked}
			<Toggle
				size="sm"
				variant="outline"
				pressed={settings.best}
				onPressedChange={(best) => (settings = { ...settings, best })}
				title="Best value so far, for metrics where higher or lower is better"
			>
				Best so far
			</Toggle>
		{/if}
		{#if grouped}
			<Select.Root
				type="single"
				value={settings.spread}
				onValueChange={(v) =>
					(settings = { ...settings, spread: v as ChartSettings['spread'] })}
			>
				<Select.Trigger size="sm" class="w-40" aria-label="Group band">
					<span class="text-muted-foreground">Groups</span>
					{settings.spread === 'std' ? 'mean ± std' : 'min – max'}
				</Select.Trigger>
				<Select.Content>
					<Select.Item value="std" label="mean ± std" />
					<Select.Item value="range" label="min – max" />
				</Select.Content>
			</Select.Root>
		{/if}
		{#if view}
			<Button variant="ghost" size="sm" onclick={() => (view = null)}>
				<RotateCcw /> Reset zoom
			</Button>
		{/if}
	</div>

	{#if loaded && shownKeys.length === 0}
		<p class="text-sm text-muted-foreground">No metric matches.</p>
	{/if}

	{#snippet chartSection(id: string, label: string, sectionKeys: string[])}
		{@const open = !collapsed[`section:${id}`]}
		<section>
			<button
				class="mb-3 flex items-center gap-1.5 text-sm font-medium text-muted-foreground hover:text-foreground"
				onclick={() => (collapsed[`section:${id}`] = open)}
				aria-expanded={open}
			>
				<ChevronRight class={['size-4 transition-transform', open && 'rotate-90']} />
				{#if id === '\u0000important'}<Star class="size-3.5 fill-current" />{/if}
				{label}
				<span class="text-xs tabular-nums">{sectionKeys.length}</span>
			</button>
			{#if open}
				<div class={['panels', CHART_COLUMNS[appearance.current.columns].grid]}>
					{#each sectionKeys as key (key)}
						{@const members = groups.get(key)}
						{#if members && viewsOf.get(key)?.includes('heatmap')}
							<FamilyHeatmap
								name={key}
								title={titleOf(key)}
								href={metricHref(project, key)}
								labelOf={labelOf(key)}
								param={paramOf(key)}
								{members}
								{series}
								{source}
								{settings}
								bind:view
							/>
						{/if}
						{#if members && viewsOf.get(key)?.includes('multiples')}
							<FamilyMultiples
								name={key}
								title={titleOf(key)}
								href={metricHref(project, key)}
								labelOf={labelOf(key)}
								param={paramOf(key)}
								{members}
								{highlight}
								{series}
								{source}
								{markers}
								{selectedMarker}
								{onMarker}
								{settings}
								override={overrideOf(key)}
								{xOptions}
								bind:view
							/>
						{/if}
						{#if !members || viewsOf.get(key)?.includes('lines')}
							<MetricChart
								{highlight}
								{series}
								metric={key}
								members={groups.get(key)}
								memberLabel={members ? labelOf(key) : undefined}
								title={members
									? titleOf(key)
									: prefix
										? key.slice(prefix.length)
										: key}
								href={metricHref(project, key)}
								{source}
								{onRename}
								{markers}
								{selectedMarker}
								{onMarker}
								{settings}
								override={overrideOf(key)}
								onOverride={(o) => setOverride(key, o)}
								{xOptions}
								bind:view
							/>
						{/if}
					{/each}
				</div>
			{/if}
		</section>
	{/snippet}

	<!-- Hovering one chart marks the same x on all of them (lib/charts/cursor.svelte.ts, drawn
	     over each canvas: through LayerChart's ChartGroup, every chart would redraw all its
	     lines on each move); zoom is shared through `view`. -->
	<div>
		<div class="grid gap-6">
			{#if starred.length}
				{@render chartSection('\u0000important', 'Important', starred)}
			{/if}
			{#if families.length && summaryOf}
				{@const open = !collapsed['\u0000families']}
				<section>
					<button
						class="mb-3 flex items-center gap-1.5 text-sm font-medium text-muted-foreground hover:text-foreground"
						onclick={() => (collapsed['\u0000families'] = open)}
						aria-expanded={open}
					>
						<ChevronRight
							class={['size-4 transition-transform', open && 'rotate-90']}
						/>
						Families
						<span class="text-xs tabular-nums">{families.length}</span>
					</button>
					{#if open}
						<div class={['panels', CHART_COLUMNS[appearance.current.columns].grid]}>
							{#each families as f (f.def.name)}
								<FamilyChart
									def={f.def}
									members={f.members}
									{series}
									{summaryOf}
									{source}
									href={metricHref(project, f.def.name)}
								/>
							{/each}
						</div>
					{/if}
				</section>
			{/if}
			{#each sections as [section, sectionKeys] (section)}
				{@render chartSection(section, section || 'Charts', sectionKeys)}
			{/each}
		</div>
	</div>
{/if}
