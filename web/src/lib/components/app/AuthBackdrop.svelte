<!-- The sign-in page's default background: the contour lines of a landscape, faint, in the
     theme's colour, fading out towards the middle where the form is. Deterministic: the same
     drawing every time. An administrator's own image replaces it (LOSSCAPE_AUTH_BACKGROUND). -->
<script lang="ts">
	const W = 1600;
	const H = 1000;
	const LINES = 28;

	/** One contour: a gently rolling line across the page, its own mix of waves. */
	function contour(i: number): string {
		const base = (H / (LINES - 1)) * i;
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

	const paths = Array.from({ length: LINES }, (_, i) => contour(i));
</script>

<svg
	class="pointer-events-none absolute inset-0 size-full text-primary"
	viewBox="0 0 {W} {H}"
	preserveAspectRatio="xMidYMid slice"
	aria-hidden="true"
>
	<defs>
		<radialGradient id="auth-fade" cx="50%" cy="50%" r="60%">
			<stop offset="0.25" stop-color="white" stop-opacity="0.15" />
			<stop offset="1" stop-color="white" stop-opacity="1" />
		</radialGradient>
		<mask id="auth-mask">
			<rect width={W} height={H} fill="url(#auth-fade)" />
		</mask>
	</defs>
	<g mask="url(#auth-mask)" fill="none" stroke="currentColor">
		{#each paths as d, i (i)}
			<path {d} stroke-width={i % 4 === 0 ? 1.4 : 0.9} opacity={i % 4 === 0 ? 0.22 : 0.12} />
		{/each}
	</g>
</svg>
