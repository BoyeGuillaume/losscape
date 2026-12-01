// What a metric goes with among the settings that differ between runs: Compare's Effects.
//
// Plain statistics, honest with few runs (5 to 40): a rank correlation for numbers, how far
// apart the categories' results are for the others, both from 0 (nothing) to 1. Runs that
// differ only by their seed are repeats of one setting: they count once, as their mean, so
// seed noise isn't taken for an effect. Settings always changed together can't be told apart:
// they're one row.

import type { RunSummary } from '#lib/api/types.js';
import { flatRun } from '#lib/filter.js';
import { metricValue, SEED } from './board.js';

type Scalar = string | number | boolean;

/** A value of a setting, as one run had it (missing: the run doesn't set it). */
const MISSING = '∅';

export type Level = {
	value: Scalar;
	/** The metric over the runs with that value. */
	mean: number;
	min: number;
	max: number;
	runs: number;
};

export type Effect = {
	/** The setting; several when they were always changed together. */
	keys: string[];
	kind: 'number' | 'category';
	/** How closely the metric follows it: 0 (not at all) to 1. */
	score: number;
	/** Numbers: the metric rises (1) or falls (-1) as the value rises; null when it doesn't go
	 * one way (best in the middle, say). */
	direction: 1 | -1 | null;
	/** Settings tried (repeats counted once), and the runs behind them. */
	groups: number;
	runs: number;
	/** Each value, in order, with the metric's mean and range there. */
	levels: Level[];
};

export type Analysis = {
	/** Runs with the metric. */
	runs: number;
	/** Settings that differ (keys, seeds aside). */
	settings: number;
	/** Distinct combinations of them, and how many were run more than once. */
	groups: number;
	repeated: number;
	/** Keys taken as seeds. */
	seeds: string[];
	/** Strongest first. */
	effects: Effect[];
};

type Row = { run: RunSummary; y: number; config: Map<string, unknown> };

const isScalar = (v: unknown): v is Scalar =>
	typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean';

/** Ranks, ties sharing the mean of theirs. */
function ranks(values: number[]): number[] {
	const order = values.map((v, i) => [v, i] as const).sort((a, b) => a[0] - b[0]);
	const out = new Array<number>(values.length);
	for (let i = 0; i < order.length;) {
		let j = i;
		while (j + 1 < order.length && order[j + 1][0] === order[i][0]) j++;
		for (let k = i; k <= j; k++) out[order[k][1]] = (i + j) / 2;
		i = j + 1;
	}
	return out;
}

function pearson(xs: number[], ys: number[]): number {
	const n = xs.length;
	const mx = xs.reduce((a, b) => a + b, 0) / n;
	const my = ys.reduce((a, b) => a + b, 0) / n;
	let sxy = 0;
	let sxx = 0;
	let syy = 0;
	for (let i = 0; i < n; i++) {
		sxy += (xs[i] - mx) * (ys[i] - my);
		sxx += (xs[i] - mx) ** 2;
		syy += (ys[i] - my) ** 2;
	}
	return sxx === 0 || syy === 0 ? 0 : sxy / Math.sqrt(sxx * syy);
}

/** Spearman's rank correlation, -1 to 1. */
export const spearman = (xs: number[], ys: number[]) => pearson(ranks(xs), ranks(ys));

/** How far apart the groups' means are, against all the spread (the correlation ratio). */
export function correlationRatio(groups: number[][]): number {
	const all = groups.flat();
	const mean = all.reduce((a, b) => a + b, 0) / all.length;
	const total = all.reduce((a, v) => a + (v - mean) ** 2, 0);
	if (total === 0) return 0;
	const between = groups.reduce((a, g) => {
		const m = g.reduce((s, v) => s + v, 0) / g.length;
		return a + g.length * (m - mean) ** 2;
	}, 0);
	return Math.sqrt(between / total);
}

const textOf = (v: Scalar | typeof MISSING) => String(v);

/** Whether two settings always went together: each value of one with only one of the other. */
function together(rows: Row[], a: string, b: string): boolean {
	const ab = new Map<string, string>();
	const ba = new Map<string, string>();
	for (const r of rows) {
		const va = textOf((r.config.get(a) as Scalar | undefined) ?? MISSING);
		const vb = textOf((r.config.get(b) as Scalar | undefined) ?? MISSING);
		if ((ab.get(va) ?? vb) !== vb || (ba.get(vb) ?? va) !== va) return false;
		ab.set(va, vb);
		ba.set(vb, va);
	}
	return true;
}

