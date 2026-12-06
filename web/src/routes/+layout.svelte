<script lang="ts">
	import './layout.css';
	import Search from '@lucide/svelte/icons/search';
	import favicon from '#lib/assets/favicon.svg';
	import { ModeWatcher, setMode } from 'mode-watcher';
	import { untrack } from 'svelte';
	import { onNavigate } from '$app/navigation';
	import { trackHistory } from '#lib/history.svelte.js';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import type { LayoutProps } from './$types';

	import { app, loadApp } from '#lib/app.svelte.js';
	import { appearance, PALETTE_KEY } from '#lib/appearance.svelte.js';
	import { auth, loadMe } from '#lib/auth.svelte.js';
	import AuthScreen from '#lib/components/app/AuthScreen.svelte';
	import AppSidebar from '#lib/components/app/AppSidebar.svelte';
	import PageBackdrop from '#lib/components/app/PageBackdrop.svelte';
	import CommandPalette from '#lib/components/app/CommandPalette.svelte';
	import ConnectionBanner from '#lib/components/app/ConnectionBanner.svelte';
	import NotificationBell from '#lib/components/app/NotificationBell.svelte';
	import ErrorCard from '#lib/components/app/ErrorCard.svelte';
	import * as Breadcrumb from '#lib/components/ui/breadcrumb/index.js';
	import { Separator } from '#lib/components/ui/separator/index.js';
	import * as Sidebar from '#lib/components/ui/sidebar/index.js';
	import { Toaster } from '#lib/components/ui/sonner/index.js';
	import * as Tooltip from '#lib/components/ui/tooltip/index.js';
	import { onRestored } from '#lib/connection.svelte.js';
	import { nav } from '#lib/nav.svelte.js';
	import { palette } from '#lib/palette.svelte.js';
	import { sidebarWidth } from '#lib/sidebar-width.svelte.js';

	let { children }: LayoutProps = $props();
	const mac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform);

	// From one page to another, a short cross-fade (where the browser can, and nobody asked for
	// less motion). Not when only the page's state changes (a filter, a sort): that's in place.
	// Where back links go: the entries of this tab's history (lib/history.svelte.ts).
	trackHistory();

	onNavigate((navigation) => {
		if (
			!document.startViewTransition ||
			matchMedia('(prefers-reduced-motion: reduce)').matches ||
			navigation.from?.url.pathname === navigation.to?.url.pathname
		) {
			return;
		}
		return new Promise((started) => {
			document.startViewTransition(async () => {
				started();
				await navigation.complete;
			});
		});
	});

	/** The docs: readable signed in or not, outside the app's frame. */
	const docs = $derived(page.route.id?.startsWith('/docs') ?? false);

	$effect(() => {
		// The public docs site has no server to ask.
		if (__DOCS_SITE__) return;
		void loadMe();
		void loadApp();
		// It may have been upgraded, or have been the reason these failed.
		return onRestored(() => {
			if (auth.user === undefined) void loadMe();
			void loadApp();
		});
	});

	/** Project tabs other than the run list, named in the header. */
	const TAB_LABELS: Record<string, string> = {
		'/p/[project]/(tabs)/compare': 'Compare',
		'/p/[project]/(tabs)/metrics': 'Metrics',
		'/p/[project]/(tabs)/tags': 'Tags',
		'/p/[project]/(tabs)/settings': 'Settings'
	};

	const project = $derived(page.params.project);
	const run = $derived(page.params.run);

	/** Where we are, for the header. */
	const crumbs = $derived.by((): { label: string; href?: string }[] => {
		if (page.error) {
			return [{ label: page.status === 404 ? 'Page not found' : 'Something went wrong' }];
		}
		if (page.route.id === '/settings') return [{ label: 'Settings' }];
		if (page.route.id === '/settings/appearance') {
			return [{ label: 'Settings', href: resolve('/settings') }, { label: 'Appearance' }];
		}
		if (page.route.id === '/settings/admin') {
			return [{ label: 'Settings', href: resolve('/settings') }, { label: 'Administration' }];
		}
		if (page.route.id === '/about') return [{ label: 'About' }];
		const trail: { label: string; href?: string }[] = [
			{ label: 'Projects', href: resolve('/') }
		];
		if (project)
			trail.push({
				label: project,
				href: resolve('/p/[project]/(tabs)/overview', { project })
			});
		const tab = TAB_LABELS[page.route.id ?? ''];
		if (tab) trail.push({ label: tab });
		if (project && page.route.id === '/p/[project]/(tabs)/metrics/[...name]') {
			const name = page.params.name ?? '';
			trail.push(
				{ label: 'Metrics', href: resolve('/p/[project]/(tabs)/metrics', { project }) },
				{ label: name.endsWith('/*') ? name.slice(0, -1) : name }
			);
		}
		if (run) trail.push({ label: nav.runName ?? run.slice(0, 8) });
		return trail;
	});

	// The theme in use: this browser's, else the account's, else the system's. Untracked:
	// mode-watcher reads its own state while setting it.
	$effect(() => {
		// Not before the account's settings are known: they'd flash from the defaults to them.
		if (auth.user === undefined) return;
		const theme = appearance.current.theme;
		untrack(() => setMode(theme));
	});
	// Its colours: remembered for the next visit to have them from the start (src/app.html).
	$effect(() => {
		if (auth.user === undefined) return;
		const palette = appearance.current.palette;
		document.documentElement.dataset.palette = palette;
		try {
			localStorage.setItem(PALETTE_KEY, palette);
		} catch {
			// The next visit starts with the default colours, for a moment.
		}
	});
