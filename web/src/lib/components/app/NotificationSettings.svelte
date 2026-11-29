<!-- Account settings: where notifications of runs reach you. Which runs is per project. -->
<script lang="ts">
	import Bell from '@lucide/svelte/icons/bell';
	import Check from '@lucide/svelte/icons/check';
	import Copy from '@lucide/svelte/icons/copy';
	import Mail from '@lucide/svelte/icons/mail';
	import Monitor from '@lucide/svelte/icons/monitor';
	import Send from '@lucide/svelte/icons/send';
	import Webhook from '@lucide/svelte/icons/webhook';
	import type { Component, Snippet } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { resolve } from '$app/paths';

	import { apiJson, apiSend } from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Card from '#lib/components/ui/card/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import * as RadioGroup from '#lib/components/ui/radio-group/index.js';
	import { notifyError, withToast } from '#lib/notify.js';
	import { desktopBlocked, enableDesktop, notifications } from '#lib/run-notifications.svelte.js';

	type Channels = {
		email: { available: boolean; address: string | null; on: boolean; pending: string | null };
		webhook: {
			available: boolean;
			url: string | null;
			format: 'json' | 'slack' | 'discord';
			on: boolean;
			secret: string | null;
		};
	};

	const PATH = '/me/notification-channels';
	let channels = $state.raw<Channels | null>(null);
	$effect(() => {
		apiJson<Channels>(PATH)
			.then((c) => {
				channels = c;
				hookUrl = c.webhook.url ?? '';
				hookFormat = c.webhook.format;
				address = c.email.pending ?? '';
			})
			.catch((err) => notifyError(err, "Couldn't load your notification settings"));
	});

	// ---- This browser
	let blocked = $state(desktopBlocked());
	async function setDesktop(value: string) {
		const want = value === 'on';
		const on = await enableDesktop(want);
		blocked = desktopBlocked();
		if (want && !on) {
			toast.error("Desktop notifications aren't allowed", {
				description: blocked
					? "This browser blocks them for this site: allow notifications in the site's settings (the icon left of the address), then choose again."
					: 'The browser asked, and they were refused.'
			});
		}
	}

	// ---- Email
	let address = $state('');
	let code = $state('');
	let sending = $state(false);

	async function sendCode(event?: SubmitEvent) {
		event?.preventDefault();
		sending = true;
		const done = await withToast(
			() => apiSend<Channels>('POST', `${PATH}/email`, { address: address.trim() }),
			{
				done: `Code sent to ${address.trim()}`,
				detail: 'Enter it below. It works for 30 minutes.',
				failed: "Couldn't send the code"
			}
		);
		sending = false;
		if (done) channels = done;
	}

	async function confirm(event: SubmitEvent) {
		event.preventDefault();
		const done = await withToast(
			() => apiSend<Channels>('POST', `${PATH}/email/confirm`, { code: code.trim() }),
			{
				done: 'Email address confirmed',
				detail: 'Notifications go there too from now on.',
				failed: "Couldn't confirm the address"
			}
		);
		if (done) {
			channels = done;
			code = '';
		}
	}

	async function forgetAddress() {
		const done = await withToast(() => apiSend<Channels>('DELETE', `${PATH}/email`), {
			done: 'Email address removed',
			failed: "Couldn't remove the address"
		});
		if (done) {
			channels = done;
			address = '';
		}
	}

	// ---- Webhook
	let hookUrl = $state('');
	let hookFormat = $state<Channels['webhook']['format']>('json');
	let copied = $state(false);
	const hookChanged = $derived(
		!!channels &&
			(hookUrl.trim() !== (channels.webhook.url ?? '') ||
				hookFormat !== channels.webhook.format)
	);

	async function saveHook(event: SubmitEvent) {
		event.preventDefault();
		const done = await withToast(
			() =>
				apiSend<Channels>('PUT', PATH, {
					webhook_url: hookUrl.trim(),
					webhook_format: hookFormat,
					// A first URL turns it on; removing it turns it off.
					...(channels?.webhook.url ? {} : { webhook_on: !!hookUrl.trim() })
				}),
			{
				done: hookUrl.trim() ? 'Webhook saved' : 'Webhook removed',
				failed: "Couldn't save the webhook"
			}
		);
		if (done) channels = done;
	}

	async function setOn(channel: 'email' | 'webhook', on: boolean) {
		try {
			channels = await apiSend<Channels>('PUT', PATH, { [`${channel}_on`]: on });
		} catch (err) {
			notifyError(err, "Couldn't change it");
		}
	}

	async function newSecret() {
		const done = await withToast(() => apiSend<Channels>('POST', `${PATH}/webhook/secret`), {
			done: 'New webhook secret',
			detail: 'The old one no longer signs anything: update the receiver.',
			failed: "Couldn't make a new secret"
		});
		if (done) channels = done;
	}

	async function test(channel: 'email' | 'webhook') {
		await withToast(() => apiSend('POST', `${PATH}/test`, { channel }), {
			pending: 'Sending a test…',
			done: channel === 'email' ? 'Test email sent' : 'Test posted to the webhook',
			detail: 'Check it arrived.',
			failed: "The test didn't go through"
		});
	}

	async function copySecret() {
		if (!channels?.webhook.secret) return;
		await navigator.clipboard?.writeText(channels.webhook.secret);
		copied = true;
		setTimeout(() => (copied = false), 1500);
	}

	const docs = resolve('/docs/[...slug]', { slug: 'ui/notifications' });
