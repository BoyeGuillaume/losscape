<!-- A page of the docs, from its Markdown tokens (docs/docs.ts), as elements: no HTML is ever
     inserted. Raw HTML in the Markdown shows as text. -->
<script lang="ts">
	import Link from '@lucide/svelte/icons/link';
	import type { Token, Tokens } from 'marked';

	import CodeBlock from '#lib/components/app/CodeBlock.svelte';
	import { langOf } from '#lib/highlight.js';
	import MdInline from './MdInline.svelte';
	import Self from './Markdown.svelte';

	let {
		tokens,
		slug,
		tight = false
	}: {
		tokens: Token[];
		slug: string;
		/** In a tight list item: paragraphs without their margins. */
		tight?: boolean;
	} = $props();

	const HEADING: Record<number, string> = {
		1: 'mb-6 text-3xl font-semibold tracking-tight',
		2: 'mt-12 mb-4 border-b pb-2 text-2xl font-semibold tracking-tight',
		3: 'mt-8 mb-3 text-xl font-semibold tracking-tight',
		4: 'mt-6 mb-2 text-base font-semibold'
	};

	const idOf = (token: Tokens.Heading) => (token as Tokens.Heading & { id?: string }).id;
	const align = (a: string | null) =>
		a === 'center' ? 'text-center' : a === 'right' ? 'text-right' : 'text-left';
</script>

{#each tokens as token, i (i)}
	{#if token.type === 'heading'}
		{@const id = idOf(token as Tokens.Heading)}
		<svelte:element
			this={`h${Math.min(token.depth, 6)}`}
			{id}
			class="group scroll-mt-20 {HEADING[token.depth] ?? HEADING[4]}"
		>
			<MdInline tokens={token.tokens ?? []} {slug} />
			{#if token.depth > 1 && id}
				<a
					href={`#${id}`}
					class="ml-1 inline-block align-middle text-muted-foreground opacity-0 group-hover:opacity-100 focus:opacity-100"
					aria-label="Link to this section"><Link class="size-4" /></a
				>
			{/if}
		</svelte:element>
	{:else if token.type === 'paragraph'}
		<p class={tight ? '' : 'my-4 leading-7'}><MdInline tokens={token.tokens ?? []} {slug} /></p>
	{:else if token.type === 'text'}
		{#if 'tokens' in token && token.tokens}<MdInline
				tokens={token.tokens}
				{slug}
			/>{:else}{token.text}{/if}
	{:else if token.type === 'code'}
		<div class="my-4"><CodeBlock code={token.text} lang={langOf(token.lang ?? '')} /></div>
	{:else if token.type === 'list'}
		{@const list = token as Tokens.List}
		<svelte:element
			this={list.ordered ? 'ol' : 'ul'}
			start={list.ordered && list.start !== '' ? Number(list.start) : undefined}
			class="my-4 ml-6 space-y-1.5 leading-7 {list.ordered ? 'list-decimal' : 'list-disc'}"
		>
			{#each list.items as item, j (j)}
				<li class="pl-1">
					<Self tokens={item.tokens} {slug} tight={!list.loose} />
				</li>
			{/each}
		</svelte:element>
	{:else if token.type === 'blockquote'}
		<blockquote class="my-4 border-l-4 pl-4 text-muted-foreground">
			<Self tokens={token.tokens ?? []} {slug} />
		</blockquote>
	{:else if token.type === 'table'}
		{@const table = token as Tokens.Table}
		<div class="my-4 overflow-x-auto rounded-lg border">
			<table class="w-full text-sm">
				<thead class="bg-muted/50">
					<tr>
						{#each table.header as cell, j (j)}
							<th class="px-3 py-2 font-medium {align(cell.align)}"
								><MdInline tokens={cell.tokens} {slug} /></th
							>
						{/each}
					</tr>
				</thead>
				<tbody>
					{#each table.rows as row, r (r)}
						<tr class="border-t align-top">
							{#each row as cell, j (j)}
								<td class="px-3 py-2 {align(cell.align)}"
									><MdInline tokens={cell.tokens} {slug} /></td
								>
							{/each}
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{:else if token.type === 'hr'}
		<hr class="my-8" />
	{:else if token.type === 'html'}
		<p class="my-4 leading-7">{token.text}</p>
	{/if}
{/each}
