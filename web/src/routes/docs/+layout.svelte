<!-- The docs' frame: readable signed in or not, and as the public docs site. -->
<script lang="ts">
	import Menu from '@lucide/svelte/icons/menu';
	import Search from '@lucide/svelte/icons/search';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import type { LayoutProps } from './$types';

	import { auth } from '#lib/auth.svelte.js';
	import DocsNav from '#lib/components/docs/DocsNav.svelte';
	import Logo from '#lib/components/app/Logo.svelte';
	import { buttonVariants } from '#lib/components/ui/button/index.js';
	import * as Sheet from '#lib/components/ui/sheet/index.js';
	import { REPOSITORY } from '#lib/docs/docs.js';
	import { pageAt } from '#lib/docs/pages.js';
	import { palette } from '#lib/palette.svelte.js';

	let { children }: LayoutProps = $props();

	const current = $derived(pageAt(page.params.slug ?? '')?.slug ?? '');
	let menu = $state(false);
	const mac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform);
</script>

<div class="min-h-svh bg-background">
	<header
		class="sticky top-0 z-40 flex h-14 items-center gap-3 border-b bg-background/85 px-4 backdrop-blur md:px-6"
	>
		<Sheet.Root bind:open={menu}>
			<Sheet.Trigger
				class="{buttonVariants({ variant: 'ghost', size: 'icon' })} -ml-2 lg:hidden"
				aria-label="Pages"><Menu /></Sheet.Trigger
			>
			<Sheet.Content side="left" class="w-72 overflow-y-auto p-4 pt-12">
				<DocsNav {current} onNavigate={() => (menu = false)} />
			</Sheet.Content>
		</Sheet.Root>
		<a href={resolve('/docs/[...slug]', { slug: '' })} class="flex min-w-0 items-center gap-2">
			<Logo />
			<span class="hidden text-muted-foreground sm:inline">Docs</span>
		</a>
		<button
			class="ml-auto flex h-9 shrink-0 items-center gap-2 rounded-md border bg-muted/40 px-2.5 text-sm text-muted-foreground hover:bg-muted sm:w-full sm:max-w-64 sm:px-3"
			onclick={() => (palette.open = true)}
			aria-label="Search"
		>
			<Search class="size-4" />
			<span class="hidden flex-1 text-left sm:inline">Search</span>
			<kbd class="hidden rounded border bg-background px-1.5 font-mono text-[10px] sm:inline"
				>{mac ? '⌘' : 'Ctrl'} K</kbd
			>
		</button>
		{#if __DOCS_SITE__}
			<!-- Another site. -->
			<!-- eslint-disable svelte/no-navigation-without-resolve -->
			<a
				class={buttonVariants({ variant: 'outline', size: 'sm' })}
				href={REPOSITORY}
				target="_blank"
				rel="noopener noreferrer">GitHub</a
			>
			<!-- eslint-enable svelte/no-navigation-without-resolve -->
		{:else if auth.user}
			<a class={buttonVariants({ variant: 'outline', size: 'sm' })} href={resolve('/')}
				><span class="hidden sm:inline">Open the app</span><span class="sm:hidden">App</span
				></a
			>
		{:else if auth.user === null}
			<a class={buttonVariants({ variant: 'outline', size: 'sm' })} href={resolve('/')}
				>Sign in</a
			>
		{/if}
	</header>
	<div class="mx-auto flex max-w-7xl gap-10 px-4 md:px-6">
		<aside
			class="sticky top-14 hidden h-[calc(100svh-3.5rem)] w-56 shrink-0 overflow-y-auto py-8 lg:block"
		>
			<DocsNav {current} />
		</aside>
		<main class="min-w-0 flex-1 py-8">
			{@render children()}
		</main>
	</div>
</div>
