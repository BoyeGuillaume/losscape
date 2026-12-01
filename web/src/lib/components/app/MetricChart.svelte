<script lang="ts">
	import { Area, Chart, Points, Rule, Spline } from 'layerchart/canvas';
	import { Tooltip, type BrushContext } from 'layerchart';
	import { scaleLog } from 'd3-scale';
	import { curveMonotoneX } from 'd3-shape';
	import type { ComponentProps } from 'svelte';
	import Download from '@lucide/svelte/icons/download';
	import SlidersHorizontal from '@lucide/svelte/icons/sliders-horizontal';
	import { mode } from 'mode-watcher';
	import { page } from '$app/state';

	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.js';
	import {
		aggregate,
		durationTicks,
		distinctTicks,
		isFlat,
		logTicks,
		smooth,
		SMOOTHING_PRESETS,
		stepTicks,
		withoutOutliers,
		xFormatter,
		xLabel,
		xMetric,
		xTitle,
		type ChartOverride,
		type ChartRun,
		type ChartSeries,
		type ChartSettings,
		type XAxis
	} from '#lib/charts/settings.js';
	import type { MetricSource } from '#lib/charts/source.js';
	import {
		chartImage,
		chartSvg,
		historyUrl,
		MAX_EXPORT_RUNS,
		shownCsv
	} from '#lib/charts/export.js';
	import { fileName, save } from '#lib/download.js';
	import { isolatedPoints } from '#lib/charts/isolated.js';
	import { levelFor, type SeriesPoints } from '#lib/charts/tiles.svelte.js';
	import { formatMetric, metricAxis, unitFor, unitTicks } from '#lib/metric-units.js';
	import {
		appearance,
		CHART_SIZES,
		DOTS_BELOW,
		MAX_CHECKPOINT_LINES
	} from '#lib/appearance.svelte.js';
	import { crossing } from '#lib/charts/crossing.js';
	import { cursor, moveCursor } from '#lib/charts/cursor.svelte.js';
	import { sharedLevels, type LineSpan } from '#lib/charts/levels.js';
	import { nearestMarker, type ChartMarker } from '#lib/charts/markers.js';
	import { nav } from '#lib/nav.svelte.js';
	import { notifyError } from '#lib/notify.js';

	import ChartToolbar from './ChartToolbar.svelte';
	import MetricChart from './MetricChart.svelte';
	import * as Dialog from '#lib/components/ui/dialog/index.js';

	/** BrushContext's event payload (not exported by name). */
	type BrushEvent = Parameters<NonNullable<ComponentProps<typeof BrushContext>['onBrushEnd']>>[0];
	/**
	 * One bucket of one series: `y` is smoothed (or the mean), `raw` the unsmoothed value;
	 * `min`/`max` bound the band (the bucket's range for a run, the spread for a group).
	 */
	type Row = {
		x: number;
		y: number | null;
		raw: number | null;
		min: number | null;
		max: number | null;
		/** Runs behind the point (groups). */
		n: number;
		/** Best value up to here (metrics where higher or lower is better). */
		best: number | null;
	};
	type Line = { series: ChartSeries; rows: Row[]; ascending: boolean };

	const MAX_TOOLTIP_ROWS = 12;
	/** More checkpoints than this and none are marked: they'd hide the lines. */
	const MAX_ZOOM_HISTORY = 50;

	let {
		highlight = null,
		series,
		metric,
		source,
		settings: pageSettings,
		override = {},
		onOverride,
		xOptions = [],
		view: sharedView = $bindable(null),
		title = metric,
		href,
		onRename,
		markers = [],
		selectedMarker = null,
		onMarker,
		fullscreen = false,
		members
	}: {
		/** The series to pick out, fading the others. */
		highlight?: string | null;
		series: ChartSeries[];
		metric: string;
		/** Shown name (defaults to the metric). */
		title?: string;
		/** Where the title links to: the metric's page. */
		href?: string;
		/** Reads metrics as shown (renamed, merged, computed). */
		source: MetricSource;
		/** Offers "Rename in this run" (the run page). */
		onRename?: (key: string) => void;
		/** The page's settings; `override` changes some of them for this chart. */
		settings: ChartSettings;
		override?: ChartOverride;
		/** Without it, the chart has no settings menu. */
		onOverride?: (override: ChartOverride | null) => void;
		xOptions?: XAxis[];
		/** Zoomed x range, shared by the charts of a page; null shows everything. */
		view?: [number, number] | null;
		/** Steps to mark with a vertical line (a run's checkpoints), when x is the step. */
		markers?: ChartMarker[];
		/** The marker to draw as chosen. */
		selectedMarker?: number | null;
		/** A marker was clicked. */
		onMarker?: (step: number) => void;
		/** Drawn alone, filling what holds it (the full-screen view). */
		fullscreen?: boolean;
		/** A grouped family's metrics, `metric` being its pattern (`system/gpu{i}/util`). */
		members?: string[];
	} = $props();
	/** The full-screen view of this chart is open. */
	let expanded = $state(false);

	const settings = $derived<ChartSettings>({ ...pageSettings, ...override });

	// What's chosen on the chart itself, for as long as it's on screen.
	/** Set on this chart; until then, the page decides. */
	let logChoice = $state<boolean | null>(null);
	let ignoreOutliers = $state(false);
	let boxZoom = $state(false);
	let shiftDrag = $state(false);
	$effect(() => {
		void pageSettings.logY;
		logChoice = null;
	});
	const wantLog = $derived(logChoice ?? pageSettings.logY);

	/** The metric's page links back here: this run, or the run list. */
	const tabLabel = () => {
		const id = page.route.id ?? '';
		if (id.endsWith('/overview')) return 'Overview';
		return id.endsWith('/compare') ? 'Compare' : `Runs of ${page.params.project ?? ''}`;
	};
	function rememberWayBack() {
		nav.back = {
			href: page.url.pathname + page.url.search,
			label: nav.runName ?? tabLabel()
		};
	}
	/** What's described, formatted and read: the metric, or a family's first member. */
	const described = $derived(members?.[0] ?? metric);
	const keyOf = (run: ChartRun) => run.key ?? metric;

	/**
	 * The lines: the series, or for a family, a line per member when there's one run (`gpu3`),
	 * else each series' members together, as their mean and range.
	 */
	const perMember = $derived(!!members && series.length === 1 && series[0].runs.length === 1);
	const lineSeries = $derived.by((): ChartSeries[] => {
		if (!members) return series;
		if (perMember) {
			const run = series[0].runs[0];
			return members
				.filter((key) => source.extentOf(run.id, key))
				.map((key, i) => ({
					id: key,
					name: memberName(key),
					color: `var(--chart-${(i % 8) + 1})`,
					runs: [{ ...run, key }]
				}));
		}
		return series.map((s) => ({
			...s,
			runs: s.runs.flatMap((r) =>
				members.filter((key) => source.extentOf(r.id, key)).map((key) => ({ ...r, key }))
			)
		}));
	});
	/** A member's name: its part of the name where the pattern's parameter is (`gpu3`). */
	function memberName(key: string): string {
		const at = metric.split('/').findIndex((part) => part.includes('{'));
		return key.split('/')[at] ?? key;
	}
	/** Members have their own colours: the page's highlight is about runs. */
	const shownHighlight = $derived(perMember ? null : highlight);

	const meta = $derived(source.registry.describe(described));
	const computed = $derived(source.registry.isComputed(described));
	/** The logged metric shown here, for a single run that renamed it. */
	const fromKey = $derived(
		!members && series.length === 1 && series[0].runs.length === 1
			? source.sourceOf(series[0].runs[0].id, metric)
			: null
	);
	const overridden = $derived(Object.keys(override).some((key) => key !== 'logY'));
	/** A chart with its own x-axis zooms on its own: the shared range is in other units. */
	const ownAxis = $derived(override.x !== undefined && override.x !== pageSettings.x);
	let localView = $state<[number, number] | null>(null);
	$effect(() => {
		void settings.x;
		localView = null;
	});
	const view = $derived(ownAxis ? localView : sharedView);
	function setView(next: [number, number] | null) {
		if (ownAxis) localView = next;
		else sharedView = next;
	}
	/** Zoomed y range. This chart's own: other charts have other units. */
	let yView = $state<[number, number] | null>(null);
	type Zoom = { x: [number, number] | null; y: [number, number] | null };
	let zoomHistory = $state.raw<Zoom[]>([]);
	function zoomTo(x: Zoom['x'], y: Zoom['y']) {
		zoomHistory = [...zoomHistory, { x: view, y: yView }].slice(-MAX_ZOOM_HISTORY);
		setView(x);
		yView = y;
	}
	function zoomBack() {
		const previous = zoomHistory.at(-1);
		if (!previous) return;
		zoomHistory = zoomHistory.slice(0, -1);
		setView(previous.x);
		yView = previous.y;
	}
	function resetZoom() {
		setView(null);
	}
	// However the x range went back to full, from any chart or the page, nothing's zoomed anymore.
	$effect(() => {
		if (view === null) {
			yView = null;
			zoomHistory = [];
		}
	});

	let card: HTMLElement;
	let visible = $state(false);
	/** The tooltip shows on the hovered chart only; the others just mark the synced x. */
	let hovered = $state(false);
	let width = $state(0);

	// Only charts on (or near) the screen fetch tiles and draw.
	$effect(() => {
		const io = new IntersectionObserver(([e]) => (visible = e.isIntersecting), {
			rootMargin: '300px'
		});
		io.observe(card);
		return () => io.disconnect();
	});

	/** x of each bucket for the current x-axis; null where unknown. */
	function xValues(
		run: ChartRun,
		s: SeriesPoints,
		from: number,
		to: number,
		level?: number
	): (number | null)[] {
		const key = xMetric(settings.x);
		if (key) {
			// Same steps and bucket size, so the same buckets: pair them by position.
			const other = source.points(run.id, key, from, to, width, level);
			if (!other) return s.x.map(() => null);
			const byStep = new Map(other.x.map((x, i) => [x, other.mean[i]]));
			return s.x.map((x) => byStep.get(x) ?? null);
		}
		if (settings.x === 'time') return s.time;
		if (settings.x === 'relative') return s.time.map((t) => (t - run.startMs) / 1000);
		return s.x;
	}

	/** Steps to load: the zoomed range in steps, found from a run's coarse data. */
	function stepWindow(run: ChartRun, full: [number, number]): [number, number] | null {
		if (!view) return full;
		const [lo, hi] = view;
		if (settings.x === 'step') {
			const from = Math.max(full[0], Math.floor(lo));
			const to = Math.min(full[1], Math.ceil(hi));
			return to >= from ? [from, to] : null;
		}
		const base = source.points(run.id, keyOf(run), full[0], full[1], width);
		if (!base) return null;
		const xs = xValues(run, base, full[0], full[1]);
		let first = Infinity;
		let last = -Infinity;
		xs.forEach((x, i) => {
			if (x !== null && x >= lo && x <= hi) {
				first = Math.min(first, base.x[i]);
				last = Math.max(last, base.x[i]);
			}
		});
		if (first > last) return null;
		const pad = 2 ** levelFor(full[1] - full[0] + 1, width);
		return [
			Math.max(full[0], Math.floor(first - pad)),
			Math.min(full[1], Math.ceil(last + pad))
		];
	}

	/** Each line's bucket size, the same averaging for all (lib/charts/levels.ts). */
	function bucketLevels(
		windows: { series: ChartSeries; runs: ChartRun[]; window: [number, number] }[]
	): Map<string, number> {
		const alongTime = settings.x === 'time' || settings.x === 'relative';
		const spans = windows.map(({ series: s, runs, window }): LineSpan => {
			if (!alongTime) return { id: s.id, window };
			// Where it is on the time axis, from its coarse points (loaded anyway).
			const base = source.points(runs[0].id, keyOf(runs[0]), window[0], window[1], width);
			const xs = base
				? xValues(runs[0], base, window[0], window[1]).filter(
						(v): v is number => v !== null && Number.isFinite(v)
					)
				: [];
			return { id: s.id, window, x: xs.length ? [Math.min(...xs), Math.max(...xs)] : null };
		});
		return sharedLevels(
			spans,
			width,
			alongTime,
			settings.x === 'step' || alongTime ? view : null
		);
	}

	const drawn = $derived.by(() => {
		if (!visible || width === 0) return null;
		const collected: {
			series: ChartSeries;
			runs: ChartRun[];
			buckets: Map<
				number,
				{ x: number[]; y: number[]; raw: number[]; lo: number; hi: number; n: number }
			>;
		}[] = [];
		let complete = true;
		// Looked at before anything is left out: a log scale depends on it.
		let negative = false;
		// Each series' steps to load (one range for all runs of a group: same buckets, so
		// they line up).
		const windows: { series: ChartSeries; runs: ChartRun[]; window: [number, number] }[] = [];
		for (const s of lineSeries) {
			const runs = s.runs.filter((r) => source.extentOf(r.id, keyOf(r)));
			if (!runs.length) continue;
			let [lo, hi] = [Infinity, -Infinity];
			for (const r of runs) {
				const e = source.extentOf(r.id, keyOf(r))!;
				[lo, hi] = [Math.min(lo, e.min), Math.max(hi, e.max)];
			}
			const window = stepWindow(runs[0], [lo, Math.max(hi, lo + 1)]);
			if (window) windows.push({ series: s, runs, window });
		}
		const levels = bucketLevels(windows);

		for (const { series: s, runs, window } of windows) {
			const level = levels.get(s.id);
			// Per step bucket: each run's x, smoothed and raw value, and bucket range.
			// eslint-disable-next-line svelte/prefer-svelte-reactivity -- local to this computation
			const buckets = new Map<
				number,
				{ x: number[]; y: number[]; raw: number[]; lo: number; hi: number; n: number }
			>();
			for (const r of runs) {
				const p = source.points(r.id, keyOf(r), window[0], window[1], width, level);
				if (!p) continue;
				complete &&= p.complete;
				const xs = xValues(r, p, window[0], window[1], level);
				const ys = smooth(p.mean, p.n, settings.smoothing);
				for (let i = 0; i < xs.length; i++) {
					const x = xs[i];
					const y = ys[i];
					if (x === null || !Number.isFinite(x) || y === null || p.mean[i] === null)
						continue;
					let b = buckets.get(p.x[i]);
					if (!b)
						buckets.set(
							p.x[i],
							(b = { x: [], y: [], raw: [], lo: Infinity, hi: -Infinity, n: 0 })
						);
					b.x.push(x);
					b.y.push(y);
					b.raw.push(p.mean[i]!);
					b.lo = Math.min(b.lo, p.min[i] ?? Infinity);
					b.hi = Math.max(b.hi, p.max[i] ?? -Infinity);
					b.n += p.n[i];
					negative ||= p.mean[i]! < 0 || (p.min[i] ?? 0) < 0;
				}
			}
			collected.push({ series: s, runs, buckets });
		}

		const log = wantLog && !negative;
		const positive = (v: number | null) => (log && v !== null && v <= 0 ? null : v);
		let hiddenAtZero = 0;
		const lines: Line[] = [];
		for (const { series: s, runs, buckets } of collected) {
			const rows: Row[] = [];
			let ascending = true;
			for (const step of [...buckets.keys()].sort((a, b) => a - b)) {
				const b = buckets.get(step)!;
				const x = b.x.reduce((a, v) => a + v, 0) / b.x.length;
				if (rows.length && x < rows[rows.length - 1].x) ascending = false;
				if (log && b.raw.every((v) => v === 0)) hiddenAtZero += b.n;
				if (runs.length === 1) {
					rows.push({
						x,
						y: positive(b.y[0]),
						raw: positive(b.raw[0]),
						min: positive(b.lo),
						max: positive(b.hi),
						n: 1,
						best: null
					});
				} else {
					const { mean, lo: low, hi: high } = aggregate(b.y, settings.spread);
					const raw = b.raw.reduce((a, v) => a + v, 0) / b.raw.length;
					rows.push({
						x,
						y: positive(mean),
						raw: positive(raw),
						min: positive(low),
						max: positive(high),
						n: b.y.length,
						best: null
					});
				}
			}
			// Best so far, from the unsmoothed values, in step order.
			if (meta.direction) {
				let best: number | null = null;
				for (const r of rows) {
					if (r.raw !== null) {
						best =
							best === null
								? r.raw
								: meta.direction === 'max'
									? Math.max(best, r.raw)
									: Math.min(best, r.raw);
					}
					r.best = best;
				}
			}
			if (rows.length) lines.push({ series: s, rows, ascending });
		}
		return { lines, complete, log, negative, hiddenAtZero };
	});

	const lines = $derived(drawn?.lines ?? []);
	const useLog = $derived(drawn?.log ?? false);
	const logBlocked = $derived(
		drawn?.negative ? "Log scale isn't possible: this metric has negative values" : null
	);

	const xDomain = $derived.by((): [number, number] => {
		if (view) return view;
		let lo = Infinity;
		let hi = -Infinity;
		if (settings.x === 'step') {
			for (const s of lineSeries) {
				for (const r of s.runs) {
					const e = source.extentOf(r.id, keyOf(r));
					if (e) [lo, hi] = [Math.min(lo, e.min), Math.max(hi, e.max)];
				}
			}
		} else {
			for (const line of lines) {
				for (const r of line.rows) [lo, hi] = [Math.min(lo, r.x), Math.max(hi, r.x)];
			}
		}
		if (!Number.isFinite(lo)) return [0, 1];
		return hi > lo ? [lo, hi] : [lo - 0.5, lo + 0.5];
	});

	/** y range of what is visible, band and unsmoothed lines included when drawn. */
	/**
	 * Curves through every point, not smoothing them (that's the smoothing setting): monotone,
	 * so they never overshoot a point. For lines going left to right only.
	 */
	const curve = $derived(appearance.current.curve === 'smooth' ? curveMonotoneX : undefined);
	/**
	 * A line's curve: none where its points are too close for one to show (more than one per
	 * 3 px), which also spares computing it, the costliest part of drawing a dense line.
	 */
	const curveOf = (line: Line) =>
		line.ascending && line.rows.length * 3 < width ? curve : undefined;

	/**
	 * Points drawn as dots, per line: all those in view when there are few (and the appearance
	 * settings want them), else only those with no neighbour to draw a line to.
	 */
	const dots = $derived(
		Object.fromEntries(
			lines.map((line) => {
				const inView = line.rows.filter(
					(r) => r.x >= xDomain[0] && r.x <= xDomain[1] && definedY(r)
				);
				const all = appearance.current.dots && inView.length < DOTS_BELOW;
				return [
					line.series.id,
					{ all, rows: all ? inView : isolatedPoints(line.rows, definedY) }
				];
			})
		)
	);

	const yDomain = $derived.by((): [number, number] | undefined => {
		// A zoomed range reaching 0 or below has no place on a log scale.
		if (yView && !(useLog && yView[0] <= 0)) return yView;
		let lo = Infinity;
		let hi = -Infinity;
		const take = (v: number | null) => {
			if (v === null || !Number.isFinite(v)) return;
			lo = Math.min(lo, v);
			hi = Math.max(hi, v);
		};
		const values: number[] = [];
		for (const line of lines) {
			for (const r of line.rows) {
				if (r.x < xDomain[0] || r.x > xDomain[1]) continue;
				take(r.y);
				if (r.y !== null) values.push(r.y);
				if (settings.smoothing > 0) take(r.raw);
				if (settings.band) {
					take(r.min);
					take(r.max);
				}
			}
			// Where lines cross the edges of the view: zoomed in between two points, that's
			// all there is of them to see.
			if (!line.ascending) continue;
			for (const edge of xDomain) {
				const at = crossing(line.rows, edge, (r) => r.y, useLog);
				take(at);
				if (at !== null) values.push(at);
				if (settings.smoothing > 0) take(crossing(line.rows, edge, (r) => r.raw, useLog));
			}
		}
		if (!Number.isFinite(lo)) return undefined;
		if (ignoreOutliers) {
			const robust = withoutOutliers(values);
			if (robust) return robust;
		}
		// Bounded metrics (0-1, 0-100%) keep their full range, unless on a log scale.
		if (meta.bounds && !useLog) {
			[lo, hi] = [meta.bounds[0] ?? lo, meta.bounds[1] ?? hi];
		}
		if (isFlat(lo, hi)) {
			return useLog
				? [lo / 2, hi * 2]
				: [lo - Math.abs(lo || 1) * 0.05, hi + Math.abs(hi || 1) * 0.05];
		}
		return [lo, hi];
	});

	/** All rows by x, for the tooltip's nearest-x lookup. */
	const merged = $derived(lines.flatMap((l) => l.rows).sort((a, b) => a.x - b.x));

	/** Each series' value at x (nearest bucket, only within its range), highest first. */
	function valuesAt(x: number) {
		const out: { series: ChartSeries; color: string; value: number; n: number }[] = [];
		for (const line of lines) {
			const rows = line.rows;
			let best: Row | undefined;
			if (line.ascending) {
				if (x < rows[0].x || x > rows[rows.length - 1].x) continue;
				let lo = 0;
				let hi = rows.length - 1;
				while (lo < hi) {
					const mid = (lo + hi) >> 1;
					if (rows[mid].x < x) lo = mid + 1;
					else hi = mid;
				}
				best = lo > 0 && x - rows[lo - 1].x < rows[lo].x - x ? rows[lo - 1] : rows[lo];
			} else {
				for (const r of rows)
					if (!best || Math.abs(r.x - x) < Math.abs(best.x - x)) best = r;
			}
			if (best?.y != null) {
				const color = colors[line.series.id];
				out.push({ series: line.series, color, value: best.y, n: best.n });
			}
		}
		return out.sort((a, b) => b.value - a.value);
	}

	const single = $derived(
		lineSeries.length === 1 && lineSeries[0].runs.length === 1 ? lines[0] : undefined
	);
	/** The last value up to the right of the view (rows can go past it, to draw the line). */
	const latest = $derived.by(() => {
		const rows = single?.rows ?? [];
		for (let i = rows.length - 1; i >= 0; i--) {
			if (rows[i].y !== null && rows[i].x <= xDomain[1]) return rows[i];
		}
		return null;
	});

	const definedY = (d: Row) => d.y !== null;
	const definedRaw = (d: Row) => d.raw !== null;
	const definedBand = (d: Row) => d.min !== null && d.max !== null;

	/**
	 * Theme colors as literal values. LayerChart memoizes the colors it resolves from CSS
	 * variables for canvas, so after a theme toggle they would go stale; literal colors
	 * need no resolution. Re-read on every mode change, a frame after the class flips.
	 */
	let themeTick = $state(0);
	$effect(() => {
		void mode.current;
		void appearance.current.palette;
		const frame = requestAnimationFrame(() => themeTick++);
		return () => cancelAnimationFrame(frame);
	});
	const resolve = $derived.by(() => {
		void themeTick;
		const style = getComputedStyle(document.documentElement);
		return (value: string) => {
			const name = /^var\((--[\w-]+)\)$/.exec(value.trim())?.[1];
			return name ? style.getPropertyValue(name).trim() : value;
		};
	});
	const grid = $derived(resolve('var(--chart-grid)'));
	const markerColor = $derived(resolve('var(--primary)'));
	/** Markers in view: all of them when few enough not to hide the data (zoom in for more);
	 * otherwise only the chosen one. */
	const shownMarkers = $derived.by(() => {
		if (settings.x !== 'step' || !appearance.current.checkpoints) return [];
		const inView = markers.filter((m) => m.step >= xDomain[0] && m.step <= xDomain[1]);
		return inView.length <= MAX_CHECKPOINT_LINES
			? inView
			: inView.filter((m) => m.step === selectedMarker);
	});
	/** Where a step is drawn, in pixels from the chart's left (the plot's padding included). */
	const markerPx = $derived((step: number) => {
		const [lo, hi] = xDomain;
		const inner = width - padLeft - 6;
		return hi > lo ? padLeft + ((step - lo) / (hi - lo)) * inner : padLeft;
	});
	/** The marker under the pointer. */
	let hoveredMarker = $state<ChartMarker | null>(null);
	/** Where a press started, and on which marker: a click there opens it, without zooming. */
	let pressed: { x: number; step: number | null } | null = null;

	function trackMarker(event: PointerEvent) {
		const box = (event.currentTarget as HTMLElement).getBoundingClientRect();
		trackCursor(event.clientX - box.left);
		if (!shownMarkers.length) return;
		hoveredMarker = nearestMarker(shownMarkers, event.clientX - box.left, markerPx);
	}

	// The x under the pointer, for the page's other charts to mark (and theirs, for this one).
	const me = Symbol('chart');
	function trackCursor(px: number) {
		const [lo, hi] = xDomain;
		const inner = width - padLeft - 6;
		const x = inner > 0 && hi > lo ? lo + ((px - padLeft) / inner) * (hi - lo) : null;
		moveCursor(x !== null && x >= lo && x <= hi ? x : null, settings.x, me);
	}
	const otherCursor = $derived(
		cursor.source !== me &&
			cursor.x !== null &&
			cursor.axis === settings.x &&
			cursor.x >= xDomain[0] &&
			cursor.x <= xDomain[1]
			? cursor.x
			: null
	);
	const label = $derived(resolve('var(--muted-foreground)'));
	const colors = $derived(Object.fromEntries(lineSeries.map((s) => [s.id, resolve(s.color)])));

	const formatX = $derived(xFormatter(settings.x, xDomain[0], xDomain[1]));
	const xTicks = $derived(
		settings.x === 'relative' || settings.x === 'time'
			? durationTicks(xDomain[0], xDomain[1], settings.x === 'time' ? 1000 : 1)
			: settings.x === 'step'
				? stepTicks(xDomain[0], xDomain[1])
				: 5
	);
	const unit = $derived(unitFor(described));
	const formatY = $derived(metricAxis(described, yDomain));
	const yTicks = $derived(
		useLog
			? (scale: { domain: () => number[] }) =>
					logTicks(...(scale.domain() as [number, number]))
			: unit
				? (scale: { domain: () => number[] }) =>
						unitTicks(unit, ...(scale.domain() as [number, number]))
				: distinctTicks(4)
	);
	/** Room for the longest y label (units make them long: "28.5 MiB"). */
	const padLeft = $derived.by(() => {
		if (!yDomain) return 40;
		const [lo, hi] = yDomain;
		const longest = Math.max(...[lo, hi, (lo + hi) / 2].map((v) => formatY(v).length));
		return Math.min(96, Math.max(32, 10 + longest * 6.5));
	});
	const logScale = scaleLog();

	function onBrushEnd(e: BrushEvent) {
		// Read the selection before reset() clears it.
		const active = e.brush.active;
		const [lo, hi] = e.brush.x;
		const [yLo, yHi] = e.brush.y;
		e.brush.reset();
		// A click on a checkpoint opens it (on click): the zoom stays.
		if (
			pressed?.step != null &&
			(!active || (typeof lo === 'number' && typeof hi === 'number' && hi - lo < 1))
		)
			return;
		if (!active || typeof lo !== 'number' || typeof hi !== 'number') return;
		const box = brushAxis === 'both' && typeof yLo === 'number' && typeof yHi === 'number';
		// Double-click selects the whole visible range: treat that as "zoom out".
		const full = view === null && lo <= xDomain[0] && hi >= xDomain[1];
		const tiny =
			settings.x === 'step' ? hi - lo < 1 : hi - lo <= (xDomain[1] - xDomain[0]) * 1e-6;
		if (tiny || (full && !box)) {
			if (view !== null || yView !== null) resetZoom();
			return;
		}
		if (box && isFlat(yLo, yHi)) return;
		zoomTo([lo, hi], box ? [yLo, yHi] : yView);
	}
	const brushAxis = $derived<'x' | 'both'>(boxZoom || shiftDrag ? 'both' : 'x');

	/** Sets one setting for this chart; the page's value again drops the override. */
	// Saving the chart: what it shows, or every point its runs logged (from the server).
	const fullData = $derived.by((): { url: string } | { reason: string } => {
		const runs: string[] = [];
		const keys: string[] = [];
		for (const s of lineSeries) {
			for (const r of s.runs) {
				if (!source.extentOf(r.id, keyOf(r))) continue;
				const logged = source.logged(r.id, keyOf(r));
				if (!logged)
					return { reason: 'A computed metric: save what the chart shows instead.' };
				if (logged.scale !== 1) {
					return {
						reason: 'Renamed with a factor: logged values differ from those shown.'
					};
				}
				if (!runs.includes(r.id)) runs.push(r.id);
				if (!keys.includes(logged.raw)) keys.push(logged.raw);
			}
		}
		const url = historyUrl(page.params.project ?? '', runs, keys);
		if (url) return { url };
		return {
			reason: runs.length
				? `More than ${MAX_EXPORT_RUNS} runs: select fewer to save all their points.`
				: 'Nothing logged yet.'
		};
	});

	/** What a saved image has besides the plot: title, what it shows, colors. */
	function imageHeader() {
		const style = getComputedStyle(card);
		const shows = [
			xLabel(settings.x),
			settings.smoothing > 0 && `smoothing ${settings.smoothing}`,
			useLog && 'log scale'
		];
		return {
			title: meta.label ?? title,
			subtitle: shows.filter(Boolean).join(' · '),
			colors: { background: style.backgroundColor, text: style.color, muted: label, grid },
			font: style.fontFamily
		};
	}

	async function saveImage() {
		const plot = card.querySelector('canvas');
		if (!plot) return;
		try {
			const image = await chartImage({
				plot,
				...imageHeader(),
				legend: lines.map((l) => ({ name: l.series.name, color: colors[l.series.id] }))
			});
			save(image, fileName(title, 'png'));
		} catch (err) {
			notifyError(err, "Couldn't save the image");
		}
	}

	function saveSvg() {
		const box = card.querySelector('canvas')?.getBoundingClientRect();
		if (!box) return;
		const svg = chartSvg({
			...imageHeader(),
			width: box.width,
			height: box.height,
			padding: { top: 6, right: 6, bottom: 20, left: padLeft },
			xDomain,
			yDomain: yDomain ?? [0, 1],
			log: useLog,
			nice: !yView && !ignoreOutliers,
			xTicks,
			yTicks,
			formatX,
			formatY,
			lines: lines.map((l) => ({
				name: l.series.name,
				color: colors[l.series.id],
				group: l.series.runs.length > 1,
				rows: l.rows,
				dots: dots[l.series.id].all,
				curved: !!curveOf(l)
			})),
			show: {
				band: settings.band,
				raw: settings.smoothing > 0,
				best: settings.best && !!meta.direction
			}
		});
		save(new Blob([svg], { type: 'image/svg+xml' }), fileName(title, 'svg'));
	}

	function saveShown() {
		const csv = shownCsv(
			lines.map((l) => ({ name: l.series.name, rows: l.rows })),
			settings.x,
			xDomain,
			{ smoothed: settings.smoothing > 0, band: settings.band }
		);
		save(new Blob([csv], { type: 'text/csv' }), fileName(title, 'csv'));
	}

	function change<K extends keyof ChartOverride>(key: K, value: ChartOverride[K]) {
		const next: ChartOverride = { ...override, [key]: value };
		if (pageSettings[key] === value) delete next[key];
		onOverride?.(Object.keys(next).length ? next : null);
	}
