import { describe, expect, it } from 'vitest';

import { curveMonotoneX, line } from 'd3-shape';

import { crossing } from './crossing.js';

const rows = [
	{ x: 0, y: 10 },
	{ x: 1000, y: 20 },
	{ x: 2000, y: null },
	{ x: 3000, y: 5 },
	{ x: 4000, y: 50 }
];
const y = (r: { y: number | null }) => r.y;

describe('crossing', () => {
	it('interpolates between the points around x', () => {
		expect(crossing(rows, 250, y)).toBe(12.5);
		expect(crossing(rows, 1000, y), 'on a point').toBe(20);
	});

	it('has no value outside the line or next to a gap', () => {
		expect(crossing(rows, -1, y)).toBe(null);
		expect(crossing(rows, 4001, y)).toBe(null);
		expect(crossing(rows, 1500, y)).toBe(null);
		expect(crossing(rows, 2500, y)).toBe(null);
		expect(crossing([], 0, y)).toBe(null);
	});

	it('follows the line as drawn on a log scale', () => {
		expect(crossing(rows, 3500, y, true)).toBeCloseTo(Math.sqrt(5 * 50));
		expect(
			crossing(
				[
					{ x: 0, y: 0 },
					{ x: 2, y: 4 }
				],
				1,
				y,
				true
			),
			'no log of 0'
		).toBe(null);
	});
});

describe('crossing a curved line', () => {
	// Points around a peak, as a zoomed-in chart's few points.
	const peak = [
		{ x: 0, y: 2.43 },
		{ x: 50, y: 2.469 },
		{ x: 100, y: 2.436 },
		{ x: 150, y: 2.51 }
	];

	/** Where d3's monotone curve, as drawn, is at `x`: its Bézier segments, recorded. */
	function drawnAt(rows: { x: number; y: number }[], x: number): number {
		const segments: number[][] = [];
		let at = [0, 0];
		const recorder = {
			moveTo: (px: number, py: number) => (at = [px, py]),
			lineTo: (px: number, py: number) => {
				segments.push([at[0], at[1], at[0], at[1], px, py, px, py]);
				at = [px, py];
			},
			bezierCurveTo: (ax: number, ay: number, bx: number, by: number, px: number, py: number) => {
				segments.push([at[0], at[1], ax, ay, bx, by, px, py]);
				at = [px, py];
			},
			closePath: () => {}
		};
		line<{ x: number; y: number }>()
			.x((r) => r.x)
			.y((r) => r.y)
			.curve(curveMonotoneX)
			.context(recorder as unknown as CanvasRenderingContext2D)(rows);
		const s = segments.find((g) => g[0] <= x && x <= g[6])!;
		const u = (x - s[0]) / (s[6] - s[0]); // control points are evenly spaced in x
		const v = 1 - u;
		return v * v * v * s[1] + 3 * v * v * u * s[3] + 3 * v * u * u * s[5] + u * u * u * s[7];
	}

	it('is where the curve is drawn, not on the straight line', () => {
		for (const x of [10, 25, 60, 95, 120, 149]) {
			expect(crossing(peak, x, y, false, true)).toBeCloseTo(drawnAt(peak, x), 9);
		}
		// Next to the peak, the curve is flatter: higher than the straight line.
		expect(crossing(peak, 60, y, false, true)!).toBeGreaterThan(crossing(peak, 60, y)!);
	});

	it('is a straight line between two points alone', () => {
		expect(crossing(peak.slice(0, 2), 25, y, false, true)).toBeCloseTo(2.4495);
	});
});
