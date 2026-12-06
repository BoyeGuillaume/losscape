<script lang="ts">
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import Eye from '@lucide/svelte/icons/eye';
	import EyeOff from '@lucide/svelte/icons/eye-off';
	import Plus from '@lucide/svelte/icons/plus';
	import Search from '@lucide/svelte/icons/search';
	import Star from '@lucide/svelte/icons/star';
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import { goto } from '$app/navigation';

	import { apiJson } from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import * as ToggleGroup from '#lib/components/ui/toggle-group/index.js';
	import { detectFamilies } from '#lib/metrics/families.js';
	import { familyMembers, familyPattern } from '#lib/metrics/family.js';
	import { directionLabel, settingsLine, summaryLabel, unitLabel } from '#lib/metrics/labels.js';
	import { isPattern } from '#lib/metrics/pattern.js';
	import { BUILTIN, familyViews, type FamilyView, type Spec } from '#lib/metrics/registry.js';
	import { projectMetrics, useProjectMetrics } from '#lib/metrics/store.svelte.js';
	import { groupBy } from '#lib/group.js';
	import { metricHref } from '#lib/metrics/href.js';
	import { param, syncUrl } from '#lib/url-state.svelte.js';

	let { project, canEdit }: { project: string; canEdit: boolean } = $props();

	useProjectMetrics(() => project);
	const defs = $derived(projectMetrics.project === project ? projectMetrics.defs : []);
	const registry = $derived(projectMetrics.registry);

	let keys = $state<string[]>([]);
	let keysLoaded = $state(false);
	$effect(() => {
		apiJson<string[]>(`/projects/${encodeURIComponent(project)}/metric-keys`).then(
			(k) => {
				keys = k;
				keysLoaded = true;
			},
			() => (keys = [])
		);
	});

	// ---- Metrics: logged, computed, and described before they were logged ----
	const SHOWS = ['all', 'important', 'computed', 'hidden'] as const;
	let query = $state(param('q') ?? '');
	let show = $state<(typeof SHOWS)[number]>(SHOWS.find((v) => v === param('show')) ?? 'all');
	syncUrl(() => ({ q: query.trim() || null, show: show === 'all' ? null : show }));
	const isComputed = (name: string) => projectMetrics.own(name)?.kind === 'formula';
	const names = $derived(
		[
			...new Set([
				...keys,
				...defs.filter((d) => d.kind !== 'family' && !isPattern(d.name)).map((d) => d.name)
			])
		].sort()
	);
	const shown = $derived(
		names.filter((name) => {
			if (query.trim() && !name.toLowerCase().includes(query.trim().toLowerCase()))
				return false;
			const meta = registry.describe(name);
			if (show === 'important') return meta.important;
			if (show === 'hidden') return meta.hidden;
			if (show === 'computed') return isComputed(name);
			return true;
		})
	);
	/** Metrics by the first part of their name (`val/acc` under "val"). */
	const sections = $derived.by(() => {
		const groups = groupBy(shown, (name) =>
			name.includes('/') ? name.slice(0, name.indexOf('/')) : ''
		);
		return groups.sort(([a], [b]) =>
			a === ''
				? -1
				: b === ''
					? 1
					: a === 'system'
						? 1
						: b === 'system'
							? -1
							: a.localeCompare(b)
		);
	});
	let collapsed = $state<Record<string, boolean>>({});

	const href = (name: string) => metricHref(project, name);

	function toggle(name: string, field: 'important' | 'hidden') {
		const on = registry.describe(name)[field];
		const inherited = registry.inherited(name)[field];
		projectMetrics.patch(name, { [field]: on ? (inherited ? false : undefined) : true });
	}

	/** A group's own settings in one line. */
	function groupLine(spec: Spec | undefined): string {
		if (!spec) return '';
		const parts: string[] = [];
		if (spec.unit) parts.push(unitLabel(spec.unit));
		if (spec.direction) parts.push(directionLabel(spec.direction));
		if (spec.summary) parts.push(summaryLabel(spec.summary));
		if (spec.hidden) parts.push('hidden');
		return parts.join(' · ');
	}

	// ---- Families: the project's and built-in ones, and others found in metric names ----
	const VIEW_LABELS: Record<FamilyView, string> = {
		lines: 'lines',
		heatmap: 'heatmap',
		multiples: 'small multiples',
		against: 'against'
	};
	const families = $derived(
		registry.allFamilies
			.map((def) => ({
				def,
				builtin: !projectMetrics.own(def.name) && BUILTIN.includes(def),
				pattern: familyPattern(def),
				members: familyMembers(def, keys),
				views: familyViews(def)
			}))
			// Built-in ones (a machine's GPUs) where runs logged them.
			.filter((f) => !f.builtin || f.members.length > 0)
	);
	/** Families the names suggest, not made yet: offered to be. */
	const suggested = $derived.by(() => {
		const taken = new Set(
			registry.allFamilies.flatMap((d) => [d.name, familyPattern(d) ?? d.name])
		);
		return detectFamilies(keys).filter((f) => !taken.has(f.pattern));
	});
	function createFamily(pattern: string) {
		projectMetrics.replace(null, { name: pattern, kind: 'family', spec: { views: ['lines'] } });
	}
	/** A blank family, filled in on its page. */
	function newFamily() {
		let name = 'new-family';
		for (let i = 2; registry.family(name) || keys.includes(name); i++) name = `new-family-${i}`;
		projectMetrics.replace(null, { name, kind: 'family', spec: { views: ['lines'] } });
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- metricHref resolves it
		void goto(href(name));
	}
	function toggleFamily(name: string) {
		const own = projectMetrics.own(name);
		const def = own ?? registry.family(name);
		if (!def) return;
		const important = def.spec.important ? undefined : true;
		// A built-in family's settings become the project's.
		projectMetrics.replace(own ?? null, {
			name,
			kind: 'family',
			spec: { ...def.spec, important }
		});
	}

	// ---- New computed metric: made blank, and filled in on its page ----
	/** Added to the project rather than logged, so it can go: logged metrics come from runs. */
	const isRemovable = (name: string) => isComputed(name) || (keysLoaded && !keys.includes(name));
	const isBlank = (name: string) =>
		isComputed(name) && !projectMetrics.own(name)?.spec.expression?.trim();

	function create() {
		// One at a time: an unfinished one opens again, rather than piling up.
		let name = names.find(isBlank);
		if (!name) {
			name = 'new-metric';
			for (let i = 2; names.includes(name); i++) name = `new-metric-${i}`;
			projectMetrics.replace(null, { name, kind: 'formula', spec: { expression: '' } });
		}
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- metricHref resolves it
		void goto(href(name));
	}
