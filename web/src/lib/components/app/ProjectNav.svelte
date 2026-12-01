<!-- The sidebar inside a project: which project (and a switch to the others), its parts, and
     its latest runs. -->
<script lang="ts">
	import ArrowLeftRight from '@lucide/svelte/icons/arrow-left-right';
	import Check from '@lucide/svelte/icons/check';
	import ChevronsUpDown from '@lucide/svelte/icons/chevrons-up-down';
	import FolderKanban from '@lucide/svelte/icons/folder-kanban';
	import LayoutDashboard from '@lucide/svelte/icons/layout-dashboard';
	import LayoutGrid from '@lucide/svelte/icons/layout-grid';
	import List from '@lucide/svelte/icons/list';
	import Plus from '@lucide/svelte/icons/plus';
	import Settings from '@lucide/svelte/icons/settings';
	import Tag from '@lucide/svelte/icons/tag';
	import Waves from '@lucide/svelte/icons/audio-waveform';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';

	import { apiJson } from '#lib/api/client.js';
	import type { ProjectSummary, RunsPage, RunState } from '#lib/api/types.js';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.js';
	import * as Sidebar from '#lib/components/ui/sidebar/index.js';
	import { Skeleton } from '#lib/components/ui/skeleton/index.js';
	import { poll } from '#lib/poll.svelte.js';
	import { selectionOf } from '#lib/runs/selection.svelte.js';

	let {
		project,
		projects,
		onNewProject
	}: {
		project: string;
		/** Every project one can open, for the switch. */
		projects: ProjectSummary[] | undefined;
		onNewProject: () => void;
	} = $props();

	const RECENT = 6;
	const summary = $derived(projects?.find((p) => p.name === project));
	const recent = poll(
		() =>
			apiJson<RunsPage>(`/projects/${encodeURIComponent(project)}/runs?limit=${RECENT}`).then(
				(p) => p.runs
			),
		() => 15_000
	);
	const picked = $derived(selectionOf(project).ids.length);

	const route = $derived(page.route.id ?? '');
	const parts = $derived([
		{
			label: 'Overview',
			icon: LayoutDashboard,
			href: resolve('/p/[project]/(tabs)/overview', { project }),
			active: route.endsWith('/overview')
		},
		{
			label: 'Runs',
			icon: List,
			href: resolve('/p/[project]/(tabs)/runs', { project }),
			active: route.endsWith('/runs') || route.includes('/r/[run]'),
			count: summary?.runs
		},
		{
			label: 'Compare',
			icon: ArrowLeftRight,
			href: resolve('/p/[project]/(tabs)/compare', { project }),
			active: route.endsWith('/compare'),
			count: picked || undefined
		},
		{
			label: 'Metrics',
			icon: Waves,
			href: resolve('/p/[project]/(tabs)/metrics', { project }),
			active: route.includes('/metrics')
		},
		{
			label: 'Tags',
			icon: Tag,
			href: resolve('/p/[project]/(tabs)/tags', { project }),
			active: route.endsWith('/tags')
		},
		{
			label: 'Settings',
			icon: Settings,
			href: resolve('/p/[project]/(tabs)/settings', { project }),
			active: route.endsWith('/settings')
		}
	]);

	const DOT: Record<RunState, string> = {
		running: 'bg-state-running',
		finished: 'bg-state-finished',
		failed: 'bg-state-failed',
		crashed: 'bg-state-crashed',
		killed: 'bg-state-killed'
	};
	const runHref = (id: string) =>
		resolve('/p/[project]/r/[run]', { project, run: id.replaceAll('-', '') });
	const openRun = $derived(page.params.run ?? '');
</script>

