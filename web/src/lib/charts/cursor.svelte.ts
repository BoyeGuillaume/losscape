// Where the pointer is on a chart, in that chart's x units (a step, a time...), for the other
// charts of the page to mark the same place: losses and accuracies line up.

export const cursor = $state<{ x: number | null; axis: string | null; source: symbol | null }>({
	x: null,
	axis: null,
	source: null
});

let frame = 0;
let next: { x: number | null; axis: string | null; source: symbol | null } | null = null;

/** At most once a frame: every chart redraws when it changes. */
export function moveCursor(x: number | null, axis: string | null, source: symbol) {
	if (x === null && cursor.source !== source && next?.source !== source) return;
	next = { x, axis, source };
	if (frame) return;
	frame = requestAnimationFrame(() => {
		frame = 0;
		if (next) Object.assign(cursor, next);
		next = null;
	});
}
