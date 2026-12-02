// Each series' collected lines, cached by what they're made of (the identity of its runs'
// points, which the metric source keeps while they don't change), so that ticking a run or a
// tile arriving for one only makes that line again. Heavy ones are made in a worker: until
// it answers, the chart keeps what it had.

import { collect, type Collected, type CollectOptions, type RunInput } from './lines.js';
import type { LinesJob, LinesResult } from './lines.worker.js';

/** Lines kept, the least recently used dropped first. */
const MAX_CACHED = 4_000;
/** Points of a series above which it's made in the worker (a round trip costs ~1 ms). */
export const HEAVY_POINTS = 8_000;

// eslint-disable-next-line svelte/prefer-svelte-reactivity -- a cache, not state
const cache = new Map<string, Collected>();
// eslint-disable-next-line svelte/prefer-svelte-reactivity -- a cache, not state
const pending = new Set<string>();
/** Bumped when the worker answers: charts waiting for it look again. */
let arrived = $state(0);

let worker: Worker | null | undefined;
let queued: LinesJob[] = [];

function linesWorker(): Worker | null {
	if (worker !== undefined) return worker;
	try {
		worker = new Worker(new URL('./lines.worker.ts', import.meta.url), { type: 'module' });
		worker.onmessage = (event: MessageEvent<{ results: LinesResult[] }>) => {
			for (const { key, collected } of event.data.results) {
				pending.delete(key);
				remember(key, collected);
			}
			arrived++;
		};
		worker.onerror = () => {
			// Made on the page from now on.
			worker = null;
			pending.clear();
			arrived++;
		};
	} catch {
		worker = null;
	}
	return worker;
}

function remember(key: string, collected: Collected) {
	cache.delete(key);
	cache.set(key, collected);
	if (cache.size > MAX_CACHED) cache.delete(cache.keys().next().value!);
}

/** Identity of an object, as a number: what a cache key says of the points it was made of. */
const ids = new WeakMap<object, number>();
let nextId = 1;
export function idOf(value: object): number {
	let id = ids.get(value);
	if (id === undefined) ids.set(value, (id = nextId++));
	return id;
}

/**
 * A series' lines, made from `runs` once per `key` (which must change whenever they do).
 * Undefined while the worker is making them.
 */
export function collected(
	key: string,
	runs: RunInput[],
	options: CollectOptions
): Collected | undefined {
	const hit = cache.get(key);
	if (hit) {
		remember(key, hit);
		return hit;
	}
	const points = runs.reduce((n, r) => n + r.x.length, 0);
	const off = points >= HEAVY_POINTS ? linesWorker() : null;
	if (!off) {
		const made = collect(runs, options);
		remember(key, made);
		return made;
	}
	void arrived; // looked at again when it answers
	if (!pending.has(key)) {
		pending.add(key);
		queued.push({ key, runs, options });
		if (queued.length === 1)
			queueMicrotask(() => {
				off.postMessage({ jobs: queued });
				queued = [];
			});
	}
	return undefined;
}
