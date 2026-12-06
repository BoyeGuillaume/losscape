<!-- A family's definition, on its page: its name, its metrics (a pattern, or picked one by one,
     each with the label it has in the charts), and how it's charted. Its settings (unit,
     importance…) are the page's usual ones: they pass to its metrics. -->
<script lang="ts">
	import ArrowDown from '@lucide/svelte/icons/arrow-down';
	import ArrowUp from '@lucide/svelte/icons/arrow-up';
	import Plus from '@lucide/svelte/icons/plus';
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import X from '@lucide/svelte/icons/x';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';

	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import * as ToggleGroup from '#lib/components/ui/toggle-group/index.js';
	import { familyProblem } from '#lib/metrics/families.js';
	import { familyMembers, familyParam, familyPattern, memberLabel } from '#lib/metrics/family.js';
	import { metricHref } from '#lib/metrics/href.js';
	import { match } from '#lib/metrics/pattern.js';
	import {
		BUILTIN,
		FAMILY_VIEWS,
		familyViews,
		type FamilyView,
		type MetricDef,
		type Spec
	} from '#lib/metrics/registry.js';
	import { projectMetrics } from '#lib/metrics/store.svelte.js';
	import Eye from '@lucide/svelte/icons/eye';
	import EyeOff from '@lucide/svelte/icons/eye-off';
	import UnitPicker from './UnitPicker.svelte';

	let {
		project,
		name,
		keys,
		canEdit
	}: {
		project: string;
		name: string;
		/** Every metric of the project. */
		keys: string[];
		canEdit: boolean;
	} = $props();

	const registry = $derived(projectMetrics.registry);
	const def = $derived(registry.family(name)!);
	const own = $derived(projectMetrics.own(name));
	const builtin = $derived(BUILTIN.find((d) => d.kind === 'family' && d.name === name));
	const pattern = $derived(familyPattern(def));
	const picked = $derived(!!def.spec.members);
	/** Its metrics, those hidden from its charts included. */
	const members = $derived(familyMembers(def, keys, true));
	const hidden = $derived(new Set(def.spec.hiddenMembers ?? []));
	function toggleHidden(key: string) {
		const next = hidden.has(key) ? [...hidden].filter((k) => k !== key) : [...hidden, key];
		update({ hiddenMembers: next.length ? next : undefined });
	}

	/** Changes the definition: the project's own, made from the built-in one if need be. */
	function update(change: Partial<Spec>, newName = name) {
		const spec: Spec = { ...def.spec, ...change };
		for (const [k, v] of Object.entries(spec)) {
			if (v === undefined) delete spec[k as keyof Spec];
		}
		const next: MetricDef = { name: newName, kind: 'family', spec };
		projectMetrics.replace(own ?? null, next);
	}

	// ---- Name ----
	/** What's typed: the name again whenever it changes. */
	let renaming = $derived(name);
	const nameProblem = $derived.by(() => {
		const n = renaming.trim();
		if (n === name) return null;
		if (!n) return 'A name is needed.';
		if (registry.family(n) || projectMetrics.own(n)) return 'Another metric setting has it.';
		if (keys.includes(n)) return 'A logged metric has it.';
		return null;
	});
	function rename() {
		const n = renaming.trim();
		if (n === name || nameProblem) return;
		// A pattern named family keeps its pattern under its new name.
		update(pattern && !def.spec.pattern ? { pattern } : {}, n);
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- metricHref resolves it
		void goto(metricHref(project, n), { replaceState: true });
	}

	// ---- Its metrics: a pattern ----
	let typed = $derived(pattern ?? def.spec.pattern ?? '');
	const typedMembers = $derived(typed.trim() ? keys.filter((k) => match(typed.trim(), k)) : []);
	const typedProblem = $derived(typed.trim() ? familyProblem(typed.trim(), typedMembers) : null);
	function setPattern() {
		const p = typed.trim();
		if (p === (pattern ?? '')) return;
		// Saved with no metric yet (runs may log them later), not malformed.
		const problem = p ? familyProblem(p, typedMembers) : null;
		if (problem && !problem.startsWith('It needs')) return;
		update({ pattern: p, members: undefined });
	}

	// ---- Its metrics: picked one by one ----
	let search = $state('');
	const choices = $derived(
		search.trim()
			? keys
					.filter(
						(k) =>
							!def.spec.members?.includes(k) &&
							k.toLowerCase().includes(search.trim().toLowerCase())
					)
					.slice(0, 8)
			: []
	);
	function add(key: string) {
		update({ members: [...(def.spec.members ?? []), key], pattern: undefined });
		search = '';
	}
	function removeMember(key: string) {
		const labels = { ...def.spec.memberLabels };
		delete labels[key];
		update({
			members: def.spec.members!.filter((m) => m !== key),
			memberLabels: Object.keys(labels).length ? labels : undefined
		});
	}
	function move(key: string, by: number) {
		const list = [...def.spec.members!];
		const at = list.indexOf(key);
		const to = Math.max(0, Math.min(list.length - 1, at + by));
		list.splice(to, 0, ...list.splice(at, 1));
		update({ members: list });
	}
	function setLabel(key: string, label: string) {
		const labels = { ...def.spec.memberLabels };
		if (label.trim() && label.trim() !== key) labels[key] = label.trim();
		else delete labels[key];
		update({ memberLabels: Object.keys(labels).length ? labels : undefined });
	}
	/** From a pattern to its metrics as they are now, to add or drop some by hand. */
	function freeze() {
		const labels = Object.fromEntries(members.map((m) => [m, memberLabel(def, m)]));
		update({ members, memberLabels: labels, pattern: undefined });
	}

	// ---- Views ----
	const VIEWS: Record<FamilyView, { label: string; title: string }> = {
		lines: {
			label: 'Lines',
			title: 'One chart over the steps, a line per metric (per run for several)'
		},
		heatmap: {
			label: 'Heatmap',
			title: 'A row per metric, its steps across, its value as a colour'
		},
		multiples: {
			label: 'Small multiples',
			title: 'A small chart per metric, every run in each'
		},
		against: {
			label: 'Against',
			title: "Each run's value against what varies across its metrics"
		}
	};
	const views = $derived(familyViews(def));
	function setViews(next: FamilyView[]) {
		update({ views: FAMILY_VIEWS.filter((v) => next.includes(v)), charts: undefined });
	}

	function remove() {
		if (!own) return;
		projectMetrics.remove(name);
		if (!builtin) void goto(resolve('/p/[project]/(tabs)/metrics', { project }));
	}
