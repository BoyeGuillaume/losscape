import { describe, expect, it } from 'vitest';

import { collect, finish, type RunInput } from './lines.js';

const run = (step: number[], mean: (number | null)[], extra: Partial<RunInput> = {}): RunInput => ({
	step,
	n: step.map(() => 1),
	mean,
	min: mean,
	max: mean,
	x: step,
	...extra
});

describe('a series made of its runs', () => {
	it('is one run as it is', () => {
		const c = collect([run([0, 1, 2], [3, null, 1])], { smoothing: 0, spread: 'range' });
		expect(c.x).toEqual([0, 2]); // gaps left out
		expect(c.y).toEqual([3, 1]);
		expect(c.ascending).toBe(true);
		expect(c.negative).toBe(false);
	});

	it('is a group as its mean, and the spread of its runs', () => {
		const c = collect([run([0, 1], [1, 3]), run([0, 1], [3, 5])], {
			smoothing: 0,
			spread: 'range'
		});
		expect(c.y).toEqual([2, 4]);
		expect(c.min).toEqual([1, 3]);
		expect(c.max).toEqual([3, 5]);
		expect(c.runs).toEqual([2, 2]);
	});

	it('is smoothed bucket by bucket, raw values kept', () => {
		const c = collect([run([0, 1], [0, 10])], { smoothing: 0.5, spread: 'range' });
		expect(c.raw).toEqual([0, 10]);
		expect(c.y[1]).toBeCloseTo(20 / 3);
	});
});

describe('rows to draw', () => {
	const c = collect([run([0, 1, 2], [0, 2, 1])], { smoothing: 0, spread: 'range' });

	it('leave out what a log scale cannot show, and say how many', () => {
		const { rows, hiddenAtZero } = finish(c, true, null);
		expect(rows.map((r) => r.y)).toEqual([null, 2, 1]);
		expect(hiddenAtZero).toBe(1);
		expect(finish(c, false, null).hiddenAtZero).toBe(0);
	});

	it('carry the best value so far', () => {
		expect(finish(c, false, 'max').rows.map((r) => r.best)).toEqual([0, 2, 2]);
		expect(finish(c, false, 'min').rows.map((r) => r.best)).toEqual([0, 0, 0]);
		expect(finish(c, false, null).rows.every((r) => r.best === null)).toBe(true);
	});
});
