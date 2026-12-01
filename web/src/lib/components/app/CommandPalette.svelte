<!-- Ctrl+K (⌘K): jump to a project, a run (by name, alias, id or tag), a page of the app, or a
     section of the docs. Projects and runs are searched by the server, the docs here. -->
<script lang="ts">
	import BookOpen from '@lucide/svelte/icons/book-open';
	import CornerDownLeft from '@lucide/svelte/icons/corner-down-left';
	import FolderKanban from '@lucide/svelte/icons/folder-kanban';
	import Archive from '@lucide/svelte/icons/archive';
	import FlaskConical from '@lucide/svelte/icons/flask-conical';
	import ChartLine from '@lucide/svelte/icons/chart-line';
	import Folders from '@lucide/svelte/icons/folders';
	import GitCompareArrows from '@lucide/svelte/icons/git-compare-arrows';
	import Hash from '@lucide/svelte/icons/hash';
	import Info from '@lucide/svelte/icons/info';
	import KeyRound from '@lucide/svelte/icons/key-round';
	import LayoutDashboard from '@lucide/svelte/icons/layout-dashboard';
	import List from '@lucide/svelte/icons/list';
	import Palette from '@lucide/svelte/icons/palette';
	import Settings from '@lucide/svelte/icons/settings';
	import ShieldCheck from '@lucide/svelte/icons/shield-check';
	import Tags from '@lucide/svelte/icons/tags';
	import UserRound from '@lucide/svelte/icons/user-round';
	import type { Component } from 'svelte';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';

	import { apiJson } from '#lib/api/client.js';
	import type { RunState } from '#lib/api/types.js';
	import { auth } from '#lib/auth.svelte.js';
	import * as Command from '#lib/components/ui/command/index.js';
	import {
		buildIndex,
		loadContent,
		searchDocs,
		type SearchEntry,
		type SearchHit
	} from '#lib/docs/docs.js';
	import { palette } from '#lib/palette.svelte.js';
	import { timeAgo } from '#lib/format.js';
	import StateBadge from './StateBadge.svelte';

	type RunHit = {
		id: string;
		name: string;
		project: string;
		state: RunState;
		aliases: string[];
		tags: string[];
		archived: boolean;
		created_at_ms: number;
	};
	type Results = { projects: { name: string; runs: number }[]; runs: RunHit[] };
	type Place = { label: string; href: string; icon: Component; hint?: string };

	let query = $state('');
	let results = $state.raw<Results | null>(null);
	let searching = $state(false);
	let index = $state.raw<SearchEntry[] | null>(null);

	/** Signed in to a server: its projects and runs can be searched. */
	const online = $derived(!__DOCS_SITE__ && !!auth.user);

	function onkeydown(event: KeyboardEvent) {
		if (event.key.toLowerCase() === 'k' && (event.metaKey || event.ctrlKey) && !event.altKey) {
			event.preventDefault();
			palette.open = !palette.open;
		}
	}

	// The docs' text loads with the first opening, not before.
	$effect(() => {
		if (palette.open && !index) void loadContent().then((texts) => (index = buildIndex(texts)));
		if (!palette.open) query = '';
	});

	// Projects and runs: asked once typing pauses; answers to older queries are dropped.
	$effect(() => {
		const q = query.trim();
		if (!online || !q) {
			results = null;
			searching = false;
			return;
		}
		searching = true;
		const timer = setTimeout(() => {
			apiJson<Results>(`/search?q=${encodeURIComponent(q)}`)
				.then((found) => {
					if (query.trim() === q) results = found;
				})
				.catch(() => {
					if (query.trim() === q) results = { projects: [], runs: [] };
				})
				.finally(() => {
					if (query.trim() === q) searching = false;
				});
		}, 150);
		return () => clearTimeout(timer);
	});

	const docs = $derived<SearchHit[]>(index && query.trim() ? searchDocs(index, query, 6) : []);

	const places = $derived.by((): Place[] => {
		const all: Place[] = [
			{ label: 'Docs', href: resolve('/docs/[...slug]', { slug: '' }), icon: BookOpen }
		];
		if (online) {
			all.unshift(
				{ label: 'Projects', href: resolve('/'), icon: Folders },
				{ label: 'Account settings', href: resolve('/settings'), icon: UserRound },
				{ label: 'API keys', href: `${resolve('/settings')}#api-keys`, icon: KeyRound },
				{ label: 'Appearance', href: resolve('/settings/appearance'), icon: Palette }
			);
			if (auth.user?.is_admin) {
				all.push({
					label: 'Administration',
					href: resolve('/settings/admin'),
					icon: ShieldCheck
				});
			}
			all.push({ label: 'About', href: resolve('/about'), icon: Info });
			const project = page.params.project;
			if (project) {
				const tabs: [string, string, Component][] = [
					['Runs', resolve('/p/[project]/(tabs)/runs', { project }), List],
					[
						'Overview',
						resolve('/p/[project]/(tabs)/overview', { project }),
						LayoutDashboard
					],
					['Metrics', resolve('/p/[project]/(tabs)/metrics', { project }), ChartLine],
					[
						'Compare',
						resolve('/p/[project]/(tabs)/compare', { project }),
						GitCompareArrows
					],
					['Tags', resolve('/p/[project]/(tabs)/tags', { project }), Tags],
					[
						'Project settings',
						resolve('/p/[project]/(tabs)/settings', { project }),
						Settings
					]
				];
				all.unshift(
					...tabs.map(([label, href, icon]) => ({ label, href, icon, hint: project }))
				);
			}
		}
		const q = query.trim().toLowerCase();
		return q ? all.filter((p) => p.label.toLowerCase().includes(q)) : all;
	});

	function go(href: string) {
		palette.open = false;
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved above
		void goto(href);
	}

	const runHref = (r: RunHit) =>
		resolve('/p/[project]/r/[run]', { project: r.project, run: r.id.replaceAll('-', '') });
	const docHref = (hit: SearchHit) => {
		const path = resolve('/docs/[...slug]', { slug: hit.entry.page.slug });
		return hit.entry.id ? `${path}#${hit.entry.id}` : path;
	};
	/** The row to highlight: the first, again whenever results arrive. */
	const first = $derived(
		results?.projects[0]
			? `project:${results.projects[0].name}`
			: results?.runs[0]
				? `run:${results.runs[0].id}`
				: places[0]
					? `place:${places[0].href}`
					: docs[0]
						? `doc:${docs[0].entry.page.slug}#${docs[0].entry.id}`
						: ''
	);
	let selected = $derived(first);

	const nothing = $derived(
		query.trim() !== '' &&
			!searching &&
			!places.length &&
			!docs.length &&
			!results?.projects.length &&
			!results?.runs.length
	);
