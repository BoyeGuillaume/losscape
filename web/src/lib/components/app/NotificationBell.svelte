<!-- Notifications of runs: unread ones counted on the bell, the latest in its menu. -->
<script lang="ts">
	import Bell from '@lucide/svelte/icons/bell';
	import CheckCheck from '@lucide/svelte/icons/check-check';
	import CircleCheck from '@lucide/svelte/icons/circle-check';
	import CirclePlay from '@lucide/svelte/icons/circle-play';
	import CircleStop from '@lucide/svelte/icons/circle-stop';
	import CircleX from '@lucide/svelte/icons/circle-x';
	import Settings2 from '@lucide/svelte/icons/settings-2';
	import TriangleAlert from '@lucide/svelte/icons/triangle-alert';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';

	import { Button } from '#lib/components/ui/button/index.js';
	import * as Popover from '#lib/components/ui/popover/index.js';
	import { timeAgo } from '#lib/format.js';
	import { notifyError } from '#lib/notify.js';
	import {
		KIND_TEXT,
		markRead,
		notifications,
		runHref,
		watchNotifications,
		type NotificationKind,
		type RunNotification
	} from '#lib/run-notifications.svelte.js';

	watchNotifications();
	let open = $state(false);

	const ICONS = {
		started: { icon: CirclePlay, class: 'text-state-running' },
		finished: { icon: CircleCheck, class: 'text-state-finished' },
		failed: { icon: CircleX, class: 'text-state-failed' },
		killed: { icon: CircleStop, class: 'text-muted-foreground' },
		crashed: { icon: TriangleAlert, class: 'text-state-crashed' }
	} satisfies Record<NotificationKind, unknown>;

	function select(n: RunNotification) {
		open = false;
		if (!n.read) markRead([n.id]).catch((err) => notifyError(err, "Couldn't mark it read"));
		void goto(runHref(n));
	}
</script>

<Popover.Root bind:open>
	<Popover.Trigger>
		{#snippet child({ props })}
			<Button
				{...props}
				variant="ghost"
				size="icon"
				class="relative size-8 shrink-0"
				aria-label={notifications.unread
					? `Notifications: ${notifications.unread} unread`
					: 'Notifications'}
			>
				<Bell />
				{#if notifications.unread}
					<span
						class="absolute -top-0.5 -right-0.5 grid h-4 min-w-4 place-items-center rounded-full bg-primary px-1 text-[10px] font-medium text-primary-foreground tabular-nums"
						>{notifications.unread > 99 ? '99+' : notifications.unread}</span
					>
				{/if}
			</Button>
		{/snippet}
	</Popover.Trigger>
	<Popover.Content align="end" class="w-96 p-0">
		<div class="flex items-center gap-2 border-b px-3 py-2">
			<p class="text-sm font-medium">Notifications</p>
			<Button
				variant="ghost"
				size="sm"
				class="ml-auto h-7 text-xs"
				disabled={!notifications.unread}
				onclick={() =>
					markRead('all').catch((err) => notifyError(err, "Couldn't mark them read"))}
			>
				<CheckCheck class="size-3.5" /> Mark all read
			</Button>
			<!-- Resolved, plus a section of the page. -->
			<!-- eslint-disable svelte/no-navigation-without-resolve -->
			<a
				href={`${resolve('/settings')}#notifications`}
				onclick={() => (open = false)}
				class="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
				title="Notification settings"
				aria-label="Notification settings"><Settings2 class="size-4" /></a
			>
			<!-- eslint-enable svelte/no-navigation-without-resolve -->
		</div>
		<div class="max-h-[60svh] overflow-y-auto p-1">
			{#each notifications.items as n (n.id)}
				{@const kind = ICONS[n.kind]}
				<button
					class="flex w-full items-start gap-2.5 rounded-md px-2 py-2 text-left text-sm hover:bg-muted"
					onclick={() => select(n)}
				>
					<kind.icon class="mt-0.5 size-4 shrink-0 {kind.class}" />
					<span class="grid min-w-0 flex-1">
						<span class="truncate {n.read ? 'text-muted-foreground' : 'font-medium'}"
							>{n.run_name} <span class="font-normal">{KIND_TEXT[n.kind]}</span></span
						>
						<span class="truncate text-xs text-muted-foreground"
							>{n.project} · {timeAgo(n.created_at_ms)}</span
						>
					</span>
					{#if !n.read}<span
							class="mt-1.5 size-2 shrink-0 rounded-full bg-primary"
							aria-label="Unread"
						></span>{/if}
				</button>
			{:else}
				<p class="px-3 py-8 text-center text-sm text-muted-foreground">
					{notifications.loaded ? 'No notifications yet.' : 'Loading…'}
					<br />
					<span class="text-xs"
						>Your runs starting and ending show here. Projects' settings say which runs
						you hear about.</span
					>
				</p>
			{/each}
		</div>
	</Popover.Content>
</Popover.Root>
