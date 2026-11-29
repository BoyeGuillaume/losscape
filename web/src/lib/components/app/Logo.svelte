<script lang="ts">
	import { app } from '#lib/app.svelte.js';
	import LogoMark from './LogoMark.svelte';
	import { cn } from '#lib/utils.js';

	let {
		class: className,
		markClass,
		compact = false
	}: { class?: string; markClass?: string; compact?: boolean } = $props();
</script>

<span class={cn('flex items-center gap-2 font-semibold tracking-tight', className)}>
	{#if app.info?.favicon}
		<img
			class={cn('size-7 shrink-0 rounded-lg object-contain', markClass)}
			src={app.info.favicon}
			alt=""
		/>
	{:else}
		<span
			class={cn(
				'grid size-7 shrink-0 place-items-center rounded-lg bg-primary text-primary-foreground',
				markClass
			)}
			aria-hidden="true"
		>
			<LogoMark class="size-[60%]" />
		</span>
	{/if}
	{#if !compact}<span>{app.name}</span>{/if}
</span>
