<!-- Inside a flow: where to look. At first (and in or out of fullscreen), the start of the
     graph, as tall as fits but readable; when a module is opened or closed, all of it if that's
     readable, else centred on it; when going to something, centred on it. -->
<script lang="ts">
	import { useSvelteFlow } from '@xyflow/svelte';

	let {
		key,
		width,
		height,
		focus,
		jump
	}: {
		/** Changes when the view should move. */
		key: string;
		/** The graph's size. */
		width: number;
		height: number;
		/** Where to centre, or null for the start. */
		focus: { x: number; y: number } | null;
		/** Going to something (from a reference), rather than opening or closing. */
		jump: boolean;
	} = $props();
	const flow = useSvelteFlow();
	/** Smallest zoom it's readable at. */
	const READABLE = 0.55;
	let last = '';
	$effect(() => {
		const now = key;
		if (now === last) return;
		const first = !last;
		last = now;
		// After the nodes are measured and the frame has its size.
		requestAnimationFrame(() => {
			const frame = document.querySelector<HTMLElement>('.model-graph');
			const [wide, tall] = [frame?.clientWidth ?? 800, frame?.clientHeight ?? 600];
			const duration = first ? 0 : 250;
			const whole = Math.min((wide - 64) / width, (tall - 120) / height);
			if (focus && jump) {
				void flow.setCenter(focus.x, focus.y, {
					zoom: Math.max(flow.getZoom(), 0.8),
					duration
				});
			} else if (focus && whole < READABLE) {
				void flow.setCenter(focus.x, focus.y, { zoom: flow.getZoom(), duration });
			} else if (focus || whole >= READABLE) {
				void flow.fitView({ padding: 0.06, maxZoom: 1.1, duration });
			} else {
				const zoom = Math.min(1.1, Math.max(READABLE, (tall - 120) / Math.max(1, height)));
				void flow.setViewport(
					{ x: 32, y: Math.max(56, (tall - height * zoom) / 2), zoom },
					{ duration }
				);
			}
		});
	});
</script>
