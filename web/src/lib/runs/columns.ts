// Runs table columns: run fields, plus any config or summary value (`config.<key>`,
// `summary.<key>`, nested keys joined with dots).

import type { RunSummary } from '#lib/api/types.js';
import { fieldValue, flatRun } from '#lib/filter.js';
import { formatValue } from '#lib/format.js';
import { detectFamilies } from '#lib/metrics/families.js';
import { familyMembers } from '#lib/metrics/family.js';
import { memberText } from '#lib/metrics/family-format.js';
import { isModelMetric } from '#lib/metrics/registry.js';
import { currentRegistry } from '#lib/metrics/store.svelte.js';

export type ColumnKind =
	'state' | 'created' | 'runtime' | 'steps' | 'checkpoints' | 'group' | 'tags' | 'value' | 'family';
export type Column = {
	id: string;
	/** Key shown in the header; `prefix` above it (config, summary). */
	label: string;
	prefix?: string;
	width: number;
	kind: ColumnKind;
	numeric: boolean;
};

const BASE: Record<string, Column> = {
	state: { id: 'state', label: 'State', width: 104, kind: 'state', numeric: false },
	created: { id: 'created', label: 'Created', width: 112, kind: 'created', numeric: true },
	runtime: { id: 'runtime', label: 'Runtime', width: 92, kind: 'runtime', numeric: true },
	steps: { id: 'steps', label: 'Steps', width: 88, kind: 'steps', numeric: true },
	checkpoints: {
		id: 'checkpoints',
		label: 'Checkpoints',
		width: 120,
		kind: 'checkpoints',
		numeric: true
	},
	group: { id: 'group', label: 'Group', width: 128, kind: 'group', numeric: false },
	tags: { id: 'tags', label: 'Tags', width: 168, kind: 'tags', numeric: false }
};
export const BASE_COLUMNS = Object.keys(BASE);

/** A family's column (`family:layers/{k}/grad_norm`): its pattern; else null. */
export const familyOf = (id: string) => (id.startsWith('family:') ? id.slice(7) : null);

/** A run's values of a family's members, in the order of the varying part. */
export type FamilyValue = { label: string; value: number };
const familyCache = new WeakMap<RunSummary, Map<string, FamilyValue[]>>();
export function familyValues(run: RunSummary, name: string): FamilyValue[] {
	let byName = familyCache.get(run);
	if (!byName) familyCache.set(run, (byName = new Map()));
	let out = byName.get(name);
	if (out) return out;
	// The project's family of that name, or one found in metric names (its pattern).
	const def = currentRegistry().family(name) ?? { name, kind: 'family' as const, spec: {} };
	const summary = flatRun(run).summary;
	out = familyMembers(def, summary.keys()).flatMap((key) => {
		const value = summary.get(key);
		return typeof value === 'number' && Number.isFinite(value)
			? [{ label: memberText(def, key), value }]
			: [];
	});
	byName.set(name, out);
	return out;
}

export function column(id: string): Column {
	if (BASE[id]) return BASE[id];
	const family = familyOf(id);
	if (family !== null) {
		return { id, label: family, prefix: 'family', width: 150, kind: 'family', numeric: false };
	}
	const dot = id.indexOf('.');
	return {
		id,
		label: id.slice(dot + 1),
		prefix: id.slice(0, dot),
		width: 120,
		kind: 'value',
		numeric: true
	};
}

/** Steps logged: the last step + 1 (undefined before the first point). */
export const stepCount = (r: RunSummary) => (r.last_step === null ? undefined : r.last_step + 1);

const endOf = (r: RunSummary, now: number) =>
	r.state === 'running' ? now : (r.finished_at_ms ?? r.heartbeat_at_ms);

/** The value a column sorts by. */
export function sortValue(run: RunSummary, id: string, now = Date.now()): unknown {
	switch (id) {
		case 'name':
			return run.name;
		case 'state':
			return run.state;
		case 'created':
			return run.created_at_ms;
		case 'runtime':
			return endOf(run, now) - run.created_at_ms;
		case 'steps':
			return stepCount(run);
		case 'checkpoints':
			// By size: what they cost.
			return run.checkpoints ? run.checkpoint_bytes : undefined;
		case 'group':
			return run.group_name ?? undefined;
		case 'tags':
			return run.tags.length ? run.tags.join(', ') : undefined;
		default: {
			// A family sorts by its members' mean.
			const family = familyOf(id);
			if (family !== null) {
				const values = familyValues(run, family);
				return values.length ? values.reduce((n, v) => n + v.value, 0) / values.length : undefined;
			}
			return fieldValue(run, id);
		}
	}
}

