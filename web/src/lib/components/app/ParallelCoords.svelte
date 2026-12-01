<!-- Runs across several settings and a metric at once: an axis each, a line per run, colored
     by the metric (stronger the better). Dragging along an axis keeps the runs in that range
     (a click on it lets go); hovering a line names its run, a click opens it. -->
<script lang="ts">
	import type { RunSummary } from '#lib/api/types.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { flatRun } from '#lib/filter.js';
	import { formatCompact } from '#lib/format.js';
	import { formatMetric } from '#lib/metric-units.js';
	import { metricValue, spansOrders } from '#lib/runs/board.js';

	let {
		runs,
		axes,
		metric,
		metricLabel = metric,
		direction = null,
		onOpen,
		onKeep
	}: {
		runs: RunSummary[];
		/** Config keys, left to right; the metric comes last. */
		axes: { key: string; label: string; kind: 'number' | 'category' }[];
		metric: string;
		metricLabel?: string;
		/** Which way the metric is better: the color says how good a run is. */
		direction?: 'max' | 'min' | null;
		onOpen?: (run: string) => void;
		/** Keeps only the runs in the ranges dragged (Compare's picked runs). */
		onKeep?: (runs: string[]) => void;
	} = $props();

	const HEIGHT = 300;
	const PAD = { top: 40, bottom: 26, left: 36, right: 56 };
	/** Wide enough to grab an axis. */
	const GRIP = 22;

	let width = $state(0);

	type Dim = {
		key: string;
		label: string;
		kind: 'number' | 'category';
		metric: boolean;
		value: (run: RunSummary) => number | string | null;
	};
	const dims = $derived<Dim[]>([
		...axes.map((a) => ({
			...a,
			metric: false,
			value: (run: RunSummary) => {
				const v = flatRun(run).config.get(a.key);
				return typeof v === 'number' || typeof v === 'string' || typeof v === 'boolean'
					? a.kind === 'number'
						? (v as number)
						: String(v)
					: null;
			}
		})),
		{
			key: metric,
			label: metricLabel,
			kind: 'number' as const,
			metric: true,
			value: (run: RunSummary) => metricValue(run, metric)
		}
	]);
	const shown = $derived(runs.filter((r) => metricValue(r, metric) !== null));

	const inner = $derived(HEIGHT - PAD.top - PAD.bottom);
	/** Room for an axis' name (px): the outer ones go inward, so they have half. */
	const room = (i: number) => {
		const spacing =
			dims.length < 2 ? width : (width - PAD.left - PAD.right) / (dims.length - 1);
		return i === 0 || i === dims.length - 1 ? spacing / 2 - 4 : spacing - 8;
	};
	/** A name in so many pixels: whole, else its last part (`warmup_steps`), else cut. */
	function fit(name: string, px: number): string {
		const chars = Math.max(4, Math.floor(px / 6.2));
		if (name.length <= chars) return name;
		const last = name.slice(name.lastIndexOf('.') + 1);
		const short = last.length < name.length ? `…${last}` : name;
		return short.length <= chars ? short : `${short.slice(0, chars - 1)}…`;
	}
	const xOf = (i: number) =>
		dims.length < 2
			? PAD.left
			: PAD.left + (i * (width - PAD.left - PAD.right)) / (dims.length - 1);

	/** Each axis: where a value goes (null: not on it), and its marks. */
	const scales = $derived(
		dims.map((d) => {
			const values = shown.map(d.value).filter((v) => v !== null);
			if (d.kind === 'category') {
				const names = [...new Set(values.map(String))].sort((a, b) =>
					a.localeCompare(b, undefined, { numeric: true })
				);
				const at = (i: number) =>
					PAD.top + (names.length < 2 ? inner / 2 : (i / (names.length - 1)) * inner);
				return {
					y: (v: number | string | null) =>
						v === null || !names.includes(String(v))
							? null
							: at(names.indexOf(String(v))),
					ticks: names.map((n, i) => ({ y: at(i), label: n }))
				};
			}
			const nums = values.filter((v): v is number => typeof v === 'number');
			const log = !d.metric && spansOrders(nums);
			const f = (v: number) => (log ? Math.log10(v) : v);
			const [lo, hi] = nums.length ? [Math.min(...nums), Math.max(...nums)] : [0, 1];
			const t = (v: number) => (f(hi) === f(lo) ? 0.5 : (f(v) - f(lo)) / (f(hi) - f(lo)));
			const fmt = (v: number) => (d.metric ? formatMetric(metric, v) : formatCompact(v));
			return {
				// Higher values up.
				y: (v: number | string | null) =>
					typeof v === 'number' && Number.isFinite(v)
						? PAD.top + (1 - t(v)) * inner
						: null,
				ticks: nums.length
					? lo === hi
						? [{ y: PAD.top + inner / 2, label: fmt(lo) }]
						: [
								{ y: PAD.top, label: fmt(hi) },
								{ y: PAD.top + inner, label: fmt(lo) }
							]
					: []
			};
		})
	);

	/** How good each run is, 0 to 1, for its color. */
	const goodness = $derived.by(() => {
		const ys = shown.map((r) => metricValue(r, metric)!);
		const [lo, hi] = [Math.min(...ys), Math.max(...ys)];
		return new Map(
			shown.map((r) => {
				const t = hi === lo ? 0.5 : (metricValue(r, metric)! - lo) / (hi - lo);
				return [r.id, direction === 'min' ? 1 - t : t];
			})
		);
	});
	const colorOf = (id: string) =>
		`color-mix(in oklab, var(--primary) ${Math.round(25 + 75 * (goodness.get(id) ?? 0.5))}%, var(--muted-foreground))`;

	/** A run's line, through the axes it has a value on. */
	function pathOf(run: RunSummary): string {
		let d = '';
		let open = false;
		dims.forEach((dim, i) => {
			const y = scales[i].y(dim.value(run));
			if (y === null) {
				open = false;
				return;
			}
			d += `${open ? 'L' : 'M'}${xOf(i).toFixed(1)},${y.toFixed(1)}`;
			open = true;
		});
		return d;
	}

	// ---- Ranges dragged on axes ----
	let brushes = $state<Record<number, [number, number]>>({});
	const inRanges = (run: RunSummary) =>
		Object.entries(brushes).every(([i, [a, b]]) => {
			const y = scales[Number(i)].y(dims[Number(i)].value(run));
			return y !== null && y >= Math.min(a, b) && y <= Math.max(a, b);
		});
	const brushed = $derived(Object.keys(brushes).length > 0);
	const kept = $derived(shown.filter(inRanges));

	let svg = $state<SVGSVGElement>();
	const yIn = (e: PointerEvent) =>
		Math.min(
			PAD.top + inner,
			Math.max(PAD.top, e.clientY - (svg?.getBoundingClientRect().top ?? 0))
		);
	function startBrush(e: PointerEvent, i: number) {
		if (e.button !== 0) return;
		e.preventDefault();
		const from = yIn(e);
		let moved = false;
		const move = (m: PointerEvent) => {
			const to = yIn(m);
			if (Math.abs(to - from) > 3) moved = true;
			if (moved) brushes = { ...brushes, [i]: [from, to] };
		};
		const up = () => {
			window.removeEventListener('pointermove', move);
			window.removeEventListener('pointerup', up);
			if (!moved) {
				// A click: that axis keeps everything again.
				const next = { ...brushes };
				delete next[i];
				brushes = next;
			}
		};
		window.addEventListener('pointermove', move);
		window.addEventListener('pointerup', up);
	}

	let hovered = $state<string | null>(null);
	const hoveredRun = $derived(shown.find((r) => r.id === hovered) ?? null);

	// Ranges on axes that changed are let go: they'd be about other values.
	$effect(() => {
		void dims.map((d) => d.key).join();
		void shown.length;
		brushes = {};
	});