</script>

<section
	bind:this={card}
	class={[
		'group/chart flex min-w-0 flex-col bg-card p-3 pb-1 text-card-foreground',
		// Full screen: room on the right for the dialog's close button.
		fullscreen ? 'h-full pr-12' : 'rounded-xl border shadow-xs'
	]}
	onpointerenter={() => (hovered = true)}
	onpointerleave={() => (hovered = false)}
	aria-label={`${metric} chart`}
>
	<header class="flex min-h-7 items-center gap-2">
		<h3
			class="flex min-w-0 items-center gap-1 truncate text-sm font-medium"
			title={[metric, meta.description].filter(Boolean).join(' — ')}
		>
			{#if computed}<span
					class="shrink-0 font-serif text-xs text-primary italic"
					title="Computed metric (Metrics tab)">ƒ</span
				>{/if}
			{#if href}
				<!-- eslint-disable svelte/no-navigation-without-resolve -- resolved by the caller -->
				<a
					class="truncate hover:underline"
					{href}
					title="Settings of this metric"
					onclick={rememberWayBack}>{meta.label ?? title}</a
				>
				<!-- eslint-enable svelte/no-navigation-without-resolve -->
			{:else}
				<span class="truncate">{meta.label ?? title}</span>
			{/if}
		</h3>
		{#if fromKey}
			<span class="shrink-0 truncate text-xs text-muted-foreground" title="Read from">
				← {fromKey}
			</span>
		{/if}
		{#if drawn && !drawn.complete}
			<span class="size-1.5 animate-pulse rounded-full bg-muted-foreground" title="Loading"
			></span>
		{/if}
		<span class="ml-auto font-mono text-xs text-muted-foreground tabular-nums">
			{#if latest}{formatMetric(described, latest.y)}{/if}
		</span>
		{#if drawn?.hiddenAtZero}
			<span
				class="shrink-0 text-xs text-muted-foreground tabular-nums"
				title="A log scale can't show 0"
			>
				{drawn.hiddenAtZero.toLocaleString('en')} at 0 hidden
			</span>
		{/if}
		<ChartToolbar
			log={useLog}
			{logBlocked}
			onLog={() => (logChoice = !wantLog)}
			box={boxZoom}
			onBox={() => (boxZoom = !boxZoom)}
			outliers={ignoreOutliers}
			onOutliers={() => {
				ignoreOutliers = !ignoreOutliers;
				yView = null;
			}}
			canGoBack={zoomHistory.length > 0}
			onBack={zoomBack}
			zoomed={view !== null || yView !== null}
			onReset={resetZoom}
			onFullscreen={fullscreen ? undefined : () => (expanded = true)}
		>
			<DropdownMenu.Root>
				<DropdownMenu.Trigger
					class="relative rounded-md p-1 text-muted-foreground opacity-0 group-hover/chart:opacity-100 hover:bg-muted hover:text-foreground focus-visible:opacity-100 data-[state=open]:opacity-100 [@media(hover:none)]:opacity-100"
					aria-label={`Save the ${title} chart`}
					title="Save this chart"
				>
					<Download class="size-3.5" />
				</DropdownMenu.Trigger>
				<DropdownMenu.Content align="end" class="w-64">
					<DropdownMenu.Label>Save this chart</DropdownMenu.Label>
					<DropdownMenu.Item onSelect={saveImage}>Image (PNG)</DropdownMenu.Item>
					<DropdownMenu.Item onSelect={saveSvg} class="flex-col items-start gap-0">
						Vector image (SVG)
						<span class="text-xs text-muted-foreground">
							Sharp at any size, editable in a vector editor
						</span>
					</DropdownMenu.Item>
					<DropdownMenu.Item onSelect={saveShown} class="flex-col items-start gap-0">
						Data as shown (CSV)
						<span class="text-xs text-muted-foreground">
							Downsampled points in view, as drawn
						</span>
					</DropdownMenu.Item>
					<DropdownMenu.Item
						disabled={'reason' in fullData}
						onSelect={() => {
							if ('url' in fullData)
								save(fullData.url, fileName(`${title}-all`, 'csv'));
						}}
						class="flex-col items-start gap-0"
					>
						Every logged point (CSV)
						<span class="text-xs text-muted-foreground">
							{'reason' in fullData
								? fullData.reason
								: 'All steps of these runs, as logged'}
						</span>
					</DropdownMenu.Item>
				</DropdownMenu.Content>
			</DropdownMenu.Root>
			{#if onOverride}
				<DropdownMenu.Root>
					<DropdownMenu.Trigger
						class={[
							'relative rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:opacity-100 data-[state=open]:opacity-100',
							!overridden && 'opacity-0 group-hover/chart:opacity-100'
						]}
						aria-label={`${title} chart settings`}
						title={overridden
							? 'Chart settings (changed for this chart)'
							: 'Chart settings'}
					>
						<SlidersHorizontal class="size-3.5" />
						{#if overridden}
							<span
								class="absolute top-0.5 right-0.5 size-1.5 rounded-full bg-primary"
							></span>
						{/if}
					</DropdownMenu.Trigger>
					<DropdownMenu.Content align="end" class="w-56">
						<DropdownMenu.Label>This chart</DropdownMenu.Label>
						<DropdownMenu.Sub>
							<DropdownMenu.SubTrigger>
								X axis <span class="ml-auto truncate pl-2 text-muted-foreground"
									>{xLabel(settings.x)}</span
								>
							</DropdownMenu.SubTrigger>
							<DropdownMenu.SubContent class="max-h-72 overflow-y-auto">
								<DropdownMenu.RadioGroup
									value={settings.x}
									onValueChange={(x) => change('x', x as XAxis)}
								>
									{#each xOptions as x (x)}
										<DropdownMenu.RadioItem value={x}
											>{xLabel(x)}</DropdownMenu.RadioItem
										>
									{/each}
								</DropdownMenu.RadioGroup>
							</DropdownMenu.SubContent>
						</DropdownMenu.Sub>
						<DropdownMenu.Sub>
							<DropdownMenu.SubTrigger>
								Smoothing <span
									class="ml-auto pl-2 font-mono text-xs text-muted-foreground"
									>{settings.smoothing.toFixed(2)}</span
								>
							</DropdownMenu.SubTrigger>
							<DropdownMenu.SubContent>
								<DropdownMenu.RadioGroup
									value={String(settings.smoothing)}
									onValueChange={(v) => change('smoothing', Number(v))}
								>
									{#each SMOOTHING_PRESETS as w (w)}
										<DropdownMenu.RadioItem value={String(w)}>
											{w === 0 ? 'Off' : w.toFixed(2)}
										</DropdownMenu.RadioItem>
									{/each}
								</DropdownMenu.RadioGroup>
							</DropdownMenu.SubContent>
						</DropdownMenu.Sub>
						<DropdownMenu.CheckboxItem
							checked={settings.band}
							closeOnSelect={false}
							onCheckedChange={(on) => change('band', on)}
						>
							Range band
						</DropdownMenu.CheckboxItem>
						<DropdownMenu.Separator />
						<DropdownMenu.Item
							disabled={!overridden}
							onSelect={() => onOverride?.(null)}
						>
							Use the page's settings
						</DropdownMenu.Item>
						{#if onRename && !computed && !members}
							<DropdownMenu.Separator />
							<DropdownMenu.Item onSelect={() => onRename(metric)}>
								Rename in this run…
							</DropdownMenu.Item>
						{/if}
					</DropdownMenu.Content>
				</DropdownMenu.Root>
			{/if}
		</ChartToolbar>
	</header>

	<div
		class={[
			'relative w-full',
			fullscreen ? 'min-h-0 flex-1' : CHART_SIZES[appearance.current.chartSize].height,
			hoveredMarker && onMarker && 'cursor-pointer'
		]}
		bind:clientWidth={width}
		ondblclickcapture={(e) => {
			// Before the brush, which would take it as "select everything".
			e.stopPropagation();
			resetZoom();
		}}
		onpointerdowncapture={(e) => {
			shiftDrag = e.shiftKey;
			pressed = { x: e.clientX, step: hoveredMarker?.step ?? null };
		}}
		onpointermove={trackMarker}
		onpointerleave={() => {
			hoveredMarker = null;
			moveCursor(null, null, me);
		}}
		onclick={(e) => {
			const step = pressed?.step;
			if (step != null && Math.abs(e.clientX - pressed!.x) < 4) onMarker?.(step);
			pressed = null;
		}}
		role="presentation"
	>
		{#if otherCursor !== null}
			<!-- Where the pointer is on another chart of the page. Over the canvas rather than
			     on it: drawn there, every chart would redraw all its lines on each move. -->
			<div
				class="pointer-events-none absolute top-1.5 bottom-5 z-10 w-px bg-muted-foreground/55"
				style:left={`${markerPx(otherCursor)}px`}
			></div>
		{/if}
		{#if hoveredMarker}
			{@const px = markerPx(hoveredMarker.step)}
			{@const flip = px > width - 200}
			<div
				class="pointer-events-none absolute top-1 z-10 rounded-md border bg-popover px-2 py-1 text-xs whitespace-nowrap text-popover-foreground shadow-sm"
				style:left={`${px}px`}
				style:transform={flip ? 'translateX(calc(-100% - 6px))' : 'translateX(6px)'}
			>
				<p class="font-medium">{hoveredMarker.title}</p>
				<p class="text-muted-foreground">{hoveredMarker.detail}</p>
				{#if onMarker}<p class="text-muted-foreground">Click to open it</p>{/if}
			</div>
		{/if}
		{#if drawn}
			<Chart
				data={merged}
				x="x"
				y="y"
				{xDomain}
				{yDomain}
				extents={yDomain ? { x: xDomain, y: yDomain } : { x: xDomain }}
				yScale={useLog ? logScale : undefined}
				yNice={!yView && !ignoreOutliers}
				clip
				padding={{ top: 6, right: 6, bottom: 20, left: padLeft }}
				axis
				grid={{ x: false, y: true, stroke: grid, yTicks }}
				highlight={{ points: false, lines: true }}
				tooltipContext={{ mode: 'bisect-x' }}
				brush={{
					axis: brushAxis,
					// The brush only takes its axis when created, which draws a box as a full-height band.
					onBrushStart: (e) => (e.brush.axis = brushAxis),
					onBrushEnd
				}}
				props={{
					xAxis: { format: formatX, ticks: xTicks, tickLabelProps: { fill: label } },
					yAxis: {
						format: formatY,
						ticks: yTicks,
						tickLabelProps: { fill: label }
					}
				}}
			>
				{#snippet belowMarks()}
					{#each shownMarkers as m (m.step)}
						{@const lit = m.step === hoveredMarker?.step || m.step === selectedMarker}
						<Rule
							x={m.step}
							stroke={lit ? markerColor : label}
							strokeWidth={lit ? 2 : 1}
							opacity={lit ? 0.9 : 0.45}
							class={lit ? undefined : '[stroke-dasharray:3_3]'}
						/>
					{/each}
					{#if settings.band}
						{#each lines as line (line.series.id)}
							<Area
								data={line.rows}
								curve={curveOf(line)}
								x="x"
								y0="min"
								y1="max"
								defined={definedBand}
								fill={colors[line.series.id]}
								opacity={line.series.runs.length > 1
									? 0.2
									: lines.length > 1
										? 0.1
										: 0.16}
								line={false}
							/>
						{/each}
					{/if}
					{#if settings.smoothing > 0}
						{#each lines as line (line.series.id)}
							<Spline
								data={line.rows}
								curve={curveOf(line)}
								x="x"
								y="raw"
								defined={definedRaw}
								stroke={colors[line.series.id]}
								strokeWidth={1}
								opacity={0.25}
								fill="none"
							/>
						{/each}
					{/if}
				{/snippet}
				{#snippet marks()}
					{#if settings.best && meta.direction}
						{#each lines as line (line.series.id)}
							<Spline
								data={line.rows}
								curve={curveOf(line)}
								x="x"
								y="best"
								defined={(d: Row) => d.best !== null}
								stroke={colors[line.series.id]}
								strokeWidth={1.25}
								class="[stroke-dasharray:4_3]"
								opacity={0.8}
								fill="none"
							/>
						{/each}
					{/if}
					{#each lines as line (line.series.id)}
						<Spline
							data={line.rows}
							curve={curveOf(line)}
							x="x"
							y="y"
							defined={definedY}
							stroke={colors[line.series.id]}
							strokeWidth={shownHighlight === line.series.id
								? 2.5
								: line.series.runs.length > 1
									? 2
									: 1.5}
							opacity={shownHighlight && shownHighlight !== line.series.id ? 0.15 : 1}
							fill="none"
						/>
						<Points
							data={dots[line.series.id].rows}
							x="x"
							y="y"
							r={dots[line.series.id].all ? 2.5 : 3}
							fill={colors[line.series.id]}
							opacity={shownHighlight && shownHighlight !== line.series.id ? 0.15 : 1}
						/>
					{/each}
				{/snippet}
				{#snippet tooltip()}
					{#if hovered}
						<Tooltip.Root
							variant="none"
							class="max-w-80 rounded-lg border bg-popover px-2.5 py-1.5 text-xs text-popover-foreground shadow-md"
						>
							{#snippet children({ data })}
								{@const values = valuesAt(data.x)}
								<Tooltip.Header value={xTitle(settings.x, data.x)} />
								<Tooltip.List>
									{#each values.slice(0, MAX_TOOLTIP_ROWS) as v (v.series.id)}
										<Tooltip.Item
											label={lineSeries.length > 1 || v.series.runs.length > 1
												? v.series.runs.length > 1
													? `${v.series.name} (mean of ${v.n})`
													: v.series.name
												: title}
											value={formatMetric(described, v.value)}
											color={v.color}
											classes={{ label: 'truncate' }}
										/>
									{/each}
								</Tooltip.List>
								{#if values.length > MAX_TOOLTIP_ROWS}
									<p class="mt-1 text-muted-foreground">
										+{values.length - MAX_TOOLTIP_ROWS} more
									</p>
								{/if}
							{/snippet}
						</Tooltip.Root>
					{/if}
				{/snippet}
			</Chart>
		{/if}
	</div>
</section>

{#if expanded}
	<Dialog.Root open onOpenChange={(open) => !open && (expanded = false)}>
		<Dialog.Content
			class="flex h-[calc(100dvh-2rem)] w-[calc(100vw-2rem)] max-w-none flex-col gap-0 p-2 sm:max-w-none"
		>
			<Dialog.Title class="sr-only">{title}</Dialog.Title>
			<Dialog.Description class="sr-only">The {title} chart, full screen</Dialog.Description>
			<MetricChart
				{highlight}
				{series}
				{metric}
				{members}
				{title}
				{href}
				{source}
				{onRename}
				settings={pageSettings}
				{override}
				{onOverride}
				{xOptions}
				bind:view={sharedView}
				{markers}
				{selectedMarker}
				onMarker={onMarker &&
					((step) => {
						expanded = false;
						onMarker(step);
					})}
				fullscreen
			/>
		</Dialog.Content>
	</Dialog.Root>
{/if}
