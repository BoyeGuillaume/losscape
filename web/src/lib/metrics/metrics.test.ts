import { readFileSync } from 'node:fs';

import { describe, expect, it } from 'vitest';

import { effectiveSummary } from './apply.js';
import { detectFamilies, familyProblem } from './families.js';
import { aggregated, allReferences, evaluate, parseFormula, references } from './formula.js';
import { isAccepted, match } from './pattern.js';
import { Registry, problems, unitOf, type MetricDef } from './registry.js';
import { formatUnit } from '#lib/units.js';

describe('hostile metric names', () => {
	it('are metrics like any other', () => {
		const names = ['constructor', 'toString', '__proto__', '__proto__/x', 'hasOwnProperty'];
		const shown = new Registry([]).forRun(names).shown;
		expect([...shown.keys()].sort()).toEqual([...names].sort());
		for (const [name, { raw, scale }] of shown) {
			expect(raw).toBe(name);
			expect(scale).toBe(1);
		}
	});
});

describe('patterns', () => {
	it('agrees with the server on what to accept', () => {
		const cases = JSON.parse(
			readFileSync(
				new URL('../../../../crates/losscape-server/tests/metric-patterns.json', import.meta.url),
				'utf8'
			)
		) as { accepted: string[]; refused: string[] };
		for (const name of cases.accepted) expect(isAccepted(name), name).toBe(true);
		for (const name of cases.refused) expect(isAccepted(name), name).toBe(false);
	});

	it('compiles any name into something safe to run', () => {
		// Each of these would be slow, or invalid, as it was written.
		const hostile = ['{x}{30}/never', '{1}', '{', '}{', 'a{2,}', '(a+)+$', '[', '\\', '{a}*', '**'];
		for (const name of hostile) {
			const started = performance.now();
			expect(() => match(name, 'a'.repeat(256))).not.toThrow();
			expect(performance.now() - started).toBeLessThan(200);
		}
		expect(match('{1}', '{1}')).toEqual({});
		expect(match('a{2}', 'a{2}')).toEqual({});
		expect(match('a{2}', 'aa')).toBe(null);
	});

	it('takes at most three wildcards, none side by side', () => {
		expect(match('{a}/{b}/{c}', 'x/y/z')).toEqual({ a: 'x', b: 'y', c: 'z' });
		expect(match('*/{b}/*', 'x/y/z')).toEqual({ b: 'y' });
		expect(match('{a}/{b}/{c}/{d}', 'w/x/y/z')).toBe(null);
		expect(match('{a}{b}', 'xy')).toBe(null);
		expect(match('*{a}', 'xy')).toBe(null);
		const started = performance.now();
		match('*a*a*a*a*a*a*b', 'a'.repeat(256));
		expect(performance.now() - started).toBeLessThan(200);
	});

	it('capture parameters and match wildcards', () => {
		expect(match('val/pck-{k}', 'val/pck-16')).toEqual({ k: '16' });
		expect(match('val/pck-{k}', 'val/pck-8/extra')).toBeNull();
		expect(match('system/*_pct', 'system/gpu0/util_pct')).toEqual({});
		expect(match('a.b', 'aXb'), 'dots are literal').toBeNull();
	});
});

