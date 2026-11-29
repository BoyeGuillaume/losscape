<!-- A page's header: its title, one line about it, and its actions on the right. -->
<script lang="ts">
	import type { Snippet } from 'svelte';

	let {
		title,
		description,
		actions
	}: { title: string; description?: string; actions?: Snippet } = $props();
</script>

<header class="mb-6 flex flex-wrap items-end justify-between gap-x-4 gap-y-3">
	<div class="grid min-w-0 gap-1">
		<h1 class="truncate text-2xl font-semibold tracking-tight">{title}</h1>
		{#if description}<p class="text-sm text-muted-foreground">{description}</p>{/if}
	</div>
	{#if actions}<div class="flex flex-wrap items-center gap-2">{@render actions()}</div>{/if}
</header>
