<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import Search from '@lucide/svelte/icons/search';
	import Tag from '@lucide/svelte/icons/tag';
	import { resolve } from '$app/paths';

	import { apiSend } from '#lib/api/client.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import * as Popover from '#lib/components/ui/popover/index.js';
	import { literal } from '#lib/filter-suggest.js';
	import { withToast } from '#lib/notify.js';
	import { tagPath } from '#lib/tags/actions.js';
	import { SWATCH_CLASSES, TAG_COLORS, colorFromName, type TagColor } from '#lib/tags/palette.js';
	import { projectTags, useProjectTags } from '#lib/tags/store.svelte.js';
	import EmptyCard from './EmptyCard.svelte';
	import TagChip from './TagChip.svelte';

	let { project, canEdit }: { project: string; canEdit: boolean } = $props();

	useProjectTags(() => project);
	const tags = $derived(projectTags.project === project ? projectTags.list : []);
	let query = $state('');
	const shown = $derived(
		tags.filter((t) => t.name.toLowerCase().includes(query.trim().toLowerCase()))
	);
	/** Descriptions being typed, by tag. */
	let drafts = $state<Record<string, string>>({});

	const runsHref = (name: string) =>
		`${resolve('/p/[project]/(tabs)/runs', { project })}?q=${encodeURIComponent(`tag:${literal(name)}`)}`;

	async function save(name: string, color: string | null, description: string) {
		await withToast(() => apiSend('PUT', tagPath(project, name), { color, description }), {
			done: `${name} saved`,
			detail:
				color === null
					? 'Its color comes from its name.'
					: `It shows in ${color} everywhere in ${project}.`,
			failed: `Couldn't save ${name}`
		});
		projectTags.refresh();
	}

	/** The tag whose color is being picked. */
	let picking = $state<string | null>(null);
	function pick(name: string, color: TagColor | null) {
		picking = null;
		void save(name, color, projectTags.info(name)?.description ?? '');
	}

	function saveDescription(name: string) {
		const draft = drafts[name];
		const info = projectTags.info(name);
		if (draft === undefined || draft.trim() === (info?.description ?? '')) return;
		void save(name, info?.color ?? null, draft.trim());
	}
</script>

{#if tags.length === 0}
	<EmptyCard icon={Tag} title="No tags yet">
		{#snippet description()}
			Tag runs on the Runs tab (tick them, then Tags), on a run's page, or from the SDK with
			<code class="font-mono text-xs">lsc.init(tags=["baseline"])</code>. Their colors and
			descriptions are set here.
		{/snippet}
	</EmptyCard>
{:else}
	<section class="section">
		<header class="section-head">
			<h2 class="section-title">Colors and descriptions</h2>
			<div class="section-description">
				Each tag's color (or Auto: one that follows from its name) and a description, shown
				when hovering it. {#if !canEdit}Only editors can change them.{/if}
			</div>
		</header>
		<div class="grid gap-3">
			<div class="relative w-full sm:w-72">
				<Search
					class="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
				/>
				<Input
					class="h-8 pl-8"
					placeholder="Find a tag"
					aria-label="Find a tag"
					bind:value={query}
				/>
			</div>
			<ul class="divide-y border-y">
				{#each shown as tag (tag.name)}
					{@const current = tag.color}
					<li
						class="grid gap-2 px-3 py-3 lg:grid-cols-[minmax(10rem,14rem)_auto_1fr] lg:items-center lg:gap-4"
					>
						<div class="flex min-w-0 items-center gap-2">
							<TagChip name={tag.name} />
							<!-- eslint-disable svelte/no-navigation-without-resolve -- resolved, plus a query -->
							<a
								class="shrink-0 text-xs text-muted-foreground tabular-nums hover:text-foreground hover:underline"
								href={runsHref(tag.name)}
								title={`Runs tagged ${tag.name}`}
								>{tag.runs.toLocaleString('en')}
								{tag.runs === 1 ? 'run' : 'runs'}</a
							>
							<!-- eslint-enable svelte/no-navigation-without-resolve -->
						</div>
						<!-- The color: one swatch, its palette when opened. -->
						<Popover.Root
							bind:open={
								() => picking === tag.name, (o) => (picking = o ? tag.name : null)
							}
						>
							<Popover.Trigger
								disabled={!canEdit}
								class="flex h-8 w-fit items-center gap-2 rounded-md border px-2 text-sm hover:bg-muted disabled:opacity-60"
								aria-label={`Color of ${tag.name}: ${current ?? `auto (${colorFromName(tag.name)})`}`}
							>
								<span
									class={[
										'size-4 rounded-full',
										SWATCH_CLASSES[
											(current as TagColor | null) ?? colorFromName(tag.name)
										],
										current === null && 'opacity-60'
									]}
								></span>
								<span class="w-14 text-left capitalize">{current ?? 'Auto'}</span>
								<ChevronDown class="size-3.5 text-muted-foreground" />
							</Popover.Trigger>
							<Popover.Content class="w-auto p-2" align="start">
								<div
									class="grid grid-cols-6 gap-1.5"
									role="radiogroup"
									aria-label={`Color of ${tag.name}`}
								>
									<button
										role="radio"
										aria-checked={current === null}
										class={[
											'col-span-6 mb-1 h-7 rounded-md border px-2 text-left text-xs text-muted-foreground hover:bg-muted',
											current === null && 'border-foreground text-foreground'
										]}
										onclick={() => pick(tag.name, null)}
										>Auto: from its name ({colorFromName(tag.name)})</button
									>
									{#each TAG_COLORS as color (color)}
										<button
											role="radio"
											aria-checked={current === color}
											aria-label={color}
											title={color}
											class={[
												'flex size-7 items-center justify-center rounded-full text-white ring-offset-2 ring-offset-background',
												SWATCH_CLASSES[color],
												current === color && 'ring-2 ring-foreground'
											]}
											onclick={() => pick(tag.name, color)}
										>
											{#if current === color}<Check
													class="size-3.5"
													strokeWidth={3}
												/>{/if}
										</button>
									{/each}
								</div>
							</Popover.Content>
						</Popover.Root>
						<Input
							class="h-8"
							placeholder="Description (optional)"
							aria-label={`Description of ${tag.name}`}
							disabled={!canEdit}
							maxlength={500}
							value={drafts[tag.name] ?? tag.description}
							oninput={(e) => (drafts[tag.name] = e.currentTarget.value)}
							onblur={() => saveDescription(tag.name)}
							onkeydown={(e) => e.key === 'Enter' && saveDescription(tag.name)}
						/>
					</li>
				{:else}
					<li class="px-3 py-3 text-sm text-muted-foreground">No tag matches.</li>
				{/each}
			</ul>
		</div>
	</section>
{/if}