describe('formulas', () => {
	it('parse with precedence and evaluate', () => {
		const f = parseFormula('2 * [val/p] * [val/r] / ([val/p] + [val/r])');
		expect([...references(f)]).toEqual(['val/p', 'val/r']);
		const env: Record<string, number> = { 'val/p': 0.5, 'val/r': 1 };
		expect(evaluate(f, (k) => env[k])).toBeCloseTo(2 / 3);
		expect(evaluate(parseFormula('-2 ^ 2 + max(1, [x], 3)'), () => 5)).toBe(1);
		expect(
			evaluate(parseFormula('1 / [x]'), () => 0),
			'not finite'
		).toBeNull();
		expect(
			evaluate(parseFormula('[x] + 1'), () => null),
			'missing'
		).toBeNull();
	});

	it('report mistakes', () => {
		for (const bad of ['', '[a', '1 +', 'foo(1)', '2 ** 3', 'val/p + 1']) {
			expect(() => parseFormula(bad), bad).toThrow();
		}
	});

	it('have math functions and constants', () => {
		const value = (src: string, x = 0) => evaluate(parseFormula(src), () => x);
		expect(value('pow([x], 3)', 2)).toBe(8);
		expect(value('sin(pi / 2)')).toBeCloseTo(1);
		expect(value('cos(0) + tan(0)')).toBe(1);
		expect(value('atan2(1, 1) * 4')).toBeCloseTo(Math.PI);
		expect(value('log(e)')).toBeCloseTo(1);
		expect(value('log2(8) + log1p(0)')).toBe(3);
		expect(value('clamp([x], 0, 1)', 7)).toBe(1);
		expect(value('round(2.5) + floor(-0.5) + ceil(0.2) + sign(-3)')).toBe(3 - 1 + 1 - 1);
		expect(value('tanh(0) + hypot(3, 4)')).toBe(5);
		expect(value('asin(2)'), 'not finite').toBeNull();
	});

	it('check how many values a function takes', () => {
		expect(() => parseFormula('pow(2)')).toThrow('pow takes 2 values');
		expect(() => parseFormula('sin(1, 2)')).toThrow('sin takes 1 value');
		expect(() => parseFormula('clamp(1, 2)')).toThrow('clamp takes 3 values');
		expect(evaluate(parseFormula('max(1, 2, 3, 4)'), () => 0)).toBe(4);
	});

	it("don't take an object's built-in names for functions", () => {
		for (const name of ['constructor', '__proto__', 'toString', 'hasOwnProperty']) {
			expect(() => parseFormula(`${name}(1)`), name).toThrow('unknown function');
		}
	});

	it('aggregate a metric over the whole run', () => {
		const f = parseFormula('([loss] - lowest([loss])) / (highest([loss]) - median([acc]))');
		expect([...references(f)], 'step by step').toEqual(['loss']);
		expect([...aggregated(f)]).toEqual(['loss', 'acc']);
		expect([...allReferences(f)]).toEqual(['loss', 'acc']);
		const totals = { lowest: 1, highest: 5, mean: 3, median: 2 };
		expect(
			evaluate(
				f,
				() => 3,
				(_key, fn) => totals[fn]
			)
		).toBe((3 - 1) / (5 - 2));
		expect(
			evaluate(
				parseFormula('mean([loss])'),
				() => null,
				() => 3
			)
		).toBe(3);
		expect(
			evaluate(f, () => 3),
			'aggregates not known'
		).toBeNull();
	});

	it('take only a metric in an aggregate', () => {
		for (const bad of [
			'mean(1)',
			'mean([a] + 1)',
			'mean([a], [b])',
			'mean',
			'mean()',
			'mean([a]'
		]) {
			expect(() => parseFormula(bad), bad).toThrow('mean takes one metric: mean([val/loss])');
		}
	});

	it('take a constant only where it has no call', () => {
		expect(evaluate(parseFormula('2 * pi'), () => 0)).toBeCloseTo(2 * Math.PI);
		expect(() => parseFormula('pi(1)')).toThrow('unknown function');
		expect(evaluate(parseFormula('1e3 + e'), () => 0)).toBeCloseTo(1000 + Math.E);
	});
});

const defs: MetricDef[] = [
	{ name: 'val/*', kind: 'describe', spec: { direction: 'max', unit: { preset: 'fraction' } } },
	{ name: 'val/pck-{k}', kind: 'family', spec: { bounds: [0, 1], summary: 'best' } },
	{
		name: 'val/pck-8',
		kind: 'describe',
		spec: { label: 'PCK at 8 px', important: true }
	},
	{ name: 'val/loss', kind: 'describe', spec: { direction: 'min', hidden: true } },
	{
		name: 'val/f1',
		kind: 'formula',
		spec: { expression: '2 * [val/p] * [val/r] / ([val/p] + [val/r])', summary: 'last' }
	},
	{ name: 'broken', kind: 'formula', spec: { expression: '1 +' } }
];
const registry = new Registry(defs);

