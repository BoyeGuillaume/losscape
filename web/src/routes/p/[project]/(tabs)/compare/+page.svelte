<script lang="ts">
	import { moveIn, ordered as inOrder } from '#lib/column-order.svelte.js';
	import Cpu from '@lucide/svelte/icons/cpu';
	import GitCompareArrows from '@lucide/svelte/icons/git-compare-arrows';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';

	import type { RunSummary } from '#lib/api/types.js';
	import {
		DEFAULT_SETTINGS,
		type ChartSeries,
		type ChartSettings
	} from '#lib/charts/settings.js';
	import ChartsPanel from '#lib/components/app/ChartsPanel.svelte';
	import CompareEffects from '#lib/components/app/CompareEffects.svelte';
	import UnderlineTabs from '#lib/components/app/UnderlineTabs.svelte';
	import CompareMetricsTable from '#lib/components/app/CompareMetricsTable.svelte';
	import ComparePicker from '#lib/components/app/ComparePicker.svelte';
	import ConfigDiff from '#lib/components/app/ConfigDiff.svelte';
	import EmptyCard from '#lib/components/app/EmptyCard.svelte';
	import { Skeleton } from '#lib/components/ui/skeleton/index.js';
	import { withMetrics } from '#lib/metrics/apply.js';
	import { currentRegistry } from '#lib/metrics/store.svelte.js';
	import { compareMetrics } from '#lib/runs/compare.js';
	import { RunList } from '#lib/runs/list.svelte.js';
	import { selectionOf } from '#lib/runs/selection.svelte.js';
	import { chartsParams, followUrl, param, readCharts, syncUrl } from '#lib/url-state.svelte.js';

	/** Runs compared at most: the first picked ones (as many as a chart draws). */
	const MAX_COMPARED = 40;
	const shortId = (id: string) => id.replaceAll('-', '');

	const project = $derived(page.params.project ?? '');
	const projectPath = $derived(`/projects/${encodeURIComponent(project)}`);

	// ---- Runs and the selection (shared with the Runs tab) ----
	let list = $state<RunList | null>(null);
	$effect(() => {
		const l = new RunList(projectPath, false, (n) => (n > 5_000 ? 30_000 : 10_000));
		list = l;
		l.start();
		return () => l.stop();
	});
	const registry = $derived(currentRegistry());
	const all = $derived((list?.runs ?? []).map((r) => withMetrics(r, registry)));
	const byId = $derived(new Map(all.map((r) => [shortId(r.id), r])));

	const selection = $derived(selectionOf(project));
	// A link with runs compares exactly those.
	const linked = param('runs')?.split(',').filter(Boolean);
	if (linked?.length) selectionOf(page.params.project ?? '').replace(linked);
	let referenceId = $state<string | null>(param('ref'));

	/** Picked runs that are in the list (archived or deleted ones aren't), in order. */
	const picked = $derived(
		selection.ids.map((id) => byId.get(id)).filter((r): r is RunSummary => !!r)
	);
	const compared = $derived(picked.slice(0, MAX_COMPARED));
	const reference = $derived(
		compared.find((r) => shortId(r.id) === referenceId) ?? compared[0] ?? null
	);
	/** The reference first, then the others in the order picked. */
	const ordered = $derived(
		reference ? [reference, ...compared.filter((r) => r !== reference)] : compared
	);
	const colors = $derived(
		new Map(compared.map((r, i): [string, string] => [r.id, `var(--chart-${(i % 8) + 1})`]))
	);
	/** What's shown of them: side by side, the settings' effects, or their machines. */
	const VIEWS = [
		{ id: 'side', label: 'Side by side' },
		{ id: 'effects', label: 'Effects' },
		{ id: 'system', label: 'System' }
	];
	let compareView = $state(VIEWS.some((v) => v.id === param('view')) ? param('view')! : 'side');
	/** The metric the Effects view looks at (null: the first important one). */
	let effectsMetric = $state<string | null>(param('metric'));
	/** The metric columns in the order chosen (in the address, like the rest of the view). */
	let metricOrder = $state<string[] | null>(param('mcols')?.split(',').filter(Boolean) ?? null);
	const metrics = $derived(inOrder(compareMetrics(compared, registry), metricOrder));

	syncUrl(
		() => ({
			runs: selection.size && selection.size <= MAX_COMPARED ? selection.ids.join(',') : null,
			ref: reference && reference !== compared[0] ? shortId(reference.id) : null,
			mcols: metricOrder?.join(',') ?? null,
			view: compareView === 'side' ? null : compareView,
			metric: compareView === 'effects' ? effectsMetric : null,
			...chartsParams({ settings, filter: metricFilter, view, overrides }),
			...chartsParams(
				{
					settings: systemSettings,
					filter: systemFilter,
					view: systemView,
					overrides: systemOverrides
				},
				'sys.',
				SYSTEM_DEFAULTS
			)
		}),
		{ push: ['view'] }
	);
	// Back and forward between its views: each is a history entry.
	followUrl(
		(params) => (VIEWS.some((v) => v.id === params.get('view')) ? params.get('view')! : 'side'),
		() => compareView,
		(v) => (compareView = v)
	);

	// ---- Charts ----
	const series = $derived<ChartSeries[]>(
		compared.map((r) => ({
			id: r.id,
			name: r.name,
			color: colors.get(r.id)!,
			runs: [{ id: r.id, startMs: r.start_ms }]
		}))
	);
	const chartsStart = readCharts();
	let settings = $state<ChartSettings>(chartsStart.settings);
	let metricFilter = $state(chartsStart.filter);
	let view = $state<[number, number] | null>(chartsStart.view);
	let overrides = $state(chartsStart.overrides);
	// System metrics: against each run's time, settings of their own (`sys.` in the URL).
	const SYSTEM_DEFAULTS: ChartSettings = { ...DEFAULT_SETTINGS, x: 'relative' };
	const systemStart = readCharts('sys.', SYSTEM_DEFAULTS);
	let systemSettings = $state<ChartSettings>(systemStart.settings);
	let systemFilter = $state(systemStart.filter);
	let systemView = $state<[number, number] | null>(systemStart.view);
	let systemOverrides = $state(systemStart.overrides);
	const openRun = (id: string) =>
		goto(resolve('/p/[project]/r/[run]', { project, run: shortId(id) }));
	const runById = $derived(new Map(all.map((r) => [r.id, r])));