</script>

<svelte:window {onkeydown} />

<Command.Dialog
	bind:open={palette.open}
	bind:value={selected}
	shouldFilter={false}
	title="Search"
	description={online ? 'Projects, runs, pages and docs' : 'The docs'}
	class="sm:max-w-xl"
>
	<Command.Input
		bind:value={query}
		placeholder={online ? 'Search projects, runs, docs…' : 'Search the docs…'}
	/>
	<Command.List class="max-h-[60svh]">
		{#if nothing}
			<p class="py-6 text-center text-sm text-muted-foreground">Nothing matches.</p>
		{/if}
		{#if results?.projects.length}
			<Command.Group heading="Projects">
				{#each results.projects as p (p.name)}
					<Command.Item
						value={`project:${p.name}`}
						onSelect={() =>
							go(resolve('/p/[project]/(tabs)/overview', { project: p.name }))}
					>
						<FolderKanban />
						<span class="min-w-0 flex-1 truncate">{p.name}</span>
						<span class="shrink-0 text-xs text-muted-foreground tabular-nums"
							>{p.runs} run{p.runs === 1 ? '' : 's'}</span
						>
					</Command.Item>
				{/each}
			</Command.Group>
		{/if}
		{#if results?.runs.length}
			<Command.Group heading="Runs">
				{#each results.runs as r (r.id)}
					<Command.Item value={`run:${r.id}`} onSelect={() => go(runHref(r))}>
						{#if r.archived}<Archive />{:else}<FlaskConical />{/if}
						<!-- Fixed columns, so projects, times and states line up from row to row. -->
						<span class="min-w-0 flex-1 truncate">
							{r.name}
							{#each r.aliases as alias (alias)}
								<span class="ml-1 text-xs text-muted-foreground">@{alias}</span>
							{/each}
						</span>
						<span
							class="hidden w-32 shrink-0 items-center gap-1 text-xs text-muted-foreground sm:flex"
							title={r.project}
						>
							<FolderKanban class="size-3!" />
							<span class="truncate">{r.project}</span>
						</span>
						<span
							class="w-20 shrink-0 text-right text-xs text-muted-foreground tabular-nums"
							>{timeAgo(r.created_at_ms)}</span
						>
						<span class="flex w-20 shrink-0 justify-end"
							><StateBadge state={r.state} /></span
						>
					</Command.Item>
				{/each}
			</Command.Group>
		{/if}
		{#if places.length}
			<Command.Group heading="Go to">
				{#each places as p (p.href)}
					<Command.Item value={`place:${p.href}`} onSelect={() => go(p.href)}>
						<p.icon />
						<span class="min-w-0 flex-1 truncate">{p.label}</span>
						{#if p.hint}<span
								class="flex max-w-40 shrink-0 items-center gap-1 text-xs text-muted-foreground"
								><FolderKanban class="size-3!" /><span class="truncate"
									>{p.hint}</span
								></span
							>{/if}
					</Command.Item>
				{/each}
			</Command.Group>
		{/if}
		{#if docs.length}
			<Command.Group heading="Docs">
				{#each docs as hit (`${hit.entry.page.slug}#${hit.entry.id}`)}
					<Command.Item
						value={`doc:${hit.entry.page.slug}#${hit.entry.id}`}
						onSelect={() => go(docHref(hit))}
						class="items-start"
					>
						{#if hit.entry.id}<Hash class="mt-0.5" />{:else}<BookOpen
								class="mt-0.5"
							/>{/if}
						<span class="grid min-w-0">
							<span class="truncate"
								>{hit.entry.heading}
								{#if hit.entry.id}<span class="text-xs text-muted-foreground"
										>· {hit.entry.page.label}</span
									>{/if}</span
							>
							<span class="line-clamp-2 text-xs text-muted-foreground"
								>{hit.snippet}</span
							>
						</span>
					</Command.Item>
				{/each}
			</Command.Group>
		{/if}
	</Command.List>
	<div class="flex items-center gap-3 border-t px-3 py-2 text-xs text-muted-foreground">
		<span class="flex items-center gap-1"><CornerDownLeft class="size-3" /> open</span>
		<span>↑↓ choose</span>
		<span>Esc close</span>
		{#if searching}<span class="ml-auto">Searching…</span>{/if}
	</div>
</Command.Dialog>
