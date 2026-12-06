// A family of metrics: by a pattern (`layers/{i}/grad_norm`, its members following what runs
// log) or a list (members added one by one, in their order), with its own name, views and
// settings, which its members inherit.

import { compile, isPattern, match } from './pattern.js';
import type { MetricDef, Spec } from './registry.js';

/** A family's pattern: its own, or its name when that's one; null for a list. */
export function familyPattern(def: MetricDef): string | null {
	if (def.spec.members) return null;
	const pattern = def.spec.pattern ?? (isPattern(def.name) ? def.name : null);
	return pattern && compile(pattern).params.length === 1 ? pattern : null;
}

export function isFamilyMember(def: MetricDef, key: string): boolean {
	if (def.spec.members) return def.spec.members.includes(key);
	const pattern = familyPattern(def);
	return pattern !== null && match(pattern, key) !== null;
}

/** Its members among `keys`: a list's in its order, a pattern's by the part that varies;
 * without those hidden from its charts unless asked. */
export function familyMembers(
	def: MetricDef,
	keys: Iterable<string>,
	withHidden = false
): string[] {
	const hidden = withHidden ? null : new Set(def.spec.hiddenMembers ?? []);
	const all = [...keys].filter((k) => !hidden?.has(k));
	if (def.spec.members) {
		const here = new Set(all);
		return def.spec.members.filter((m) => here.has(m));
	}
	const pattern = familyPattern(def);
	if (!pattern) return [];
	return all
		.filter((k) => match(pattern, k))
		.sort((a, b) =>
			memberLabel(def, a).localeCompare(memberLabel(def, b), 'en', { numeric: true })
		);
}

/** What a member is called in its family's charts: its label, the part of its name that
 * varies (`3` in `layers/3/grad_norm`), or its name. */
export function memberLabel(def: MetricDef, key: string): string {
	const own = def.spec.memberLabels?.[key]?.trim();
	if (own) return own;
	const pattern = familyPattern(def);
	if (pattern) {
		const param = compile(pattern).params[0];
		const m = match(pattern, key);
		if (m && param) return m[param];
	}
	return key;
}

/** What varies across its members, for axes and labels: the pattern's `{name}`, or "member". */
export function familyParam(def: MetricDef): string {
	const pattern = familyPattern(def);
	return (pattern && compile(pattern).params[0]) || 'member';
}

/** The settings a family passes to its members: how values read, not its own name or text. */
const PASSED: (keyof Spec)[] = ['unit', 'bounds', 'direction', 'summary', 'important', 'hidden'];
export function passedOn(spec: Spec): Spec {
	const out: Spec = {};
	for (const key of PASSED)
		if (spec[key] !== undefined) (out as Record<string, unknown>)[key] = spec[key];
	return out;
}
