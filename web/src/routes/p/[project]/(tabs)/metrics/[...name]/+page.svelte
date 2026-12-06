<script lang="ts">
	import Eye from '@lucide/svelte/icons/eye';
	import Plus from '@lucide/svelte/icons/plus';
	import EyeOff from '@lucide/svelte/icons/eye-off';
	import Star from '@lucide/svelte/icons/star';
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import Undo2 from '@lucide/svelte/icons/undo-2';
	import { toast } from 'svelte-sonner';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';

	import { apiJson, apiSend } from '#lib/api/client.js';
	import type { ProjectInfo, RunSummary } from '#lib/api/types.js';
	import { type ChartSeries, type ChartSettings } from '#lib/charts/settings.js';
	import ChartsPanel from '#lib/components/app/ChartsPanel.svelte';
	import ComputedDefinition from '#lib/components/app/ComputedDefinition.svelte';
	import FamilyEditor from '#lib/components/app/FamilyEditor.svelte';
	import MetricSettings from '#lib/components/app/MetricSettings.svelte';
	import { familyMembers } from '#lib/metrics/family.js';
	import RenameMetricDialog from '#lib/components/app/RenameMetricDialog.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { withMetrics } from '#lib/metrics/apply.js';
	import { match } from '#lib/metrics/pattern.js';
	import { projectMetrics } from '#lib/metrics/store.svelte.js';
	import { withToast } from '#lib/notify.js';
	import { poll } from '#lib/poll.svelte.js';
	import { RunList } from '#lib/runs/list.svelte.js';
	import { metricHref as metricHrefIn } from '#lib/metrics/href.js';
	import { own as ownValue } from '#lib/group.js';
	import { chartsParams, readCharts, syncUrl } from '#lib/url-state.svelte.js';

	/** Runs charted in the preview. */
	const PREVIEW_RUNS = 5;

	const project = $derived(page.params.project ?? '');
	/** A metric, or a group's pattern (`val/*`). */
	const name = $derived(page.params.name ?? '');
	const group = $derived(name.endsWith('/*'));
	/** A family: one of the project's (or built in), or a pattern that could be one. */
	const familyDef = $derived(projectMetrics.registry.family(name));
	const isFamily = $derived(!group && (!!familyDef || /\{\w+\}/.test(name)));
	const prefix = $derived(group ? name.slice(0, -1) : '');
	const projectPath = $derived(`/projects/${encodeURIComponent(project)}`);
	const listHref = $derived(resolve('/p/[project]/(tabs)/metrics', { project }));

	const info = poll(() => apiJson<ProjectInfo>(projectPath));
	const canEdit = $derived(info.data?.role === 'owner' || info.data?.role === 'editor');

	const registry = $derived(projectMetrics.registry);
	const own = $derived(projectMetrics.own(name));
	const computed = $derived(own?.kind === 'formula');
	const meta = $derived(registry.describe(name));
	const inherited = $derived(registry.inherited(name));

	// ---- Runs: who logged it, renamed it, or shows another metric as it ----
	let list = $state<RunList | null>(null);
	$effect(() => {
		const l = new RunList(projectPath, false, () => 30_000);
		list = l;
		l.start();
		return () => l.stop();
	});
	const runs = $derived(list?.runs ?? []);
	const runById = $derived(new Map(runs.map((r) => [r.id, r])));
	/** System metrics aren't part of summaries: any run may have them. */
	const isSystem = $derived(name.startsWith('system/'));
	/** Runs that have it, as shown (renames and formulas applied), newest first. */
	const shownIn = $derived(
		runs
			.map((r) => withMetrics(r, registry))
			.filter((r) =>
				isFamily
					? members.some((m) => ownValue(r.summary, m) !== undefined)
					: isSystem || ownValue(r.summary, name) !== undefined
			)
			.sort((a, b) => b.created_at_ms - a.created_at_ms)
	);
	/** Runs that logged it but show it under another name. */
	const renamedAway = $derived(runs.filter((r) => ownValue(r.renames, name) !== undefined));
	/** Runs that show another logged metric as this one. */
	const renamedHere = $derived(
		runs.flatMap((r) =>
			Object.entries(r.renames)
				.filter(([, to]) => to === name)
				.map(([from]) => ({ run: r, from }))
		)
	);
	const families = $derived(registry.families.filter((d) => match(d.name, name)));

	// ---- Preview: the latest runs that have it ----
	const series = $derived<ChartSeries[]>(
		shownIn.slice(0, PREVIEW_RUNS).map((r, i) => ({
			id: r.id,
			name: r.name,
			color: `var(--chart-${(i % 8) + 1})`,
			runs: [{ id: r.id, startMs: r.start_ms }]
		}))
	);
	const chartsStart = readCharts();
	let settings = $state<ChartSettings>(chartsStart.settings);
	let metricFilter = $state(chartsStart.filter);
	let view = $state<[number, number] | null>(chartsStart.view);
	let overrides = $state(chartsStart.overrides);
	syncUrl(() => chartsParams({ settings, filter: metricFilter, view, overrides }));

	// ---- A group: its metrics ----
	let keys = $state<string[]>([]);
	$effect(() => {
		apiJson<string[]>(`${projectPath}/metric-keys`).then(
			(k) => (keys = k),
			() => (keys = [])
		);
	});
	const members = $derived(
		group
			? keys.filter((k) => k.startsWith(prefix))
			: isFamily
				? familyMembers(familyDef ?? { name, kind: 'family', spec: {} }, keys)
				: []
	);

	// ---- Actions ----
	let renaming = $state(false);
	const runHref = (r: RunSummary) =>
		resolve('/p/[project]/r/[run]', { project, run: r.id.replaceAll('-', '') });
	const metricHref = (metric: string) => metricHrefIn(project, metric);
	// eslint-disable-next-line svelte/no-navigation-without-resolve -- metricHrefIn resolves it
	const showRenamed = (to: string) => goto(metricHref(to), { replaceState: true });

	function toggle(field: 'important' | 'hidden') {
		const on = meta[field];
		projectMetrics.patch(name, { [field]: on ? (inherited[field] ? false : undefined) : true });
	}

	async function undoRename(run: RunSummary, from: string) {
		await withToast(
			() =>
				apiSend('POST', `${projectPath}/runs/metric-renames`, {
					runs: [run.id],
					from,
					to: null
				}),
			{
				done: `${from} has its logged name again`,
				detail: `In ${run.name}.`,
				failed: `Couldn't undo the rename in ${run.name}`
			}
		);
		list?.refresh();
	}

	function deleteComputed() {
		projectMetrics.remove(name);

		void goto(listHref);
	}

	function clearOwn() {
		if (!own) return;
		projectMetrics.replace(own, null);
		toast.success(`${name} follows ${group ? 'the defaults' : 'its group'} again`, {
			description: 'Its own settings were cleared.'
		});
	}