</script>

<div class="grid gap-6">
	<section class="section">
		<header class="section-head">
			<h2 class="section-title">Logged and computed</h2>
			<div class="section-description">
				Logged and computed (ƒ) metrics. ★ Important ones are charted first and are default
				columns; hidden ones are left out of charts. Click a metric, or a group, to see and
				set how it shows.
			</div>
			<div data-slot="section-action">
				<span class="text-xs text-muted-foreground" aria-live="polite">
					{projectMetrics.status === 'waiting'
						? 'Will save when back'
						: projectMetrics.status === 'pending' || projectMetrics.status === 'saving'
							? 'Saving…'
							: projectMetrics.status === 'saved'
								? 'Saved'
								: ''}
				</span>
				{#if canEdit}
					<Button size="sm" variant="outline" onclick={create}>
						<Plus /> Computed metric
					</Button>
				{/if}
			</div>
		</header>
		<div class="grid gap-3">
			<div class="flex flex-wrap items-center gap-2">
				<div class="relative w-full sm:w-72">
					<Search
						class="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
					/>
					<Input
						class="h-8 pl-8"
						placeholder="Find a metric"
						aria-label="Find a metric"
						bind:value={query}
					/>
				</div>
				<ToggleGroup.Root
					type="single"
					variant="outline"
					size="sm"
					value={show}
					onValueChange={(v) => v && (show = v as typeof show)}
					aria-label="Show"
				>
					<ToggleGroup.Item value="all">All</ToggleGroup.Item>
					<ToggleGroup.Item value="important">Important</ToggleGroup.Item>
					<ToggleGroup.Item value="computed">Computed</ToggleGroup.Item>
					<ToggleGroup.Item value="hidden">Hidden</ToggleGroup.Item>
				</ToggleGroup.Root>
				<span class="text-sm text-muted-foreground tabular-nums">
					{shown.length} of {names.length}
				</span>
			</div>

			<div class="overflow-hidden border-y" role="list" aria-label="Metrics">
				{#each sections as [section, sectionNames] (section)}
					{@const open = !collapsed[`section:${section}`] || !!query.trim()}
					{#if section}
						<div
							class="flex items-center gap-2 border-b bg-muted/40 px-3 py-2"
							role="listitem"
						>
							<button
								class="rounded-sm text-muted-foreground hover:text-foreground"
								onclick={() => (collapsed[`section:${section}`] = open)}
								aria-expanded={open}
								aria-label={`${open ? 'Collapse' : 'Expand'} ${section}/`}
							>
								<ChevronRight
									class={['size-4 transition-transform', open && 'rotate-90']}
								/>
							</button>
							<!-- eslint-disable svelte/no-navigation-without-resolve -- metricHref resolves it -->
							<a
								class="font-mono text-sm font-medium hover:underline"
								href={href(`${section}/*`)}
								title={`Settings for every metric under ${section}/`}>{section}/</a
							>
							<!-- eslint-enable svelte/no-navigation-without-resolve -->
							<span class="text-xs text-muted-foreground tabular-nums"
								>{sectionNames.length}</span
							>
							<span class="ml-auto truncate text-xs text-muted-foreground">
								{groupLine(projectMetrics.own(`${section}/*`)?.spec)}
							</span>
						</div>
					{/if}
					{#if open}
						{#each sectionNames as name (name)}
							{@const meta = registry.describe(name)}
							<div
								class={[
									'relative flex items-center gap-2 border-b py-1.5 pr-3 last:border-b-0 hover:bg-muted/40',
									section ? 'pl-9' : 'pl-3',
									meta.hidden && 'text-muted-foreground'
								]}
								role="listitem"
							>
								<button
									class={[
										'relative z-10 flex size-6 shrink-0 items-center justify-center rounded-md hover:bg-muted disabled:pointer-events-none',
										meta.important
											? 'text-amber-500'
											: 'text-muted-foreground/40'
									]}
									aria-pressed={meta.important}
									aria-label={`${meta.important ? 'Unmark' : 'Mark'} ${name} as important`}
									disabled={!canEdit}
									onclick={() => toggle(name, 'important')}
								>
									<Star class={['size-4', meta.important && 'fill-current']} />
								</button>
								<!-- eslint-disable svelte/no-navigation-without-resolve -- metricHref resolves it -->
								<a
									class="flex min-w-0 items-baseline gap-1.5 font-mono text-sm after:absolute after:inset-0"
									href={href(name)}
								>
									<!-- eslint-enable svelte/no-navigation-without-resolve -->
									{#if isComputed(name)}<span
											class="font-serif text-xs text-primary italic"
											title="Computed">ƒ</span
										>{/if}
									<span class="truncate">{name}</span>
								</a>
								{#if meta.label}
									<span class="truncate text-sm text-muted-foreground"
										>{meta.label}</span
									>
								{/if}
								{#if isBlank(name)}
									<span class="text-sm text-muted-foreground">No formula yet</span
									>
								{/if}
								<span class="ml-auto shrink-0 text-xs text-muted-foreground">
									{settingsLine(meta)}
								</span>
								{#if canEdit && isRemovable(name)}
									<button
										class="relative z-10 flex size-6 shrink-0 items-center justify-center rounded-md text-muted-foreground/60 hover:bg-muted hover:text-destructive"
										aria-label={`Remove ${name}`}
										title="Remove: logged data is unchanged"
										onclick={() => projectMetrics.remove(name)}
									>
										<Trash2 class="size-4" />
									</button>
								{/if}
								<button
									class={[
										'relative z-10 flex size-6 shrink-0 items-center justify-center rounded-md hover:bg-muted disabled:pointer-events-none',
										meta.hidden ? 'text-foreground' : 'text-muted-foreground/40'
									]}
									aria-pressed={meta.hidden}
									aria-label={`${meta.hidden ? 'Show' : 'Hide'} ${name}`}
									title={meta.hidden
										? 'Hidden from charts and default columns'
										: 'Shown'}
									disabled={!canEdit}
									onclick={() => toggle(name, 'hidden')}
								>
									{#if meta.hidden}<EyeOff class="size-4" />{:else}<Eye
											class="size-4"
										/>{/if}
								</button>
							</div>
						{/each}
					{/if}
				{:else}
					<p class="px-3 py-4 text-sm text-muted-foreground">
						{names.length ? 'No metric matches.' : 'No metrics logged yet.'}
					</p>
				{/each}
			</div>
		</div>
	</section>

	<section class="section">
		<header class="section-head">
			<h2 class="section-title">Families</h2>
			<div class="section-description">
				Metrics charted together: those differing in one part of their name (a pattern,
				<span class="font-mono">layers/{'{i}'}/grad_norm</span>) or picked one by one. As
				lines, a heatmap, small multiples or against what varies; their settings (unit,
				importance…) pass to their metrics. Click one to set it up.
			</div>
			{#if canEdit}
				<div data-slot="section-action">
					<Button size="sm" variant="outline" onclick={newFamily}>
						<Plus /> Family
					</Button>
				</div>
			{/if}
		</header>
		<div class="grid gap-4">
			{#if families.length}
				<ul class="divide-y border-y" aria-label="Families">
					{#each families as f (f.def.name)}
						<li class="flex items-center gap-3 px-3 py-2">
							<button
								class={[
									'flex size-6 shrink-0 items-center justify-center rounded-md hover:bg-muted disabled:pointer-events-none',
									f.def.spec.important
										? 'text-amber-500'
										: 'text-muted-foreground'
								]}
								aria-pressed={!!f.def.spec.important}
								aria-label={f.def.spec.important
									? 'Unmark as important'
									: 'Mark as important'}
								disabled={!canEdit}
								onclick={() => toggleFamily(f.def.name)}
							>
								<Star class={['size-4', f.def.spec.important && 'fill-current']} />
							</button>
							<!-- eslint-disable svelte/no-navigation-without-resolve -- metricHref resolves it -->
							<a class="font-mono text-sm hover:underline" href={href(f.def.name)}
								>{f.def.spec.label || f.def.name}</a
							>
							<!-- eslint-enable svelte/no-navigation-without-resolve -->
							<span class="min-w-0 flex-1 truncate text-xs text-muted-foreground">
								{f.pattern && f.pattern !== f.def.name
									? `${f.pattern} · `
									: !f.pattern
										? 'picked metrics · '
										: ''}{f.members.length}
								{f.members.length === 1 ? 'metric' : 'metrics'}{f.builtin
									? ' · built in'
									: ''}
							</span>
							<span class="shrink-0 text-xs text-muted-foreground">
								{f.views.length
									? f.views.map((v) => VIEW_LABELS[v]).join(', ')
									: 'not charted together'}
							</span>
							{#if canEdit && projectMetrics.own(f.def.name) && !BUILTIN.some((d) => d.name === f.def.name)}
								<button
									class="flex size-6 shrink-0 items-center justify-center rounded-md text-muted-foreground/60 hover:bg-muted hover:text-destructive"
									aria-label={`Delete the family ${f.def.name}`}
									title="Delete: its metrics stay, each with its own chart"
									onclick={() => projectMetrics.remove(f.def.name)}
								>
									<Trash2 class="size-4" />
								</button>
							{/if}
						</li>
					{/each}
				</ul>
			{/if}
			{#if suggested.length}
				<div class="grid gap-2">
					<p class="text-xs font-medium text-muted-foreground">
						Found in the metric names
					</p>
					<ul class="divide-y border-y" aria-label="Families found in the metric names">
						{#each suggested as f (f.pattern)}
							<li class="flex items-center gap-3 px-3 py-2">
								<span class="font-mono text-sm">{f.pattern}</span>
								<span class="min-w-0 flex-1 truncate text-xs text-muted-foreground">
									{f.members.length} metrics: {f.members.join(', ')}
								</span>
								{#if canEdit}
									<Button
										size="sm"
										variant="outline"
										class="h-7"
										onclick={() => createFamily(f.pattern)}>Create</Button
									>
								{/if}
							</li>
						{/each}
					</ul>
				</div>
			{:else if !families.length}
				<p class="text-sm text-muted-foreground">
					None yet: make one, or log metrics named alike but for a number (<span
						class="font-mono">val/pck-4</span
					>, <span class="font-mono">val/pck-8</span>…) to have them offered here.
				</p>
			{/if}
		</div>
	</section>
</div>
