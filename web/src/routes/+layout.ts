import { redirect } from '@sveltejs/kit';
import { resolve } from '$app/paths';

// Client-side only: the app is a static SPA behind an authenticated API.
export const ssr = false;

export function load({ url }: { url: URL }) {
	// The public docs site is the docs only.
	const docs = resolve('/docs/[...slug]', { slug: '' }).replace(/\/$/, '');
	if (__DOCS_SITE__ && !url.pathname.startsWith(docs)) redirect(307, docs);
}