/** Settings of these runs and what `metric` goes with among them. */
export function analyzeEffects(runs: RunSummary[], metric: string): Analysis {
	const rows: Row[] = runs.flatMap((run) => {
		const y = metricValue(run, metric);
		return y === null ? [] : [{ run, y, config: flatRun(run).config }];
	});

	// Keys with scalar values that differ; all-different text (paths, ids) says nothing.
	const valuesOf = new Map<string, Scalar[]>();
	for (const r of rows) {
		for (const [key, value] of r.config) {
			if (!isScalar(value)) continue;
			const list = valuesOf.get(key) ?? [];
			list.push(value);
			valuesOf.set(key, list);
		}
	}
	const varied = [...valuesOf]
		.filter(([, values]) => {
			const distinct = new Set(values.map(String)).size;
			const allDifferentText =
				values.length > 2 &&
				distinct === values.length &&
				values.every((v) => typeof v === 'string');
			return distinct > 1 && !allDifferentText;
		})
		.map(([key]) => key)
		.sort();
	const seeds = varied.filter((k) => SEED.test(k));
	const settings = varied.filter((k) => !SEED.test(k));

	// Repeats: the same settings (seeds aside) make one group.
	const signature = (r: Row) =>
		JSON.stringify(settings.map((k) => textOf((r.config.get(k) as Scalar) ?? MISSING)));
	const groupOf = new Map<string, Row[]>();
	for (const r of rows) {
		const s = signature(r);
		groupOf.set(s, [...(groupOf.get(s) ?? []), r]);
	}
	const groups = [...groupOf.values()].map((members) => ({
		members,
		mean: members.reduce((a, m) => a + m.y, 0) / members.length
	}));

	// Changed together: one row for them, named by all.
	const clusters: string[][] = [];
	for (const key of settings) {
		const cluster = clusters.find((c) => together(rows, c[0], key));
		if (cluster) cluster.push(key);
		else clusters.push([key]);
	}

	const effects: Effect[] = [];
	for (const keys of clusters) {
		const key = keys[0];
		// Per group: its value of the setting and its mean.
		const points = groups.flatMap((g) => {
			const v = g.members[0].config.get(key);
			return isScalar(v) ? [{ v, y: g.mean, members: g.members }] : [];
		});
		if (points.length < 2) continue;
		const numeric = points.every((p) => typeof p.v === 'number');
		const byValue = new Map<string, { value: Scalar; groupMeans: number[]; ys: number[] }>();
		for (const p of points) {
			const id = textOf(p.v);
			const entry = byValue.get(id) ?? { value: p.v, groupMeans: [], ys: [] };
			entry.groupMeans.push(p.y);
			entry.ys.push(...p.members.map((m) => m.y));
			byValue.set(id, entry);
		}
		if (byValue.size < 2) continue;

		let score: number;
		let direction: 1 | -1 | null = null;
		if (numeric && byValue.size > 2) {
			const rho = spearman(
				points.map((p) => p.v as number),
				points.map((p) => p.y)
			);
			// Not always one way (a learning rate, best in the middle): how far apart the
			// values' results are against the spread of runs at one value, when some value has
			// several runs to measure that spread with.
			const levels = [...byValue.values()];
			const eta = levels.some((e) => e.ys.length > 1)
				? correlationRatio(levels.map((e) => e.ys))
				: 0;
			score = Math.max(Math.abs(rho), eta);
			// One way when that's most of it; else no direction, its best value tells.
			if (Math.abs(rho) >= eta - 0.15) direction = rho > 0 ? 1 : rho < 0 ? -1 : null;
		} else {
			score = correlationRatio([...byValue.values()].map((e) => e.groupMeans));
			if (numeric) {
				// Two values: which way, from the lower to the higher.
				const [lo, hi] = [...byValue.values()].sort(
					(a, b) => (a.value as number) - (b.value as number)
				);
				const d = mean(hi.groupMeans) - mean(lo.groupMeans);
				direction = d > 0 ? 1 : d < 0 ? -1 : null;
			}
		}
		const levels = [...byValue.values()]
			.map((e): Level => ({
				value: e.value,
				mean: mean(e.ys),
				min: Math.min(...e.ys),
				max: Math.max(...e.ys),
				runs: e.ys.length
			}))
			.sort((a, b) =>
				numeric
					? (a.value as number) - (b.value as number)
					: String(a.value).localeCompare(String(b.value), undefined, { numeric: true })
			);
		effects.push({
			keys,
			kind: numeric ? 'number' : 'category',
			score,
			direction,
			groups: points.length,
			runs: points.reduce((a, p) => a + p.members.length, 0),
			levels
		});
	}
	effects.sort((a, b) => b.score - a.score || b.groups - a.groups);

	return {
		runs: rows.length,
		settings: settings.length,
		groups: groups.length,
		repeated: groups.filter((g) => g.members.length > 1).length,
		seeds,
		effects
	};
}

const mean = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length;
