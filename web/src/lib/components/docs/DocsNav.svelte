<!-- The docs' pages, by section. -->
<script lang="ts">
	import { resolve } from '$app/paths';

	import { SECTIONS } from '#lib/docs/pages.js';
	import { cn } from '#lib/utils.js';

	let { current, onNavigate }: { current: string; onNavigate?: () => void } = $props();
</script>

<nav class="grid gap-6 text-sm" aria-label="Docs">
	{#each SECTIONS as section (section.title)}
		<div class="grid gap-1">
			<p class="px-2 text-xs font-medium text-muted-foreground">{section.title}</p>
			{#each section.pages as p (p.slug)}
				<a
					href={resolve('/docs/[...slug]', { slug: p.slug })}
					onclick={onNavigate}
					aria-current={p.slug === current ? 'page' : undefined}
					class={cn(
						'rounded-md px-2 py-1 hover:bg-muted hover:text-foreground',
						p.slug === current
							? 'bg-muted font-medium text-foreground'
							: 'text-muted-foreground'
					)}>{p.label}</a
				>
			{/each}
		</div>
	{/each}
</nav>
