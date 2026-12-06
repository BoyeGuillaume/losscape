<!-- A family as a heatmap: a row per member (a layer, a head…), its steps across, its value as a
     colour. How per-layer metrics (gradient norms, activations) are read over a training: what
     a chart of 48 lines can't show. One run at a time (a group: its runs' mean). -->
<script lang="ts">
	import { mode } from 'mode-watcher';

	import { appearance, CHART_SIZES } from '#lib/appearance.svelte.js';
	import { cursor, moveCursor } from '#lib/charts/cursor.svelte.js';
	import type { ChartSeries, ChartSettings } from '#lib/charts/settings.js';
	import type { MetricSource } from '#lib/charts/source.js';
	import { levelFor } from '#lib/charts/tiles.svelte.js';
	import { formatMetric, formatSteps } from '#lib/metric-units.js';
	import * as Select from '#lib/components/ui/select/index.js';

	let {
		name,
		title,
		href,
		labelOf,
		param,
		members,
		series,
		source,
		settings,
		view = $bindable(null)
	}: {
		/** The family's name, and how it's shown. */
		name: string;
		title?: string;
		/** Its page. */
		href?: string;
		/** What a member is called here (`3` for `layers/3/grad_norm`). */
		labelOf: (key: string) => string;
		/** What varies across members: the rows' name. */
		param: string;
		/** Its metrics here, in order. */
		members: string[];
		series: ChartSeries[];
		source: MetricSource;
		settings: ChartSettings;
		/** The page's zoomed range: steps here, when the page's charts go by step. */
		view?: [number, number] | null;
	} = $props();

	const me = Symbol('heatmap');

	let chosen = $state<string | null>(null);
	const shown = $derived(series.find((s) => s.id === chosen) ?? series[0]);

	/** Zoomed steps: the page's when its charts go by step, else this chart's own. */
	let ownView = $state<[number, number] | null>(null);
	const byStep = $derived(settings.x === 'step');
	const zoom = $derived(byStep ? view : ownView);
	function setZoom(next: [number, number] | null) {
		if (byStep) view = next;
		else ownView = next;
	}

	let width = $state(0);
	let height = $state(0);
	const PAD = { left: 52, right: 8, top: 4, bottom: 20 };
	const plotW = $derived(Math.max(0, width - PAD.left - PAD.right));
	const plotH = $derived(Math.max(0, height - PAD.top - PAD.bottom));

	/** The steps shown, the cells' values (a row a member), how they're coloured. */
	const grid = $derived.by(() => {
		const runs = shown?.runs ?? [];
		let lo = Infinity;
		let hi = -Infinity;
		for (const key of members)
			for (const r of runs) {
				const e = source.extentOf(r.id, key);
				if (e) [lo, hi] = [Math.min(lo, e.min), Math.max(hi, e.max)];
			}
		if (!Number.isFinite(lo) || plotW < 10) return null;
		const [from, to] = zoom ? [Math.max(lo, zoom[0]), Math.min(hi, zoom[1])] : [lo, hi];
		if (to < from) return null;
		const cols = Math.max(1, Math.min(600, Math.floor(plotW / 3)));
		const level = levelFor(to - from + 1, cols);
		const span = to - from + 1;
		const sums = new Float64Array(members.length * cols);
		const counts = new Uint32Array(members.length * cols);
		let complete = true;
		members.forEach((key, row) => {
			for (const r of runs) {
				const p = source.points(r.id, key, from, to, cols, level);
				if (!p) continue;
				complete &&= p.complete;
				for (let i = 0; i < p.x.length; i++) {
					const v = p.mean[i];
					if (v === null || !Number.isFinite(v) || p.x[i] < from || p.x[i] > to) continue;
					const c = Math.min(cols - 1, Math.floor(((p.x[i] - from) / span) * cols));
					sums[row * cols + c] += v;
					counts[row * cols + c]++;
				}
			}
		});
		const values = new Float64Array(members.length * cols).fill(NaN);
		const finite: number[] = [];
		for (let i = 0; i < values.length; i++) {
			if (counts[i]) {
				values[i] = sums[i] / counts[i];
				finite.push(values[i]);
			}
		}
		if (!finite.length) return { from, to, cols, values, complete, lo: 0, hi: 1, log: false };
		finite.sort((a, b) => a - b);
		const at = (q: number) => finite[Math.round((finite.length - 1) * q)];
		// From the 2nd to the 98th percentile: one spike doesn't wash out the rest.
		let [cLo, cHi] = [at(0.02), at(0.98)];
		if (cHi <= cLo) [cLo, cHi] = [finite[0], finite[finite.length - 1]];
		// Spanning orders of magnitude (gradient norms): coloured by their logarithm.
		const log = cLo > 0 && cHi / cLo >= 100;
		return { from, to, cols, values, complete, lo: cLo, hi: cHi, log };
	});

	/** A perceptual ramp (dark violet to yellow, as viridis), in oklch. */
	const STOPS: [number, number, number][] = [
		[0.27, 0.09, 300],
		[0.43, 0.12, 265],
		[0.6, 0.1, 200],
		[0.76, 0.15, 145],
		[0.92, 0.18, 100]
	];
	const RAMP = Array.from({ length: 64 }, (_, i) => {
		const t = (i / 63) * (STOPS.length - 1);
		const k = Math.min(STOPS.length - 2, Math.floor(t));
		const f = t - k;
		const [a, b] = [STOPS[k], STOPS[k + 1]];
		const mix = (j: number) => a[j] + (b[j] - a[j]) * f;
		return `oklch(${mix(0).toFixed(3)} ${mix(1).toFixed(3)} ${mix(2).toFixed(1)})`;
	});
	function colorOf(v: number, g: NonNullable<typeof grid>): string {
		const f = g.log ? Math.log : (x: number) => x;
		const t = (f(Math.max(v, g.log ? g.lo : -Infinity)) - f(g.lo)) / (f(g.hi) - f(g.lo) || 1);
		return RAMP[Math.max(0, Math.min(63, Math.round(t * 63)))];
	}

	let canvas = $state<HTMLCanvasElement>();
	// Theme colours, for the labels.
	const labelColor = $derived.by(() => {
		void mode.current;
		void appearance.current.palette;
		return typeof document === 'undefined'
			? '#888'
			: getComputedStyle(document.documentElement).getPropertyValue('--muted-foreground');
	});

	/** Rows labelled: all when they fit, else one every few. */
	const labelEvery = $derived(Math.max(1, Math.ceil((members.length * 12) / Math.max(1, plotH))));

	$effect(() => {
		const g = grid;
		const c = canvas;
		if (!c || !g) return;
		const dpr = window.devicePixelRatio || 1;
		c.width = Math.round(width * dpr);
		c.height = Math.round(height * dpr);
		const ctx = c.getContext('2d')!;
		ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
		ctx.clearRect(0, 0, width, height);
		const rowH = plotH / members.length;
		const colW = plotW / g.cols;
		for (let row = 0; row < members.length; row++) {
			for (let col = 0; col < g.cols; col++) {
				const v = g.values[row * g.cols + col];
				if (Number.isNaN(v)) continue;
				ctx.fillStyle = colorOf(v, g);
				// A hair wider than the cell: no seams between them.
				ctx.fillRect(PAD.left + col * colW, PAD.top + row * rowH, colW + 0.5, rowH + 0.5);
			}
		}
		ctx.fillStyle = labelColor;
		ctx.font = '10px ui-monospace, monospace';
		ctx.textBaseline = 'middle';
		ctx.textAlign = 'right';
		members.forEach((key, row) => {
			if (row % labelEvery) return;
			ctx.fillText(labelOf(key), PAD.left - 6, PAD.top + (row + 0.5) * rowH, PAD.left - 8);
		});
		ctx.textAlign = 'center';
		ctx.textBaseline = 'top';
		const ticks = 4;
		for (let i = 0; i <= ticks; i++) {
			const step = g.from + ((g.to - g.from) * i) / ticks;
			const x = PAD.left + (plotW * i) / ticks;
			ctx.textAlign = i === 0 ? 'left' : i === ticks ? 'right' : 'center';
			ctx.fillText(formatSteps(Math.round(step)), x, PAD.top + plotH + 5);
		}
	});

	// The pointer: what's under it, the other charts' cursor at its step, and drag to zoom.
	let hover = $state<{ row: number; col: number; x: number; y: number } | null>(null);
	let drag = $state<{ from: number; to: number } | null>(null);
	const stepAtPx = (px: number) =>
		grid ? grid.from + ((px - PAD.left) / plotW) * (grid.to - grid.from + 1) : 0;
	function pointer(e: PointerEvent) {
		const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
		const [x, y] = [e.clientX - box.left, e.clientY - box.top];
		if (drag) drag = { ...drag, to: x };
		if (!grid || x < PAD.left || x > PAD.left + plotW || y < PAD.top || y > PAD.top + plotH) {
			hover = null;
			moveCursor(null, null, me);
			return;
		}
		const col = Math.min(grid.cols - 1, Math.floor(((x - PAD.left) / plotW) * grid.cols));
		const row = Math.min(
			members.length - 1,
			Math.floor(((y - PAD.top) / plotH) * members.length)
		);
		hover = { row, col, x, y };
		if (byStep) moveCursor(Math.round(stepAtPx(x)), 'step', me);
	}
	function release() {
		if (drag && Math.abs(drag.to - drag.from) > 4) {
			const [a, b] = [stepAtPx(drag.from), stepAtPx(drag.to)].sort((p, q) => p - q);
			setZoom([Math.floor(a), Math.ceil(b)]);
		}
		drag = null;
	}
	/** Another chart's cursor, where it falls here. */
	const otherCursor = $derived.by(() => {
		if (!grid || !byStep || cursor.source === me || cursor.x === null || cursor.axis !== 'step')
			return null;
		const t = (cursor.x - grid.from) / (grid.to - grid.from + 1);
		return t >= 0 && t <= 1 ? PAD.left + t * plotW : null;
	});
	const hovered = $derived.by(() => {
		if (!hover || !grid) return null;
		const v = grid.values[hover.row * grid.cols + hover.col];
		const step = grid.from + ((hover.col + 0.5) / grid.cols) * (grid.to - grid.from + 1);
		return { key: members[hover.row], step: Math.round(step), value: v };
	});
