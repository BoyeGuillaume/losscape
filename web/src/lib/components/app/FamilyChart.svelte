<script lang="ts">
	import { Chart, Points, Spline } from 'layerchart/canvas';
	import { Tooltip } from 'layerchart';
	import { scaleLog } from 'd3-scale';
	import { mode } from 'mode-watcher';

	import { cursor } from '#lib/charts/cursor.svelte.js';
	import type { MetricSource } from '#lib/charts/source.js';
	import * as Select from '#lib/components/ui/select/index.js';
	import { Toggle } from '#lib/components/ui/toggle/index.js';

	import { distinctTicks, isFlat, type ChartSeries } from '#lib/charts/settings.js';
	import { appearance, CHART_SIZES } from '#lib/appearance.svelte.js';
	import { formatMetric, metricAxis } from '#lib/metric-units.js';
	import { familyParam, memberLabel } from '#lib/metrics/family.js';
	import { memberText } from '#lib/metrics/family-format.js';
	import type { MetricDef } from '#lib/metrics/registry.js';
	import { currentRegistry } from '#lib/metrics/store.svelte.js';

	type Row = { x: number; y: number; series: number };

	let {
		def,
		members,
		series,
		summaryOf,
		source,
		href
	}: {
		/** A family: a pattern with one parameter, e.g. `val/pck-{k}`. */
		def: MetricDef;
		/** Its metrics present here. */
		members: string[];
		series: ChartSeries[];
		summaryOf: (run: string) => Record<string, unknown> | undefined;
		/** For values other than the last: the best, or at a step. */
		source?: MetricSource;
		/** The family's page. */
		href?: string;
	} = $props();

	/** Which value of each member: the last (the summary's), the best, or at a step. */
	let which = $state<'last' | 'best' | 'step'>('last');
	/** The step chosen with the slider; while the pointer is on another chart, its step. */
	let chosenStep = $state<number | null>(null);

	const param = $derived(familyParam(def));
	/** Members by parameter value: numbers in order, or names in order of appearance. */
	const points = $derived.by(() => {
		let raw = members.map((key) => ({ key, value: memberLabel(def, key) }));
		// Numbers on a numeric axis (others, e.g. `8-fine`, left out); else names in order.
		const isNumber = (v: string) => v.trim() !== '' && Number.isFinite(Number(v));
		const numeric = raw.some((p) => isNumber(p.value));
		if (numeric) raw = raw.filter((p) => isNumber(p.value));
		const sorted = numeric ? [...raw].sort((a, b) => Number(a.value) - Number(b.value)) : raw;
		return sorted.map((p, i) => ({ ...p, x: numeric ? Number(p.value) : i }));
	});

	/** The steps the members span, for the slider. */
	const stepRange = $derived.by((): [number, number] | null => {
		if (!source) return null;
		let [lo, hi] = [Infinity, -Infinity];
		for (const s of series)
			for (const r of s.runs)
				for (const key of members) {
					const e = source.extentOf(r.id, key);
					if (e) [lo, hi] = [Math.min(lo, e.min), Math.max(hi, e.max)];
				}
		return Number.isFinite(lo) ? [lo, hi] : null;
	});
	/** The step looked at: another chart's cursor while it's on one, else the slider's. */
	const atStep = $derived(
		which !== 'step'
			? null
			: cursor.x !== null && cursor.axis === 'step'
				? cursor.x
				: (chosenStep ?? stepRange?.[1] ?? null)
	);
	const direction = $derived(currentRegistry().describe(members[0]).direction);

	/** A member's value in a run, as asked: the summary's last, its best, or at the step. */
	function valueOf(run: string, key: string): unknown {
		if (which === 'last' || !source) return summaryOf(run)?.[key];
		const e = source.extentOf(run, key);
		if (!e) return undefined;
		// Coarse points over the whole run: bucket bounds are exact extremes, and enough to find a
		// step's value at this chart's resolution.
		const p = source.points(run, key, e.min, e.max, 400);
		if (!p) return undefined;
		if (which === 'best') {
			if (!direction) return summaryOf(run)?.[key];
			const bounds = (direction === 'max' ? p.max : p.min).filter(
				(v): v is number => v !== null
			);
			return bounds.length
				? direction === 'max'
					? Math.max(...bounds)
					: Math.min(...bounds)
				: undefined;
		}
		let value: number | null = null;
		for (let i = 0; i < p.x.length && p.x[i] <= (atStep ?? Infinity); i++)
			if (p.mean[i] !== null) value = p.mean[i];
		return value ?? undefined;
	}

	/** One line per series: each member's value (mean over a group's runs). */
	const lines = $derived(
		series.map((s, index) => {
			const rows: Row[] = [];
			for (const p of points) {
				const values = s.runs
					.map((r) => valueOf(r.id, p.key))
					.filter((v): v is number => typeof v === 'number' && Number.isFinite(v));
				if (values.length) {
					rows.push({
						x: p.x,
						y: values.reduce((a, b) => a + b, 0) / values.length,
						series: index
					});
				}
			}
			return { series: s, rows };
		})
	);
	const all = $derived(lines.flatMap((l) => l.rows).sort((a, b) => a.x - b.x));
	const meta = $derived(currentRegistry().describe(members[0]));
	const yDomain = $derived.by((): [number, number] | undefined => {
		if (!all.length) return undefined;
		let [lo, hi] = [Math.min(...all.map((r) => r.y)), Math.max(...all.map((r) => r.y))];
		if (meta.bounds) [lo, hi] = [meta.bounds[0] ?? lo, meta.bounds[1] ?? hi];
		return isFlat(lo, hi) ? [lo - 1, hi + 1] : [lo, hi];
	});
	const xDomain = $derived.by((): [number, number] => {
		const xs = points.map((p) => p.x);
		const [lo, hi] = [Math.min(...xs), Math.max(...xs)];
		return lo === hi ? [lo - 1, hi + 1] : [lo, hi];
	});
	/** A tick's member, in the unit of what varies. */
	const labelOf = (x: number) => {
		const p = points.find((point) => point.x === x);
		return p ? memberText(def, p.key) : '';
	};
	/** Numbers that grow by multiples (sizes 4, 8, 16, 32…) spaced evenly: on a log axis. */
	const canLog = $derived(
		points.length > 1 && points.every((p) => p.x > 0 && Number(p.value) === p.x)
	);
	const geometric = $derived(
		canLog && Math.max(...points.map((p) => p.x)) / Math.min(...points.map((p) => p.x)) >= 8
	);
	let logChoice = $state<boolean | null>(null);
	const logX = $derived(canLog && (logChoice ?? geometric));

	// Theme colors as literal values (see MetricChart).
	let themeTick = $state(0);
	$effect(() => {
		void mode.current;
		void appearance.current.palette;
		const frame = requestAnimationFrame(() => themeTick++);
		return () => cancelAnimationFrame(frame);
	});
	const resolveColor = $derived.by(() => {
		void themeTick;
		const style = getComputedStyle(document.documentElement);
		return (value: string) => {
			const name = /^var\((--[\w-]+)\)$/.exec(value.trim())?.[1];
			return name ? style.getPropertyValue(name).trim() : value;
		};
	});
	const colors = $derived(series.map((s) => resolveColor(s.color)));
	const grid = $derived(resolveColor('var(--chart-grid)'));
	const label = $derived(resolveColor('var(--muted-foreground)'));
	let hovered = $state(false);
