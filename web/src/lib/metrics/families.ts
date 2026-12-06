// Families found in metric names: metrics that differ only by a number, wherever it is
// (val/pck-4, val/pck-8, val/pck-16; layers/0/grad_norm, layers/1/grad_norm…), offered in the
// Metrics tab as `val/pck-{k}`, `layers/{k}/grad_norm`. Families of names (`loss/{task}`)
// aren't guessed: too many unrelated metrics share a prefix. They're made by typing a pattern.

export type FamilyCandidate = { pattern: string; members: string[] };

const NUMBER = /\d+(?:\.\d+)?/g;

/** Families of at least `min` metrics, system metrics aside. A metric with several numbers is
 * a member of the family the most metrics share (`layer3/head5/attn`: the layers', if more
 * metrics differ by their layer); among equals, the one of its last number. */
export function detectFamilies(keys: Iterable<string>, min = 3): FamilyCandidate[] {
	const sizes = new Map<string, number>();
	const patternsOf = new Map<string, string[]>();
	for (const key of keys) {
		if (key.startsWith('system/') || /[*{}]/.test(key)) continue;
		const patterns: string[] = [];
		for (const m of key.matchAll(NUMBER)) {
			const at = m.index!;
			// Whole numbers only: not the "2" of "1.2", nor a number glued to another.
			if (/[\d.]/.test(key[at - 1] ?? '') || /\d/.test(key[at + m[0].length] ?? '')) continue;
			const pattern = `${key.slice(0, at)}{k}${key.slice(at + m[0].length)}`;
			patterns.push(pattern);
			sizes.set(pattern, (sizes.get(pattern) ?? 0) + 1);
		}
		if (patterns.length) patternsOf.set(key, patterns);
	}
	const groups = new Map<string, string[]>();
	for (const [key, patterns] of patternsOf) {
		let best = patterns[patterns.length - 1];
		for (const p of patterns) if (sizes.get(p)! > sizes.get(best)!) best = p;
		groups.set(best, [...(groups.get(best) ?? []), key]);
	}
	return [...groups]
		.filter(([, members]) => members.length >= min)
		.map(([pattern, members]) => ({ pattern, members: members.sort(byNumber(pattern)) }))
		.sort((a, b) => a.pattern.localeCompare(b.pattern));
}

/** Members in order of their number. */
function byNumber(pattern: string) {
	const at = pattern.indexOf('{k}');
	const num = (key: string) => parseFloat(key.slice(at));
	return (a: string, b: string) => num(a) - num(b);
}

/** Why a typed pattern can't be a family, or null if it can: one `{name}`, and metrics. */
export function familyProblem(pattern: string, members: string[]): string | null {
	const params = [...pattern.matchAll(/\{([A-Za-z_]\w*)\}/g)];
	if (params.length !== 1)
		return 'A family has one part that varies: write it {name}, e.g. layers/{i}/grad_norm.';
	if (pattern.includes('*')) return 'No * in a family: its members vary by {name} only.';
	if (members.length < 2) return 'It needs at least two metrics: none or one matches.';
	return null;
}