describe('registry', () => {
	it('describes field by field: own, then the most specific pattern, then built-in', () => {
		const pck8 = registry.describe('val/pck-8');
		expect([pck8.label, pck8.important, pck8.direction, pck8.summary]).toEqual([
			'PCK at 8 px',
			true,
			'max',
			'best'
		]);
		expect(pck8.def?.name, 'its own definition').toBe('val/pck-8');
		expect(pck8.unit?.scale, 'unit from val/*').toBe(100);
		expect(registry.describe('val/pck-16').bounds).toEqual([0, 1]);
		expect(registry.describe('val/loss').direction, 'own beats the pattern').toBe('min');
		expect(registry.describe('val/f1').summary).toBe('last');
		expect(registry.describe('system/cpu/util').bounds).toEqual([0, 100]);
		expect(registry.describe('system/gpu1/memory_usage').bounds).toEqual([0, 100]);
		const process = registry.describe('system/cpu/process');
		expect(process.bounds, 'many threads: above 100%').toEqual([0, null]);
		expect(process.unit?.steps[0].suffix).toBe('%');
		const read = registry.describe('system/disk/read').unit!;
		expect(formatUnit(3.5 * 2 ** 20, read), 'scaled').toBe('3.5 MiB/s');
		expect(formatUnit(512, read)).toBe('512 B/s');
		expect(registry.describe('train/loss').def).toBeNull();
		expect(registry.inherited('val/pck-8').label, 'without its own').toBeNull();
	});

	it('skips invalid definitions and explains them', () => {
		expect(registry.computedNames).toEqual(['val/f1']);
		expect(problems(defs[5])[0]).toMatch(/^Formula:/);
		expect(problems({ name: 'blank', kind: 'formula', spec: { expression: '' } })).toEqual([]);
		expect(problems({ name: 'val/{a}-{b}', kind: 'family', spec: {} })).toHaveLength(1);
	});

	it('shows renamed and rescaled metrics, leaving hidden ones out', () => {
		const run = registry.forRun(['val/pck-8-fine', 'val/loss'], {
			renames: { 'val/pck-8-fine': 'val/pck-8' },
			rename_scales: { 'val/pck-8-fine': 0.01 }
		});
		expect(run.resolve('val/pck-8')).toEqual({ kind: 'key', raw: 'val/pck-8-fine', scale: 0.01 });
		expect(run.source('val/pck-8')).toBe('val/pck-8-fine');
		expect(run.keys()).toEqual(['val/pck-8']);
		expect(run.keys(true)).toEqual(['val/pck-8', 'val/loss']);
	});

	it('resolves formulas only when every input exists', () => {
		expect(registry.forRun(['val/p', 'val/r']).resolve('val/f1')?.kind).toBe('formula');
		expect(registry.forRun(['val/p']).resolve('val/f1')).toBeNull();
	});
});

describe('effective summaries', () => {
	it('apply renames with their scale, best values and formulas', () => {
		const summary = effectiveSummary(
			{
				summary: { 'val/pck-8-fine': 70, 'val/p': 0.5, 'val/r': 1, old: 3 },
				metric_min: { 'val/pck-8-fine': 10, 'val/p': 0.1, 'val/r': 0.2, old: 1 },
				metric_max: { 'val/pck-8-fine': 80, 'val/p': 0.6, 'val/r': 1, old: 4 },
				renames: { old: 'new', 'val/pck-8-fine': 'val/pck-8' },
				rename_scales: { 'val/pck-8-fine': 0.01 }
			},
			registry
		);
		expect(summary['new']).toBe(3);
		expect(summary['old']).toBeUndefined();
		expect(summary['val/pck-8'], 'best of the logged metric, scaled').toBeCloseTo(0.8);
		expect(summary['val/f1']).toBeCloseTo(2 / 3);
		expect(summary['val/p'], 'last unless "best"').toBe(0.5);
	});
});

