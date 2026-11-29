// The sidebar's width, as dragged (SidebarResizer.svelte): remembered by this browser, since it
// depends on the screen more than on the person.

const KEY = 'losscape.sidebar-width';
export const DEFAULT_WIDTH = 256;
export const MIN_WIDTH = 200;
export const MAX_WIDTH = 480;

export const clampWidth = (px: number) => Math.round(Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, px)));

function saved(): number {
	try {
		const px = Number(localStorage.getItem(KEY));
		return px ? clampWidth(px) : DEFAULT_WIDTH;
	} catch {
		return DEFAULT_WIDTH;
	}
}

export const sidebarWidth = $state({ px: saved(), resizing: false });

export function saveWidth() {
	try {
		if (sidebarWidth.px === DEFAULT_WIDTH) localStorage.removeItem(KEY);
		else localStorage.setItem(KEY, String(sidebarWidth.px));
	} catch {
		// Back to the default width next time.
	}
}
