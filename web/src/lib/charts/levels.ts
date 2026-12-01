// How much each line of a chart is averaged: the same for all of them, whatever their length.
// A short run read with smaller buckets than a long one would look noisier for no reason.

import { levelFor } from './tiles.svelte.js';

export type LineSpan = {
	id: string;
	/** Steps loaded for it. */
	window: [number, number];
	/** Where it is along the x axis (for a time axis), in its units; null if unknown. */
	x?: [number, number] | null;
};

/**
 * The bucket level of each line. Along steps (or another metric): one level for the chart,
 * from the steps across its width (`view`, zoomed, else all lines together). Along time, lines
 * log at their own pace: each gets the level that gives it as many buckets per pixel as the
 * others, from the share of the axis it covers.
 */
export function sharedLevels(
	lines: LineSpan[],
	width: number,
	alongTime: boolean,
	view: [number, number] | null
): Map<string, number> {
	const out = new Map<string, number>();
	if (!lines.length || width <= 0) return out;
	if (!alongTime) {
		let [lo, hi] = [Infinity, -Infinity];
		for (const { window } of lines) [lo, hi] = [Math.min(lo, window[0]), Math.max(hi, window[1])];
		const steps = view ? view[1] - view[0] : hi - lo;
		const level = levelFor(Math.max(1, steps) + 1, width);
		for (const { id } of lines) out.set(id, level);
		return out;
	}
	const known = lines.flatMap((l) => (l.x && l.x[1] >= l.x[0] ? [l.x] : []));
	const [d0, d1] = view ?? [
		Math.min(...known.map((x) => x[0])),
		Math.max(...known.map((x) => x[1]))
	];
	for (const { id, window, x } of lines) {
		const share = x && d1 > d0 ? (Math.min(x[1], d1) - Math.max(x[0], d0)) / (d1 - d0) : 1;
		const pixels = Math.max(1, width * Math.min(1, Math.max(0, share)));
		out.set(id, levelFor(window[1] - window[0] + 1, pixels));
	}
	return out;
}
