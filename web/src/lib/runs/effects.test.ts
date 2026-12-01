import { describe, expect, it } from 'vitest';

import type { RunSummary } from '#lib/api/types.js';
import { analyzeEffects, correlationRatio, spearman } from './effects.js';

let n = 0;
function run(config: Record<string, unknown>, acc: number | null): RunSummary {
	n++;
	return {
		id: `01a18923-ac7d-70fc-8a16-${String(n).padStart(12, '0')}`,
		name: `run-${n}`,
		state: 'finished',
		group_name: null,
		tags: [],
		aliases: [],
		created_at_ms: 0,
		start_ms: 0,
		archived_at_ms: null,
		last_step: null,
		metric_min: {},
		metric_max: {},
		abort_requested_at_ms: null,
		renames: {},
		rename_scales: {},
		checkpoints: 0,
		checkpoint_bytes: 0,
		heartbeat_at_ms: 0,
		finished_at_ms: null,
		summary: acc === null ? {} : { 'val/acc': acc },
		config
	};
}

describe('statistics', () => {
	it('ranks', () => {
		expect(spearman([1, 2, 3, 4], [10, 20, 30, 40])).toBeCloseTo(1);
		expect(spearman([1, 2, 3, 4], [9, 4, 1, 0])).toBeCloseTo(-1);
		// Monotone but not linear: still all the way.
		expect(spearman([1, 10, 100, 1000], [1, 2, 3, 4])).toBeCloseTo(1);
		expect(spearman([1, 1, 1], [1, 2, 3])).toBe(0);
	});

	it('tells groups apart', () => {
		expect(
			correlationRatio([
				[1, 1],
				[5, 5]
			])
		).toBeCloseTo(1);
		expect(
			correlationRatio([
				[1, 5],
				[1, 5]
			])
		).toBeCloseTo(0);
	});
});

describe('effects of settings', () => {
	// A learning rate sweep (warmup changed with it), two optimizers, a constant batch size,
	// and two seeds per setting.
	const runs = [0.001, 0.003, 0.01, 0.03].flatMap((lr, i) =>
		['adamw', 'sgd'].flatMap((opt) =>
			[0, 1].map((seed) =>
				run(
					{ optimizer: { lr, name: opt }, warmup: [100, 300, 1000, 3000][i], batch: 256, seed },
					// Falls with lr; adamw a point better; the seed adds noise.
					80 - 3 * i + (opt === 'adamw' ? 1 : 0) + (seed ? 0.2 : -0.2)
				)
			)
		)
	);
	const a = analyzeEffects([...runs, run({ optimizer: { lr: 1 } }, null)], 'val/acc');

	it('counts what it looks at', () => {
		expect(a.runs).toBe(16); // the one without the metric left out
		expect(a.seeds).toEqual(['seed']);
		expect(a.settings).toBe(3); // lr, optimizer name, warmup: not batch (the same) or seed
		expect(a.groups).toBe(8);
		expect(a.repeated).toBe(8);
	});

	it('puts settings changed together in one row', () => {
		expect(a.effects.map((e) => e.keys)).toEqual([['optimizer.lr', 'warmup'], ['optimizer.name']]);
	});

	it('ranks the strongest first, with its direction', () => {
		const [lr, opt] = a.effects;
		expect(lr.kind).toBe('number');
		expect(lr.direction).toBe(-1);
		expect(lr.score).toBeGreaterThan(0.85);
		expect(lr.groups).toBe(8);
		expect(lr.runs).toBe(16);
		expect(opt.kind).toBe('category');
		expect(opt.score).toBeLessThan(lr.score);
		expect(opt.levels.map((l) => [l.value, l.runs])).toEqual([
			['adamw', 8],
			['sgd', 8]
		]);
		expect(opt.levels[0].mean - opt.levels[1].mean).toBeCloseTo(1);
	});

	it('takes seeds for repeats, not a setting', () => {
		expect(a.effects.some((e) => e.keys.includes('seed'))).toBe(false);
		const lr = a.effects[0];
		expect(lr.levels[0]).toMatchObject({ value: 0.001, runs: 4 });
		expect(lr.levels[0].max - lr.levels[0].min).toBeCloseTo(1.4);
	});

	it('sees an effect that goes both ways: best in the middle', () => {
		// A learning rate sweep, two seeds each: the loss is lowest in the middle.
		const sweep = [1e-4, 3e-4, 1e-3, 3e-3, 1e-2].flatMap((lr, i) =>
			[0, 1].map((seed) =>
				run({ lr, seed }, [3.2, 3.05, 3.0, 3.06, 3.4][i] + (seed ? 0.005 : -0.005))
			)
		);
		const [lr] = analyzeEffects(sweep, 'val/acc').effects;
		expect(lr.score).toBeGreaterThan(0.9);
		expect(lr.direction).toBeNull();
		expect(lr.levels.map((l) => l.value)).toEqual([1e-4, 3e-4, 1e-3, 3e-3, 1e-2]);
	});

	it('leaves out text that differs in every run (paths, ids)', () => {
		const b = analyzeEffects(
			[run({ out: '/a' }, 1), run({ out: '/b' }, 2), run({ out: '/c' }, 3)],
			'val/acc'
		);
		expect(b.effects).toEqual([]);
	});
});
