<!-- A project's activity, like a contribution calendar: a square per day (a column per week,
     today last), darker the more runs started then. Hovering a day grows it and shows its
     count, with the date above. As many weeks as fit, up to `days`. With no runs at all, a
     faint empty calendar and how to start one. With `onPick`, a click picks a day, a drag (or
     a shift-click) the days between. -->
<script lang="ts">
	let {
		activity,
		days = 182,
		project,
		picked = null,
		onPick
	}: {
		/** [days ago, runs, failed or crashed], days without runs left out. */
		activity: [number, number, number][];
		days?: number;
		/** For the line that starts a run, when there's none. */
		project: string;
		/** The days picked (`2026-11-12`, both included), ringed. */
		picked?: { from: string; to: string } | null;
		/** Makes days pickable: a click picks a day (from = to), a drag or shift-click the days
		 * between, as local dates (`2026-11-12`), the earlier first. */
		onPick?: (from: string, to: string) => void;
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
	const pad = (n: number) => String(n).padStart(2, '0');
	/** A day as the filter writes it: `2026-11-12`. */
	const dateOf = (ago: number) => {
		const d = dayOf(ago);
		return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
	};
	/** Picked, or being dragged over. */
	const inPick = (ago: number) => {
		if (dragging) {
			const [lo, hi] = [
				Math.min(dragging.from, dragging.to),
				Math.max(dragging.from, dragging.to)
			];
			return ago >= lo && ago <= hi;
		}
		const d = dateOf(ago);
		return !!picked && d >= picked.from && d <= picked.to;
	};
	/** The only day picked. */
	const onlyPicked = (ago: number) =>
		!!picked && picked.from === picked.to && picked.from === dateOf(ago);

	/** What a hovered day says: its runs, and what a click does when it can be picked. */
	const hint = (day: NonNullable<Day>) => {
		if (dragging) {
			const n = Math.abs(dragging.from - dragging.to) + 1;
			return `${n} day${n === 1 ? '' : 's'}: let go to show their runs`;
		}
		if (!onPick || !day.runs) return describe(day);
		return `${describe(day)} · ${onlyPicked(day.ago) ? 'click to show all' : 'click or drag to show them'}`;
	};

	// ---- Picking: a click, a drag over days (with runs or not), or shift to extend ----
	/** Where a drag started and where it is, in days ago. */
	let dragging = $state<{ from: number; to: number } | null>(null);
	function finish(from: number, to: number) {
		const [older, newer] = from >= to ? [from, to] : [to, from];
		onPick?.(dateOf(older), dateOf(newer));
	}
	/** Days ago of a picked date (`2026-11-12`). */
	const agoOf = (date: string) =>
		Math.round((dayOf(0).getTime() - new Date(`${date}T00:00`).getTime()) / 86_400_000);
	/** The day under a point: drags follow touch too, which has no enter events. */
	function agoAt(x: number, y: number): number | null {
		const el = document.elementFromPoint(x, y)?.closest<HTMLElement>('[data-ago]');
		return el ? Number(el.dataset.ago) : null;
	}
	function startPick(event: PointerEvent, ago: number) {
		if (!onPick || event.button !== 0) return;
		event.preventDefault();
		// From the picked days to this one.
		if (event.shiftKey && picked) return finish(agoOf(picked.from), ago);
		dragging = { from: ago, to: ago };
		const move = (e: PointerEvent) => {
			const at = agoAt(e.clientX, e.clientY);
			if (at !== null && dragging) dragging = { ...dragging, to: at };
		};
		const stop = (done: boolean) => {
			window.removeEventListener('pointermove', move);
			window.removeEventListener('pointerup', up);
			window.removeEventListener('pointercancel', cancel);
			if (done && dragging) finish(dragging.from, dragging.to);
			dragging = null;
		};
		const up = () => stop(true);
		const cancel = () => stop(false);
		window.addEventListener('pointermove', move);
		window.addEventListener('pointerup', up);
		window.addEventListener('pointercancel', cancel);
	}
	/** From the keyboard (a pointer's click was a pick already): a day, or with shift, up to it. */
	function keyPick(event: MouseEvent, ago: number) {
		if (event.detail !== 0) return;
		if (event.shiftKey && picked) finish(agoOf(picked.from), ago);
		else finish(ago, ago);
	}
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
		role={onPick ? 'group' : 'img'}
		class:touch-none={!!onPick}
		class:select-none={!!onPick}
		aria-label={`${total} run${total === 1 ? '' : 's'} in the last ${weeks} weeks`}
		onpointerleave={() => (hovered = null)}
	>
		{#each columns as column, c (c)}
			<div class="grid grid-rows-7 gap-[3px]">
				{#each column as day, r (r)}
					{#if day && !empty}
						{@const lit = hovered?.day.ago === day.ago}
						{@const pickable = !!onPick && day.runs > 0}
						{@const isPicked = inPick(day.ago)}
						<!-- For the pointer: the calendar's label says it all to screen readers
						     (and a day that can be picked is a button, named after it). -->
						<!-- svelte-ignore a11y_no_static_element_interactions -->
						<svelte:element
							this={pickable ? 'button' : 'span'}
							type={pickable ? 'button' : undefined}
							aria-label={pickable
								? `${describe(day)}: ${onlyPicked(day.ago) ? 'stop filtering by it' : 'show only those (with shift: the days up to it)'}`
								: undefined}
							aria-pressed={pickable ? isPicked : undefined}
							class="relative grid place-items-center rounded-[2px] leading-none font-semibold tabular-nums transition-transform duration-150 ease-out focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none motion-reduce:transition-none {shade(
								day
							)} {lit
								? 'z-10 scale-[1.35] shadow-md ring-1 ring-background'
								: ''} {isPicked ? 'z-10 ring-2 ring-foreground' : ''} {pickable
								? 'cursor-pointer'
								: ''}"
							style:width={`${cell}px`}
							style:height={`${cell}px`}
							style:font-size={`${Math.max(6, cell * 0.65)}px`}
							data-ago={day.ago}
							onpointerenter={() => (hovered = { day, c, r })}
							onpointerdown={pickable
								? (e: PointerEvent) => startPick(e, day.ago)
								: undefined}
							onclick={pickable ? (e: MouseEvent) => keyPick(e, day.ago) : undefined}
							>{#if lit && day.runs}{day.runs > 99
									? '99+'
									: day.runs}{/if}</svelte:element
						>
					{:else}
						<span
							data-ago={day && onPick ? day.ago : undefined}
							class="rounded-[2px] {day ? 'bg-muted' : ''} {day &&
							onPick &&
							inPick(day.ago)
								? 'ring-2 ring-foreground/60'
								: ''}"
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
			{hint(hovered.day)}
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
