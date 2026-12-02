<!-- Behind the top of every page: the sign-in screen's contour lines, much fainter, and a tint
     of the theme's colour from the top right, all fading out before the content below (tables,
     charts) starts, so it stays on a plain background. Off in Appearance settings. -->
<script lang="ts">
	import { BACKDROP, contourPaths } from '#lib/backdrop.js';

	const { width: W, height: H } = BACKDROP;
</script>

<div
	class="page-backdrop pointer-events-none absolute inset-x-0 top-0 -z-10 h-[30rem]"
	aria-hidden="true"
>
	<div
		class="absolute inset-0 bg-[radial-gradient(ellipse_at_top_right,color-mix(in_oklch,var(--primary)_11%,transparent),transparent_65%)]"
	></div>
	<svg
		class="absolute inset-0 size-full text-primary"
		viewBox="0 0 {W} {H / 2}"
		preserveAspectRatio="xMidYMin slice"
	>
		<g fill="none" stroke="currentColor">
			{#each contourPaths as d, i (i)}
				<path
					{d}
					stroke-width={i % 4 === 0 ? 1.2 : 0.8}
					opacity={i % 4 === 0 ? 0.13 : 0.07}
				/>
			{/each}
		</g>
	</svg>
</div>

<style>
	/* Strongest at the top right, gone by the bottom: the drawing never reaches the content. */
	.page-backdrop {
		mask-image:
			linear-gradient(to bottom, black 0%, rgb(0 0 0 / 0.5) 45%, transparent 100%),
			linear-gradient(to left, black 30%, rgb(0 0 0 / 0.55) 100%);
		mask-composite: intersect;
	}
</style>
