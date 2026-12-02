<!-- The sign-in page's default background: the contour lines of a landscape, faint, in the
     theme's colour, fading out towards the middle where the form is. Deterministic: the same
     drawing every time. An administrator's own image replaces it (LOSSCAPE_AUTH_BACKGROUND). -->
<script lang="ts">
	import { BACKDROP, contourPaths as paths } from '#lib/backdrop.js';

	const { width: W, height: H } = BACKDROP;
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
