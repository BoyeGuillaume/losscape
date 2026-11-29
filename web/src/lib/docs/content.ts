// The text of every page, bundled at build time: loaded as one chunk, the first time the docs
// are read or searched.

const files = import.meta.glob<string>(
	'../../../../docs/{getting-started,sdk,ui,server,reference}/*.md',
	{ query: '?raw', import: 'default', eager: true }
);

/** By slug (`server/https`). */
export const CONTENT: Record<string, string> = Object.fromEntries(
	Object.entries(files).map(([path, text]) => [
		path.replace(/^.*\/docs\//, '').replace(/\.md$/, ''),
		text
	])
);
