// A family's member as its charts show it: its label, in the unit of what varies
// (`16 px` for `val/pck-16`).

import { formatUnit } from '#lib/units.js';
import { memberLabel } from './family.js';
import { unitOf, type MetricDef } from './registry.js';

export function memberText(def: MetricDef, key: string): string {
	const label = memberLabel(def, key);
	const unit = unitOf(def.spec.paramUnit);
	const n = Number(label);
	return unit && label.trim() !== '' && Number.isFinite(n) ? formatUnit(n, unit) : label;
}