describe('family detection', () => {
	it('groups names that differ by a number in their last part', () => {
		const keys = [
			'val/pck-16',
			'val/pck-4',
			'val/pck-8',
			'val/pck-8-fine',
			'train/loss',
			'layer2/w',
			'system/gpu0/util_pct',
			'system/gpu1/util_pct',
			'system/gpu2/util_pct'
		];
		expect(detectFamilies(keys)).toEqual([
			{ pattern: 'val/pck-{k}', members: ['val/pck-4', 'val/pck-8', 'val/pck-16'] }
		]);
		expect(detectFamilies(['top1', 'top5'], 2)[0].pattern).toBe('top{k}');
		expect(detectFamilies(['val/pck-16px', 'val/pck-4px', 'val/pck-8px'])).toEqual([
			{ pattern: 'val/pck-{k}px', members: ['val/pck-4px', 'val/pck-8px', 'val/pck-16px'] }
		]);
		expect(match('val/pck-{k}px', 'val/pck-16px'), 'a suffix after the number').toEqual({
			k: '16'
		});
	});

	it('finds the number anywhere in the name', () => {
		const layers = [0, 1, 2, 10].map((i) => `layers/${i}/grad_norm`);
		expect(detectFamilies([...layers, 'layers/0/w'])).toEqual([
			{ pattern: 'layers/{k}/grad_norm', members: layers }
		]);
		// Two numbers: the family more metrics share (4 layers, 2 heads).
		const both = [0, 1, 2, 3].flatMap((l) => [0, 1].map((h) => `layer${l}/head${h}/entropy`));
		const found = detectFamilies(both);
		expect(found.map((f) => f.pattern)).toEqual([
			'layer{k}/head0/entropy',
			'layer{k}/head1/entropy'
		]);
		// A decimal is one number.
		expect(detectFamilies(['lr0.1/acc', 'lr0.3/acc', 'lr1.5/acc'])[0].pattern).toBe('lr{k}/acc');
	});

	it('says what is wrong with a typed one', () => {
		expect(familyProblem('loss/{task}', ['loss/a', 'loss/b'])).toBeNull();
		expect(familyProblem('loss/task', ['loss/task'])).toMatch(/one part that varies/);
		expect(familyProblem('{a}/{b}', ['x/y', 'z/w'])).toMatch(/one part that varies/);
		expect(familyProblem('loss/{task}', ['loss/a'])).toMatch(/at least two/);
	});
});

describe('custom units', () => {
	it('show a suffix, with SI prefixes if asked, times a factor', () => {
		expect(formatUnit(12_345, unitOf({ preset: 'custom', suffix: 'px' })!)).toBe('12300 px');
		const large = unitOf({ preset: 'custom', suffix: 'Hz', prefixes: 'large' })!;
		expect([950, 12_345, 2.4e9, 0.002].map((v) => formatUnit(v, large))).toEqual([
			'950 Hz',
			'12.3 kHz',
			'2.4 GHz',
			'0.002 Hz'
		]);
		const all = unitOf({ preset: 'custom', suffix: 'V', prefixes: 'all' })!;
		expect([0.0045, 3.3e-7, 0].map((v) => formatUnit(v, all))).toEqual(['4.5 mV', '330 nV', '0 V']);
		const scaled = unitOf({ preset: 'custom', suffix: 'tok', prefixes: 'large', scale: 1000 })!;
		expect(formatUnit(1.5, scaled), 'logged in thousands').toBe('1.5 ktok');
		expect(formatUnit(12_345, unitOf({ preset: 'custom', prefixes: 'large' })!), 'no suffix').toBe(
			'12.3k'
		);
	});

	it('include watts, with every prefix unless told otherwise', () => {
		const watts = unitOf({ preset: 'watts' })!;
		expect([0.0000045, 0.25, 350, 1200, 0, 3.5e9].map((v) => formatUnit(v, watts))).toEqual([
			'4.5 µW',
			'250 mW',
			'350 W',
			'1.2 kW',
			'0 W',
			'3.5 GW'
		]);
		expect(formatUnit(0.9999, watts), 'rounding up to the next prefix').toBe('1 W');
		expect(formatUnit(0.25, unitOf({ preset: 'watts', prefixes: 'large' })!)).toBe('0.25 W');
		expect(formatUnit(1.2, unitOf({ preset: 'watts', scale: 1e3 })!), 'logged in kW').toBe(
			'1.2 kW'
		);
	});
});

