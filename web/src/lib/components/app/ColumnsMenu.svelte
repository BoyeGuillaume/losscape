<script lang="ts">
	import Columns3 from '@lucide/svelte/icons/columns-3';

	import type { RunSummary } from '#lib/api/types.js';
	import { buttonVariants } from '#lib/components/ui/button/index.js';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { isModelMetric } from '#lib/metrics/registry.js';
	import { currentRegistry } from '#lib/metrics/store.svelte.js';
	import { detectFamilies } from '#lib/metrics/families.js';
	import { familyMembers } from '#lib/metrics/family.js';
	import { availableKeys, BASE_COLUMNS, column } from '#lib/runs/columns.js';

	let {
		runs,
		columns,
		customized,
		onSet,
		onReset
	}: {
		/** Where the config and summary keys to choose from come from. */
		runs: RunSummary[];
		columns: string[];
		/** Chosen by hand, so there's something to reset. */
		customized: boolean;
		onSet: (id: string, on: boolean) => void;
		onReset: () => void;
	} = $props();

	let query = $state('');
	const keys = $derived(availableKeys(runs));
	/** A summary column's metric label (`Parameters` for model/params), if it has one. */
	const labelOf = (id: string) =>
		id.startsWith('summary.') ? currentRegistry().describe(id.slice(8)).label : null;
	const choices = $derived.by(() => {
		const q = query.trim().toLowerCase();
		const summary = keys.summary.map((k) => `summary.${k}`);
		const model = (id: string) => isModelMetric(id.slice('summary.'.length));
		// Families with at least two members in the summaries: found in names, or the project's.
		const patterns = new Set([
			...currentRegistry().allFamilies.map((d) => d.name),
			...detectFamilies(keys.summary).map((f) => f.pattern)
		]);
		const registry = currentRegistry();
		const families = [...patterns]
			.filter((name) => {
				const def = registry.family(name) ?? { name, kind: 'family' as const, spec: {} };
				return familyMembers(def, keys.summary).length >= 2;
			})
			.sort()
			.map((p) => `family:${p}`);
		const groups: [string, string[]][] = [
			['Run', BASE_COLUMNS],
			// What run.describe_model() recorded: parameters, FLOPs, size.
			['Model', summary.filter(model)],
			// A family's members in one column, as small bars.
			['Families', families],
			['Config', keys.config.map((k) => `config.${k}`)],
			['Summary', summary.filter((id) => !model(id))]
		];
		const found = (id: string) =>
			!q || id.toLowerCase().includes(q) || !!labelOf(id)?.toLowerCase().includes(q);
		return groups
			.map(([label, ids]): [string, string[]] => [label, ids.filter(found).slice(0, 100)])
			.filter(([, ids]) => ids.length);
	});
</script>

<DropdownMenu.Root onOpenChange={(open) => !open && (query = '')}>
	<DropdownMenu.Trigger class={buttonVariants({ variant: 'outline', size: 'sm' })}>
		<Columns3 /> Columns
	</DropdownMenu.Trigger>
	<DropdownMenu.Content align="end" class="max-h-96 w-72">
		<div class="p-1">
			<Input
				class="h-8"
				placeholder="Find a column"
				aria-label="Find a column"
				bind:value={query}
				onkeydown={(e) => e.stopPropagation()}
			/>
		</div>
		{#each choices as [label, ids] (label)}
			<DropdownMenu.Group>
				<DropdownMenu.GroupHeading>{label}</DropdownMenu.GroupHeading>
				{#each ids as id (id)}
					<DropdownMenu.CheckboxItem
						checked={columns.includes(id)}
						closeOnSelect={false}
						onCheckedChange={(on) => onSet(id, on)}
					>
						{@const label = labelOf(id)}
						<span class="truncate">{label ?? column(id).label}</span>
						{#if label}
							<span
								class="ml-auto truncate font-mono text-[11px] text-muted-foreground"
								>{column(id).label}</span
							>
						{/if}
					</DropdownMenu.CheckboxItem>
				{/each}
			</DropdownMenu.Group>
		{:else}
			<p class="px-2 py-1.5 text-sm text-muted-foreground">No column matches.</p>
		{/each}
		{#if customized}
			<DropdownMenu.Separator />
			<DropdownMenu.Item onSelect={onReset}>Reset to defaults</DropdownMenu.Item>
		{/if}
	</DropdownMenu.Content>
</DropdownMenu.Root>