<Sidebar.Group>
	<Sidebar.Menu>
		<Sidebar.MenuItem>
			<DropdownMenu.Root>
				<DropdownMenu.Trigger>
					{#snippet child({ props })}
						<Sidebar.MenuButton
							{...props}
							size="lg"
							class="border bg-sidebar-accent/40 data-[state=open]:bg-sidebar-accent"
							tooltipContent={`${project}: switch project`}
						>
							<span
								class="grid size-8 shrink-0 place-items-center rounded-md bg-primary/12 text-sm font-semibold text-primary uppercase"
								aria-hidden="true">{project.slice(0, 1)}</span
							>
							<span class="grid min-w-0 flex-1 text-left leading-tight">
								<span class="truncate font-medium">{project}</span>
								<span class="truncate text-xs text-muted-foreground">
									{#if summary}{summary.runs}
										{summary.runs === 1 ? 'run' : 'runs'}{#if summary.running}
											· <span class="text-state-running"
												>{summary.running} running</span
											>{/if}{:else}Project{/if}
								</span>
							</span>
							<ChevronsUpDown class="ml-auto size-4 text-muted-foreground" />
						</Sidebar.MenuButton>
					{/snippet}
				</DropdownMenu.Trigger>
				<DropdownMenu.Content
					align="start"
					class="w-(--bits-dropdown-menu-anchor-width) min-w-64"
				>
					<DropdownMenu.Label class="text-xs text-muted-foreground"
						>Projects</DropdownMenu.Label
					>
					<div class="max-h-80 overflow-y-auto">
						{#each projects ?? [] as p (p.name)}
							<DropdownMenu.Item
								onSelect={() =>
									goto(
										resolve('/p/[project]/(tabs)/overview', { project: p.name })
									)}
							>
								<FolderKanban />
								<span class="truncate">{p.name}</span>
								{#if p.name === project}<Check class="ml-auto" />{:else}<span
										class="ml-auto text-xs text-muted-foreground tabular-nums"
										>{p.runs}</span
									>{/if}
							</DropdownMenu.Item>
						{/each}
					</div>
					<DropdownMenu.Separator />
					<DropdownMenu.Item onSelect={() => goto(resolve('/'))}>
						<LayoutGrid /> All projects
					</DropdownMenu.Item>
					<DropdownMenu.Item onSelect={onNewProject}>
						<Plus /> New project
					</DropdownMenu.Item>
				</DropdownMenu.Content>
			</DropdownMenu.Root>
		</Sidebar.MenuItem>
	</Sidebar.Menu>
</Sidebar.Group>

<Sidebar.Group>
	<Sidebar.Menu>
		{#each parts as part (part.label)}
			<Sidebar.MenuItem>
				<Sidebar.MenuButton isActive={part.active} tooltipContent={part.label}>
					{#snippet child({ props })}
						<a href={part.href} {...props}>
							<part.icon />
							<span>{part.label}</span>
						</a>
					{/snippet}
				</Sidebar.MenuButton>
				{#if part.count !== undefined}
					<Sidebar.MenuBadge class="tabular-nums">{part.count}</Sidebar.MenuBadge>
				{/if}
			</Sidebar.MenuItem>
		{/each}
	</Sidebar.Menu>
</Sidebar.Group>

<Sidebar.Group class="group-data-[collapsible=icon]:hidden">
	<Sidebar.GroupLabel>Latest runs</Sidebar.GroupLabel>
	<Sidebar.Menu>
		{#if recent.data}
			{#each recent.data as run (run.id)}
				<Sidebar.MenuItem>
					<Sidebar.MenuButton
						size="sm"
						isActive={openRun === run.id.replaceAll('-', '')}
						tooltipContent={`${run.name}: ${run.state}`}
					>
						{#snippet child({ props })}
							<a href={runHref(run.id)} {...props}>
								<span class="relative grid size-4 shrink-0 place-items-center">
									{#if run.state === 'running'}<span
											class="absolute size-2 animate-ping rounded-full opacity-60 motion-reduce:hidden {DOT[
												run.state
											]}"
										></span>{/if}
									<span class="size-2 rounded-full {DOT[run.state]}"></span>
								</span>
								<span class="truncate">{run.name}</span>
								<span class="sr-only">{run.state}</span>
							</a>
						{/snippet}
					</Sidebar.MenuButton>
				</Sidebar.MenuItem>
			{:else}
				<p class="px-2 text-xs text-muted-foreground">No runs yet</p>
			{/each}
		{:else}
			{#each [0, 1, 2] as i (i)}
				<Sidebar.MenuItem><Skeleton class="h-6 w-full" /></Sidebar.MenuItem>
			{/each}
		{/if}
	</Sidebar.Menu>
</Sidebar.Group>
