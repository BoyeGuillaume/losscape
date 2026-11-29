<!-- Inline Markdown (text, emphasis, code, links) as elements: text is always text. -->
<script lang="ts">
	import ExternalLink from '@lucide/svelte/icons/external-link';
	import type { Token } from 'marked';
	import { resolve } from '$app/paths';

	import { resolveLink } from '#lib/docs/docs.js';
	import Self from './MdInline.svelte';

	let { tokens, slug }: { tokens: Token[]; slug: string } = $props();

	const SAFE = /^(https?:|mailto:)/i;

	function target(href: string): { href: string; external: boolean } | null {
		const to = resolveLink(href, slug);
		if ('page' in to) {
			const path = resolve('/docs/[...slug]', { slug: to.page });
			return { href: to.hash ? `${path}#${to.hash}` : path, external: false };
		}
		return SAFE.test(to.href) ? to : null;
	}
</script>

{#each tokens as token, i (i)}
	{#if token.type === 'strong'}
		<strong class="font-semibold"><Self tokens={token.tokens ?? []} {slug} /></strong>
	{:else if token.type === 'em'}
		<em><Self tokens={token.tokens ?? []} {slug} /></em>
	{:else if token.type === 'del'}
		<del><Self tokens={token.tokens ?? []} {slug} /></del>
	{:else if token.type === 'codespan'}
		<code class="rounded bg-muted px-1 py-0.5 font-mono text-[0.85em]">{token.text}</code>
	{:else if token.type === 'br'}
		<br />
	{:else if token.type === 'link'}
		{@const to = target(token.href)}
		<!-- Resolved in target(): pages with resolve(), the rest http(s) or mailto only. -->
		<!-- eslint-disable svelte/no-navigation-without-resolve -->
		{#if to?.external}
			<a
				href={to.href}
				target="_blank"
				rel="noopener noreferrer"
				class="font-medium underline decoration-foreground/30 underline-offset-4 hover:decoration-foreground"
				><Self tokens={token.tokens ?? []} {slug} /><ExternalLink
					class="ml-0.5 inline size-3 align-baseline opacity-60"
				/></a
			>
		{:else if to}
			<a
				href={to.href}
				class="font-medium underline decoration-foreground/30 underline-offset-4 hover:decoration-foreground"
				><Self tokens={token.tokens ?? []} {slug} /></a
			>
			<!-- eslint-enable svelte/no-navigation-without-resolve -->
		{:else}
			<Self tokens={token.tokens ?? []} {slug} />
		{/if}
	{:else if token.type === 'image'}
		{token.text}
	{:else if 'tokens' in token && token.tokens}
		<Self tokens={token.tokens} {slug} />
	{:else if 'text' in token}
		{token.text}
	{/if}
{/each}
