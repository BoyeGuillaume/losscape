// Where "back" goes: the page this tab was on before, as the browser remembers it. Each history
// entry's address and title are kept (by SvelteKit's index of the entry, in sessionStorage), so a
// back link can say where it goes and go there the browser's way: as it was left, filters and
// scroll included. Entries of the same page (its tabs) are passed over: back is to another page.

import { afterNavigate, beforeNavigate } from '$app/navigation';
import { tick } from 'svelte';

type Entry = { path: string; title: string };
const KEY = 'losscape:history';

/** SvelteKit's index of the current history entry (in `sveltekit:metadata`), if it has one. */
function currentIndex(): number | null {
	const metadata = (history.state as Record<string, { historyIndex?: unknown }> | null)?.[
		'sveltekit:metadata'
	];
	return typeof metadata?.historyIndex === 'number' ? metadata.historyIndex : null;
}

function load(): Record<number, Entry> {
	try {
		return JSON.parse(sessionStorage.getItem(KEY) ?? '{}');
	} catch {
		// Storage unavailable: back links fall back to the page's parent.
		return {};
	}
}

/** The title without the app's name: `llama-1.1b · losscape` is `llama-1.1b`. */
const shortTitle = () => document.title.replace(/\s·\s[^·]*$/, '');

/** Notes the current entry: where it is, as it is now (a filter typed, a tab chosen). */
export function recordEntry() {
	const index = currentIndex();
	if (index === null) return;
	const entries = load();
	entries[index] = { path: location.pathname + location.search, title: shortTitle() };
	try {
		sessionStorage.setItem(KEY, JSON.stringify(entries));
	} catch {
		// Not kept: back links fall back to the page's parent.
	}
	updatePrevious();
}

export type Previous = { href: string; label: string; steps: number };

/** The last other page of this tab, and how many entries back it is; null if unknown. */
export const previous = $state<{ page: Previous | null }>({ page: null });

function updatePrevious() {
	const index = currentIndex();
	const entries = load();
	let found: Previous | null = null;
	if (index !== null) {
		for (let i = index - 1, steps = 1; i >= 0; i--, steps++) {
			const entry = entries[i];
			// Not this app's, or from before it was remembered: unknown, no guess.
			if (!entry) break;
			if (entry.path.split('?')[0] !== location.pathname) {
				found = { href: entry.path, label: entry.title, steps };
				break;
			}
		}
	}
	previous.page = found;
}

/** Keeps the entries noted: call once, from the root layout. */
export function trackHistory() {
	// Leaving: the page's last state (and title).
	beforeNavigate(() => recordEntry());
	// Arrived: once the page has its title.
	afterNavigate(() => {
		void tick().then(() => setTimeout(recordEntry, 0));
	});
}

/** Back to `p`, the browser's way. */
export function goBack(p: Previous) {
	history.go(-p.steps);
}
