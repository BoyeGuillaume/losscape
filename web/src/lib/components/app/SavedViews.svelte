<!-- A project's saved views of a page, shared by its members: a name and the page's address
     query (all of a page's state is in its address). Applying one opens that address; editors
     save the page as it is, or delete views. -->
<script lang="ts">
	import Bookmark from '@lucide/svelte/icons/bookmark';
	import BookmarkPlus from '@lucide/svelte/icons/bookmark-plus';
	import Check from '@lucide/svelte/icons/check';
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import { page } from '$app/state';

	import { apiJson, apiSend } from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { withToast } from '#lib/notify.js';
	import { poll } from '#lib/poll.svelte.js';

	type View = {
		id: number;
		page: string;
		name: string;
		query: string;
		created_by: string | null;
		created_at_ms: number;
	};

	let {
		project,
		view: pageName,
		canEdit,
		query = () => page.url.search,
		onCurrent
	}: {
		project: string;
		/** The page the views are of (`runs`). */
		view: string;
		canEdit: boolean;
		/** What saving saves: the page's address query (by default), or what it describes. */
		query?: () => string;
		/** Told the name of the view shown (null: none), when it changes. */
		onCurrent?: (name: string | null) => void;
	} = $props();

	const path = $derived(`/projects/${encodeURIComponent(project)}/views`);
	const views = poll(
		() => apiJson<View[]>(path).then((all) => all.filter((v) => v.page === pageName)),
		() => 60_000
	);
	/** The address's query in a canonical order: views match whatever order it was written in. */
	const canonical = (query: string) => {
		const params = [...new URLSearchParams(query)].sort(([a], [b]) => a.localeCompare(b));
		return new URLSearchParams(params).toString();
	};
	const current = $derived(
		(views.data ?? []).find((v) => canonical(v.query) === canonical(page.url.search)) ?? null
	);
	$effect(() => {
		onCurrent?.(current?.name ?? null);
	});

	function apply(view: View) {
		// A page reads its address when it opens: opened again, it shows the view.
		window.location.assign(`${page.url.pathname}${view.query}`);
	}

	let saving = $state(false);
	let name = $state('');
	async function save(event: SubmitEvent) {
		event.preventDefault();
		const chosen = name.trim();
		if (!chosen) return;
		const replaces = views.data?.some((v) => v.name === chosen);
		const done = await withToast(
			() =>
				apiSend('POST', path, {
					page: pageName,
					name: chosen,
					query: query()
				}).then(() => true),
			{
				done: replaces ? `${chosen} updated` : `${chosen} saved`,
				detail: 'Every member of the project finds it under Views.',
				failed: `Couldn't save ${chosen}`
			}
		);
		if (done) {
			saving = false;
			views.refresh();
		}
	}
	async function remove(view: View) {
		const done = await withToast(
			() => apiSend('DELETE', `${path}/${view.id}`).then(() => true),
			{ done: `${view.name} deleted`, failed: `Couldn't delete ${view.name}` }
		);
		if (done) views.refresh();
	}
</script>

<DropdownMenu.Root>
	<DropdownMenu.Trigger>
		{#snippet child({ props })}
			<Button {...props} variant="outline" size="sm" class="max-w-56">
				<Bookmark />
				<span class="truncate">{current ? current.name : 'Views'}</span>
			</Button>
		{/snippet}
	</DropdownMenu.Trigger>
	<DropdownMenu.Content align="end" class="w-72">
		<DropdownMenu.Label class="text-xs text-muted-foreground">Saved views</DropdownMenu.Label>
		{#each views.data ?? [] as view (view.id)}
			<DropdownMenu.Item
				onSelect={() => apply(view)}
				title={view.query || 'Everything, as it opens'}
			>
				<span class="flex size-4 shrink-0 items-center"
					>{#if view === current}<Check />{/if}</span
				>
				<span class="min-w-0 flex-1 truncate">{view.name}</span>
				{#if view.created_by}<span class="shrink-0 text-xs text-muted-foreground"
						>@{view.created_by}</span
					>{/if}
			</DropdownMenu.Item>
		{:else}
			<p class="px-2 py-1.5 text-xs text-muted-foreground">
				{views.data ? 'None yet.' : 'Loading…'}
				{canEdit
					? 'Save this page as it is: its filter, grouping, columns and charts.'
					: ''}
			</p>
		{/each}
		{#if canEdit}
			<DropdownMenu.Separator />
			<DropdownMenu.Item
				onSelect={() => {
					name = current?.name ?? '';
					saving = true;
				}}
			>
				<BookmarkPlus />
				{current ? `Update or save as…` : 'Save as view…'}
			</DropdownMenu.Item>
			{#if views.data?.length}
				<DropdownMenu.Sub>
					<DropdownMenu.SubTrigger><Trash2 /> Delete a view</DropdownMenu.SubTrigger>
					<DropdownMenu.SubContent class="w-56">
						{#each views.data as view (view.id)}
							<DropdownMenu.Item onSelect={() => remove(view)}>
								<span class="truncate">{view.name}</span>
							</DropdownMenu.Item>
						{/each}
					</DropdownMenu.SubContent>
				</DropdownMenu.Sub>
			{/if}
		{/if}
	</DropdownMenu.Content>
</DropdownMenu.Root>

<Dialog.Root bind:open={saving}>
	<Dialog.Content class="sm:max-w-md">
		<form class="grid gap-4" onsubmit={save}>
			<Dialog.Header>
				<Dialog.Title>Save this view</Dialog.Title>
				<Dialog.Description>
					The page as it is now (filter, grouping, columns, sorting and charts), under a
					name every member of {project} finds in Views. A view of the same name is replaced.
				</Dialog.Description>
			</Dialog.Header>
			<Input
				aria-label="Name of the view"
				placeholder="e.g. LR sweep, baselines only"
				maxlength={100}
				autocomplete="off"
				bind:value={name}
			/>
			<Dialog.Footer>
				<Button variant="outline" type="button" onclick={() => (saving = false)}
					>Cancel</Button
				>
				<Button type="submit" disabled={!name.trim()}>Save</Button>
			</Dialog.Footer>
		</form>
	</Dialog.Content>
</Dialog.Root>