</script>

{#snippet eye(key: string)}
	<Button
		variant="ghost"
		size="icon-sm"
		aria-pressed={hidden.has(key)}
		aria-label={hidden.has(key) ? `Show ${key} in its charts` : `Hide ${key} from its charts`}
		title={hidden.has(key) ? 'Hidden from the family’s charts' : 'In the family’s charts'}
		disabled={!canEdit}
		onclick={() => toggleHidden(key)}
		>{#if hidden.has(key)}<EyeOff />{:else}<Eye />{/if}</Button
	>
{/snippet}

<div class="grid gap-6">
	<div class="grid gap-1.5">
		<label class="text-sm font-medium" for="family-name">Name</label>
		<div class="flex gap-2">
			<Input
				id="family-name"
				class="max-w-md font-mono"
				bind:value={renaming}
				disabled={!canEdit}
				onkeydown={(e) => e.key === 'Enter' && rename()}
			/>
			{#if renaming.trim() !== name}
				<Button variant="outline" disabled={!!nameProblem} onclick={rename}>Rename</Button>
			{/if}
		</div>
		<p class={['text-xs', nameProblem ? 'text-destructive' : 'text-muted-foreground']}>
			{nameProblem ??
				'Its charts are titled by it, or by its display name in the settings below.'}
		</p>
	</div>

	<div class="grid gap-2">
		<div class="flex flex-wrap items-center gap-3">
			<p class="text-sm font-medium">Its metrics</p>
			<ToggleGroup.Root
				type="single"
				variant="outline"
				size="sm"
				value={picked ? 'picked' : 'pattern'}
				onValueChange={(v) => {
					if (v === 'picked' && !picked) freeze();
					if (v === 'pattern' && picked)
						update({
							members: undefined,
							memberLabels: undefined,
							pattern: typed.trim()
						});
				}}
				disabled={!canEdit}
				aria-label="Its metrics are"
			>
				<ToggleGroup.Item value="pattern">By a pattern</ToggleGroup.Item>
				<ToggleGroup.Item value="picked">Picked one by one</ToggleGroup.Item>
			</ToggleGroup.Root>
		</div>
		{#if !picked}
			<div class="flex max-w-xl gap-2">
				<Input
					class="font-mono"
					placeholder="layers/{'{i}'}/grad_norm"
					aria-label="Pattern"
					bind:value={typed}
					disabled={!canEdit}
					onchange={setPattern}
					onkeydown={(e) => e.key === 'Enter' && setPattern()}
				/>
			</div>
			<p class={['text-xs', typedProblem ? 'text-destructive' : 'text-muted-foreground']}>
				{#if typedProblem}{typedProblem}{:else if typed.trim()}
					The part that varies is written {'{name}'}; new metrics like it join as runs log
					them. Now {typedMembers.length}.
				{:else}Write the metrics' name, with {'{name}'} for the part that varies:
					<span class="font-mono">loss/{'{task}'}</span>.{/if}
				{#if canEdit && members.length}
					<button class="ml-1 underline-offset-2 hover:underline" onclick={freeze}
						>Pick them one by one instead</button
					>
				{/if}
			</p>
			{#if members.length}
				<ul class="max-w-2xl divide-y border-y" aria-label="Its metrics">
					{#each members as key (key)}
						<li class="flex items-center gap-2 px-2 py-1">
							<span
								class={[
									'min-w-0 flex-1 truncate font-mono text-sm',
									hidden.has(key) && 'text-muted-foreground line-through'
								]}>{key}</span
							>
							<span class="text-xs text-muted-foreground"
								>{memberLabel(def, key)}</span
							>
							{@render eye(key)}
						</li>
					{/each}
				</ul>
			{/if}
		{:else}
			{#if canEdit}
				<div class="relative max-w-xl">
					<Input
						placeholder="Add a metric: type its name"
						aria-label="Add a metric"
						bind:value={search}
						onkeydown={(e) => e.key === 'Enter' && choices[0] && add(choices[0])}
					/>
					{#if choices.length}
						<ul
							class="absolute inset-x-0 top-full z-20 mt-1 rounded-md border bg-popover p-1 shadow-md"
						>
							{#each choices as c (c)}
								<li>
									<button
										class="flex w-full items-center gap-2 rounded px-2 py-1 text-left font-mono text-sm hover:bg-muted"
										onclick={() => add(c)}><Plus class="size-3.5" /> {c}</button
									>
								</li>
							{/each}
						</ul>
					{/if}
				</div>
			{/if}
			{#if def.spec.members?.length}
				<ol class="max-w-2xl divide-y border-y" aria-label="Its metrics, in order">
					{#each def.spec.members as key, i (key)}
						<li class="flex items-center gap-2 px-2 py-1.5">
							<span class="w-6 text-right text-xs text-muted-foreground tabular-nums"
								>{i + 1}</span
							>
							<span
								class={[
									'min-w-0 flex-1 truncate font-mono text-sm',
									hidden.has(key) && 'text-muted-foreground line-through'
								]}
								title={key}
								>{key}{#if !keys.includes(key)}<span
										class="ml-2 font-sans text-xs text-muted-foreground"
										>not logged</span
									>{/if}</span
							>
							<Input
								class="h-7 w-36 text-xs"
								placeholder="Label"
								aria-label={`Label of ${key}`}
								value={def.spec.memberLabels?.[key] ?? ''}
								disabled={!canEdit}
								onchange={(e) => setLabel(key, e.currentTarget.value)}
							/>
							{@render eye(key)}
							{#if canEdit}
								<Button
									variant="ghost"
									size="icon-sm"
									aria-label={`Move ${key} up`}
									disabled={i === 0}
									onclick={() => move(key, -1)}><ArrowUp /></Button
								>
								<Button
									variant="ghost"
									size="icon-sm"
									aria-label={`Move ${key} down`}
									disabled={i === def.spec.members.length - 1}
									onclick={() => move(key, 1)}><ArrowDown /></Button
								>
								<Button
									variant="ghost"
									size="icon-sm"
									aria-label={`Remove ${key}`}
									onclick={() => removeMember(key)}><X /></Button
								>
							{/if}
						</li>
					{/each}
				</ol>
			{:else}
				<p class="text-xs text-muted-foreground">
					None yet: add its metrics above, in the order its charts show them.
				</p>
			{/if}
		{/if}
	</div>

	<div class="grid gap-1.5">
		<p class="text-sm font-medium">Unit of {familyParam(def)}</p>
		<p class="text-xs text-muted-foreground">
			What varies across its metrics (<span class="font-mono">16</span> in
			<span class="font-mono">val/pck-16</span>: pixels), in its charts' labels and axes. The
			unit of their values is in the settings below.
		</p>
		<div class="max-w-xl">
			<UnitPicker
				value={def.spec.paramUnit}
				inherited={null}
				disabled={!canEdit}
				onChange={(unit) => update({ paramUnit: unit })}
			/>
		</div>
	</div>

	<div class="grid gap-2">
		<p class="text-sm font-medium">Charted, on run pages</p>
		<ToggleGroup.Root
			type="multiple"
			variant="outline"
			size="sm"
			class="justify-start"
			value={views}
			onValueChange={(v) => setViews(v as FamilyView[])}
			disabled={!canEdit}
			aria-label="Charted as"
		>
			{#each FAMILY_VIEWS as v (v)}
				<ToggleGroup.Item value={v} title={VIEWS[v].title}
					>{VIEWS[v].label}</ToggleGroup.Item
				>
			{/each}
		</ToggleGroup.Root>
		<p class="text-xs text-muted-foreground">
			{views.length
				? 'In place of its metrics’ own charts (against: in the Families section).'
				: 'Not together: its metrics have their own charts.'}
		</p>
	</div>

	{#if canEdit && own}
		<div>
			<Button variant="outline" size="sm" onclick={remove}>
				<Trash2 />
				{builtin ? 'Use the built-in definition' : 'Delete the family'}
			</Button>
		</div>
	{/if}
</div>
