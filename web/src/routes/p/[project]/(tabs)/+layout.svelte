<script lang="ts">
	import type { Snippet } from 'svelte';
	import { resolve } from '$app/paths';
	import BackLink from '#lib/components/app/BackLink.svelte';
	import { page } from '$app/state';

	import { ApiError, apiJson } from '#lib/api/client.js';
	import type { ProjectInfo } from '#lib/api/types.js';
	import ErrorCard from '#lib/components/app/ErrorCard.svelte';
	import { buttonVariants } from '#lib/components/ui/button/index.js';
	import { poll } from '#lib/poll.svelte.js';
	import { useProjectMetrics } from '#lib/metrics/store.svelte.js';
	import { useProjectTags } from '#lib/tags/store.svelte.js';

	let { children }: { children: Snippet } = $props();

	const project = $derived(page.params.project ?? '');
	useProjectMetrics(() => project);
	useProjectTags(() => project);
	// Mistyped, deleted, or access lost, also while looking at it.
	const info = poll(
		() => apiJson<ProjectInfo>(`/projects/${encodeURIComponent(project)}`),
		() => 60_000
	);
	const gone = $derived(info.error instanceof ApiError && info.error.status === 404);

	const tabs = $derived([
		{
			label: 'Overview',
			href: resolve('/p/[project]/(tabs)/overview', { project }),
			route: '/overview'
		},
		{ label: 'Runs', href: resolve('/p/[project]/(tabs)/runs', { project }), route: '/runs' },
		{
			label: 'Compare',
			href: resolve('/p/[project]/(tabs)/compare', { project }),
			route: '/compare'
		},
		{
			label: 'Metrics',
			href: resolve('/p/[project]/(tabs)/metrics', { project }),
			route: '/metrics'
		},
		{ label: 'Tags', href: resolve('/p/[project]/(tabs)/tags', { project }), route: '/tags' },
		{
			label: 'Settings',
			href: resolve('/p/[project]/(tabs)/settings', { project }),
			route: '/settings'
		}
	]);
	const current = $derived(page.route.id?.replace('/p/[project]/(tabs)', '') ?? '');
	/** The part of the project shown (the sidebar goes from one to another). */
	const section = $derived(tabs.find((t) => current === t.route));
	/** A metric's page links back to where it was opened from (a chart), or to the list. */
	const onMetricPage = $derived(current === '/metrics/[...name]');
	/** Where a metric's page goes back to without a page before it: the Metrics tab. */
	const back = $derived({
		href: resolve('/p/[project]/(tabs)/metrics', { project }),
		label: 'Metrics'
	});
</script>

{#snippet content()}
	<!-- The Overview has a header of its own: the project at a glance. -->
	<header class={section?.route === '/overview' ? 'contents' : 'mb-6'}>
		{#if onMetricPage}
			<BackLink fallback={back} />
		{/if}
		{#if section && section.route !== '/overview'}
			<a
				href={resolve('/p/[project]/(tabs)/overview', { project })}
				class="text-sm text-muted-foreground hover:text-foreground">{project}</a
			>
			<h1 class="text-2xl font-semibold tracking-tight">{section.label}</h1>
		{/if}
	</header>
	{@render children()}
{/snippet}

<div class="mx-auto max-w-[1600px]">
	{#if gone}
		<ErrorCard error={info.error} what="project">
			<a class={buttonVariants({ size: 'sm' })} href={resolve('/')}>Go to projects</a>
		</ErrorCard>
	{:else}
		{@render content()}
	{/if}
</div>
