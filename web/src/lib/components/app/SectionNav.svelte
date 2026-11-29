<!-- A long page's sections, beside it on wide screens: where you are, and a jump to the rest. -->
<script lang="ts">
	import { cn } from '#lib/utils.js';

	let { items }: { items: { id: string; label: string }[] } = $props();
	let current = $state('');

	// The section at the top of the view is the one being read.
	$effect(() => {
		const sections = items
			.map((i) => document.getElementById(i.id))
			.filter((e): e is HTMLElement => !!e);
		// eslint-disable-next-line svelte/prefer-svelte-reactivity -- bookkeeping, not shown
		const seen = new Map<string, boolean>();
		const observer = new IntersectionObserver(
			(entries) => {
				for (const e of entries) seen.set(e.target.id, e.isIntersecting);
				current = items.find((i) => seen.get(i.id))?.id ?? current;
			},
			{ rootMargin: '-64px 0px -55% 0px' }
		);
		for (const s of sections) observer.observe(s);
		return () => observer.disconnect();
	});
</script>

<nav aria-label="Sections" class="sticky top-20 hidden h-fit text-sm lg:block">
	<ul class="grid gap-0.5 border-l">
		{#each items as item (item.id)}
			<li>
				<a
					href={`#${item.id}`}
					aria-current={current === item.id ? 'location' : undefined}
					class={cn(
						'-ml-px block border-l-2 border-transparent py-1 pl-3 text-muted-foreground transition-colors hover:text-foreground',
						current === item.id && 'border-primary font-medium text-foreground'
					)}>{item.label}</a
				>
			</li>
		{/each}
	</ul>
</nav>