</script>

<svelte:head>
	<!-- Only once known, so a custom icon doesn't follow a flash of the built-in one. Docs
	     pages name themselves. -->
	{#if app.name && !docs}
		<link rel="icon" href={app.info?.favicon ?? favicon} />
		<title>{crumbs[crumbs.length - 1].label} · {app.name}</title>
	{/if}
</svelte:head>

<ModeWatcher />
<Toaster position="bottom-right" closeButton />
<ConnectionBanner />
<Tooltip.Provider>
	{#if docs || auth.user}
		<CommandPalette />
	{/if}
	{#if docs}
		{@render children()}
	{:else if auth.user === undefined}
		<div class="grid min-h-svh place-items-center p-4" aria-busy={!auth.error}>
			{#if auth.error}
				<div class="w-full max-w-lg">
					<ErrorCard error={auth.error} what="session" retry={() => void loadMe()} />
				</div>
			{/if}
		</div>
	{:else if auth.user}
		<!-- Its width, as dragged; no animation while dragging, so it follows the pointer. -->
		<Sidebar.Provider
			style="--sidebar-width: {sidebarWidth.px}px"
			class={sidebarWidth.resizing ? '[&_*]:transition-none!' : ''}
		>
			<AppSidebar />
			<!-- isolate: the backdrop goes behind the page, not behind the inset's background. -->
			<Sidebar.Inset class="isolate min-w-0">
				{#if appearance.current.backdrop === 'contours'}<PageBackdrop />{/if}
				<header
					class="sticky top-0 z-40 flex h-12 shrink-0 items-center gap-2 border-b bg-background/85 px-4 backdrop-blur"
				>
					<Sidebar.Trigger class="-ml-1" />
					<Separator
						orientation="vertical"
						class="mr-1 data-[orientation=vertical]:h-4"
					/>
					<Breadcrumb.Root class="min-w-0">
						<Breadcrumb.List class="flex-nowrap">
							{#each crumbs as crumb, i (i)}
								{#if i > 0}<Breadcrumb.Separator />{/if}
								<Breadcrumb.Item class="min-w-0">
									{#if crumb.href && i < crumbs.length - 1}
										<Breadcrumb.Link class="truncate" href={crumb.href}
											>{crumb.label}</Breadcrumb.Link
										>
									{:else}
										<Breadcrumb.Page class="truncate"
											>{crumb.label}</Breadcrumb.Page
										>
									{/if}
								</Breadcrumb.Item>
							{/each}
						</Breadcrumb.List>
					</Breadcrumb.Root>
					<div class="ml-auto"></div>
					<NotificationBell />
					<button
						class="flex h-8 shrink-0 items-center gap-2 rounded-md border bg-muted/40 px-2.5 text-sm text-muted-foreground hover:bg-muted sm:w-56"
						onclick={() => (palette.open = true)}
						aria-label="Search"
					>
						<Search class="size-4" />
						<span class="hidden flex-1 text-left sm:inline">Search</span>
						<kbd
							class="hidden rounded border bg-background px-1.5 font-mono text-[10px] sm:inline"
							>{mac ? '⌘' : 'Ctrl'} K</kbd
						>
					</button>
				</header>
				<div class="flex-1 p-4 md:p-6">
					{@render children()}
				</div>
			</Sidebar.Inset>
		</Sidebar.Provider>
	{:else if page.route.id === '/about'}
		{@render children()}
	{:else}
		<AuthScreen />
	{/if}
</Tooltip.Provider>
