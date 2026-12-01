<script lang="ts">
	import type { Component, Snippet } from 'svelte';

	/** A placeholder for a missing part of a run: what's missing, why, and how to add it. */
	let {
		icon: Icon,
		title,
		description,
		children
	}: {
		icon: Component;
		title: string;
		description: Snippet;
		/** Under the description, aligned with it, e.g. a code example. */
		children?: Snippet;
	} = $props();
</script>

<!-- Not a card: an open space with a dashed edge, where the missing thing would be. -->
<div class="rounded-lg border border-dashed px-6 py-8">
	<div class="mx-auto flex max-w-3xl items-start gap-4">
		<div class="shrink-0 rounded-full bg-muted p-2.5 text-muted-foreground">
			<Icon class="size-5" />
		</div>
		<div class="grid min-w-0 flex-1 gap-1">
			<h3 class="text-base font-medium">{title}</h3>
			<p class="text-sm text-muted-foreground">{@render description()}</p>
			{#if children}
				<div class="mt-4 grid max-w-3xl gap-3">{@render children()}</div>
			{/if}
		</div>
	</div>
</div>
