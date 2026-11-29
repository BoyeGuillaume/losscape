// Notifications of runs starting and ending (server: notifications.rs). Asked for every 20 s,
// and when the tab comes back. New ones show as a toast, or, with desktop notifications on and
// the tab in the background, as a notification of the system. Who gets what is set per project
// (Project settings, Notifications) and per run (mute, on its page).

import { toast } from 'svelte-sonner';
import { goto } from '$app/navigation';
import { resolve } from '$app/paths';

import { apiJson, apiSend } from '#lib/api/client.js';

export type NotificationKind = 'started' | 'finished' | 'failed' | 'killed' | 'crashed';

export type RunNotification = {
	id: number;
	kind: NotificationKind;
	run_id: string;
	run_name: string;
	project: string;
	created_at_ms: number;
	read: boolean;
};

const EVERY_MS = 20_000;
/** Desktop notifications on in this browser. */
const DESKTOP_KEY = 'losscape.desktop-notifications';
/** The newest notification shown by any tab of this browser: not shown twice. */
const SHOWN_KEY = 'losscape.notified-up-to';

export const KIND_TEXT: Record<NotificationKind, string> = {
	started: 'started',
	finished: 'finished',
	failed: 'failed',
	killed: 'was stopped',
	crashed: 'crashed (no news for 2 minutes)'
};

export const notifications = $state<{
	items: RunNotification[];
	unread: number;
	loaded: boolean;
	desktop: boolean;
}>({ items: [], unread: 0, loaded: false, desktop: readDesktop() });

function readDesktop(): boolean {
	try {
		return localStorage.getItem(DESKTOP_KEY) === '1';
	} catch {
		return false;
	}
}

function shownUpTo(): number {
	try {
		return Number(localStorage.getItem(SHOWN_KEY)) || 0;
	} catch {
		return 0;
	}
}

function setShownUpTo(id: number) {
	try {
		localStorage.setItem(SHOWN_KEY, String(id));
	} catch {
		// Another tab may show it too.
	}
}

export const runHref = (n: RunNotification) =>
	resolve('/p/[project]/r/[run]', { project: n.project, run: n.run_id.replaceAll('-', '') });

export const notificationTitle = (n: RunNotification) => `${n.run_name} ${KIND_TEXT[n.kind]}`;

/** Asks the system for permission; true if desktop notifications are on. */
export async function enableDesktop(on: boolean): Promise<boolean> {
	if (on && typeof Notification !== 'undefined' && Notification.permission !== 'granted') {
		on = (await Notification.requestPermission()) === 'granted';
	}
	notifications.desktop = on;
	try {
		localStorage.setItem(DESKTOP_KEY, on ? '1' : '0');
	} catch {
		// For this page only.
	}
	return on;
}

export const desktopBlocked = () =>
	typeof Notification === 'undefined' || Notification.permission === 'denied';

export async function markRead(ids: number[] | 'all') {
	const body = ids === 'all' ? { all: true } : { ids };
	await apiSend('POST', '/me/notifications/read', body);
	for (const n of notifications.items) {
		if (ids === 'all' || ids.includes(n.id)) n.read = true;
	}
	notifications.unread = notifications.items.filter((n) => !n.read).length;
	void refresh();
}

function open(n: RunNotification) {
	void markRead([n.id]);
	void goto(runHref(n));
}

/** Tells about notifications newer than the last one shown. */
function show(fresh: RunNotification[]) {
	const since = shownUpTo();
	const unseen = fresh.filter((n) => n.id > since && !n.read).reverse();
	if (!unseen.length) return;
	setShownUpTo(Math.max(...unseen.map((n) => n.id)));
	const desktop =
		notifications.desktop &&
		document.visibilityState === 'hidden' &&
		typeof Notification !== 'undefined' &&
		Notification.permission === 'granted';
	for (const n of unseen.slice(-5)) {
		if (desktop) {
			const shown = new Notification(notificationTitle(n), {
				body: n.project,
				tag: `losscape-${n.id}`
			});
			shown.onclick = () => {
				window.focus();
				open(n);
			};
		} else {
			const options = {
				description: n.project,
				action: { label: 'Open', onClick: () => open(n) }
			};
			if (n.kind === 'failed' || n.kind === 'crashed') {
				toast.error(notificationTitle(n), options);
			} else if (n.kind === 'started') toast.info(notificationTitle(n), options);
			else toast.success(notificationTitle(n), options);
		}
	}
}

let inflight: Promise<void> | null = null;

export function refresh(): Promise<void> {
	inflight ??= (async () => {
		try {
			const first = !notifications.loaded;
			const found = await apiJson<{ unread: number; items: RunNotification[] }>(
				'/me/notifications?limit=30'
			);
			// What was there before this page: not announced again.
			if (first) {
				const newest = found.items[0]?.id ?? 0;
				if (newest > shownUpTo()) setShownUpTo(newest);
			} else {
				show(found.items);
			}
			notifications.items = found.items;
			notifications.unread = found.unread;
			notifications.loaded = true;
		} catch {
			// Asked again next time (ConnectionBanner says when the server is unreachable).
		} finally {
			inflight = null;
		}
	})();
	return inflight;
}

/** Polls while signed in: call from a component; stops with it. */
export function watchNotifications() {
	$effect(() => {
		void refresh();
		const timer = setInterval(() => void refresh(), EVERY_MS);
		const visible = () => document.visibilityState === 'visible' && void refresh();
		document.addEventListener('visibilitychange', visible);
		return () => {
			clearInterval(timer);
			document.removeEventListener('visibilitychange', visible);
		};
	});
}