describe('value modes', () => {
	const registry = new Registry([
		{ name: 'acc', kind: 'describe', spec: { direction: 'max', summary: 'best' } },
		{ name: 'loss', kind: 'describe', spec: { direction: 'min' } },
		{ name: 'plain', kind: 'describe', spec: {} },
		{ name: 'flipped', kind: 'describe', spec: { direction: 'max' } }
	]);
	const run = {
		summary: { acc: 0.8, loss: 0.5, plain: 3, raw: 2 },
		metric_min: { acc: 0.1, loss: 0.2, plain: 1, raw: 1 },
		metric_max: { acc: 0.9, loss: 2, plain: 5, raw: 4 },
		renames: { raw: 'flipped' },
		rename_scales: { raw: -1 }
	};
	const of = (mode?: 'default' | 'last' | 'best') => effectiveSummary(run, registry, mode);

	it('follows each metric by default', () => {
		expect(of()).toMatchObject({ acc: 0.9, loss: 0.5, plain: 3 });
		expect(of('default')).toEqual(of());
	});
	it('can take the last value of all', () => {
		expect(of('last')).toMatchObject({ acc: 0.8, loss: 0.5, plain: 3 });
	});
	it('can take the best of all that have a direction', () => {
		expect(of('best')).toMatchObject({ acc: 0.9, loss: 0.2, plain: 3 });
	});
	it('gives lowest and highest over the run to formulas, not mean or median', () => {
		const computed = new Registry([
			{ name: 'range', kind: 'formula', spec: { expression: 'highest([loss]) - lowest([loss])' } },
			{ name: 'flip', kind: 'formula', spec: { expression: 'highest([flipped])' } },
			{ name: 'centered', kind: 'formula', spec: { expression: '[loss] - mean([loss])' } }
		]);
		const summary = effectiveSummary(run, computed);
		expect(summary.range).toBe(2 - 0.2);
		expect(summary.flip, 'highest shown is the lowest logged, negated').toBe(-1);
		expect(summary.centered).toBeUndefined();
	});

	it('reads the right end through a negative scale', () => {
		expect(of('best').flipped).toBe(-1);
		expect(of('last').flipped).toBe(-2);
	});
});

describe('families', () => {
	const names = (r: Registry) => r.families.map((d) => d.name);
	it("charts a machine's GPUs together by default, as one family per measure", () => {
		const gpus = new Registry([]).families.filter((d) => d.name.startsWith('system/gpu'));
		expect(gpus.map((d) => d.spec.charts)).toEqual(Array(5).fill('grouped'));
		expect(match('system/gpu{i}/memory', 'system/gpu3/memory')).toEqual({ i: '3' });
		expect(match('system/gpu{i}/memory', 'system/gpu3/memory_usage')).toBeNull();
	});
	it('lets a project redefine or switch off a built-in family, and keeps one of each', () => {
		const own = (charts: 'both' | 'none'): MetricDef => ({
			name: 'system/gpu{i}/util',
			kind: 'family',
			spec: { charts }
		});
		const both = new Registry([own('both')]);
		expect(names(both).filter((n) => n === 'system/gpu{i}/util')).toHaveLength(1);
		expect(both.families.find((d) => d.name === 'system/gpu{i}/util')?.spec.charts).toBe('both');
		expect(names(new Registry([own('none')]))).not.toContain('system/gpu{i}/util');
	});
});

describe("a described model's figures", () => {
	it('read as what they are, in their unit, unless the project says otherwise', () => {
		const builtin = new Registry([]);
		expect(builtin.describe('model/params').label).toBe('Parameters');
		expect(formatUnit(1.1e9, builtin.describe('model/params').unit!)).toBe('1.1B');
		expect(builtin.describe('model/flops').label).toBe('FLOPs (forward)');
		// A named model's keep their names; a project's own label wins.
		expect(builtin.describe('model/encoder/params').label).toBeNull();
		const own = new Registry([{ name: 'model/params', kind: 'describe', spec: { label: 'Size' } }]);
		expect(own.describe('model/params').label).toBe('Size');
	});
});
