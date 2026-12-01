<script lang="ts">
	import FolderKanban from '@lucide/svelte/icons/folder-kanban';
	import Plus from '@lucide/svelte/icons/plus';
	import { resolve } from '$app/paths';

	import { apiJson } from '#lib/api/client.js';
	import type { ProjectSummary } from '#lib/api/types.js';
	import EmptyCard from '#lib/components/app/EmptyCard.svelte';
	import PageHeader from '#lib/components/app/PageHeader.svelte';
	import RunCalendar from '#lib/components/app/RunCalendar.svelte';
	import ErrorCard from '#lib/components/app/ErrorCard.svelte';
	import SdkQuickstart from '#lib/components/app/SdkQuickstart.svelte';
	import NewProjectDialog from '#lib/components/app/NewProjectDialog.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Card from '#lib/components/ui/card/index.js';
	import { Skeleton } from '#lib/components/ui/skeleton/index.js';
	import { timeAgo } from '#lib/format.js';
	import { poll } from '#lib/poll.svelte.js';
	import { onProjectsChanged } from '#lib/projects.svelte.js';

	/** Six months of each project's activity. */
	const CALENDAR_DAYS = 182;
	const projects = poll(
		() =>
			apiJson<ProjectSummary[]>(
				`/projects?days=${CALENDAR_DAYS}&tz=${-new Date().getTimezoneOffset()}`
			),
		() => 10_000
	);
	onProjectsChanged(projects.refresh);

	let creating = $state(false);
</script>

<div class="mx-auto max-w-6xl">
	<PageHeader title="Projects" description="The projects you're a member of, most active first.">
		{#snippet actions()}
			<Button onclick={() => (creating = true)}><Plus /> New project</Button>
		{/snippet}
	</PageHeader>

	{#if projects.data?.length}
		<!-- How to read the calendars. -->
		<div
			class="-mt-3 mb-4 flex flex-wrap items-center justify-end gap-x-4 gap-y-1 text-xs text-muted-foreground"
			aria-hidden="true"
		>
			<span class="flex items-center gap-1 whitespace-nowrap">
				<span class="mr-1 hidden sm:inline">Runs started per day:</span>
				fewer
				{#each ['bg-muted', 'bg-(--heat-1)', 'bg-(--heat-2)', 'bg-(--heat-3)', 'bg-(--heat-4)'] as shade (shade)}
					<span class="size-2.5 rounded-[2px] {shade}"></span>
				{/each}
				more
			</span>
		</div>
	{/if}

	{#if projects.error}
		<ErrorCard error={projects.error} what="project list" retry={projects.refresh} />
	{:else if !projects.data}
		<div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
			{#each [0, 1, 2] as i (i)}<Skeleton class="h-28 rounded-xl" />{/each}
		</div>
	{:else if projects.data.length === 0}
		<EmptyCard icon={FolderKanban} title="No projects yet">
			{#snippet description()}
				A project holds the runs of one experiment or model.
				<button class="underline" onclick={() => (creating = true)}>Create one</button>,
				then log runs to it from Python:
			{/snippet}
			<SdkQuickstart project="my-project" />
		</EmptyCard>
	{:else}
		<div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
			{#each projects.data as project (project.name)}
				<a
					href={resolve('/p/[project]/(tabs)/overview', { project: project.name })}
					class="group rounded-xl focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
				>
					<Card.Root
						class="h-full gap-4 transition-[background-color,box-shadow,translate] group-hover:-translate-y-0.5 group-hover:shadow-md motion-reduce:group-hover:translate-y-0"
					>
						<Card.Header class="gap-1">
							<div class="flex items-center gap-2">
								<FolderKanban class="size-4 shrink-0 text-primary" />
								<Card.Title class="truncate">{project.name}</Card.Title>
								{#if project.running}
									<span
										class="ml-auto flex shrink-0 items-center gap-1.5 text-xs font-medium text-state-running"
									>
										<span class="relative grid size-2 place-items-center">
											<span
												class="absolute size-2 animate-ping rounded-full bg-current opacity-60 motion-reduce:hidden"
											></span>
											<span class="size-2 rounded-full bg-current"></span>
										</span>
										{project.running} running
									</span>
								{/if}
							</div>
						</Card.Header>
						<Card.Content class="grid min-w-0 grid-cols-1 gap-3">
							<RunCalendar
								activity={project.activity}
								days={CALENDAR_DAYS}
								project={project.name}
							/>
							<p class="text-xs text-muted-foreground">
								<span class="capitalize">{project.role}</span> ·
								<span class="tabular-nums">{project.runs}</span>
								{project.runs === 1 ? 'run' : 'runs'}
								{#if project.last_activity_ms}· active {timeAgo(
										project.last_activity_ms
									)}{/if}
							</p>
						</Card.Content>
					</Card.Root>
				</a>
			{/each}
		</div>
	{/if}
</div>

<NewProjectDialog bind:open={creating} />
