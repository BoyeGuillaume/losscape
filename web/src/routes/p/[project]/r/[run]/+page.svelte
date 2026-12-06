<script lang="ts">
	import MuteRun from '#lib/components/app/MuteRun.svelte';
	import Archive from '@lucide/svelte/icons/archive';
	import ArchiveRestore from '@lucide/svelte/icons/archive-arrow-up';
	import AtSign from '@lucide/svelte/icons/at-sign';
	import Tag from '@lucide/svelte/icons/tag';
	import Check from '@lucide/svelte/icons/check';
	import Copy from '@lucide/svelte/icons/copy';
	import Cpu from '@lucide/svelte/icons/cpu';
	import GitCompareArrows from '@lucide/svelte/icons/git-compare-arrows';
	import Lock from '@lucide/svelte/icons/lock';
	import Plus from '@lucide/svelte/icons/plus';
	import X from '@lucide/svelte/icons/x';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';

	import { appearance, CHART_COLUMNS } from '#lib/appearance.svelte.js';
	import { apiJson, apiSend } from '#lib/api/client.js';
	import type { ProjectInfo, RunDetail } from '#lib/api/types.js';
	import {
		DEFAULT_SETTINGS,
		type ChartSeries,
		type ChartSettings
	} from '#lib/charts/settings.js';
	import AbortRuns from '#lib/components/app/AbortRuns.svelte';
	import ChartsPanel from '#lib/components/app/ChartsPanel.svelte';
	import ConsoleLog from '#lib/components/app/ConsoleLog.svelte';
	import ModelInfo from '#lib/components/app/ModelInfo.svelte';
	import RunCheckpoints from '#lib/components/app/RunCheckpoints.svelte';
	import RunConfig from '#lib/components/app/RunConfig.svelte';
	import RunEnvironmentCards from '#lib/components/app/RunEnvironmentCards.svelte';
	import KeyValueList from '#lib/components/app/KeyValueList.svelte';
	import StateBadge from '#lib/components/app/StateBadge.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { buttonVariants } from '#lib/components/ui/button/index.js';
	import { Skeleton } from '#lib/components/ui/skeleton/index.js';
	import { dateTime, duration, flatten, timeAgo } from '#lib/format.js';
	import type { ChartMarker } from '#lib/charts/markers.js';
	import type { Snippet } from 'svelte';
	import { BYTES, formatUnit } from '#lib/units.js';
	import { formatMetric } from '#lib/metric-units.js';
	import { effectiveSummary } from '#lib/metrics/apply.js';
	import { currentRegistry, useProjectMetrics } from '#lib/metrics/store.svelte.js';
	import TagChip from '#lib/components/app/TagChip.svelte';
	import TagsMenu from '#lib/components/app/TagsMenu.svelte';
	import UnderlineTabs from '#lib/components/app/UnderlineTabs.svelte';
	import { literal } from '#lib/filter-suggest.js';
	import { changeTags } from '#lib/tags/actions.js';
	import { useProjectTags } from '#lib/tags/store.svelte.js';
	import { nav } from '#lib/nav.svelte.js';
	import BackLink from '#lib/components/app/BackLink.svelte';
	import { selectionOf } from '#lib/runs/selection.svelte.js';
	import { notifyError, withToast } from '#lib/notify.js';
	import { projectsChanged } from '#lib/projects.svelte.js';
	import { toast } from 'svelte-sonner';
	import EmptyCard from '#lib/components/app/EmptyCard.svelte';
	import ErrorCard from '#lib/components/app/ErrorCard.svelte';
	import { poll, type Polled } from '#lib/poll.svelte.js';
	import { metricHref } from '#lib/metrics/href.js';
	import {
		chartSettingsParams,
		param,
		readChartSettings,
		readCharts,
		chartsParams,
		followUrl,
		readZoom,
		overridesParam,
		readOverrides,
		syncUrl,
		zoomParam
	} from '#lib/url-state.svelte.js';

	const project = $derived(page.params.project ?? '');
	/** A run id, or `@alias`. */
	const runParam = $derived(page.params.run ?? '');
	const aliasPath = (alias: string) =>
		`/projects/${encodeURIComponent(project)}/aliases/${encodeURIComponent(alias)}`;

	const run: Polled<RunDetail> = poll(
		async () => {
			let id = runParam;
			if (id.startsWith('@'))
				id = (await apiJson<{ run: string }>(aliasPath(id.slice(1)))).run;
			return apiJson<RunDetail>(`/runs/${encodeURIComponent(id)}`);
		},
		(): number | false => (run.data?.state === 'running' ? 5_000 : false)
	);
	const running = $derived(run.data?.state === 'running');

	useProjectMetrics(() => project);
	useProjectTags(() => project);

	/** The project's runs with this tag. */
	const tagFilterHref = (tag: string) =>
		`${resolve('/p/[project]/(tabs)/runs', { project })}?q=${encodeURIComponent(`tag:${literal(tag)}`)}`;

	/** The project's selection: what the Runs and Compare tabs show. */
	const selection = $derived(selectionOf(project));

	function toggleCompare(id: string, name: string) {
		const on = !selection.has(id);
		selection.toggle([id], on);
		const n = selection.size;
		toast.success(on ? `${name} added to compare` : `${name} removed from compare`, {
			description:
				n === 1
					? 'Comparing takes two runs or more: pick at least one more.'
					: `${n} runs are picked in ${project}.`,
			action:
				n > 1
					? {
							label: 'Open Compare',
							onClick: () =>
								void goto(resolve('/p/[project]/(tabs)/compare', { project }))
						}
					: undefined
		});
	}

	function openTag(tag: string) {
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved, plus a query
		void goto(tagFilterHref(tag));
	}

	async function removeTag(tag: string) {
		if (run.data && (await changeTags(project, [run.data.id], { remove: [tag] })))
			run.refresh();
	}
	const summary = $derived(run.data ? effectiveSummary(run.data, currentRegistry()) : {});
	const renames = (): Record<string, string> => run.data?.renames ?? {};
	const renameScale = (from: string) => run.data?.rename_scales[from] ?? 1;
	/** Where the back link goes without a page before it (a link opened, a reload): the run
	 * list, as it was last left in this tab. */
	const backFallback = $derived({
		href: `${resolve('/p/[project]/(tabs)/runs', { project })}${nav.runsQuery[project] ?? ''}`,
		label: `Runs of ${project}`
	});

	const isHeadline = ([key, value]: readonly [unknown, unknown]) => {
		const meta = currentRegistry().describe(String(key));
		return meta.important && !meta.hidden && typeof value === 'number';
	};
	/** Important metrics: at the top of the charts and the overview, as figures. */
	const headlines = $derived(
		flatten(summary)
			.filter(isHeadline)
			.map(([key, value]) => ({ key: String(key), value }))
	);

	/** Favourite (important) metrics as the Checkpoints tab reads them: logged name and factor. */
	const favorites = $derived(
		headlines.map(({ key }) => {
			const from = Object.entries(renames()).find(([, to]) => to === key)?.[0] ?? key;
			return { name: key, key: from, scale: renameScale(from) };
		})
	);

	/** Checkpoints marked on the charts: all of them (charts draw those in view, when few
	 * enough not to hide the data). */
	type Brief = {
		step: number[];
		committed_at_ms: number[];
		size: number[];
		file_count: number[];
		important: boolean[];
	};
	let checkpointMarkers = $state<ChartMarker[]>([]);
	/** Bumped when a checkpoint changes (marked important, deleted): markers load again. */
	let checkpointsChanged = $state(0);
	const markedRun = $derived(run.data?.id ?? '');
	const checkpointCount = $derived(run.data?.checkpoints ?? 0);
	$effect(() => {
		const id = markedRun;
		const count = checkpointCount;
		void checkpointsChanged;
		if (!id || count === 0 || !canReadCheckpoints) {
			checkpointMarkers = [];
			return;
		}
		let current = true;
		apiJson<Brief>(`/runs/${encodeURIComponent(id)}/checkpoints/brief`).then(
			(b) => current && (checkpointMarkers = b.step.map((step, i) => checkpointMarker(b, i))),
			() => {}
		);
		return () => (current = false);
	});

	function checkpointMarker(b: Brief, i: number): ChartMarker {
		const files = b.file_count[i];
		return {
			step: b.step[i],
			title: `Checkpoint at step ${b.step[i].toLocaleString('en')}`,
			detail: `${timeAgo(b.committed_at_ms[i])} · ${files} file${files === 1 ? '' : 's'} · ${formatUnit(b.size[i], BYTES)}${b.important[i] ? ' · important' : ''}`
		};
	}

	/** The checkpoint shown on the Checkpoints tab (by step), from a click on a chart too. */
	let selectedCheckpoint = $state<number | null>(
		param('ckpt') !== null && Number.isInteger(Number(param('ckpt')))
			? Number(param('ckpt'))
			: null
	);
	function openCheckpoint(step: number) {
		selectedCheckpoint = step;
		tab = 'checkpoints';
		window.scrollTo({ top: 0, behavior: 'smooth' });
	}
	/** Metrics the Checkpoints tab can chart: the favourites, and the one picking the best. */
	const checkpointMetrics = $derived.by(() => {
		const names = favorites.map((f) => f.name);
		const best = projectInfo.data?.checkpoint_retention.best?.metric;
		const logged = (run.data?.metrics ?? []).map((m) => m.key);
		if (best && logged.includes(best) && !names.includes(best)) names.unshift(best);
		if (!names.length) {
			const first = logged.find((k) => !k.startsWith('system/'));
			if (first) names.push(first);
		}
		return names;
	});
	let checkpointSettings = $state<ChartSettings>({ ...DEFAULT_SETTINGS });
	let checkpointView = $state<[number, number] | null>(null);

	const projectInfo = poll(() =>
		apiJson<ProjectInfo>(`/projects/${encodeURIComponent(project)}`)
	);
	/** Guests read runs and charts, not checkpoints. */
	const canReadCheckpoints = $derived(projectInfo.data?.role !== 'guest');
	const canEdit = $derived(
		projectInfo.data?.role === 'owner' || projectInfo.data?.role === 'editor'
	);
	const deleteAt = $derived(
		run.data?.archived_at_ms && projectInfo.data
			? run.data.archived_at_ms + projectInfo.data.archive_days * 86_400_000
			: null
	);

	async function setArchived(archive: boolean, undoable = true) {
		const id = run.data?.id;
		if (!id) return;
		const action = archive ? 'archive' : 'restore';
		try {
			await apiSend('POST', `/projects/${encodeURIComponent(project)}/runs/${action}`, {
				runs: [id]
			});
			const name = run.data?.name ?? 'Run';
			toast.success(archive ? `${name} archived` : `${name} restored`, {
				description: archive
					? `It is hidden from ${project} and deleted for good after ${projectInfo.data?.archive_days ?? 30} days unless restored.`
					: `It is back in the ${project} run list.`,
				action: undoable
					? { label: 'Undo', onClick: () => void setArchived(!archive, false) }
					: undefined
			});
		} catch (err) {
			notifyError(err, archive ? "Couldn't archive this run" : "Couldn't restore this run");
		}
		run.refresh();
		projectsChanged();
	}

	$effect(() => {
		nav.runName = run.data?.name ?? null;
		return () => (nav.runName = null);
	});

	const chartSeries = $derived<ChartSeries[]>(
		run.data
			? [
					{
						id: run.data.id,
						name: run.data.name,
						color: 'var(--chart-1)',
						runs: [{ id: run.data.id, startMs: run.data.start_ms }]
					}
				]
			: []
	);

	let settings = $state<ChartSettings>(readChartSettings());
	let metricFilter = $state(param('metrics') ?? '');
	let view = $state(readZoom());
	let overrides = $state(readOverrides());
	const SYSTEM_DEFAULTS: ChartSettings = { ...DEFAULT_SETTINGS, x: 'relative' };
	const systemStart = readCharts('sys.', SYSTEM_DEFAULTS);
	let systemOverrides = $state(systemStart.overrides);
	const TAB_ITEMS = [
		{ id: 'charts', label: 'Charts' },
		{ id: 'system', label: 'System' },
		{ id: 'logs', label: 'Logs' },
		{ id: 'config', label: 'Config' },
		{ id: 'model', label: 'Model' },
		{ id: 'checkpoints', label: 'Checkpoints' },
		{ id: 'environment', label: 'Environment' }
	];
	const tabItems = $derived(
		TAB_ITEMS.map((t) =>
			t.id === 'checkpoints' ? { ...t, count: run.data?.checkpoints ?? 0 } : t
		)
	);
	const TABS = TAB_ITEMS.map((t) => t.id);
	// `overview`: the Environment tab's name before.
	const tabOf = (params: Pick<URLSearchParams, 'get'>) => {
		const asked = params.get('tab');
		const t = asked === 'overview' ? 'environment' : asked;
		return TABS.includes(t ?? '') ? t! : 'charts';
	};
	let tab = $state(tabOf(page.url.searchParams));
	// Back and forward between tabs: each is a history entry.
	followUrl(
		tabOf,
		() => tab,
		(t) => (tab = t)
	);
	// System metrics: against time by default, settings of their own (`sys.` in the URL).
	let systemSettings = $state<ChartSettings>(systemStart.settings);
	let systemFilter = $state(systemStart.filter);
	let systemView = $state<[number, number] | null>(systemStart.view);
	let configView = $state<'tree' | 'yaml'>(param('cfg') === 'yaml' ? 'yaml' : 'tree');
	syncUrl(
		() => ({
			...chartSettingsParams(settings),
			metrics: metricFilter.trim() || null,
			zoom: zoomParam(view),
			charts: overridesParam(overrides),
			tab: tab === 'charts' ? null : tab,
			cfg: configView === 'yaml' ? 'yaml' : null,
			ckpt:
				tab === 'checkpoints' && selectedCheckpoint !== null
					? String(selectedCheckpoint)
					: null,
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
		{ push: ['tab'] }
	);

	// Ticks once a second while running, for the live duration.
	let now = $state(Date.now());
	$effect(() => {
		if (!running) return;
		const t = setInterval(() => (now = Date.now()), 1000);
		return () => clearInterval(t);
	});

	let copied = $state(false);
	async function copyId() {
		await navigator.clipboard?.writeText(run.data?.id ?? '');
		copied = true;
		setTimeout(() => (copied = false), 1500);
	}

	let addingAlias = $state(false);
	let newAlias = $state('');

	async function addAlias(event: SubmitEvent) {
		event.preventDefault();
		const alias = newAlias.trim().replace(/^@/, '');
		const id = run.data?.id;
		if (!alias || !id) return;
		const ok = await withToast(
			() => apiSend('PUT', aliasPath(alias), { run: id }).then(() => true),
			{
				done: `Alias @${alias} set`,
				detail: `It points to this run now (moved here if another run had it). Open it at /p/${project}/r/@${alias}.`,
				failed: `Couldn't set @${alias}`
			}
		);
		run.refresh();
		if (ok) {
			newAlias = '';
			addingAlias = false;
		}
	}

	async function removeAlias(alias: string) {
		await withToast(() => apiSend('DELETE', aliasPath(alias)), {
			done: `Alias @${alias} removed`,
			detail: 'Links and filters using it no longer find this run.',
			failed: `Couldn't remove @${alias}`
		});
		run.refresh();
	}

	// ---- Metric renames (this run only) ----
	/** The logged name being renamed, the new name and its factor (text, may be empty). */
	let renaming = $state<{ from: string; to: string; scale: string } | null>(null);
	const renamePath = (from: string) =>
		`/runs/${encodeURIComponent(run.data?.id ?? '')}/metric-renames/${from
			.split('/')
			.map(encodeURIComponent)
			.join('/')}`;

	function startRename(shown: string) {
		const from = Object.entries(renames()).find(([, to]) => to === shown)?.[0] ?? shown;
		const scale = renameScale(from);
		renaming = { from, to: shown, scale: scale === 1 ? '' : String(scale) };
	}

	async function saveRename(event: SubmitEvent) {
		event.preventDefault();
		if (!renaming) return;
		const { from } = renaming;
		const to = renaming.to.trim();
		const scale = renaming.scale.trim() === '' ? 1 : Number(renaming.scale);
		if (to === from && scale === 1) {
			if (renames()[from]) await removeRename(from);
			renaming = null;
			return;
		}
		const ok = await withToast(
			() => apiSend('PUT', renamePath(from), { to, scale }).then(() => true),
			{
				done: to === from ? `${from} rescaled` : `${from} renamed to ${to}`,
				detail: `Only in this run${scale === 1 ? '' : `, times ${scale}`}: charts, tables and filters show it as ${to}. Logged data is unchanged. To rename it in many runs, use the Metrics tab.`,
				failed: `Couldn't rename ${from}`
			}
		);
		run.refresh();
		if (ok) renaming = null;
	}

	async function removeRename(from: string) {
		await withToast(() => apiSend('DELETE', renamePath(from)), {
			done: `${from} has its logged name again`,
			detail: `It was shown as ${renames()[from] ?? 'another name'} in this run.`,
			failed: `Couldn't undo the rename of ${from}`
		});
		run.refresh();
	}
</script>

{#if run.error}
	<ErrorCard error={run.error} what="run" retry={run.refresh}>
		<a
			class={buttonVariants({ variant: 'outline', size: 'sm' })}
			href={resolve('/p/[project]/(tabs)/runs', { project })}>Back to the runs of {project}</a
		>
	</ErrorCard>
{:else if !run.data}
	<div class="grid gap-4">
		<Skeleton class="h-24 rounded-xl" />
		<div class={['panels', CHART_COLUMNS[appearance.current.columns].grid]}>
			{#each [0, 1, 2] as i (i)}<Skeleton class="h-60 rounded-xl" />{/each}
		</div>
	</div>
{:else}
	{@const r = run.data}
	<div class="mx-auto max-w-[1600px]">
		<header class="mb-5">
			<BackLink fallback={backFallback} />
			<div class="flex flex-wrap items-start gap-x-6 gap-y-3">
				<div class="min-w-0">
					<div class="flex flex-wrap items-center gap-3">
						<h1 class="truncate text-2xl font-semibold tracking-tight">{r.name}</h1>
						<StateBadge state={r.state} />
					</div>
					<p class="mt-1 text-sm text-muted-foreground">
						<span title={dateTime(r.created_at_ms)}
							>Started {timeAgo(r.created_at_ms)}</span
						>
						·
						<span class="tabular-nums"
							>{running ? 'running for' : 'ran'}
							{duration(
								r.created_at_ms,
								running ? now : (r.finished_at_ms ?? r.heartbeat_at_ms)
							)}</span
						>
					</p>
				</div>
				<div class="ml-auto flex flex-wrap items-center gap-2">
					<Button
						variant="outline"
						size="sm"
						aria-pressed={selection.has(r.id)}
						title={selection.has(r.id)
							? 'Picked for comparing: click to remove it'
							: 'Pick it for the Compare tab'}
						onclick={() => toggleCompare(r.id, r.name)}
					>
						{#if selection.has(r.id)}<Check /> In compare{:else}<GitCompareArrows /> Add to
							compare{/if}
					</Button>
					<MuteRun run={r.id} />
					{#if canEdit}
						<AbortRuns {project} runs={[r]} onDone={() => run.refresh()} />
						<Button
							variant="outline"
							size="sm"
							onclick={() => setArchived(!r.archived_at_ms)}
						>
							{#if r.archived_at_ms}<ArchiveRestore /> Restore{:else}<Archive /> Archive{/if}
						</Button>
					{/if}
					<Button
						variant="outline"
						size="sm"
						class="font-mono text-xs"
						onclick={copyId}
						title="Copy run id"
					>
						{#if copied}<Check />{:else}<Copy />{/if}
						{r.id.replaceAll('-', '').slice(0, 12)}…
					</Button>
				</div>
			</div>
		</header>
		{#if r.archived_at_ms}
			<div
				class="mb-5 flex items-center gap-2 rounded-lg border border-dashed px-3 py-2 text-sm text-muted-foreground"
			>
				<Archive class="size-4" />
				Archived {timeAgo(r.archived_at_ms)}{#if deleteAt}; deleted for good on {dateTime(
						deleteAt
					)}{/if}.
			</div>
		{/if}

		<div class="grid gap-x-8 gap-y-6 lg:grid-cols-[minmax(0,1fr)_19rem]">
			<div class="min-w-0">
				<UnderlineTabs
					class="mb-5"
					label="Run"
					items={tabItems}
					current={tab}
					onSelect={(id) => (tab = id)}
				/>
				<div
					role="tabpanel"
					id="panel-charts"
					aria-labelledby="tab-charts"
					hidden={tab !== 'charts'}
				>
					<ChartsPanel
						{project}
						series={chartSeries}
						running={running ? [r.id] : []}
						bind:settings
						bind:metricFilter
						bind:view
						bind:overrides
						renames={(id) => (id === run.data?.id ? run.data : undefined)}
						summaryOf={() => summary}
						onRename={canEdit ? startRename : undefined}
						onRunState={() => run.refresh()}
						markers={checkpointMarkers}
						onMarker={openCheckpoint}
					/>
				</div>

				<!-- The charts tab stays mounted when hidden (its live updates keep cached tiles
		     current); the others mount only while shown. -->
				{#if tab === 'system'}<div
						role="tabpanel"
						id="panel-system"
						aria-labelledby="tab-system"
					>
						<ChartsPanel
							{project}
							prefix="system/"
							series={chartSeries}
							running={running ? [r.id] : []}
							bind:settings={systemSettings}
							bind:metricFilter={systemFilter}
							bind:view={systemView}
							bind:overrides={systemOverrides}
							renames={(id) => (id === run.data?.id ? run.data : undefined)}
							summaryOf={() => summary}
							onRename={canEdit ? startRename : undefined}
							empty={{
								icon: Cpu,
								title: running ? 'No system metrics yet' : 'No system metrics',
								text: running
									? 'CPU, memory, disk, network and GPU usage are sampled every 5 seconds while the run is going; the first ones show up shortly.'
									: 'CPU, memory, disk, network and GPU usage are sampled every 5 seconds while a run is going. This one has none: it ran with `system_metrics=False` (or `LOSSCAPE_SYSTEM_METRICS=0`), or ended before the first sample.'
							}}
						/>
					</div>{/if}

				{#if tab === 'logs'}<div role="tabpanel" id="panel-logs" aria-labelledby="tab-logs">
						<ConsoleLog
							{project}
							run={r.id}
							{running}
							capture={r.environment.console}
						/>
					</div>{/if}

				{#if tab === 'model'}<div
						role="tabpanel"
						id="panel-model"
						aria-labelledby="tab-model"
					>
						<ModelInfo {project} run={r.id} {running} />
					</div>{/if}
				{#if tab === 'checkpoints'}<div
						role="tabpanel"
						id="panel-checkpoints"
						aria-labelledby="tab-checkpoints"
					>
						{#if canReadCheckpoints}
							<RunCheckpoints
								{project}
								run={r.id}
								name={r.name}
								{running}
								{canEdit}
								{favorites}
								metrics={checkpointMetrics}
								retention={projectInfo.data?.checkpoint_retention ?? null}
								bind:selected={selectedCheckpoint}
								count={r.checkpoints}
								onChanged={() => {
									run.refresh();
									checkpointsChanged++;
								}}
							>
								{#snippet chart(metric, selected, select)}
									<ChartsPanel
										{project}
										series={chartSeries}
										running={running ? [r.id] : []}
										bind:settings={checkpointSettings}
										bind:view={checkpointView}
										only={metric}
										renames={(id) =>
											id === run.data?.id ? run.data : undefined}
										summaryOf={() => summary}
										markers={checkpointMarkers}
										selectedMarker={selected}
										onMarker={select}
									/>
								{/snippet}
							</RunCheckpoints>
						{:else}
							<EmptyCard icon={Lock} title="Checkpoints aren't part of your role">
								{#snippet description()}
									As a guest of {project}, you read its runs and charts, not its
									checkpoints. Its owner can make you a viewer (project settings,
									Members).
								{/snippet}
							</EmptyCard>
						{/if}
					</div>{/if}
				{#if tab === 'config'}<div
						role="tabpanel"
						id="panel-config"
						aria-labelledby="tab-config"
					>
						<RunConfig
							{project}
							name={r.name}
							config={r.config}
							bind:view={configView}
						/>
					</div>{/if}

				{#if tab === 'environment'}<div
						role="tabpanel"
						id="panel-environment"
						aria-labelledby="tab-environment"
					>
						<div class="sections-grid">
							{#if Object.keys(r.renames).length}
								<section class="section">
									<header class="section-head">
										<h2 class="section-title">Renamed metrics</h2>
										<div class="section-description">
											Shown under a new name in this run only; the logged data
											keeps its name.
										</div>
									</header>
									<div>
										<ul class="grid gap-1 font-mono text-sm">
											{#each Object.entries(r.renames) as [from, to] (from)}
												<li class="flex items-center gap-2">
													<span class="truncate text-muted-foreground"
														>{from}</span
													>
													<span
														aria-hidden="true"
														class="text-muted-foreground">→</span
													>
													<span class="truncate">{to}</span>
													{#if renameScale(from) !== 1}<span
															class="shrink-0 text-xs text-muted-foreground"
															>× {renameScale(from)}</span
														>{/if}
													{#if canEdit}
														<span class="ml-auto flex shrink-0 gap-1">
															<Button
																variant="ghost"
																size="sm"
																class="h-7"
																onclick={() => startRename(to)}
																>Edit</Button
															>
															<Button
																variant="ghost"
																size="icon"
																class="size-7 text-muted-foreground"
																onclick={() => removeRename(from)}
																title={`Show ${from} under its logged name again`}
																aria-label={`Undo rename of ${from}`}
															>
																<X />
															</Button>
														</span>
													{/if}
												</li>
											{/each}
										</ul>
									</div>
								</section>
							{/if}
							<section class="section">
								<header class="section-head">
									<h2 class="section-title">Run</h2>
								</header>
								<div>
									<KeyValueList
										mono={false}
										rows={[
											['Run id', r.id],
											['Created', dateTime(r.created_at_ms)],
											[
												'Finished',
												r.finished_at_ms ? dateTime(r.finished_at_ms) : null
											],
											['Exit code', r.exit_code],
											['Group', r.group_name],
											[
												'Aliases',
												r.aliases.map((a) => `@${a}`).join(', ') || null
											],
											['Notes', r.notes]
										]}
									/>
								</div>
							</section>
							<RunEnvironmentCards run={r.id} env={r.environment} />
						</div>
					</div>{/if}
			</div>
			<aside
				class="min-w-0 lg:sticky lg:top-16 lg:max-h-[calc(100dvh-5rem)] lg:self-start lg:overflow-y-auto lg:border-l lg:pl-6"
				aria-label="About this run"
			>
				{@render rail(r)}
			</aside>
		</div>
	</div>
{/if}

{#snippet railPart(label: string, body: Snippet)}
	<section class="border-t py-4 first:border-t-0 first:pt-0">
		<h2 class="mb-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">
			{label}
		</h2>
		{@render body()}
	</section>
{/snippet}

{#snippet facts(rows: [string, string | number | null | undefined, string?][])}
	<dl class="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
		{#each rows.filter(([, v]) => v !== null && v !== undefined && v !== '') as [k, v, title] (k)}
			<dt class="text-muted-foreground">{k}</dt>
			<dd class="min-w-0 truncate text-right tabular-nums" {title}>{v}</dd>
		{/each}
	</dl>
{/snippet}

{#snippet rail(r: RunDetail)}
	{@const env = r.environment}
	{@const gpus = env.gpu?.devices ?? []}
	{#if headlines.length}
		{#snippet results()}
			<dl class="grid gap-2.5">
				{#each headlines as { key, value } (key)}
					<div class="grid min-w-0">
						<dt class="truncate text-xs text-muted-foreground" title={key}>
							<!-- eslint-disable svelte/no-navigation-without-resolve -- metricHref resolves it -->
							<a class="hover:underline" href={metricHref(project, key)}>
								<!-- eslint-enable svelte/no-navigation-without-resolve -->
								{currentRegistry().describe(key).label || key}
							</a>
						</dt>
						<dd class="truncate text-xl font-semibold tabular-nums">
							{formatMetric(key, value)}
						</dd>
					</div>
				{/each}
			</dl>
		{/snippet}
		{@render railPart('Results', results)}
	{/if}
	{#snippet labels()}
		<div class="flex flex-wrap items-center gap-1.5 text-sm">
			{#each new Set(r.tags) as tag (tag)}
				<TagChip
					name={tag}
					onclick={() => openTag(tag)}
					onremove={canEdit ? () => removeTag(tag) : undefined}
				/>
			{/each}
			{#if canEdit}
				<TagsMenu {project} runs={[r]} onChanged={() => run.refresh()}>
					{#snippet trigger(props)}
						<Button
							{...props}
							variant="ghost"
							size="sm"
							class="h-7 text-muted-foreground"
							title="Add or remove tags"
							aria-label="Edit tags"
						>
							<Tag />{#if !r.tags.length}Add tag{/if}
						</Button>
					{/snippet}
				</TagsMenu>
			{/if}
			{#each r.aliases as alias (alias)}
				<span
					class="inline-flex items-center gap-0.5 rounded-md bg-secondary py-0.5 pr-0.5 pl-1.5 font-mono text-xs text-secondary-foreground"
				>
					@{alias}
					{#if canEdit}
						<button
							class="rounded-sm p-0.5 text-muted-foreground hover:bg-background hover:text-foreground"
							onclick={() => removeAlias(alias)}
							title={`Remove @${alias}`}
							aria-label={`Remove alias ${alias}`}
						>
							<X class="size-3" />
						</button>
					{/if}
				</span>
			{/each}
			{#if !canEdit}
				<!-- Aliases are set by editors and owners. -->
			{:else if addingAlias}
				<form class="flex items-center gap-1" onsubmit={addAlias}>
					<Input
						class="h-7 w-40 font-mono text-xs"
						placeholder="best"
						aria-label="New alias"
						autocomplete="off"
						bind:value={() => newAlias, (v) => (newAlias = v.replace(/\s/g, '-'))}
						title="Letters, digits, '.', '_' and '-' (a space becomes '-')"
						onkeydown={(e) => e.key === 'Escape' && (addingAlias = false)}
					/>
					<Button type="submit" size="sm" class="h-7" disabled={!newAlias.trim()}
						>Set</Button
					>
					<Button
						variant="ghost"
						size="sm"
						class="h-7"
						onclick={() => (addingAlias = false)}
					>
						Cancel
					</Button>
				</form>
			{:else}
				<Button
					variant="ghost"
					size="sm"
					class="h-7 text-muted-foreground"
					onclick={() => (addingAlias = true)}
					title="An alias names one run of the project, e.g. @best. Setting it here moves it from another run."
					aria-label="Add alias"
				>
					{#if r.aliases.length}<Plus />{:else}<AtSign /> Add alias{/if}
				</Button>
			{/if}
		</div>
	{/snippet}
	{@render railPart('Tags and aliases', labels)}
	{#snippet runFacts()}
		{@render facts([
			['Started', dateTime(r.created_at_ms)],
			[
				running ? 'Last seen' : 'Ended',
				r.finished_at_ms ? dateTime(r.finished_at_ms) : dateTime(r.heartbeat_at_ms)
			],
			['Steps', r.last_step === null ? null : (r.last_step + 1).toLocaleString('en')],
			['Exit code', r.exit_code],
			['Group', r.group_name],
			['Checkpoints', r.checkpoints || null]
		])}
	{/snippet}
	{@render railPart('Run', runFacts)}
	{#snippet machine()}
		{@render facts([
			['Host', env.hostname],
			[
				'GPUs',
				gpus.length
					? `${gpus.length} × ${(gpus[0].name ?? 'GPU').replace(/^NVIDIA /, '')}`
					: null,
				gpus.map((g) => g.name).join(', ')
			],
			['Python', env.python_version],
			['SDK', env.sdk_version]
		])}
	{/snippet}
	{@render railPart('Machine', machine)}
	{#if env.git?.commit}
		{#snippet code()}
			{@render facts([
				['Branch', env.git_branch],
				[
					'Commit',
					`${env.git?.commit?.slice(0, 10)}${env.git?.dirty ? ' (changed)' : ''}`,
					env.git?.commit
				],
				[
					'Repository',
					env.git?.remote?.replace(/^.*[:/]([^/]+\/[^/]+?)(\.git)?$/, '$1'),
					env.git?.remote
				]
			])}
		{/snippet}
		{@render railPart('Code', code)}
	{/if}
	{#if r.notes}
		{#snippet notes()}
			<p class="text-sm whitespace-pre-line">{r.notes}</p>
		{/snippet}
		{@render railPart('Notes', notes)}
	{/if}
	<button
		class="mt-1 text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
		onclick={() => (tab = 'environment')}
	>
		All of its environment →
	</button>
{/snippet}

{#if renaming}
	<Dialog.Root open onOpenChange={(open) => !open && (renaming = null)}>
		<Dialog.Content class="sm:max-w-md">
			<form class="grid gap-4" onsubmit={saveRename}>
				<Dialog.Header>
					<Dialog.Title>Rename a metric in this run</Dialog.Title>
					<Dialog.Description>
						<span class="font-mono">{renaming.from}</span> is shown under the new name in
						this run: on charts, beside other runs' metric of that name, and in tables and
						filters. The logged data keeps its name.
					</Dialog.Description>
				</Dialog.Header>
				<div class="grid grid-cols-[1fr_6rem] gap-2">
					<Input
						class="font-mono"
						aria-label="New name"
						autocomplete="off"
						bind:value={renaming.to}
					/>
					<Input
						aria-label="Times"
						placeholder="× 1"
						title="Shown values are the logged ones times this (0.01 for a percent shown as 0-1)"
						aria-invalid={renaming.scale.trim() !== '' &&
							!(
								Number(renaming.scale) > 0 &&
								Number.isFinite(Number(renaming.scale))
							)}
						bind:value={renaming.scale}
					/>
				</div>
				<Dialog.Footer>
					<Button variant="outline" type="button" onclick={() => (renaming = null)}
						>Cancel</Button
					>
					<Button
						type="submit"
						disabled={!renaming.to.trim() ||
							(renaming.scale.trim() !== '' &&
								!(
									Number(renaming.scale) > 0 &&
									Number.isFinite(Number(renaming.scale))
								))}>Rename</Button
					>
				</Dialog.Footer>
			</form>
		</Dialog.Content>
	</Dialog.Root>
{/if}