</script>

<section
	class="flex min-w-0 flex-col rounded-xl border bg-card p-3 pb-1 text-card-foreground shadow-xs"
	aria-label={`${name} heatmap`}
>
	<header class="flex min-h-7 items-center gap-2">
		{#if href}
			<!-- eslint-disable svelte/no-navigation-without-resolve -- metricHref resolves it -->
			<a
				class="truncate font-mono text-sm font-medium hover:underline"
				{href}
				title={`${name}: its page`}>{title ?? name}</a
			>
			<!-- eslint-enable svelte/no-navigation-without-resolve -->
		{:else}
			<h3 class="truncate font-mono text-sm font-medium" title={name}>{title ?? name}</h3>
		{/if}
		{#if grid && !grid.complete}
			<span class="size-1.5 shrink-0 animate-pulse rounded-full bg-muted-foreground/60"
			></span>
		{/if}
		<div class="ml-auto flex shrink-0 items-center gap-2">
			{#if series.length > 1}
				<Select.Root
					type="single"
					value={shown?.id ?? ''}
					onValueChange={(v) => (chosen = v)}
				>
					<Select.Trigger size="sm" class="h-7 max-w-40 text-xs" aria-label="Run shown">
						<span class="truncate">{shown?.name}</span>
					</Select.Trigger>
					<Select.Content>
						{#each series as s (s.id)}
							<Select.Item value={s.id} label={s.name} />
						{/each}
					</Select.Content>
				</Select.Root>
			{/if}
			{#if grid}
				<!-- The colour scale, and its ends. -->
				<span class="flex items-center gap-1 font-mono text-[10px] text-muted-foreground">
					{formatMetric(members[0], grid.lo)}
					<span
						class="h-2 w-16 rounded-sm"
						style:background={`linear-gradient(to right, ${RAMP[0]}, ${RAMP[16]}, ${RAMP[32]}, ${RAMP[48]}, ${RAMP[63]})`}
						title={grid.log ? 'Logarithmic colour scale' : 'Linear colour scale'}
					></span>
					{formatMetric(members[0], grid.hi)}{grid.log ? ' (log)' : ''}
				</span>
			{/if}
		</div>
	</header>
	<div
		class={['relative w-full select-none', CHART_SIZES[appearance.current.chartSize].height]}
		bind:clientWidth={width}
		bind:clientHeight={height}
		onpointermove={pointer}
		onpointerdown={(e) => {
			const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
			const x = e.clientX - box.left;
			if (x >= PAD.left) drag = { from: x, to: x };
		}}
		onpointerup={release}
		onpointerleave={() => {
			hover = null;
			drag = null;
			moveCursor(null, null, me);
		}}
		ondblclick={() => setZoom(null)}
		role="img"
		aria-label={`${members.length} ${param} values over steps, as colours`}
	>
		<canvas bind:this={canvas} class="absolute inset-0 size-full"></canvas>
		{#if !grid}
			<p class="pt-16 text-center text-sm text-muted-foreground">No values yet.</p>
		{/if}
		{#if otherCursor !== null}
			<div
				class="pointer-events-none absolute w-px bg-foreground/60"
				style:left={`${otherCursor}px`}
				style:top={`${PAD.top}px`}
				style:height={`${plotH}px`}
			></div>
		{/if}
		{#if drag && Math.abs(drag.to - drag.from) > 4}
			<div
				class="pointer-events-none absolute bg-primary/15 ring-1 ring-primary/50"
				style:left={`${Math.min(drag.from, drag.to)}px`}
				style:width={`${Math.abs(drag.to - drag.from)}px`}
				style:top={`${PAD.top}px`}
				style:height={`${plotH}px`}
			></div>
		{/if}
		{#if hover && hovered && !drag}
			{@const flip = hover.x > width - 180}
			<div
				class="pointer-events-none absolute z-10 rounded-md border bg-popover px-2 py-1 text-xs whitespace-nowrap text-popover-foreground shadow-sm"
				style:left={`${hover.x}px`}
				style:top={`${hover.y}px`}
				style:transform={flip
					? 'translate(calc(-100% - 10px), -50%)'
					: 'translate(10px, -50%)'}
			>
				<p class="font-mono">{param} = {labelOf(hovered.key)}</p>
				<p class="text-muted-foreground">
					step {hovered.step.toLocaleString('en')} ·
					<span class="text-foreground"
						>{Number.isNaN(hovered.value)
							? 'no value'
							: formatMetric(hovered.key, hovered.value)}</span
					>
				</p>
			</div>
		{/if}
	</div>
</section>
