// What lines are made of, with nothing of the page in it: usable in a worker (lines.worker.ts).

/**
 * Debiased exponential moving average over downsampled buckets: a bucket of `n` points
 * decays the average as much as `n` single points would, so smoothing looks the same at
 * every zoom level. Empty buckets stay gaps.
 */
export function smooth(mean: (number | null)[], n: number[], weight: number): (number | null)[] {
	if (weight <= 0) return mean;
	let average = 0;
	let norm = 0;
	return mean.map((value, i) => {
		if (value === null || n[i] === 0) return null;
		const decay = weight ** n[i];
		average = average * decay + (1 - decay) * value;
		norm = norm * decay + (1 - decay);
		return average / norm;
	});
}

/** How a group's runs spread at one step: their range, or one standard deviation. */
export type Spread = 'range' | 'std';

/** Mean, and the band for `spread`, of the values of a group at one step. */
export function aggregate(values: number[], spread: Spread) {
	const n = values.length;
	const mean = values.reduce((a, b) => a + b, 0) / n;
	if (spread === 'range') return { mean, lo: Math.min(...values), hi: Math.max(...values) };
	const std = n > 1 ? Math.sqrt(values.reduce((a, v) => a + (v - mean) ** 2, 0) / (n - 1)) : 0;
	return { mean, lo: mean - std, hi: mean + std };
}
