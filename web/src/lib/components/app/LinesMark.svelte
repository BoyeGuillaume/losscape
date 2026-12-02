<!-- All of a chart's lines in one mark, drawn in one pass on its canvas: bands, unsmoothed
     lines, best so far, lines, dots. A LayerChart mark per line registers each with the chart,
     and every registration makes the chart work out its domains and every mark's positions
     again: with many runs, that's what froze the page. This registers no mark (the chart is
     given its domains), just something to draw. -->
<script lang="ts">
	import { getChartContext } from 'layerchart';
	import { area, curveLinear, line as linePath, type CurveFactory } from 'd3-shape';

	import type { Row } from '#lib/charts/lines.js';
	import type { ChartSeries } from '#lib/charts/settings.js';

	type Line = { series: ChartSeries; rows: Row[]; ascending: boolean };

	let {
		lines,
		colors,
		highlight,
		band,
		raw,
		best,
		curveOf,
		dots
	}: {
		lines: Line[];
		colors: Record<string, string>;
		/** The series picked out; the others fade. */
		highlight: string | null;
		/** Each line's band (its range, or a group's spread). */
		band: boolean;
		/** The unsmoothed values, faint, under the smoothed line. */
		raw: boolean;
		/** The best value so far, dashed. */
		best: boolean;
		curveOf: (line: Line) => CurveFactory | undefined;
		dots: Record<string, { all: boolean; rows: Row[] }>;
	} = $props();

	const chart = getChartContext();

	function render(ctx: CanvasRenderingContext2D) {
		const x = chart.xScale as unknown as (v: number) => number;
		const y = chart.yScale as unknown as (v: number) => number;
		const faded = (l: Line) => !!highlight && highlight !== l.series.id;
		const stroke = (
			l: Line,
			value: (r: Row) => number | null,
			width: number,
			alpha: number,
			dash: number[] = []
		) => {
			const path = linePath<Row>()
				.x((r) => x(r.x))
				.y((r) => y(value(r)!))
				.defined((r) => value(r) !== null)
				.curve(curveOf(l) ?? curveLinear)
				.context(ctx);
			ctx.beginPath();
			path(l.rows);
			ctx.strokeStyle = colors[l.series.id];
			ctx.lineWidth = width;
			ctx.globalAlpha = alpha;
			ctx.setLineDash(dash);
			ctx.stroke();
		};
		ctx.save();
		ctx.lineJoin = 'round';
		ctx.lineCap = 'round';
		if (band) {
			for (const l of lines) {
				const path = area<Row>()
					.x((r) => x(r.x))
					.y0((r) => y(r.min!))
					.y1((r) => y(r.max!))
					.defined((r) => r.min !== null && r.max !== null)
					.curve(curveOf(l) ?? curveLinear)
					.context(ctx);
				ctx.beginPath();
				path(l.rows);
				ctx.fillStyle = colors[l.series.id];
				ctx.globalAlpha = l.series.runs.length > 1 ? 0.2 : lines.length > 1 ? 0.1 : 0.16;
				ctx.fill();
			}
		}
		if (raw) for (const l of lines) stroke(l, (r) => r.raw, 1, 0.25);
		if (best) for (const l of lines) stroke(l, (r) => r.best, 1.25, 0.8, [4, 3]);
		for (const l of lines) {
			const width = highlight === l.series.id ? 2.5 : l.series.runs.length > 1 ? 2 : 1.5;
			const alpha = faded(l) ? 0.15 : 1;
			stroke(l, (r) => r.y, width, alpha);
			const d = dots[l.series.id];
			if (!d?.rows.length) continue;
			ctx.fillStyle = colors[l.series.id];
			ctx.globalAlpha = alpha;
			ctx.beginPath();
			const radius = d.all ? 2.5 : 3;
			for (const r of d.rows) {
				if (r.y === null) continue;
				const [cx, cy] = [x(r.x), y(r.y)];
				ctx.moveTo(cx + radius, cy);
				ctx.arc(cx, cy, radius, 0, 2 * Math.PI);
			}
			ctx.fill();
		}
		ctx.restore();
	}

	chart.registerComponent({
		name: 'Lines',
		kind: 'mark',
		canvasRender: {
			render,
			deps: () => [
				lines,
				colors,
				highlight,
				band,
				raw,
				best,
				curveOf,
				dots,
				chart.xScale,
				chart.yScale
			]
		}
	});
</script>