/** Numbers before text, missing values last in both directions. */
export function compareRuns(id: string, desc: boolean) {
	const now = Date.now();
	return (a: RunSummary, b: RunSummary) => {
		const [x, y] = [sortValue(a, id, now), sortValue(b, id, now)];
		const missing = (v: unknown) => v === undefined || v === null;
		if (missing(x) || missing(y)) return missing(x) === missing(y) ? 0 : missing(x) ? 1 : -1;
		let order: number;
		if (typeof x === 'number' && typeof y === 'number') order = x - y;
		else if (typeof x === 'number') order = -1;
		else if (typeof y === 'number') order = 1;
		else order = String(x).localeCompare(String(y), undefined, { numeric: true });
		return desc ? -order : order;
	};
}

/** Whether a value column holds numbers (in most of the first runs that have it). */
export function isNumeric(runs: RunSummary[], id: string): boolean {
	let numbers = 0;
	let others = 0;
	for (const run of runs.slice(0, 500)) {
		const v = fieldValue(run, id);
		if (typeof v === 'number') numbers++;
		else if (v !== undefined && v !== null) others++;
	}
	return numbers >= others;
}

/** Runs scanned to discover config and summary keys. */
const SCAN = 2_000;
const isScalar = (v: unknown) => v === null || ['number', 'string', 'boolean'].includes(typeof v);

/** Config and summary keys present in the runs, most common first. */
export function availableKeys(runs: RunSummary[]) {
	const config = new Map<string, number>();
	const summary = new Map<string, number>();
	for (const run of runs.slice(0, SCAN)) {
		const flat = flatRun(run);
		for (const [k, v] of flat.config) if (isScalar(v)) config.set(k, (config.get(k) ?? 0) + 1);
		for (const [k, v] of flat.summary) if (isScalar(v)) summary.set(k, (summary.get(k) ?? 0) + 1);
	}
	const ranked = (m: Map<string, number>) =>
		[...m].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([k]) => k);
	return { config: ranked(config), summary: ranked(summary) };
}

/**
 * Default columns: run fields, then summary values: the important metrics, then the most
 * common numeric ones (hidden metrics left out). Config keys (there can be many) are added
 * by hand, from the column picker.
 */
export function defaultColumns(runs: RunSummary[]): string[] {
	const sample = runs.slice(0, SCAN);
	const { summary } = availableKeys(sample);
	const registry = currentRegistry();
	const numericSummary = summary.filter(
		(key) =>
			!registry.describe(key).hidden &&
			(!isModelMetric(key) || registry.describe(key).important) &&
			sample.some((run) => typeof flatRun(run).summary.get(key) === 'number')
	);
	// A family's members (layers/0/grad_norm, layers/1/…) as one column of small bars, where the
	// first of them would be.
	const patterns = [
		...registry.allFamilies.map((d) => d.name),
		...detectFamilies(numericSummary).map((f) => f.pattern)
	];
	const familyOfKey = new Map<string, string>();
	for (const name of patterns) {
		const def = registry.family(name) ?? { name, kind: 'family' as const, spec: {} };
		const members = familyMembers(def, numericSummary).filter((k) => !familyOfKey.has(k));
		if (members.length >= 2) for (const k of members) familyOfKey.set(k, `family:${name}`);
	}
	const shown = (keys: string[]) => [
		...new Set(keys.map((k) => familyOfKey.get(k) ?? `summary.${k}`))
	];
	const important = numericSummary.filter((key) => registry.describe(key).important);
	const others = numericSummary.filter((key) => !registry.describe(key).important);
	const importantIds = shown(important);
	const otherIds = shown(others).filter((id) => !importantIds.includes(id));
	return [
		'state',
		'created',
		'runtime',
		'steps',
		...(sample.some((run) => run.checkpoints > 0) ? ['checkpoints'] : []),
		'tags',
		...importantIds,
		...otherIds.slice(0, Math.max(0, 6 - importantIds.length))
	];
}

/** Runs sharing one value of the group-by column. */
export type RunGroup = { key: string; label: string; runs: RunSummary[] };

const MISSING = '\u0000none';

/** Groups `runs` by the value of column `by`, in order of first appearance. */
export function groupRuns(runs: RunSummary[], by: string): RunGroup[] {
	const groups = new Map<string, RunGroup>();
	const name = column(by).prefix ? column(by).label : column(by).label.toLowerCase();
	for (const run of runs) {
		const value = by === 'name' ? run.name : sortValue(run, by);
		const key =
			value === undefined || value === null || value === ''
				? MISSING
				: typeof value === 'string'
					? value
					: JSON.stringify(value);
		let group = groups.get(key);
		if (!group) {
			const label =
				key === MISSING
					? `no ${name}`
					: `${name} = ${typeof value === 'string' ? value : formatValue(value)}`;
			groups.set(key, (group = { key, label, runs: [] }));
		}
		group.runs.push(run);
	}
	return [...groups.values()];
}
