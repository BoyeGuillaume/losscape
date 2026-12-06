// View state kept in the URL's query, so a link opens the same view. Pages read their
// state from `page.url` and mirror changes back with `syncUrl`: in place for what's adjusted
// (a filter typed, a zoom), as a history entry of its own for where one goes (a run's tab, a
// view of Compare), so the browser's back returns to it.

import { untrack } from 'svelte';
import { pushState, replaceState } from '$app/navigation';
import { recordEntry } from '#lib/history.svelte.js';
import { page } from '$app/state';

import {
	DEFAULT_SETTINGS,
	type ChartOverride,
	type ChartSettings,
	type XAxis
} from '#lib/charts/settings.js';

/** The address shown: a `pushState` of the page's own (a tab) is `page.shallow`'s. */
const shownUrl = () => page.shallow?.url ?? page.url;

export const param = (name: string) => shownUrl().searchParams.get(name);

/**
 * Mirrors `params()` (null or empty: parameter left out) into the URL. Those in `push` are
 * places (a tab): a change to one is a history entry, at once. The others are adjusted in
 * place, at most every 300 ms. Call from a component's script.
 */
export function syncUrl(
	params: () => Record<string, string | null>,
	{ push = [] }: { push?: string[] } = {}
) {
	let timer: ReturnType<typeof setTimeout> | undefined;
	const write = (next: Record<string, string | null>, entry: boolean) => {
		// eslint-disable-next-line svelte/prefer-svelte-reactivity -- a one-off copy to edit
		const url = new URL(window.location.href);
		for (const [name, value] of Object.entries(next)) {
			if (value) url.searchParams.set(name, value);
			else url.searchParams.delete(name);
		}
		if (url.search === window.location.search) return;
		const state = untrack(() => page.state);
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- the current page's own URL
		if (entry) pushState(url, state);
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- the current page's own URL
		else replaceState(url, state);
		recordEntry();
	};
	$effect(() => {
		const next = params();
		clearTimeout(timer);
		// eslint-disable-next-line svelte/prefer-svelte-reactivity -- read once, here
		const current = new URLSearchParams(window.location.search);
		if (push.some((name) => (next[name] || null) !== current.get(name))) {
			write(next, true);
			return;
		}
		timer = setTimeout(() => write(next, false), 300);
		return () => clearTimeout(timer);
	});
}

/**
 * `read()` again whenever the URL changes (back or forward between entries of the page), so
 * state that `syncUrl` pushes follows the browser. `apply` sets it when it differs.
 */
export function followUrl<T>(
	read: (params: Pick<URLSearchParams, 'get'>) => T,
	current: () => T,
	apply: (value: T) => void
) {
	$effect(() => {
		const value = read(shownUrl().searchParams);
		if (value !== untrack(current)) apply(value);
	});
}

/**
 * Chart settings from `x`, `smooth`, `log`, `band`, `spread`, `best`: with `prefix`, another
 * set of charts' on the page (`sys.x`: the system charts'), from `defaults` of their own.
 */
export function readChartSettings(prefix = '', defaults = DEFAULT_SETTINGS): ChartSettings {
	const p = (name: string) => param(prefix + name);
	const smoothing = Number(p('smooth'));
	return {
		x: (p('x') as XAxis | null) ?? defaults.x,
		smoothing: Number.isFinite(smoothing) ? Math.min(Math.max(smoothing, 0), 0.99) : 0,
		logY: p('log') === '1',
		band: p('band') !== '0',
		spread: p('spread') === 'range' ? 'range' : 'std',
		best: p('best') === '1'
	};
}

export function chartSettingsParams(
	s: ChartSettings,
	prefix = '',
	defaults = DEFAULT_SETTINGS
): Record<string, string | null> {
	return {
		[`${prefix}x`]: s.x === defaults.x ? null : s.x,
		[`${prefix}smooth`]: s.smoothing > 0 ? String(s.smoothing) : null,
		[`${prefix}log`]: s.logY ? '1' : null,
		[`${prefix}band`]: s.band ? null : '0',
		[`${prefix}spread`]: s.spread === 'range' ? 'range' : null,
		[`${prefix}best`]: s.best ? '1' : null
	};
}

/** A set of charts on a page, all in the URL: settings, metric filter, zoom, own settings. */
export function readCharts(prefix = '', defaults = DEFAULT_SETTINGS) {
	return {
		settings: readChartSettings(prefix, defaults),
		filter: param(`${prefix}metrics`) ?? '',
		view: readZoom(prefix),
		overrides: readOverrides(prefix)
	};
}
export function chartsParams(
	c: {
		settings: ChartSettings;
		filter: string;
		view: [number, number] | null;
		overrides: Record<string, ChartOverride>;
	},
	prefix = '',
	defaults = DEFAULT_SETTINGS
): Record<string, string | null> {
	return {
		...chartSettingsParams(c.settings, prefix, defaults),
		[`${prefix}metrics`]: c.filter.trim() || null,
		[`${prefix}zoom`]: zoomParam(c.view),
		[`${prefix}charts`]: overridesParam(c.overrides)
	};
}

/** Zoom as `lo,hi`. */
export function readZoom(prefix = ''): [number, number] | null {
	const [lo, hi] = (param(`${prefix}zoom`) ?? '').split(',').map(Number);
	return Number.isFinite(lo) && Number.isFinite(hi) && hi > lo ? [lo, hi] : null;
}

export const zoomParam = (view: [number, number] | null) =>
	view ? `${Number(view[0].toPrecision(8))},${Number(view[1].toPrecision(8))}` : null;

/** Per-chart settings, as JSON in `charts` (`{"train/loss": {"logY": true}}`). */
export function readOverrides(prefix = ''): Record<string, ChartOverride> {
	try {
		const parsed = JSON.parse(param(`${prefix}charts`) ?? '{}');
		return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {};
	} catch {
		return {};
	}
}

export const overridesParam = (overrides: Record<string, ChartOverride>) =>
	Object.keys(overrides).length ? JSON.stringify(overrides) : null;