</script>

<div class="grid gap-6">
	<section class="section">
		<header class="section-head">
			<h2 class="section-title">Runs to compare</h2>
			<div class="section-description">
				The runs picked on the Runs tab (the same selection). Add or remove runs with a
				filter, or one by one. {#if picked.length > MAX_COMPARED}The first {MAX_COMPARED} of the
					{picked.length}
					picked runs are compared.{/if}
				{#if selection.size > picked.length}{selection.size - picked.length} picked
					{selection.size - picked.length === 1 ? 'run is' : 'runs are'} archived or deleted
					and left out.{/if}
			</div>
		</header>
		<div>
			{#if list?.runs}
				<ComparePicker
					{project}
					runs={all}
					{selection}
					{picked}
					max={MAX_COMPARED}
					reference={compared.length > 1 ? (reference?.id ?? null) : null}
					{colors}
					onReference={(id) => (referenceId = shortId(id))}
				/>
			{:else}
				<Skeleton class="h-16 rounded-lg" />
			{/if}
		</div>
	</section>

	{#if list?.runs && compared.length === 0}
		<EmptyCard icon={GitCompareArrows} title="No runs picked">
			{#snippet description()}
				Tick runs on the Runs tab, use "Add to compare" on a run's page, or add the runs a
				filter matches above. Their metrics, charts and configs show here side by side.
			{/snippet}
		</EmptyCard>
	{:else if compared.length === 1}
		<EmptyCard icon={GitCompareArrows} title="Pick at least one more run">
			{#snippet description()}
				Comparing takes two runs or more: only {compared[0].name} is picked. Add others with a
				filter above, by ticking them on the Runs tab, or with "Add to compare" on a run's page.
			{/snippet}
		</EmptyCard>
	{:else if compared.length}
		<UnderlineTabs
			label="View"
			items={VIEWS}
			current={compareView}
			onSelect={(id) => (compareView = id)}
		/>
		{#if compareView === 'effects'}<div
				role="tabpanel"
				id="panel-effects"
				aria-labelledby="tab-effects"
			>
				<CompareEffects
					{project}
					runs={compared}
					{colors}
					bind:metric={effectsMetric}
					onOpen={openRun}
					onKeep={(ids) => selection.replace(ids.map(shortId))}
				/>
			</div>{:else if compareView === 'system'}<div
				role="tabpanel"
				id="panel-system"
				aria-labelledby="tab-system"
			>
				<ChartsPanel
					{project}
					prefix="system/"
					{series}
					running={compared.filter((r) => r.state === 'running').map((r) => r.id)}
					bind:settings={systemSettings}
					bind:metricFilter={systemFilter}
					bind:view={systemView}
					bind:overrides={systemOverrides}
					renames={(id) => runById.get(id)}
					empty={{
						icon: Cpu,
						title: 'No system metrics',
						text: 'These runs recorded none: they ran with `system_metrics=False` (or `LOSSCAPE_SYSTEM_METRICS=0`), or ended before the first sample.'
					}}
				/>
			</div>{:else}<div
				role="tabpanel"
				id="panel-side"
				aria-labelledby="tab-side"
				class="grid gap-6"
			>
				<section class="section">
					<header class="section-head">
						<h2 class="section-title">Metrics</h2>
						<div class="section-description">
							{metrics.some((k) => registry.describe(k).important)
								? 'The important metrics'
								: 'The metrics most of these runs logged (mark some as important in the Metrics tab to choose)'}:
							★ marks the best value, and the difference to the reference is below
							each value.
						</div>
					</header>
					<div>
						{#if metrics.length}
							<CompareMetricsTable
								{project}
								runs={ordered}
								{metrics}
								reference={reference?.id ?? null}
								{colors}
								onMove={(key, target, after) =>
									(metricOrder = moveIn(metrics, key, target, after))}
							/>
						{:else}
							<p class="text-sm text-muted-foreground">
								These runs have no summary values yet.
							</p>
						{/if}
					</div>
				</section>

				<section class="section">
					<header class="section-head">
						<h2 class="section-title">Config</h2>
						<div class="section-description">
							Each run's config, key by key, next to the reference's.
						</div>
					</header>
					<div>
						<ConfigDiff runs={ordered} reference={reference?.id ?? null} {colors} />
					</div>
				</section>

				<section class="grid gap-3">
					<h2 class="text-lg font-semibold">Charts</h2>
					<ChartsPanel
						{project}
						{series}
						running={compared.filter((r) => r.state === 'running').map((r) => r.id)}
						bind:settings
						bind:metricFilter
						bind:view
						bind:overrides
						renames={(id) => runById.get(id)}
						summaryOf={(id) => runById.get(id)?.summary}
						onRunState={() => list?.refresh()}
					/>
				</section>
			</div>{/if}
	{/if}
</div>