</script>

<figure class="grid gap-2">
	<div class="relative" bind:clientWidth={width}>
		{#if width}
			<svg
				bind:this={svg}
				{width}
				height={HEIGHT}
				class="block touch-none select-none"
				role="img"
				aria-label={`${shown.length} runs across ${dims.length - 1} settings and ${metricLabel}`}
			>
				<!-- Runs: those out of the ranges faded, under the others. -->
				{#each shown as run (run.id)}
					{@const out = brushed && !kept.includes(run)}
					<path
						d={pathOf(run)}
						fill="none"
						stroke={out ? 'var(--border)' : colorOf(run.id)}
						stroke-width={hovered === run.id ? 3 : 1.5}
						stroke-opacity={out ? 0.7 : hovered && hovered !== run.id ? 0.35 : 0.9}
						stroke-linejoin="round"
					/>
				{/each}
				<!-- Wide, invisible: what the pointer finds. -->
				{#each shown as run (run.id)}
					<!-- svelte-ignore a11y_no_static_element_interactions, a11y_click_events_have_key_events -->
					<path
						d={pathOf(run)}
						fill="none"
						stroke="transparent"
						stroke-width="9"
						class="cursor-pointer"
						onpointerenter={() => (hovered = run.id)}
						onpointerleave={() => (hovered = null)}
						onclick={() => onOpen?.(run.id)}
					/>
				{/each}

				{#each dims as dim, i (dim.key)}
					{@const x = xOf(i)}
					<line
						x1={x}
						x2={x}
						y1={PAD.top}
						y2={PAD.top + inner}
						stroke="var(--muted-foreground)"
						stroke-opacity="0.5"
					/>
					{#each scales[i].ticks as tick (tick.label)}
						<text
							x={x - 6}
							y={tick.y}
							dy="0.32em"
							text-anchor="end"
							class="fill-muted-foreground text-[10px] tabular-nums"
							>{tick.label.length > 14
								? `${tick.label.slice(0, 13)}…`
								: tick.label}</text
						>
					{/each}
					<!-- The outer axes' names go inward: centered, they'd be cut at the edges. -->
					<text
						{x}
						y={PAD.top - 14}
						text-anchor={i === 0 ? 'start' : i === dims.length - 1 ? 'end' : 'middle'}
						class={[
							'text-[11px] font-medium',
							dim.metric ? 'fill-primary' : 'fill-foreground'
						]}
					>
						<title>{dim.key}</title>
						{fit(dim.label, room(i))}
					</text>
					{#if brushes[i]}
						{@const [a, b] = brushes[i]}
						<rect
							x={x - 7}
							width="14"
							y={Math.min(a, b)}
							height={Math.max(2, Math.abs(b - a))}
							rx="2"
							class="fill-primary/15 stroke-primary"
						/>
					{/if}
					<!-- svelte-ignore a11y_no_static_element_interactions -->
					<rect
						x={x - GRIP / 2}
						width={GRIP}
						y={PAD.top - 4}
						height={inner + 8}
						fill="transparent"
						class="cursor-ns-resize"
						onpointerdown={(e) => startBrush(e, i)}
					>
						<title>Drag to keep a range of {dim.label}; click to let go</title>
					</rect>
				{/each}
			</svg>
		{/if}
		{#if hoveredRun}
			<div
				class="pointer-events-none absolute top-0 right-0 rounded-md bg-foreground px-2 py-1 text-xs text-background shadow-md"
			>
				{hoveredRun.name} · {formatMetric(metric, metricValue(hoveredRun, metric))}
			</div>
		{/if}
	</div>
	<figcaption
		class="flex min-h-8 flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground"
	>
		{#if brushed}
			<span class="tabular-nums"
				>{kept.length} of {shown.length} runs in the ranges dragged.</span
			>
			{#if onKeep && kept.length > 1 && kept.length < shown.length}
				<Button
					variant="outline"
					size="sm"
					class="h-7"
					onclick={() => onKeep(kept.map((r) => r.id))}>Compare only these</Button
				>
			{/if}
			<Button variant="ghost" size="sm" class="h-7" onclick={() => (brushes = {})}
				>Show all</Button
			>
		{:else}
			<span
				>A line per run, the stronger its color, the better its {metricLabel}. Drag along an
				axis to keep a range; click a line to open its run.</span
			>
		{/if}
	</figcaption>
</figure>