</script>

<div class="grid max-w-5xl gap-6">
	<div class="grid gap-2">
		<div class="flex flex-wrap items-center gap-3">
			{#if !group && (!isFamily || familyDef)}
				<button
					class={[
						'flex size-8 items-center justify-center rounded-md hover:bg-muted disabled:pointer-events-none',
						meta.important ? 'text-amber-500' : 'text-muted-foreground'
					]}
					aria-pressed={meta.important}
					aria-label={meta.important ? 'Unmark as important' : 'Mark as important'}
					title={meta.important
						? 'Important: charted first, a default column'
						: 'Mark as important'}
					disabled={!canEdit}
					onclick={() => toggle('important')}
				>
					<Star class={['size-5', meta.important && 'fill-current']} />
				</button>
			{/if}
			<h2 class="flex min-w-0 items-baseline gap-2 text-xl font-semibold">
				{#if computed}<span
						class="font-serif text-base text-primary italic"
						title="Computed">ƒ</span
					>{/if}
				<span class="truncate font-mono">{group ? prefix : name}</span>
				{#if group}<span class="text-base font-normal text-muted-foreground"
						>settings for all its metrics</span
					>{:else if isFamily}<span class="text-base font-normal text-muted-foreground"
						>a family of {members.length} metrics</span
					>{:else if meta.label}<span
						class="truncate text-base font-normal text-muted-foreground"
						>{meta.label}</span
					>{/if}
			</h2>
			<div class="ml-auto flex items-center gap-3">
				<span class="text-xs text-muted-foreground" aria-live="polite">
					{projectMetrics.status === 'waiting'
						? 'Will save when back'
						: projectMetrics.status === 'pending' || projectMetrics.status === 'saving'
							? 'Saving…'
							: projectMetrics.status === 'saved'
								? 'Saved'
								: ''}
				</span>
				<Button
					class={isFamily && !familyDef ? 'hidden' : undefined}
					variant="outline"
					size="sm"
					disabled={!canEdit}
					aria-pressed={meta.hidden}
					onclick={() => toggle('hidden')}
					title="Hidden metrics are left out of charts and default columns"
				>
					{#if meta.hidden}<EyeOff /> Hidden{:else}<Eye /> Shown{/if}
				</Button>
			</div>
		</div>
	</div>

	{#if computed}
		<!-- Above the preview, which appears as it's typed. Not clipped: suggestions reach past it. -->
		<section class="section overflow-visible">
			<header class="section-head">
				<h2 class="section-title">Definition</h2>
				{#if !canEdit}<div class="section-description">
						Only editors can change it.
					</div>{/if}
				{#if canEdit}
					<div data-slot="section-action">
						<Button variant="outline" size="sm" onclick={deleteComputed}>
							<Trash2 /> Delete
						</Button>
					</div>
				{/if}
			</header>
			<div>
				<ComputedDefinition {name} {canEdit} {keys} onRename={showRenamed} />
			</div>
		</section>
	{/if}

	{#if !group}
		<section class="section">
			<header class="section-head">
				<h2 class="section-title">Preview</h2>
				<div class="section-description">
					{#if computed && !own?.spec.expression?.trim()}Shows up here once it has a
						formula.{:else if !list?.runs}Loading runs…{:else if series.length}The {series.length}
						latest
						{series.length === 1 ? 'run' : 'runs'}{isSystem
							? ''
							: ' with it'}{#if isFamily}, in every way a family can be charted:
							choose which the run pages show in the Families card of the Metrics tab{:else};
							settings below apply here at once{/if}.{:else}No run has it yet.{/if}
				</div>
			</header>
			{#if series.length}
				<div>
					<div class="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs">
						{#each series as s (s.id)}
							<span class="inline-flex items-center gap-1.5">
								<span class="size-2.5 rounded-sm" style:background-color={s.color}
								></span>
								{s.name}
							</span>
						{/each}
					</div>
					<ChartsPanel
						{project}
						{series}
						running={series
							.filter((s) => runById.get(s.id)?.state === 'running')
							.map((s) => s.id)}
						bind:settings
						bind:metricFilter
						bind:view
						bind:overrides
						renames={(id) => runById.get(id)}
						only={isFamily ? undefined : name}
						family={isFamily ? name : undefined}
						summaryOf={(id) => shownIn.find((r) => r.id === id)?.summary}
					/>
				</div>
			{/if}
		</section>
	{/if}

	{#if isFamily}
		<section class="section overflow-visible">
			<header class="section-head">
				<h2 class="section-title">Definition</h2>
				<div class="section-description">
					{#if familyDef}What's in it, and how it's charted.{#if !canEdit}
							Only editors can change it.{/if}{:else}Found in the metric names: not a
						family yet.{/if}
				</div>
			</header>
			<div>
				{#if familyDef}
					<FamilyEditor {project} {name} {keys} {canEdit} />
				{:else if canEdit}
					<Button
						variant="outline"
						onclick={() =>
							projectMetrics.replace(null, {
								name,
								kind: 'family',
								spec: { views: ['lines'] }
							})}><Plus /> Create this family</Button
					>
				{/if}
			</div>
		</section>
	{/if}

	{#if !isFamily || familyDef}
		<section class="section">
			<header class="section-head">
				<h2 class="section-title">Settings</h2>
				<div class="section-description">
					{#if group}
						They apply to every metric under <span class="font-mono">{prefix}</span>,
						unless the metric sets its own. Auto keeps the defaults.
					{:else}
						Auto keeps what it gets from its group or the defaults (shown in brackets).
					{/if}
					{#if !canEdit}Only editors can change them.{/if}
				</div>
			</header>
			<div>
				<MetricSettings {name} {canEdit} />
			</div>
		</section>
	{/if}

	<!-- A family lists its metrics in its definition, above; one not made yet, here. -->
	{#if group || (isFamily && !familyDef)}
		<section class="section">
			<header class="section-head">
				<h2 class="section-title">{isFamily ? 'Its metrics' : `Metrics in ${prefix}`}</h2>
			</header>
			<div>
				<ul class="grid gap-1 sm:grid-cols-2 lg:grid-cols-3">
					{#each members as member (member)}
						<li>
							<!-- eslint-disable svelte/no-navigation-without-resolve -- metricHref resolves it -->
							<a class="font-mono text-sm hover:underline" href={metricHref(member)}
								>{member}</a
							>
							<!-- eslint-enable svelte/no-navigation-without-resolve -->
						</li>
					{:else}
						<li class="text-sm text-muted-foreground">None logged yet.</li>
					{/each}
				</ul>
			</div>
		</section>
	{:else}
		<section class="section">
			<header class="section-head">
				<h2 class="section-title">Runs</h2>
				<div class="section-description">
					{#if !list?.runs}Loading…{:else if isSystem}
						Sampled every 5 seconds while a run is going, unless it turned system
						metrics off.
					{:else}
						{shownIn.length.toLocaleString('en')}
						{shownIn.length === 1 ? 'run has' : 'runs have'} it{#if families.length};
							part of the family
							{#each families as f, i (f.name)}{i ? ', ' : ''}<span class="font-mono"
									>{f.name}</span
								>{/each}{/if}.
					{/if}
				</div>
				{#if canEdit && !computed}
					<div data-slot="section-action">
						<Button size="sm" variant="outline" onclick={() => (renaming = true)}>
							Rename in runs…
						</Button>
					</div>
				{/if}
			</header>
			{#if renamedAway.length || renamedHere.length}
				<div class="grid gap-4 text-sm">
					{#if renamedHere.length}
						<div>
							<p class="mb-1 font-medium">Shown as {name} in</p>
							<ul class="grid gap-1">
								{#each renamedHere as { run, from } (`${run.id}:${from}`)}
									<li class="flex items-center gap-2">
										<a class="hover:underline" href={runHref(run)}>{run.name}</a
										>
										<span
											class="truncate font-mono text-xs text-muted-foreground"
											>logged as {from}{#if (run.rename_scales[from] ?? 1) !== 1},
												× {run.rename_scales[from]}{/if}</span
										>
										{#if canEdit}
											<Button
												variant="ghost"
												size="sm"
												class="ml-auto h-7"
												onclick={() => undoRename(run, from)}
											>
												<Undo2 /> Undo
											</Button>
										{/if}
									</li>
								{/each}
							</ul>
						</div>
					{/if}
					{#if renamedAway.length}
						<div>
							<p class="mb-1 font-medium">Logged, but shown under another name, in</p>
							<ul class="grid gap-1">
								{#each renamedAway as run (run.id)}
									<li class="flex items-center gap-2">
										<a class="hover:underline" href={runHref(run)}>{run.name}</a
										>
										<span
											class="truncate font-mono text-xs text-muted-foreground"
											>as {ownValue(run.renames, name)}</span
										>
										{#if canEdit}
											<Button
												variant="ghost"
												size="sm"
												class="ml-auto h-7"
												onclick={() => undoRename(run, name)}
											>
												<Undo2 /> Undo
											</Button>
										{/if}
									</li>
								{/each}
							</ul>
						</div>
					{/if}
				</div>
			{/if}
		</section>
	{/if}

	{#if canEdit && own && !computed}
		<section class="section">
			<header class="section-head">
				<h2 class="section-title">Reset</h2>
				<div class="section-description">
					{#if group}
						Clears the settings of the group: its metrics keep only their own and the
						defaults.
					{:else}
						Clears its own settings: it follows its group and the defaults again.
					{/if}
				</div>
				<div data-slot="section-action">
					<Button variant="outline" size="sm" onclick={clearOwn}
						>Clear its settings</Button
					>
				</div>
			</header>
		</section>
	{/if}
</div>

{#if renaming}
	<RenameMetricDialog
		{project}
		from={name}
		{keys}
		onClose={() => ((renaming = false), list?.refresh())}
	/>
{/if}
