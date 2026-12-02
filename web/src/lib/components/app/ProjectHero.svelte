<!-- The top of a project's Overview: what the project is at a glance, and the way to each of
     its parts, with what's in it. -->
<script lang="ts">
	import ArrowUpRight from '@lucide/svelte/icons/arrow-up-right';
	import { resolve } from '$app/paths';

	import type { ProjectInfo, RunSummary } from '#lib/api/types.js';
	import { timeAgo } from '#lib/format.js';
	import RunCalendar from './RunCalendar.svelte';

	let {
		project,
		info,
		runs,
		picked,
		metrics,
		important,
		tags,
		pickedDays = null,
		onPickDays,
		empty = false
	}: {
		project: string;
		info: ProjectInfo | undefined;
		/** Every run of the project (not archived). */
		runs: RunSummary[];
		/** Runs picked to compare. */
		picked: number;
		/** Metrics in the runs' summaries, and how many of them are marked important. */
		metrics: number;
		important: number;
		tags: number;
		/** The days the board is filtered to (`2026-11-12`, both included), and picking some in
		 * the calendar. */
		pickedDays?: { from: string; to: string } | null;
		onPickDays?: (from: string, to: string) => void;
		/** No runs yet: the name alone, what's there to start with taking the page. */
		empty?: boolean;
	} = $props();

	const DAY = 86_400_000;
	const CALENDAR_DAYS = 182;

	const running = $derived(runs.filter((r) => r.state === 'running').length);
	const latest = $derived(Math.max(0, ...runs.map((r) => r.created_at_ms)));
	/** Ended badly in the last week: what may need a look. */
	const troubled = $derived(
		runs.filter(
			(r) =>
				(r.state === 'failed' || r.state === 'crashed') &&
				r.created_at_ms > Date.now() - 7 * DAY
		).length
	);

	/** Runs started per day, as the calendar takes them: [days ago, runs, failed or crashed]. */
	const activity = $derived.by((): [number, number, number][] => {
		const today = new Date();
		const midnight = new Date(today.getFullYear(), today.getMonth(), today.getDate());
		// eslint-disable-next-line svelte/prefer-svelte-reactivity -- local to this computation
		const days = new Map<number, [number, number]>();
		for (const r of runs) {
			const ago = Math.max(0, Math.ceil((midnight.getTime() - r.created_at_ms) / DAY));
			if (ago > CALENDAR_DAYS) continue;
			const d = days.get(ago) ?? [0, 0];
			d[0] += 1;
			if (r.state === 'failed' || r.state === 'crashed') d[1] += 1;
			days.set(ago, d);
		}
		return [...days].map(([ago, [n, bad]]) => [ago, n, bad]);
	});

	const parts = $derived([
		{
			label: 'Runs',
			value: runs.length,
			note: running
				? `${running} running`
				: troubled
					? `${troubled} failed this week`
					: 'all',
			tone: running ? 'running' : troubled ? 'failed' : null,
			href: resolve('/p/[project]/(tabs)/runs', { project })
		},
		{
			label: 'Compare',
			value: picked,
			note: picked ? 'picked' : 'none picked yet',
			tone: null,
			href: resolve('/p/[project]/(tabs)/compare', { project })
		},
		{
			label: 'Metrics',
			value: metrics,
			note: important ? `${important} important` : 'none marked important',
			tone: null,
			href: resolve('/p/[project]/(tabs)/metrics', { project })
		},
		{
			label: 'Tags',
			value: tags,
			note: tags ? 'in use' : 'none yet',
			tone: null,
			href: resolve('/p/[project]/(tabs)/tags', { project })
		}
	]);
</script>

<header class="mb-8 grid gap-5">
	<div>
		<div class="grid min-w-0 gap-1">
			<h1 class="truncate text-3xl font-semibold tracking-tight">{project}</h1>
			<p class="text-sm text-muted-foreground">
				{[
					info && `${info.role[0].toUpperCase()}${info.role.slice(1)}`,
					info && `created ${timeAgo(info.created_at_ms)}`,
					latest && `last run started ${timeAgo(latest)}`
				]
					.filter(Boolean)
					.join(' · ')}
			</p>
		</div>
	</div>
	{#if !empty}
		<!-- The parts of the project, each with what's in it: a strip, not cards. -->
		<nav aria-label="Parts of the project" class="flex flex-wrap border-y">
			{#each parts as part (part.label)}
				<a
					href={part.href}
					class="group grid min-w-36 flex-1 gap-0.5 border-r px-4 py-3 transition-colors last:border-r-0 hover:bg-muted/50 focus-visible:bg-muted/50 focus-visible:outline-none"
				>
					<span
						class="flex items-center gap-1 text-xs font-medium tracking-wide text-muted-foreground uppercase"
					>
						{part.label}
						<ArrowUpRight
							class="size-3 opacity-0 transition-opacity group-hover:opacity-100"
						/>
					</span>
					<span class="text-2xl font-semibold tabular-nums">
						{part.value.toLocaleString('en')}
					</span>
					<span
						class={[
							'truncate text-xs',
							part.tone === 'running'
								? 'text-state-running'
								: part.tone === 'failed'
									? 'text-state-failed'
									: 'text-muted-foreground'
						]}>{part.note}</span
					>
				</a>
			{/each}
		</nav>
		<!-- Under the parts: the runs started each day. -->
		<div class="w-full max-w-[28rem] min-w-0">
			<p class="mb-1 text-xs font-medium tracking-wide text-muted-foreground uppercase">
				Runs started
			</p>
			<RunCalendar
				{activity}
				days={CALENDAR_DAYS}
				{project}
				picked={pickedDays}
				onPick={onPickDays}
			/>
		</div>
	{/if}
</header>
