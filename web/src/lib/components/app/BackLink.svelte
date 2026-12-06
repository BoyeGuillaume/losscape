<!-- "← back": to the page this tab was on before (as it was left), else to `fallback`, the
     page's parent (a link opened from elsewhere, or after a reload). -->
<script lang="ts">
	import ArrowLeft from '@lucide/svelte/icons/arrow-left';

	import { goBack, previous } from '#lib/history.svelte.js';

	let { fallback }: { fallback: { href: string; label: string } } = $props();
	const to = $derived(previous.page);
</script>

<!-- eslint-disable svelte/no-navigation-without-resolve -- resolved by whoever recorded or passed it -->
<a
	href={to?.href ?? fallback.href}
	class="mb-2 inline-flex w-fit max-w-full items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
	onclick={(e) => {
		// The browser's back: as the page was left. A new tab or window: just the link.
		if (!to || e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
		e.preventDefault();
		goBack(to);
	}}
>
	<ArrowLeft class="size-4 shrink-0" />
	<span class="truncate">{to?.label ?? fallback.label}</span>
</a>
<!-- eslint-enable svelte/no-navigation-without-resolve -->
