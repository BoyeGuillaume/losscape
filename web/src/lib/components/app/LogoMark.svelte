<!-- losscape's mark: a loss landscape (a ridge behind), and a loss curve settling into its
     valley, the minimum marked. Also lib/assets/favicon.svg. -->
<script lang="ts">
	let { class: className = 'size-4' }: { class?: string } = $props();
</script>

<svg viewBox="0 0 24 24" class={className} fill="none" stroke="currentColor" aria-hidden="true">
	<path
		d="M3 10.5c2.5 0 3.5-3 6-3s3.5 4 6.5 4 3-2 5.5-2"
		stroke-width="1.6"
		stroke-linecap="round"
		opacity="0.45"
	/>
	<path
		d="M3 5.5c2 0 3 11.5 7 11.5s3.5-3 6-3 2.5 1.5 5 1.5"
		stroke-width="2.25"
		stroke-linecap="round"
		stroke-linejoin="round"
	/>
	<circle cx="10" cy="17" r="1.9" fill="currentColor" stroke="none" />
</svg>
