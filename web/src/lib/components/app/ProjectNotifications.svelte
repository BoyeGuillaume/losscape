<!-- Which runs of a project you hear about: yours (the default), all of them, or none. Your
     choice only: everyone chooses for themselves. -->
<script lang="ts">
	import { resolve } from '$app/paths';

	import { apiJson, apiSend } from '#lib/api/client.js';
	import * as Card from '#lib/components/ui/card/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import * as RadioGroup from '#lib/components/ui/radio-group/index.js';
	import { notifyError } from '#lib/notify.js';

	type Level = 'all' | 'mine' | 'none';
	let { project }: { project: string } = $props();

	const path = $derived(`/projects/${encodeURIComponent(project)}/notifications`);
	let level = $state<Level | null>(null);
	$effect(() => {
		const current = path;
		level = null;
		apiJson<{ level: Level }>(current)
			.then((r) => current === path && (level = r.level))
			.catch((err) => notifyError(err, "Couldn't load your notification setting"));
	});

	const OPTIONS: [Level, string, string][] = [
		['mine', 'Your runs', 'When a run you started starts or ends.'],
		['all', 'All runs', "When any of the project's runs starts or ends, whoever started it."],
		['none', 'None', 'Nothing from this project.']
	];

	async function choose(next: string) {
		if (!next || next === level) return;
		const before = level;
		level = next as Level;
		try {
			await apiSend('PUT', path, { level: next });
		} catch (err) {
			level = before;
			notifyError(err, "Couldn't change your notification setting");
		}
	}
</script>

<Card.Root>
	<Card.Header>
		<Card.Title>Notifications</Card.Title>
		<!-- Its link: resolved, plus a section of the page. -->
		<!-- eslint-disable svelte/no-navigation-without-resolve -->
		<Card.Description>
			Which of this project's runs you hear about, in the bell at the top of the page. Your
			own setting: everyone chooses for themselves. Mute one run from its page; where
			notifications reach you (this computer, email, a webhook) is in your <a
				class="font-medium text-foreground underline underline-offset-4"
				href={`${resolve('/settings')}#notifications`}>account settings</a
			>.
		</Card.Description>
		<!-- eslint-enable svelte/no-navigation-without-resolve -->
	</Card.Header>
	<Card.Content>
		<RadioGroup.Root
			value={level ?? ''}
			onValueChange={choose}
			disabled={level === null}
			aria-label="Runs you hear about"
		>
			{#each OPTIONS as [value, label, hint] (value)}
				<div class="flex items-start gap-2.5">
					<RadioGroup.Item {value} id={`notify-${value}`} class="mt-0.5" />
					<Label for={`notify-${value}`} class="grid gap-0.5 font-normal">
						<span class="font-medium">{label}</span>
						<span class="text-xs text-muted-foreground">{hint}</span>
					</Label>
				</div>
			{/each}
		</RadioGroup.Root>
	</Card.Content>
</Card.Root>
