<!-- The administrator's list of accounts, and deleting one. -->
<script lang="ts">
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import Users from '@lucide/svelte/icons/users';

	import { apiJson, apiSend } from '#lib/api/client.js';
	import { auth } from '#lib/auth.svelte.js';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.js';
	import { Badge } from '#lib/components/ui/badge/index.js';
	import { Button, buttonVariants } from '#lib/components/ui/button/index.js';
	import * as Card from '#lib/components/ui/card/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Skeleton } from '#lib/components/ui/skeleton/index.js';
	import * as Table from '#lib/components/ui/table/index.js';
	import { dateTime, timeAgo } from '#lib/format.js';
	import { withToast } from '#lib/notify.js';
	import { poll } from '#lib/poll.svelte.js';
	import { projectsChanged } from '#lib/projects.svelte.js';
	import EmptyCard from './EmptyCard.svelte';
	import ErrorCard from './ErrorCard.svelte';

	type Account = {
		username: string;
		display_name: string | null;
		email: string | null;
		is_admin: boolean;
		disabled: boolean;
		created_at_ms: number;
		last_seen_ms: number | null;
		owns: string[];
		projects: number;
		runs: number;
		external: boolean;
	};

	const accounts = poll(() => apiJson<Account[]>('/admin/users'));
	let query = $state('');
	const shown = $derived.by(() => {
		const q = query.trim().toLowerCase();
		const all = accounts.data ?? [];
		if (!q) return all;
		return all.filter((a) =>
			[a.username, a.display_name, a.email].some((v) => v?.toLowerCase().includes(q))
		);
	});

	let deleting = $state<Account | null>(null);
	let typed = $state('');

	async function remove() {
		const a = deleting;
		if (!a) return;
		deleting = null;
		typed = '';
		const done = await withToast(
			() =>
				apiSend('DELETE', `/admin/users/${encodeURIComponent(a.username)}`, {
					take_projects: a.owns.length > 0
				}).then(() => true),
			{
				done: `@${a.username}'s account deleted`,
				detail: a.owns.length
					? `You own ${a.owns.join(', ')} now.`
					: 'Its runs stay in their projects.',
				failed: `Couldn't delete @${a.username}`
			}
		);
		if (done) {
			accounts.refresh();
			if (a.owns.length) projectsChanged();
		}
	}
</script>

<Card.Root>
	<Card.Header>
		<Card.Title>Users</Card.Title>
		<Card.Description>
			Everyone with an account here{accounts.data ? ` (${accounts.data.length})` : ''}.
		</Card.Description>
	</Card.Header>
	<Card.Content>
		{#if accounts.error}
			<ErrorCard error={accounts.error} what="accounts" retry={accounts.refresh} />
		{:else if !accounts.data}
			<Skeleton class="h-40 rounded-lg" />
		{:else}
			<Input
				class="max-w-72"
				placeholder="Find by name or email"
				aria-label="Find a user"
				bind:value={query}
			/>
			{#if shown.length}
				<div class="overflow-x-auto rounded-lg border">
					<Table.Root>
						<Table.Header>
							<Table.Row>
								<Table.Head>User</Table.Head>
								<Table.Head>Joined</Table.Head>
								<Table.Head>Last seen</Table.Head>
								<Table.Head>Projects</Table.Head>
								<Table.Head class="text-right">Runs</Table.Head>
								<Table.Head class="w-12"
									><span class="sr-only">Actions</span></Table.Head
								>
							</Table.Row>
						</Table.Header>
						<Table.Body>
							{#each shown as a (a.username)}
								{@const you = a.username === auth.user?.username}
								<Table.Row>
									<Table.Cell>
										<div class="grid gap-0.5">
											<span class="flex flex-wrap items-center gap-1.5">
												<span class="font-medium"
													>{a.display_name || a.username}</span
												>
												<span class="text-muted-foreground"
													>@{a.username}</span
												>
												{#if a.is_admin}<Badge variant="secondary"
														>Administrator</Badge
													>{/if}
												{#if you}<Badge variant="outline">You</Badge>{/if}
												{#if a.disabled}<Badge variant="destructive"
														>Can't sign in</Badge
													>{/if}
												{#if a.external}<Badge variant="outline"
														>External sign-in</Badge
													>{/if}
											</span>
											{#if a.email}<span class="text-xs text-muted-foreground"
													>{a.email}</span
												>{/if}
										</div>
									</Table.Cell>
									<Table.Cell class="text-muted-foreground">
										<span title={dateTime(a.created_at_ms)}
											>{timeAgo(a.created_at_ms)}</span
										>
									</Table.Cell>
									<Table.Cell class="text-muted-foreground">
										{#if a.last_seen_ms}<span title={dateTime(a.last_seen_ms)}
												>{timeAgo(a.last_seen_ms)}</span
											>{:else}never{/if}
									</Table.Cell>
									<Table.Cell>
										<span class="tabular-nums">{a.projects}</span>
										{#if a.owns.length}
											<span
												class="block max-w-56 truncate text-xs text-muted-foreground"
												title={a.owns.join(', ')}
												>owns {a.owns.join(', ')}</span
											>
										{/if}
									</Table.Cell>
									<Table.Cell class="text-right tabular-nums">{a.runs}</Table.Cell
									>
									<Table.Cell>
										<Button
											variant="ghost"
											size="icon"
											class="size-8 text-muted-foreground hover:text-destructive"
											disabled={you}
											title={you
												? "That's you: your own account can't be deleted here"
												: `Delete @${a.username}'s account`}
											aria-label={`Delete @${a.username}'s account`}
											onclick={() => ((deleting = a), (typed = ''))}
										>
											<Trash2 />
										</Button>
									</Table.Cell>
								</Table.Row>
							{/each}
						</Table.Body>
					</Table.Root>
				</div>
			{:else}
				<EmptyCard icon={Users} title="No user matches">
					{#snippet description()}
						Looked for in names, usernames and email addresses.
					{/snippet}
				</EmptyCard>
			{/if}
		{/if}
	</Card.Content>
</Card.Root>

<AlertDialog.Root open={deleting !== null} onOpenChange={(open) => !open && (deleting = null)}>
	<AlertDialog.Content>
		{#if deleting}
			<AlertDialog.Header>
				<AlertDialog.Title>Delete @{deleting.username}'s account?</AlertDialog.Title>
				<AlertDialog.Description>
					<span class="grid gap-2 text-left">
						<span>
							It can't be undone. Its sessions, API keys (running jobs stop
							uploading), linked sign-ins, memberships and notification settings go
							now.
						</span>
						<span>
							Its {deleting.runs} run{deleting.runs === 1 ? '' : 's'} and their checkpoints
							stay in their projects, with no one as their creator.
						</span>
						{#if deleting.owns.length}
							<span class="font-medium text-foreground">
								The projects it owns become yours: {deleting.owns.join(', ')}.
							</span>
						{/if}
					</span>
				</AlertDialog.Description>
			</AlertDialog.Header>
			<label class="grid gap-1.5 text-sm">
				<span>Type <span class="font-mono">{deleting.username}</span> to confirm</span>
				<Input autocomplete="off" bind:value={typed} />
			</label>
			<AlertDialog.Footer>
				<AlertDialog.Cancel>Cancel</AlertDialog.Cancel>
				<AlertDialog.Action
					class={buttonVariants({ variant: 'destructive' })}
					disabled={typed.trim().toLowerCase() !== deleting.username.toLowerCase()}
					onclick={remove}>Delete account</AlertDialog.Action
				>
			</AlertDialog.Footer>
		{/if}
	</AlertDialog.Content>
</AlertDialog.Root>
