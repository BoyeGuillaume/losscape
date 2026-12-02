// The contour lines of a landscape, drawn behind the sign-in form and (fainter) the top of the
// app's pages. Deterministic: the same drawing every time.

export const BACKDROP = { width: 1600, height: 1000, lines: 28 };

/** One contour: a gently rolling line across the drawing, its own mix of waves. */
function contour(i: number, { width: W, height: H, lines }: typeof BACKDROP): string {
	const base = (H / (lines - 1)) * i;
	const points: [number, number][] = [];
	for (let x = -40; x <= W + 40; x += 40) {
		const t = x / W;
		const y =
			base +
			38 * Math.sin(t * 5.1 + i * 0.35) +
			22 * Math.sin(t * 11.3 - i * 0.21) +
			60 * Math.exp(-(((t - 0.72) * 4) ** 2)) * Math.sin(i * 0.4) +
			45 * Math.exp(-(((t - 0.22) * 5) ** 2)) * Math.cos(i * 0.31);
		points.push([x, y]);
	}
	// Smooth through the points (Catmull-Rom as cubic Béziers).
	let d = `M${points[0][0]},${points[0][1].toFixed(1)}`;
	for (let k = 0; k < points.length - 1; k++) {
		const [p0, p1, p2, p3] = [
			points[Math.max(0, k - 1)],
			points[k],
			points[k + 1],
			points[Math.min(points.length - 1, k + 2)]
		];
		const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
		const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
		d += ` C${c1[0].toFixed(1)},${c1[1].toFixed(1)} ${c2[0].toFixed(1)},${c2[1].toFixed(1)} ${p2[0]},${p2[1].toFixed(1)}`;
	}
	return d;
}

/** Every contour's path; every 4th is an index line, drawn stronger. */
export const contourPaths = Array.from({ length: BACKDROP.lines }, (_, i) => contour(i, BACKDROP));