</script>

{#snippet channel(
	icon: Component,
	title: string,
	description: string,
	body: Snippet,
	unavailable: string | null = null
)}
	{@const Icon = icon}
	<section class="grid gap-3 border-t py-5 first:border-t-0 first:pt-0 last:pb-0">
		<div class="flex items-start gap-3">
			<Icon class="mt-0.5 size-4 shrink-0 text-muted-foreground" />
			<div class="grid gap-1">
				<h3 class="text-sm font-medium">{title}</h3>
				<p class="text-sm text-muted-foreground">{description}</p>
			</div>
		</div>
		{#if unavailable}
			<p
				class="ml-7 rounded-md border border-dashed bg-muted/40 px-3 py-2 text-sm text-muted-foreground"
			>
				{unavailable}
			</p>
		{:else}
			<div class="ml-7 grid gap-3">{@render body()}</div>
		{/if}
	</section>
{/snippet}

{#snippet option(id: string, value: string, label: string, hint: string, disabled = false)}
	<div class="flex items-start gap-2.5">
		<RadioGroup.Item {value} {id} {disabled} class="mt-0.5" />
		<Label for={id} class="grid gap-0.5 font-normal {disabled ? 'opacity-50' : ''}">
			<span class="font-medium">{label}</span>
			<span class="text-xs text-muted-foreground">{hint}</span>
		</Label>
	</div>
{/snippet}

{#snippet app()}
	<p class="text-sm text-muted-foreground">Always on.</p>
{/snippet}

{#snippet desktop()}
	<RadioGroup.Root
		value={notifications.desktop ? 'on' : 'off'}
		onValueChange={setDesktop}
		aria-label="Desktop notifications"
	>
		{@render option('desktop-off', 'off', 'Off', 'Only the bell and the messages in the tab.')}
		{@render option(
			'desktop-on',
			'on',
			'Show them with my system',
			"While this server's tab is open but not in view.",
			blocked && !notifications.desktop
		)}
	</RadioGroup.Root>
	{#if blocked}
		<p class="text-xs text-muted-foreground">
			This browser blocks notifications for this site: allow them in its settings for the site
			(the icon left of the address) first.
		</p>
	{/if}
{/snippet}

{#snippet email()}
	{#if channels?.email.address}
		<RadioGroup.Root
			value={channels.email.on ? 'on' : 'off'}
			onValueChange={(v) => setOn('email', v === 'on')}
			aria-label="Email notifications"
		>
			{@render option('email-off', 'off', 'Off', 'No email.')}
			{@render option(
				'email-on',
				'on',
				`To ${channels.email.address}`,
				'One email per notification.'
			)}
		</RadioGroup.Root>
		<div class="flex flex-wrap gap-2">
			<Button variant="outline" size="sm" onclick={() => test('email')}
				><Send /> Send a test</Button
			>
			<Button variant="ghost" size="sm" onclick={forgetAddress}>Use another address</Button>
		</div>
	{:else if channels?.email.pending}
		<form class="flex flex-wrap items-end gap-2" onsubmit={confirm}>
			<div class="grid gap-1.5">
				<Label for="email-code">Code sent to {channels.email.pending}</Label>
				<Input
					id="email-code"
					class="w-36 font-mono tracking-widest"
					inputmode="numeric"
					autocomplete="one-time-code"
					maxlength={6}
					placeholder="123456"
					bind:value={code}
				/>
			</div>
			<Button type="submit" disabled={code.trim().length !== 6}>Confirm</Button>
			<Button type="button" variant="ghost" disabled={sending} onclick={() => sendCode()}
				>Send again</Button
			>
			<Button type="button" variant="ghost" onclick={forgetAddress}>Another address</Button>
		</form>
	{:else}
		<form class="flex flex-wrap items-end gap-2" onsubmit={sendCode}>
			<div class="grid min-w-64 flex-1 gap-1.5">
				<Label for="email-address">Your address</Label>
				<Input
					id="email-address"
					type="email"
					autocomplete="email"
					placeholder="you@example.com"
					bind:value={address}
				/>
			</div>
			<Button type="submit" disabled={sending || !address.includes('@')}>Send a code</Button>
		</form>
		<p class="text-xs text-muted-foreground">
			A code is mailed to it, to check it's yours; enter it here to turn email on.
		</p>
	{/if}
{/snippet}

{#snippet webhook()}
	<form class="grid gap-3" onsubmit={saveHook}>
		<div class="grid gap-1.5">
			<Label for="webhook-url">URL</Label>
			<Input
				id="webhook-url"
				type="url"
				placeholder="https://hooks.slack.com/services/…"
				autocomplete="off"
				bind:value={hookUrl}
			/>
		</div>
		<div class="grid gap-1.5">
			<span class="text-sm font-medium">Format</span>
			<RadioGroup.Root
				value={hookFormat}
				onValueChange={(v) => (hookFormat = v as typeof hookFormat)}
				class="gap-2"
				aria-label="Webhook format"
			>
				{@render option(
					'format-slack',
					'slack',
					'Slack or Mattermost',
					'An incoming webhook: a message in a channel.'
				)}
				{@render option(
					'format-discord',
					'discord',
					'Discord',
					"A channel's webhook: a message in it."
				)}
				{@render option(
					'format-json',
					'json',
					'JSON',
					'For your own service: the event, run, project and link, signed.'
				)}
			</RadioGroup.Root>
		</div>
		<div>
			<Button type="submit" size="sm" disabled={!hookChanged}>Save</Button>
		</div>
	</form>
	{#if channels?.webhook.url}
		<RadioGroup.Root
			value={channels.webhook.on ? 'on' : 'off'}
			onValueChange={(v) => setOn('webhook', v === 'on')}
			aria-label="Webhook notifications"
		>
			{@render option('webhook-off', 'off', 'Off', 'Nothing posted.')}
			{@render option('webhook-on', 'on', 'On', 'One post per notification.')}
		</RadioGroup.Root>
		<div class="flex flex-wrap gap-2">
			<Button variant="outline" size="sm" onclick={() => test('webhook')}
				><Send /> Send a test</Button
			>
		</div>
		{#if channels.webhook.secret}
			<div class="grid gap-1.5">
				<span class="text-sm font-medium">Secret</span>
				<div class="flex flex-wrap items-center gap-2">
					<code class="min-w-0 rounded-md bg-muted px-2 py-1 font-mono text-xs break-all"
						>{channels.webhook.secret}</code
					>
					<Button
						variant="ghost"
						size="icon"
						class="size-7"
						aria-label="Copy the secret"
						onclick={copySecret}
						>{#if copied}<Check />{:else}<Copy />{/if}</Button
					>
					<Button variant="ghost" size="sm" onclick={newSecret}>New secret</Button>
				</div>
				<p class="text-xs text-muted-foreground">
					Each post carries <code class="font-mono">X-Losscape-Signature: sha256=…</code>,
					the HMAC-SHA256 of its body with this secret: check it to know a post came from
					this server.
				</p>
			</div>
		{/if}
	{/if}
{/snippet}

<Card.Root id="notifications" class="scroll-mt-16">
	<Card.Header>
		<Card.Title>Notifications</Card.Title>
		<Card.Description>
			When runs start and end: finished, failed, stopped, or crashed. Which runs is set per
			project (in its settings: yours, all, or none) and a run's page can mute it; here is
			where they reach you.
		</Card.Description>
	</Card.Header>
	<Card.Content class="gap-0">
		{@render channel(
			Bell,
			'In the app',
			'The bell at the top of every page, and a message in the corner of an open tab.',
			app
		)}

		{@render channel(
			Monitor,
			'On this computer',
			'Your system shows them, like other apps. For this browser only.',
			desktop
		)}

		{@render channel(
			Mail,
			'By email',
			'At an address of yours, confirmed with a code sent to it.',
			email,
			channels && !channels.email.available
				? "This server doesn't send email: its administrator sets it up with LOSSCAPE_SMTP_URL and LOSSCAPE_EMAIL_FROM."
				: null
		)}

		{@render channel(
			Webhook,
			'To a webhook',
			'Posted to a URL: a Slack, Mattermost or Discord channel, or a service of yours.',
			webhook,
			channels && !channels.webhook.available
				? "This server doesn't call webhooks: its administrator turned them off (LOSSCAPE_WEBHOOKS)."
				: null
		)}

		<p class="mt-5 text-xs text-muted-foreground">
			More in the <a class="underline underline-offset-4" href={docs}>docs</a>.
		</p>
	</Card.Content>
</Card.Root>
