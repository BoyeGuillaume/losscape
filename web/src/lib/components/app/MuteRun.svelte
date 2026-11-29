<!-- Mutes a run, for you: no more notifications about it, whatever its project's setting. -->
<script lang="ts">
	import Bell from '@lucide/svelte/icons/bell';
	import BellOff from '@lucide/svelte/icons/bell-off';

	import { apiJson, apiSend } from '#lib/api/client.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { notifyError } from '#lib/notify.js';

	let { run }: { run: string } = $props();

	const path = $derived(`/runs/${run.replaceAll('-', '')}/mute`);
	let muted = $state<boolean | null>(null);
	$effect(() => {
		const current = path;
		muted = null;
		apiJson<{ muted: boolean }>(current)
			.then((r) => current === path && (muted = r.muted))
			.catch(() => {
				// The button stays disabled.
			});
	});

	async function toggle() {
		const next = !muted;
		muted = next;
		try {
			await apiSend(next ? 'PUT' : 'DELETE', path);
		} catch (err) {
			muted = !next;
			notifyError(err, next ? "Couldn't mute this run" : "Couldn't unmute this run");
		}
	}
</script>

<Button
	variant="outline"
	size="sm"
	disabled={muted === null}
	aria-pressed={muted ?? false}
	title={muted
		? "Muted: you won't hear when it starts or ends. Click to hear about it again."
		: 'Stop notifications about this run, for you'}
	onclick={toggle}
>
	{#if muted}<BellOff /> Muted{:else}<Bell /> Mute{/if}
</Button>
