<!-- A project's activity, like a contribution calendar: a square per day (a column per week,
     today last), darker the more runs started then. Hovering a day grows it and shows its
     count, with the date above. As many weeks as fit, up to `days`. With no runs at all, a
     faint empty calendar and how to start one. -->
<script lang="ts">
	let {
		activity,
		days = 182,
		project
	}: {
		/** [days ago, runs, failed or crashed], days without runs left out. */
		activity: [number, number, number][];
		days?: number;
		/** For the line that starts a run, when there's none. */
		project: string;
	} = $props();

	/** Squares between these sizes (px), filling the width: fewer weeks when narrow. */
	const MIN_CELL = 8;
	const MAX_CELL = 14;
	const GAP = 3;
	let width = $state(0);
	const weeks = $derived(
		Math.max(4, Math.min(Math.ceil(days / 7), Math.floor((width + GAP) / (MIN_CELL + GAP))))
	);
	const cell = $derived(
		width ? Math.min(MAX_CELL, (width - GAP * (weeks - 1)) / weeks) : MIN_CELL
	);

	const byAgo = $derived(new Map(activity.map(([ago, runs]) => [ago, runs])));
	const today = new Date();
	const weekday = today.getDay();
	/** The day `ago` days before today (months and years roll over by themselves). */
	const dayOf = (ago: number) =>
		new Date(today.getFullYear(), today.getMonth(), today.getDate() - ago);

	type Day = { ago: number; runs: number } | null;
	/** Columns of 7 days, oldest week first, Sunday on top; null: after today. */
	const columns = $derived.by((): Day[][] =>
		Array.from({ length: weeks }, (_, c) =>
			Array.from({ length: 7 }, (_, r) => {
				const ago = (weeks - 1 - c) * 7 + (weekday - r);
				return ago < 0 ? null : { ago, runs: byAgo.get(ago) ?? 0 };
			})
		)
	);
	const busiest = $derived(Math.max(1, ...columns.flat().map((d) => d?.runs ?? 0)));
	const total = $derived(columns.flat().reduce((n, d) => n + (d?.runs ?? 0), 0));
	const empty = $derived(activity.length === 0);

	// Colours from few runs to the busiest day (each palette's ramp, src/routes/layout.css), and
	// a text colour that reads on each: classes written out for Tailwind to find.
	const SHADES = [
		'bg-(--heat-1) text-(--heat-ink-low)',
		'bg-(--heat-2) text-(--heat-ink-low)',
		'bg-(--heat-3) text-(--heat-ink-high)',
		'bg-(--heat-4) text-(--heat-ink-high)'
	];
	function shade(day: NonNullable<Day>): string {
		if (!day.runs) return 'bg-muted text-muted-foreground';
		return SHADES[Math.min(3, Math.ceil((4 * day.runs) / busiest) - 1)];
	}

	/** "today", "yesterday", or "on Thu, Oct 1". */
	const when = (ago: number) =>
		ago === 0
			? 'today'
			: ago === 1
				? 'yesterday'
				: `on ${dayOf(ago).toLocaleDateString(undefined, {
						weekday: 'short',
						month: 'short',
						day: 'numeric'
					})}`;
	const describe = (day: NonNullable<Day>) =>
		`${day.runs === 0 ? 'No runs' : `${day.runs} run${day.runs === 1 ? '' : 's'}`} ${when(day.ago)}`;

	/** The day under the pointer, and where its square is. */
	let hovered = $state<{ day: NonNullable<Day>; c: number; r: number } | null>(null);
	/** The month names' row, above the squares (h-3, and the gap). */
	const MONTHS_ROW = 16;

	/** Month names above the first week of each month, when there's room for them. */
	const months = $derived.by(() => {
		const out: { column: number; label: string }[] = [];
		for (let c = 0; c < weeks; c++) {
			const first = columns[c].find((d) => d !== null);
			if (!first) continue;
			const month = dayOf(first.ago).getMonth();
			const previous = c > 0 ? columns[c - 1].find((d) => d !== null) : null;
			const changed = !previous || dayOf(previous.ago).getMonth() !== month;
			if (!changed || (out.length && c - out[out.length - 1].column < 3)) continue;
			if (c > weeks - 2 && out.length) continue;
			out.push({
				column: c,
				label: dayOf(first.ago).toLocaleDateString(undefined, { month: 'short' })
			});
		}
		return out;
	});
</script>

<!-- min-w-0: as a grid or flex item it would otherwise keep the width of the weeks it drew,
     and measure that instead of the card when the card narrows. -->
<div class="relative grid min-w-0 gap-1" bind:clientWidth={width}>
	<div
		class="relative h-3 text-[10px] leading-3 text-muted-foreground"
		class:opacity-40={empty}
		aria-hidden="true"
	>
		{#each months as m (m.column)}
			<span class="absolute" style:left={`${m.column * (cell + GAP)}px`}>{m.label}</span>
		{/each}
	</div>
	<div
		class="flex gap-[3px]"
		class:opacity-40={empty}
		role="img"
		aria-label={`${total} run${total === 1 ? '' : 's'} in the last ${weeks} weeks`}
		onpointerleave={() => (hovered = null)}
	>
		{#each columns as column, c (c)}
			<div class="grid grid-rows-7 gap-[3px]">
				{#each column as day, r (r)}
					{#if day && !empty}
						{@const lit = hovered?.day.ago === day.ago}
						<!-- For the pointer: the calendar's label says it all to screen readers. -->
						<!-- svelte-ignore a11y_no_static_element_interactions -->
						<span
							class="relative grid place-items-center rounded-[2px] leading-none font-semibold tabular-nums transition-transform duration-150 ease-out motion-reduce:transition-none {shade(
								day
							)} {lit ? 'z-10 scale-[1.35] shadow-md ring-1 ring-background' : ''}"
							style:width={`${cell}px`}
							style:height={`${cell}px`}
							style:font-size={`${Math.max(6, cell * 0.65)}px`}
							onpointerenter={() => (hovered = { day, c, r })}
							>{#if lit && day.runs}{day.runs > 99 ? '99+' : day.runs}{/if}</span
						>
					{:else}
						<span
							class="rounded-[2px] {day ? 'bg-muted' : ''}"
							style:width={`${cell}px`}
							style:height={`${cell}px`}
						></span>
					{/if}
				{/each}
			</div>
		{/each}
	</div>

	{#if hovered}
		<!-- The day under the pointer: above its square, kept inside the card. -->
		{@const x = hovered.c * (cell + GAP) + cell / 2}
		<span
			class="pointer-events-none absolute z-20 rounded-md bg-foreground px-2 py-1 text-xs whitespace-nowrap text-background shadow-md motion-safe:animate-in motion-safe:fade-in-0 motion-safe:zoom-in-95"
			style:left={`${Math.min(Math.max(x, 60), Math.max(60, width - 60))}px`}
			style:top={`${MONTHS_ROW + hovered.r * (cell + GAP) - 10}px`}
			style:transform="translate(-50%, -100%)"
		>
			{describe(hovered.day)}
		</span>
	{/if}

	{#if empty}
		<!-- No runs at all: the calendar stays, faint, with how to fill it. -->
		<div class="absolute inset-0 grid place-items-center">
			<div
				class="grid justify-items-center gap-1 rounded-lg border bg-card/90 px-3 py-2 text-center shadow-sm backdrop-blur-sm"
			>
				<span class="text-sm font-medium">No runs yet</span>
				<code class="font-mono text-[11px] text-muted-foreground"
					>lsc.init(project="{project}")</code
				>
			</div>
		</div>
	{/if}
</div>
