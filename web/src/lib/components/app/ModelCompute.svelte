<!-- Where a model's parameters and compute are: by share, down its tree of modules or by
     class of module. From FLOPs where they were counted per module, else parameters. -->
<script lang="ts">
	import ChevronRight from '@lucide/svelte/icons/chevron-right';

	import type { ModelDescription, ModelNode } from '#lib/api/types.js';
	import * as ToggleGroup from '#lib/components/ui/toggle-group/index.js';
	import {
		byClass,
		classColors,
		classOf,
		icicle,
		nodeAt,
		valueOf,
		type Measure
	} from '#lib/runs/model-compute.js';
	import { COUNT, FLOPS, formatUnit } from '#lib/units.js';

	let { model }: { model: ModelDescription } = $props();

	/** Per module, or only in total (older runs, or none counted). */
	const perModule = $derived((model.tree.children ?? []).some((c) => c.flops !== undefined));
	let measure = $state<Measure>('flops');
	const shown = $derived<Measure>(perModule ? measure : 'params');
	const fmt = (n: number, m: Measure = shown) =>
		m === 'flops' ? formatUnit(n, FLOPS) : formatUnit(n, COUNT);
	const pct = (part: number, whole: number) => {
		const p = (part / (whole || 1)) * 100;
		return p >= 10 || p === 0 ? `${p.toFixed(0)}%` : p >= 1 ? `${p.toFixed(1)}%` : '<1%';
	};

	const classes = $derived(byClass(model.tree));
	/** Colours by class: the chart's, for the classes doing the most; grey for the rest. */
	const colors = $derived(classColors(classes, perModule));
	const NEUTRAL = 'color-mix(in oklab, var(--muted) 85%, var(--foreground))';
	const colorOf = (node: ModelNode) => colors.get(classOf(node)) ?? NEUTRAL;

	// By share: the tree from a module (names joined with dots; '' the model), or by class.
	let group = $state<'tree' | 'class'>('tree');
	let focus = $state('');
	const focusNode = $derived(nodeAt(model.tree, focus) ?? model.tree);
	const cells = $derived(icicle(focusNode, shown, 6, focus));
	const levels = $derived(Math.max(1, ...cells.map((c) => c.depth + 1)));
	const crumbs = $derived(
		focus
			? focus.split('.').map((name, i, all) => ({ name, key: all.slice(0, i + 1).join('.') }))
			: []
	);
	const ranked = $derived(
		[...classes].filter((c) => c[shown] > 0).sort((a, b) => b[shown] - a[shown])
	);
	/** In the table: all of them, those with none of what's shown last. */
	const everyClass = $derived(
		[...classes].sort((a, b) => b[shown] - a[shown] || b.params - a.params)
	);
	const classTotal = $derived(
		Math.max(
			1,
			ranked.reduce((n, c) => n + c[shown], 0)
		)
	);

	const label = (node: ModelNode) => (node.name ? `${node.name} ${node.class}` : node.class);
</script>