</script>

<section
	class="flex min-w-0 flex-col rounded-xl border bg-card p-3 pb-1 text-card-foreground shadow-xs"
	aria-label={`${def.name} family chart`}
	onpointerenter={() => (hovered = true)}
	onpointerleave={() => (hovered = false)}
>
	<header class="flex min-h-7 items-baseline gap-2">
		{#if href}
			<!-- eslint-disable svelte/no-navigation-without-resolve -- metricHref resolves it -->
			<a
				class="truncate font-mono text-sm font-medium hover:underline"
				{href}
				title={def.spec.description ?? `${def.name}: its page`}
				>{def.spec.label || def.name}</a
			>
			<!-- eslint-enable svelte/no-navigation-without-resolve -->
		{:else}
			<h3
				class="truncate font-mono text-sm font-medium"
				title={def.spec.description ?? def.name}
			>
				{def.spec.label || def.name}
			</h3>
		{/if}
		<div class="ml-auto flex shrink-0 items-center gap-1.5">
			{#if source}
				<Select.Root
					type="single"
					value={which}
					onValueChange={(v) => v && (which = v as typeof which)}
				>
					<Select.Trigger size="sm" class="h-7 text-xs" aria-label="Which value">
						{which === 'last'
							? 'Last value'
							: which === 'best'
								? 'Best value'
								: 'At a step'}
					</Select.Trigger>
					<Select.Content>
						<Select.Item value="last" label="Last value" />
						<Select.Item value="best" label="Best value" disabled={!direction} />
						<Select.Item value="step" label="At a step" />
					</Select.Content>
				</Select.Root>
			{:else}
				<span class="text-xs text-muted-foreground">last value</span>
			{/if}
			{#if canLog}
				<Toggle
					size="sm"
					variant="outline"
					class="h-7 px-2 text-xs"
					pressed={logX}
					onPressedChange={(on) => (logChoice = on)}
					title={`${param} on a logarithmic axis`}>Log {param}</Toggle
				>
			{/if}
		</div>
	</header>
	{#if which === 'step' && stepRange && stepRange[1] > stepRange[0]}
		<!-- The step: dragged here, or where the pointer is on another chart. -->
		<label class="flex items-center gap-2 text-xs text-muted-foreground">
			<input
				type="range"
				class="h-1 flex-1 accent-primary"
				min={stepRange[0]}
				max={stepRange[1]}
				value={atStep ?? stepRange[1]}
				oninput={(e) => (chosenStep = Number(e.currentTarget.value))}
				aria-label="Step"
			/>
			<span class="w-24 text-right font-mono tabular-nums"
				>step {Math.round(atStep ?? stepRange[1]).toLocaleString('en')}</span
			>
		</label>
	{/if}
	<div class={['w-full', CHART_SIZES[appearance.current.chartSize].height]}>
		{#if all.length}
			<Chart
				data={all}
				x="x"
				y="y"
				{xDomain}
				{yDomain}
				xScale={logX ? scaleLog() : undefined}
				yNice
				padding={{ top: 6, right: 10, bottom: 20, left: 44 }}
				axis
				grid={{ x: false, y: true, stroke: grid, yTicks: distinctTicks() }}
				tooltipContext={{ mode: 'bisect-x' }}
				props={{
					xAxis: {
						ticks: points.map((p) => p.x),
						format: (x: number) => labelOf(x),
						tickLabelProps: { fill: label }
					},
					yAxis: {
						format: metricAxis(members[0]),
						ticks: 4,
						tickLabelProps: { fill: label }
					}
				}}
			>
				{#snippet marks()}
					{#each lines as line, i (line.series.id)}
						<Spline
							data={line.rows}
							x="x"
							y="y"
							stroke={colors[i]}
							strokeWidth={1.5}
							fill="none"
						/>
						<Points data={line.rows} x="x" y="y" r={2.5} fill={colors[i]} />
					{/each}
				{/snippet}
				{#snippet tooltip()}
					{#if hovered}
						<Tooltip.Root
							variant="none"
							class="max-w-80 rounded-lg border bg-popover px-2.5 py-1.5 text-xs text-popover-foreground shadow-md"
						>
							{#snippet children({ data })}
								{@const at = lines
									.map((l, i) => ({
										l,
										i,
										row: l.rows.find((r) => r.x === data.x)
									}))
									.filter((v) => v.row)
									.sort((a, b) => b.row!.y - a.row!.y)}
								<Tooltip.Header value={`${param} = ${labelOf(data.x)}`} />
								<Tooltip.List>
									{#each at as v (v.l.series.id)}
										<Tooltip.Item
											label={v.l.series.name}
											value={formatMetric(members[0], v.row!.y)}
											color={colors[v.i]}
											classes={{ label: 'truncate' }}
										/>
									{/each}
								</Tooltip.List>
							{/snippet}
						</Tooltip.Root>
					{/if}
				{/snippet}
			</Chart>
		{:else}
			<p class="pt-16 text-center text-sm text-muted-foreground">No summary values yet.</p>
		{/if}
	</div>
</section>
