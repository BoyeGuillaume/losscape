// The docs: which pages, in what order. Their text is in docs/ at the root of the repository
// (docs/STYLE.md says how it's written), shown by every server at /docs.

export type DocPage = {
	/** Its path under /docs, and its file under docs/ (with .md). */
	slug: string;
	/** In the sidebar; the page's own `# Title` is shown on it. */
	label: string;
	/**
	 * Its examples name the server being read (https://losscape.example.com is replaced by it):
	 * pages for people using a server, not for people setting one up.
	 */
	live?: boolean;
};

export type DocSection = { title: string; pages: DocPage[] };

export const SECTIONS: DocSection[] = [
	{
		title: 'Getting started',
		pages: [
			{ slug: 'getting-started/introduction', label: 'Introduction' },
			{ slug: 'getting-started/quickstart', label: 'Quickstart', live: true }
		]
	},
	{
		title: 'Using the SDK',
		pages: [
			{ slug: 'sdk/logging', label: 'Logging runs', live: true },
			{ slug: 'sdk/checkpoints', label: 'Checkpoints', live: true },
			{ slug: 'sdk/offline', label: 'Offline runs and sync', live: true },
			{ slug: 'sdk/reading', label: 'Reading runs back', live: true },
			{ slug: 'sdk/cli', label: 'Command line', live: true }
		]
	},
	{
		title: 'The web interface',
		pages: [
			{ slug: 'ui/runs', label: 'Runs', live: true },
			{ slug: 'ui/charts', label: 'Charts and metrics', live: true },
			{ slug: 'ui/compare', label: 'Comparing runs', live: true },
			{ slug: 'ui/projects', label: 'Projects and settings', live: true },
			{ slug: 'ui/notifications', label: 'Notifications', live: true },
			{ slug: 'ui/search', label: 'Search and shortcuts', live: true }
		]
	},
	{
		title: 'Running a server',
		pages: [
			{ slug: 'server/install', label: 'Install with Docker' },
			{ slug: 'server/security', label: 'Before opening it' },
			{ slug: 'server/https', label: 'HTTPS' },
			{ slug: 'server/sign-in', label: 'External sign-in' },
			{ slug: 'server/branding', label: 'Name and look' },
			{ slug: 'server/operating', label: 'Operating it' },
			{ slug: 'server/backups', label: 'Upgrades and backups' },
			{ slug: 'server/manual', label: 'Setting it up by hand' },
			{ slug: 'server/troubleshooting', label: 'Troubleshooting' }
		]
	},
	{
		title: 'Reference',
		pages: [
			{ slug: 'reference/whats-new', label: "What's new", live: true },
			{ slug: 'reference/sdk', label: 'Python SDK', live: true },
			{ slug: 'server/settings', label: 'Server settings' },
			{ slug: 'reference/releasing', label: 'Publishing releases' }
		]
	}
];

export const PAGES: DocPage[] = SECTIONS.flatMap((s) => s.pages);

/** The page at a path under /docs; the first one for /docs itself. */
export function pageAt(slug: string): DocPage | undefined {
	const clean = slug.replace(/^\/+|\/+$/g, '');
	return clean ? PAGES.find((p) => p.slug === clean) : PAGES[0];
}

/** The pages before and after one, for "previous" and "next" links. */
export function neighbours(page: DocPage): { previous?: DocPage; next?: DocPage } {
	const i = PAGES.indexOf(page);
	return { previous: PAGES[i - 1], next: PAGES[i + 1] };
}
