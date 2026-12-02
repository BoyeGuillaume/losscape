// Charts drawn a few at a time: a page of many charts, loaded or changed at once (runs picked,
// settings), would otherwise draw them all in one go and freeze. Each chart asks for its turn;
// every frame, the most wanted ones (the one under the pointer, then those on screen, nearest
// the middle first) draw within a budget, and the others wait for the next frames.

import { flushSync } from 'svelte';

/** Time given to drawing charts per frame, in ms: the page still answers in between. */
const BUDGET_MS = 8;

type Job = { draw: () => void; priority: () => number };

const jobs = new Map<unknown, Job>();
let frame: number | null = null;

const nextFrame: (fn: () => void) => number =
	typeof requestAnimationFrame === 'function'
		? requestAnimationFrame
		: (fn) => setTimeout(fn, 0) as unknown as number;

/**
 * Has `draw` run on `chart`'s turn (replacing what it had asked for before, if it hasn't run
 * yet). `priority`: lower goes first, asked when it's time to choose.
 */
export function schedule(chart: unknown, draw: () => void, priority: () => number) {
	jobs.set(chart, { draw, priority });
	if (frame === null) frame = nextFrame(work);
}

/** Forgets what `chart` asked for (it's gone). */
export function unschedule(chart: unknown) {
	jobs.delete(chart);
}

function work() {
	frame = null;
	const start = performance.now();
	const order = [...jobs].map(([chart, job]) => ({ chart, job, at: job.priority() }));
	order.sort((a, b) => a.at - b.at);
	for (const { chart, job } of order) {
		// At least one a frame, however long it takes.
		if (performance.now() - start > BUDGET_MS && order[0].chart !== chart) break;
		jobs.delete(chart);
		job.draw();
		// Drawn now, within this frame's budget, rather than all together after it.
		flushSync();
	}
	if (jobs.size && frame === null) frame = nextFrame(work);
}

/** Where a chart is on screen, as a priority: the one under the pointer first, then those in
 * view, nearest the middle first, then those beyond, nearest first. */
export function screenPriority(element: Element | undefined, hovered: boolean): number {
	if (hovered) return -1;
	if (!element) return Infinity;
	const box = element.getBoundingClientRect();
	const middle = window.innerHeight / 2;
	const distance = Math.abs((box.top + box.bottom) / 2 - middle);
	const inView = box.bottom > 0 && box.top < window.innerHeight;
	return (inView ? 0 : 1e6) + distance;
}
