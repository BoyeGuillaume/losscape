import { existsSync, readFileSync } from 'node:fs';
import type { Token } from 'marked';
import { describe, expect, it } from 'vitest';
import { buildIndex, parse, resolveLink, searchDocs, slugify } from './docs.js';
import { PAGES } from './pages.js';

// Read from disk, not through content.ts: Vitest caches what its file list found, and a page
// just added would be missing from it.
const DOCS = new URL('../../../../docs/', import.meta.url);
const CONTENT: Record<string, string> = Object.fromEntries(
	PAGES.map((p) => new URL(`${p.slug}.md`, DOCS))
		.map((url, i) => [PAGES[i].slug, existsSync(url) ? readFileSync(url, 'utf8') : undefined])
		.filter(([, text]) => text !== undefined)
);

/** Every link of a page, with where it points. */
function links(tokens: Token[], out: string[] = []): string[] {
	for (const token of tokens) {
		if (token.type === 'link') out.push(token.href);
		for (const key of ['tokens', 'items', 'header', 'rows'] as const) {
			const children = (token as Record<string, unknown>)[key];
			if (Array.isArray(children)) {
				for (const child of children.flat()) {
					if (child && typeof child === 'object') links([child as Token], out);
				}
			}
		}
	}
	return out;
}

describe('the docs', () => {
	it('has every page it lists, each with a title', () => {
		for (const page of PAGES) {
			expect(CONTENT[page.slug], `docs/${page.slug}.md`).toBeDefined();
			expect(parse(CONTENT[page.slug] ?? '').title, page.slug).not.toBe('');
		}
	});

	it('links only to pages and sections that exist', () => {
		const ids = new Map(
			PAGES.map((p) => [p.slug, new Set(parse(CONTENT[p.slug] ?? '').headings.map((h) => h.id))])
		);
		const broken: string[] = [];
		for (const page of PAGES) {
			for (const href of links(parse(CONTENT[page.slug] ?? '').tokens)) {
				const to = resolveLink(href, page.slug);
				if ('page' in to) {
					if (to.hash && !ids.get(to.page)?.has(to.hash)) broken.push(`${page.slug}: ${href}`);
				} else if (!to.external) {
					broken.push(`${page.slug}: ${href}`);
				} else if (to.href.startsWith('https://github.com/BoyeGuillaume/losscape/blob/')) {
					// A file of the repository: it must be there.
					const file = to.href.split('/blob/master/')[1]?.split('#')[0] ?? '';
					if (file.endsWith('.md')) broken.push(`${page.slug}: ${href} (not a docs page)`);
				}
			}
		}
		expect(broken).toEqual([]);
	});
});

describe('anchors', () => {
	it('are made as GitHub makes them', () => {
		expect(slugify('Your own certificate, for internal DNS')).toBe(
			'your-own-certificate-for-internal-dns'
		);
		expect(slugify('Before opening it to others')).toBe('before-opening-it-to-others');
		expect(slugify('`lsc.init()` options')).toBe('lscinit-options');
	});

	it('number repeated headings', () => {
		const { headings } = parse('# T\n\n## Setup\n\n## Setup\n');
		expect(headings.map((h) => h.id)).toEqual(['setup', 'setup-1']);
	});
});

describe('links', () => {
	it('go to pages, files of the repository, or out', () => {
		expect(resolveLink('https.md#own', 'server/install')).toEqual({
			page: 'server/https',
			hash: 'own'
		});
		expect(resolveLink('../sdk/cli.md', 'server/install')).toEqual({ page: 'sdk/cli', hash: '' });
		expect(resolveLink('#here', 'sdk/cli')).toEqual({ page: 'sdk/cli', hash: 'here' });
		expect(resolveLink('../../deploy/env.example', 'server/settings')).toEqual({
			href: 'https://github.com/BoyeGuillaume/losscape/blob/master/deploy/env.example',
			external: true
		});
		expect(resolveLink('https://pypi.org', 'sdk/cli')).toEqual({
			href: 'https://pypi.org',
			external: true
		});
	});
});

describe('examples', () => {
	it('name the server being read, on pages that ask for it', () => {
		const { tokens } = parse(
			'```sh\nlosscape login https://losscape.example.com\n```',
			'http://lab:8080'
		);
		expect((tokens[0] as { text: string }).text).toBe('losscape login http://lab:8080');
	});
});

describe('search', () => {
	const index = buildIndex({
		'server/https':
			'# HTTPS\n\nIntro.\n\n## Your own certificate\n\nFor internal DNS.\n\n```sh\n# not a heading\nLOSSCAPE_CERTIFICATE=files\n```\n',
		'sdk/cli': '# The command line\n\n## losscape login\n\nSaves a key.\n'
	});

	it('finds sections by the words starting theirs', () => {
		const hits = searchDocs(index, 'own cert');
		expect(hits[0]?.entry.heading).toBe('Your own certificate');
		expect(hits[0]?.entry.id).toBe('your-own-certificate');
	});

	it('looks in code, but takes no heading from it', () => {
		expect(index.some((e) => e.heading === 'not a heading')).toBe(false);
		expect(searchDocs(index, 'LOSSCAPE_CERTIFICATE')[0]?.entry.page.slug).toBe('server/https');
	});

	it('needs every word', () => {
		expect(searchDocs(index, 'login certificate')).toEqual([]);
		expect(searchDocs(index, '  ')).toEqual([]);
	});

	it('covers every page of the real docs', () => {
		const real = buildIndex(CONTENT);
		expect(new Set(real.map((e) => e.page.slug)).size).toBe(
			PAGES.filter((p) => CONTENT[p.slug] !== undefined).length
		);
		expect(searchDocs(real, 'trusted proxies').length).toBeGreaterThan(0);
	});
});
