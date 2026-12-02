// A chart's lines from its runs' downsampled points: each series' runs bucket by bucket
// (smoothed, a group's runs aggregated), then made ready to draw (log scale, best so far).
// Pure: run on the page or in a worker (lines.worker.ts), and cached line by line by the
// chart (lines-cache.svelte.ts), so a change to one series doesn't redo the others.

import { aggregate, smooth, type Spread } from './math.js';

/** One run of a series: its points, and where each lands on the x-axis (null: nowhere). */
export type RunInput = {
	/** Bucket steps (what pairs a group's runs). */
	step: number[];
	n: number[];
	mean: (number | null)[];
	min: (number | null)[];
	max: (number | null)[];
	x: (number | null)[];
};

export type CollectOptions = { smoothing: number; spread: Spread };

/** A series' rows before the log scale and best-so-far: what costs, cached. */
export type Collected = {
	x: number[];
	y: (number | null)[];
	raw: (number | null)[];
	min: (number | null)[];
	max: (number | null)[];
	/** Runs behind each row (groups), or 1. */
	runs: number[];
	/** Points of each row whose values are all 0 (hidden on a log scale). */
	zeros: number[];
	ascending: boolean;
	/** Some value or bound below 0: no log scale. */
	negative: boolean;
};

/** Every run's buckets, merged step by step: one run as it is, several as their aggregate. */
export function collect(runs: RunInput[], { smoothing, spread }: CollectOptions): Collected {
	type Bucket = { x: number[]; y: number[]; raw: number[]; lo: number; hi: number; n: number };
	const buckets = new Map<number, Bucket>();
	let negative = false;
	for (const r of runs) {
		const ys = smooth(r.mean, r.n, smoothing);
		for (let i = 0; i < r.x.length; i++) {
			const x = r.x[i];
			const y = ys[i];
			const mean = r.mean[i];
			if (x === null || !Number.isFinite(x) || y === null || mean === null) continue;
			let b = buckets.get(r.step[i]);
			if (!b)
				buckets.set(r.step[i], (b = { x: [], y: [], raw: [], lo: Infinity, hi: -Infinity, n: 0 }));
			b.x.push(x);
			b.y.push(y);
			b.raw.push(mean);
			b.lo = Math.min(b.lo, r.min[i] ?? Infinity);
			b.hi = Math.max(b.hi, r.max[i] ?? -Infinity);
			b.n += r.n[i];
			negative ||= mean < 0 || (r.min[i] ?? 0) < 0;
		}
	}
	const out: Collected = {
		x: [],
		y: [],
		raw: [],
		min: [],
		max: [],
		runs: [],
		zeros: [],
		ascending: true,
		negative
	};
	const one = runs.length === 1;
	for (const step of [...buckets.keys()].sort((a, b) => a - b)) {
		const b = buckets.get(step)!;
		const x = b.x.reduce((a, v) => a + v, 0) / b.x.length;
		if (out.x.length && x < out.x[out.x.length - 1]) out.ascending = false;
		out.x.push(x);
		out.zeros.push(b.raw.every((v) => v === 0) ? b.n : 0);
		if (one) {
			out.y.push(b.y[0]);
			out.raw.push(b.raw[0]);
			out.min.push(b.lo);
			out.max.push(b.hi);
			out.runs.push(1);
		} else {
			const { mean, lo, hi } = aggregate(b.y, spread);
			out.y.push(mean);
			out.raw.push(b.raw.reduce((a, v) => a + v, 0) / b.raw.length);
			out.min.push(lo);
			out.max.push(hi);
			out.runs.push(b.y.length);
		}
	}
	return out;
}

/** One bucket of one line, as drawn (see MetricChart). */
export type Row = {
	x: number;
	y: number | null;
	raw: number | null;
	min: number | null;
	max: number | null;
	n: number;
	best: number | null;
};

/** Rows to draw: on a log scale, values at or below 0 left out; the best so far, if a
 * direction is known. Also how many points the log scale hid. */
export function finish(
	c: Collected,
	log: boolean,
	direction: 'min' | 'max' | null
): { rows: Row[]; hiddenAtZero: number } {
	const positive = (v: number | null) => (log && v !== null && v <= 0 ? null : v);
	const rows: Row[] = [];
	let hiddenAtZero = 0;
	let best: number | null = null;
	for (let i = 0; i < c.x.length; i++) {
		if (log) hiddenAtZero += c.zeros[i];
		const raw = positive(c.raw[i]);
		if (direction && raw !== null) {
			best = best === null ? raw : direction === 'max' ? Math.max(best, raw) : Math.min(best, raw);
		}
		rows.push({
			x: c.x[i],
			y: positive(c.y[i]),
			raw,
			min: positive(c.min[i]),
			max: positive(c.max[i]),
			n: c.runs[i],
			best: direction ? best : null
		});
	}
	return { rows, hiddenAtZero };
}
