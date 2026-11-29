// Reading the docs: their Markdown parsed into tokens (rendered as elements by Markdown.svelte,
// never as HTML), links between pages, and search.

import { Lexer, type Token, type Tokens } from 'marked';

import { PAGES, pageAt, type DocPage } from './pages.js';

export const REPOSITORY = 'https://github.com/BoyeGuillaume/losscape';
/** The server in examples, replaced by the one being read on pages for its users. */
export const EXAMPLE_SERVER = 'https://losscape.example.com';

let content: Promise<Record<string, string>> | null = null;

export function loadContent(): Promise<Record<string, string>> {
	content ??= import('./content.js').then((m) => m.CONTENT);
	return content;
}

export type Heading = { depth: number; text: string; id: string };
export type Parsed = { title: string; tokens: Token[]; headings: Heading[] };

/** A heading's anchor, as GitHub makes them: lowercase, punctuation dropped, spaces as `-`. */
export function slugify(text: string): string {
	return text
		.toLowerCase()
		.trim()
		.replace(/[^\p{L}\p{N}\s_-]/gu, '')
		.replace(/\s/g, '-');
}

/** Text without Markdown's inline marks: what a heading or a search result shows. */
export function plainText(markdown: string): string {
	return (
		markdown
			.replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
			// Not `_`: it's in names (LOSSCAPE_API_KEY), and the docs emphasize with `*`.
			.replace(/[`*]/g, '')
			.trim()
	);
}

/** Parses a page; headings get the ids of their anchors. */
export function parse(markdown: string, server?: string): Parsed {
	const source = server ? markdown.replaceAll(EXAMPLE_SERVER, server) : markdown;
	const tokens = new Lexer({ gfm: true }).lex(source);
	const headings: Heading[] = [];
	const used = new Map<string, number>();
	let title = '';
	for (const token of tokens) {
		if (token.type !== 'heading') continue;
		const heading = token as Tokens.Heading & { id?: string };
		const text = plainText(heading.text);
		const base = slugify(text);
		const n = used.get(base) ?? 0;
		used.set(base, n + 1);
		heading.id = n ? `${base}-${n}` : base;
		if (heading.depth === 1 && !title) title = text;
		else headings.push({ depth: heading.depth, text, id: heading.id });
	}
	return { title, tokens, headings };
}

/** Where a link of the page at `from` goes: a docs page, a file of the repository, or out. */
export function resolveLink(
	href: string,
	from: string
): { href: string; external: boolean } | { page: string; hash: string } {
	if (/^[a-z][a-z0-9+.-]*:/i.test(href)) return { href, external: true };
	if (href.startsWith('#')) return { page: from, hash: href.slice(1) };
	const [path, hash = ''] = href.split('#');
	// From the page's folder, in the repository: docs/<section>/.
	const parts = ['docs', ...from.split('/').slice(0, -1)];
	for (const part of path.split('/')) {
		if (part === '..') parts.pop();
		else if (part && part !== '.') parts.push(part);
	}
	const target = parts.join('/');
	const slug = target.replace(/^docs\//, '').replace(/\.md$/, '');
	if (target.startsWith('docs/') && target.endsWith('.md') && PAGES.some((p) => p.slug === slug)) {
		return { page: slug, hash };
	}
	// Anything else of the repository (deploy/env.example...): on GitHub.
	return { href: `${REPOSITORY}/blob/master/${target}${hash ? `#${hash}` : ''}`, external: true };
}

export type SearchEntry = {
	page: DocPage;
	/** The page's title, or the heading of the section. */
	heading: string;
	/** Its anchor; empty for the top of the page. */
	id: string;
	text: string;
	/** Lowercase words of the heading and of the text, for matching. */
	headingWords: string[];
	words: string[];
};

const WORD = /[\p{L}\p{N}_]+/gu;
const words = (text: string) => text.toLowerCase().match(WORD) ?? [];

/** Every section of every page (up to ###), with its text. */
export function buildIndex(texts: Record<string, string>): SearchEntry[] {
	const entries: SearchEntry[] = [];
	for (const page of PAGES) {
		const text = texts[page.slug];
		if (text === undefined) continue;
		let current: SearchEntry | null = null;
		let fenced = false;
		const used = new Map<string, number>();
		for (const line of text.split('\n')) {
			if (line.trimStart().startsWith('```')) {
				fenced = !fenced;
				continue;
			}
			const heading = fenced ? null : /^(#{1,6})\s+(.*)$/.exec(line);
			if (heading) {
				// Numbered as parse() does, over all levels, so anchors match.
				const title = plainText(heading[2]);
				const base = slugify(title);
				const n = used.get(base) ?? 0;
				used.set(base, n + 1);
				if (heading[1].length <= 3) {
					if (current) entries.push(current);
					current = {
						page,
						heading: title,
						id: heading[1].length === 1 ? '' : n ? `${base}-${n}` : base,
						text: '',
						headingWords: words(title),
						words: []
					};
					continue;
				}
			}
			// Table rules (`|---|`) say nothing; cells are separated by spaces.
			if (!fenced && /^\s*\|?\s*:?-{3,}/.test(line)) continue;
			const shown = fenced ? line : line.replaceAll('|', ' ');
			// Code too: settings and commands are looked for by name.
			if (current) current.text += `${plainText(heading ? heading[2] : shown)} `;
		}
		if (current) entries.push(current);
	}
	for (const entry of entries) {
		entry.text = entry.text.replace(/\s+/g, ' ').trim();
		entry.words = words(entry.text);
	}
	return entries;
}

export type SearchHit = { entry: SearchEntry; snippet: string };

/** Sections where every word typed starts a word, best first: in headings, then in text. */
export function searchDocs(index: SearchEntry[], query: string, limit = 8): SearchHit[] {
	const terms = words(query);
	if (!terms.length) return [];
	const scored: { entry: SearchEntry; score: number }[] = [];
	for (const entry of index) {
		let score = entry.id === '' ? 1 : 0;
		let all = true;
		for (const term of terms) {
			const inHeading = entry.headingWords.some((w) => w.startsWith(term));
			const inText = inHeading || entry.words.some((w) => w.startsWith(term));
			if (!inText) {
				all = false;
				break;
			}
			score += inHeading ? 10 : 1;
		}
		if (all) scored.push({ entry, score });
	}
	scored.sort((a, b) => b.score - a.score);
	return scored.slice(0, limit).map(({ entry }) => ({
		entry,
		snippet: snippet(entry.text, terms[0] ?? '')
	}));
}

/** Some of the text around the first word starting with `term`. */
function snippet(text: string, term: string, around = 60): string {
	const lower = text.toLowerCase();
	const found = new RegExp(`(^|[^\\p{L}\\p{N}_])${escapeRegExp(term)}`, 'u').exec(lower);
	const at = found ? found.index + found[1].length : 0;
	const start = Math.max(0, at - around);
	const end = Math.min(text.length, at + term.length + around * 2);
	return `${start > 0 ? '…' : ''}${text.slice(start, end).trim()}${end < text.length ? '…' : ''}`;
}

function escapeRegExp(text: string): string {
	return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

export { pageAt };
