<script lang="ts">
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import Pencil from '@lucide/svelte/icons/pencil';
	import { tick } from 'svelte';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';

	import { app } from '#lib/app.svelte.js';
	import Markdown from '#lib/components/docs/Markdown.svelte';
	import { Skeleton } from '#lib/components/ui/skeleton/index.js';
	import { loadContent, parse, REPOSITORY, type Parsed } from '#lib/docs/docs.js';
	import { neighbours, pageAt } from '#lib/docs/pages.js';

	const doc = $derived(pageAt(page.params.slug ?? ''));
	let parsed = $state.raw<Parsed | null>(null);
	let missing = $state(false);

	$effect(() => {
		const current = doc;
		parsed = null;
		missing = false;
		if (!current) return;
		let live = true;
		void loadContent().then(async (texts) => {
			if (!live) return;
			const text = texts[current.slug];
			if (text === undefined) {
				missing = true;
				return;
			}
			// Commands to copy as they are: this server, rather than the example one.
			parsed = parse(text, current.live && !__DOCS_SITE__ ? location.origin : undefined);
			await tick();
			const id = decodeURIComponent(location.hash.slice(1));
			if (id) document.getElementById(id)?.scrollIntoView();
			else window.scrollTo(0, 0);
		});
		return () => (live = false);
	});

	const around = $derived(doc ? neighbours(doc) : {});
	const toc = $derived(parsed?.headings.filter((h) => h.depth <= 3) ?? []);
	const site = $derived(__DOCS_SITE__ ? 'losscape' : app.name || 'losscape');
</script>

<svelte:head>
	<title>{parsed?.title ?? 'Docs'} · {site} docs</title>
</svelte:head>

{#if !doc || missing}
	<div class="max-w-3xl">
		<h1 class="mb-4 text-3xl font-semibold tracking-tight">Page not found</h1>
		<p class="text-muted-foreground">
			There's no such page in these docs. <a
				class="font-medium text-primary hover:underline"
				href={resolve('/docs/[...slug]', { slug: '' })}>Start from the beginning</a
			>, or search (Ctrl+K).
		</p>
	</div>
{:else}
	<div class="flex gap-10">
		<article class="max-w-3xl min-w-0 flex-1">
			{#if parsed}
				<Markdown tokens={parsed.tokens} slug={doc.slug} />
			{:else}
				<Skeleton class="mb-6 h-9 w-2/3" />
				{#each [0, 1, 2, 3] as i (i)}<Skeleton class="mb-3 h-4 w-full" />{/each}
			{/if}
			<footer class="mt-16 grid gap-6 border-t pt-6 text-sm">
				<div class="flex gap-4">
					{#if around.previous}
						<a
							class="group flex flex-1 items-center gap-2 rounded-lg border p-3 hover:bg-muted"
							href={resolve('/docs/[...slug]', { slug: around.previous.slug })}
						>
							<ChevronLeft class="size-4 text-muted-foreground" />
							<span class="grid">
								<span class="text-xs text-muted-foreground">Previous</span>
								<span class="font-medium">{around.previous.label}</span>
							</span>
						</a>
					{:else}<span class="flex-1"></span>{/if}
					{#if around.next}
						<a
							class="group flex flex-1 items-center justify-end gap-2 rounded-lg border p-3 text-right hover:bg-muted"
							href={resolve('/docs/[...slug]', { slug: around.next.slug })}
						>
							<span class="grid">
								<span class="text-xs text-muted-foreground">Next</span>
								<span class="font-medium">{around.next.label}</span>
							</span>
							<ChevronRight class="size-4 text-muted-foreground" />
						</a>
					{:else}<span class="flex-1"></span>{/if}
				</div>
				<!-- Another site. -->
				<!-- eslint-disable svelte/no-navigation-without-resolve -->
				<a
					class="flex items-center gap-1.5 text-muted-foreground hover:text-foreground"
					href={`${REPOSITORY}/edit/master/docs/${doc.slug}.md`}
					target="_blank"
					rel="noopener noreferrer"
					><Pencil class="size-3.5" /> Suggest a change to this page</a
				>
				<!-- eslint-enable svelte/no-navigation-without-resolve -->
			</footer>
		</article>
		{#if toc.length}
			<nav
				class="sticky top-22 hidden h-fit max-h-[calc(100svh-7rem)] w-52 shrink-0 overflow-y-auto text-sm xl:block"
				aria-label="On this page"
			>
				<p class="mb-2 text-xs font-medium text-muted-foreground">On this page</p>
				<ul class="grid gap-1.5">
					{#each toc as h (h.id)}
						<li class={h.depth === 3 ? 'pl-3' : ''}>
							<a class="text-muted-foreground hover:text-foreground" href={`#${h.id}`}
								>{h.text}</a
							>
						</li>
					{/each}
				</ul>
			</nav>
		{/if}
	</div>
{/if}