<div class="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-8">
	<section aria-labelledby="model-icicle">
		<div class="mb-3 flex flex-wrap items-center justify-between gap-2">
			<h3 id="model-icicle" class="text-[15px] font-semibold tracking-tight">
				Modules by share
			</h3>
			<div class="flex flex-wrap gap-2">
				<ToggleGroup.Root
					type="single"
					variant="outline"
					size="sm"
					value={group}
					onValueChange={(v) => v && (group = v as typeof group)}
					aria-label="Grouped"
				>
					<ToggleGroup.Item value="tree">Tree</ToggleGroup.Item>
					<ToggleGroup.Item value="class">Class</ToggleGroup.Item>
				</ToggleGroup.Root>
				{#if perModule}
					<ToggleGroup.Root
						type="single"
						variant="outline"
						size="sm"
						value={measure}
						onValueChange={(v) => v && (measure = v as Measure)}
						aria-label="Sized by"
					>
						<ToggleGroup.Item value="flops">FLOPs</ToggleGroup.Item>
						<ToggleGroup.Item value="params">Parameters</ToggleGroup.Item>
					</ToggleGroup.Root>
				{/if}
			</div>
		</div>

		{#if group === 'tree'}
			<nav class="mb-2 flex flex-wrap items-center gap-1 text-xs" aria-label="Module shown">
				<button
					class={[
						'rounded px-1 hover:bg-muted',
						focus ? 'text-muted-foreground' : 'font-medium'
					]}
					onclick={() => (focus = '')}>{model.class}</button
				>
				{#each crumbs as crumb (crumb.key)}
					<ChevronRight class="size-3 text-muted-foreground" />
					<button
						class="rounded px-1 font-mono hover:bg-muted"
						onclick={() => (focus = crumb.key)}>{crumb.name}</button
					>
				{/each}
			</nav>
			<!-- Each module as wide as its share, what's in it below; click one to look inside. -->
			<div
				class="relative w-full"
				style:height={`${levels * 28}px`}
				role="group"
				aria-label="Modules by share"
			>
				{#each cells as cell (cell.key)}
					{@const wide = cell.x1 - cell.x0}
					<button
						class="absolute flex items-center overflow-hidden rounded-[3px] border border-background px-1.5 text-left text-[11px] leading-none hover:brightness-110 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
						style:left={`${cell.x0 * 100}%`}
						style:width={`${wide * 100}%`}
						style:top={`${cell.depth * 28}px`}
						style:height="26px"
						style:background={colorOf(cell.node)}
						title={`${cell.key || model.class}: ${cell.node.class}${cell.copies > 1 ? ` × ${cell.copies}` : ''} · ${fmt(
							cell.value
						)} (${pct(cell.value, cells[0]?.value || 1)})`}
						onclick={() => (focus = cell.key)}
					>
						{#if wide > 0.06}
							<span class="truncate font-medium text-foreground"
								>{label(cell.node)}{cell.node.repeat
									? ` × ${cell.node.repeat}`
									: ''}</span
							>
						{/if}
					</button>
				{/each}
			</div>
		{:else}
			<!-- By class: what each class of module does itself, its submodules counting for theirs. -->
			<div
				class="flex h-[26px] w-full overflow-hidden rounded-[3px]"
				role="img"
				aria-label={`${shown === 'flops' ? 'FLOPs' : 'Parameters'} by class: ${ranked
					.map((c) => `${c.name} ${pct(c[shown], classTotal)}`)
					.join(', ')}`}
			>
				{#each ranked as c (c.name)}
					{@const wide = c[shown] / classTotal}
					<span
						class="flex h-full items-center overflow-hidden border-r border-background px-1.5 text-[11px] font-medium last:border-r-0"
						style:width={`${wide * 100}%`}
						style:background={colors.get(c.name)}
						title={`${c.name}: ${fmt(c[shown])} (${pct(c[shown], classTotal)})`}
						>{#if wide > 0.06}<span class="truncate">{c.name}</span>{/if}</span
					>
				{/each}
			</div>
			<table class="mt-3 w-full border-y text-sm">
				<thead class="text-xs text-muted-foreground">
					<tr class="border-b">
						<th class="py-1.5 pr-3 text-left font-medium">Class</th>
						<th class="px-3 py-1.5 text-right font-medium">Modules</th>
						<th class="px-3 py-1.5 text-right font-medium">Parameters</th>
						{#if perModule}<th class="py-1.5 pl-3 text-right font-medium">FLOPs</th
							>{/if}
					</tr>
				</thead>
				<tbody>
					{#each everyClass as c (c.name)}
						<tr class="border-b last:border-b-0">
							<td class="py-1.5 pr-3">
								<span class="flex min-w-0 items-center gap-2">
									<span
										class="size-2.5 shrink-0 rounded-sm"
										style:background={colors.get(c.name)}
									></span>
									<span class="truncate">{c.name}</span>
								</span>
							</td>
							<td class="px-3 py-1.5 text-right text-muted-foreground tabular-nums"
								>{c.modules}</td
							>
							<td class="px-3 py-1.5 text-right font-mono text-xs tabular-nums">
								{fmt(c.params, 'params')}
								<span class="ml-1 inline-block w-10 text-muted-foreground"
									>{pct(c.params, model.params)}</span
								>
							</td>
							{#if perModule}
								<td class="py-1.5 pl-3 text-right font-mono text-xs tabular-nums">
									{fmt(c.flops, 'flops')}
									<span class="ml-1 inline-block w-10 text-muted-foreground"
										>{pct(c.flops, valueOf(model.tree, 'flops'))}</span
									>
								</td>
							{/if}
						</tr>
					{/each}
				</tbody>
			</table>
		{/if}
		<p class="mt-2 text-xs text-muted-foreground">
			{group === 'class'
				? 'Each class counts what its modules do themselves: what their submodules do counts for theirs. '
				: ''}{shown === 'flops'
				? 'FLOPs of a forward pass for the example input (a multiply-add counts 2); training costs about three times that.'
				: 'Parameters, shared weights counted once.'}
		</p>
	</section>
</div>
