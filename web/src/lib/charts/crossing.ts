// Where a line crosses a vertical: for fitting the y range to a view that falls between two
// points, where the line is all there is to see.

/** Slope at a point between two others, as d3's monotone curve takes it (Steffen's method). */
function slope3(x0: number, y0: number, x1: number, y1: number, x2: number, y2: number) {
	const h0 = x1 - x0;
	const h1 = x2 - x1;
	const s0 = (y1 - y0) / h0;
	const s1 = (y2 - y1) / h1;
	const p = (s0 * h1 + s1 * h0) / (h0 + h1);
	const sign = (v: number) => (v < 0 ? -1 : 1);
	return (sign(s0) + sign(s1)) * Math.min(Math.abs(s0), Math.abs(s1), 0.5 * Math.abs(p)) || 0;
}

/** Slope at an end of a line, from the slope `t` at the other end of its segment (d3's). */
function slope2(x0: number, y0: number, x1: number, y1: number, t: number) {
	const h = x1 - x0;
	return h ? ((3 * (y1 - y0)) / h - t) / 2 : t;
}

/**
 * The value at `x` of the line through `rows` (sorted by x), as drawn: straight between the
 * two points around it, or along the monotone curve through them (`curved`, as d3's
 * curveMonotoneX draws it); in log space on a log scale. Null where there's no line: outside
 * the rows, or next to a point that isn't drawn (a gap).
 */
export function crossing<Row extends { x: number }>(
	rows: readonly Row[],
	x: number,
	value: (row: Row) => number | null,
	log = false,
	curved = false
): number | null {
	const usable = (v: number | null): v is number =>
		v !== null && Number.isFinite(v) && (!log || v > 0);
	// Last row at or before x.
	let lo = 0;
	let hi = rows.length - 1;
	if (hi < 0 || x < rows[0].x || x > rows[hi].x) return null;
	while (lo < hi) {
		const mid = Math.ceil((lo + hi) / 2);
		if (rows[mid].x <= x) lo = mid;
		else hi = mid - 1;
	}
	const a = value(rows[lo]);
	if (rows[lo].x === x) return usable(a) ? a : null;
	const next = rows[lo + 1];
	const b = next ? value(next) : null;
	if (!usable(a) || !usable(b)) return null;
	const f = (v: number) => (log ? Math.log(v) : v);
	const back = (v: number) => (log ? Math.exp(v) : v);
	const [x0, x1, y0, y1] = [rows[lo].x, next.x, f(a), f(b)];
	const u = (x - x0) / (x1 - x0);
	if (!curved) return back(y0 + u * (y1 - y0));
	// The curve's slopes at both ends of the segment, from the points beyond them when drawn.
	const before = lo > 0 ? value(rows[lo - 1]) : null;
	const after = lo + 2 < rows.length ? value(rows[lo + 2]) : null;
	let t0 = usable(before) ? slope3(rows[lo - 1].x, f(before), x0, y0, x1, y1) : null;
	let t1 = usable(after) ? slope3(x0, y0, x1, y1, rows[lo + 2].x, f(after)) : null;
	// Two points alone: a straight line.
	if (t0 === null && t1 === null) return back(y0 + u * (y1 - y0));
	t0 ??= slope2(x0, y0, x1, y1, t1!);
	t1 ??= slope2(x0, y0, x1, y1, t0);
	// The segment is a cubic Bézier whose control points are evenly spaced across x.
	const dx = x1 - x0;
	const [c0, c1] = [y0 + (dx * t0) / 3, y1 - (dx * t1) / 3];
	const v = 1 - u;
	return back(v * v * v * y0 + 3 * v * v * u * c0 + 3 * v * u * u * c1 + u * u * u * y1);
}
