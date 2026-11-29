<!-- The sidebar's edge: drag to resize it, double-click for its default width, click to expand
     it when collapsed. With the keyboard: arrows resize, Enter collapses or expands. -->
<script lang="ts">
	import { useSidebar } from '#lib/components/ui/sidebar/context.svelte.js';
	import {
		clampWidth,
		DEFAULT_WIDTH,
		MAX_WIDTH,
		MIN_WIDTH,
		saveWidth,
		sidebarWidth
	} from '#lib/sidebar-width.svelte.js';

	const sidebar = useSidebar();
	/**
	 * A press follows the pointer through the window's events: the sidebar resizes under the
	 * pointer, and the browser would drop a pointer capture on the way. A press that barely
	 * moves is a click: it expands a collapsed sidebar (the header's button collapses it).
	 */
	function onpointerdown(event: PointerEvent) {
		if (event.button !== 0) return;
		event.preventDefault();
		const start = { x: event.clientX, px: sidebarWidth.px };
		let moved = false;
		const move = (e: PointerEvent) => {
			if (sidebar.state === 'collapsed') return;
			const dx = e.clientX - start.x;
			if (!moved && Math.abs(dx) < 3) return;
			moved = true;
			sidebarWidth.resizing = true;
			sidebarWidth.px = clampWidth(start.px + dx);
		};
		const end = () => {
			window.removeEventListener('pointermove', move);
			window.removeEventListener('pointerup', end);
			window.removeEventListener('pointercancel', end);
			document.body.style.cursor = '';
			if (moved) {
				sidebarWidth.resizing = false;
				saveWidth();
			} else if (sidebar.state === 'collapsed') {
				sidebar.toggle();
			}
		};
		window.addEventListener('pointermove', move);
		window.addEventListener('pointerup', end);
		window.addEventListener('pointercancel', end);
		// The resize cursor stays while dragging, wherever the pointer goes.
		if (sidebar.state === 'expanded') document.body.style.cursor = 'col-resize';
	}

	function reset() {
		sidebarWidth.px = DEFAULT_WIDTH;
		saveWidth();
	}

	function onkeydown(event: KeyboardEvent) {
		const step = event.shiftKey ? 64 : 16;
		const by: Record<string, number> = { ArrowLeft: -step, ArrowRight: step };
		if (event.key in by && sidebar.state === 'expanded') {
			event.preventDefault();
			sidebarWidth.px = clampWidth(sidebarWidth.px + by[event.key]);
			saveWidth();
		} else if (event.key === 'Home' || event.key === 'End') {
			event.preventDefault();
			sidebarWidth.px = event.key === 'Home' ? MIN_WIDTH : MAX_WIDTH;
			saveWidth();
		} else if (event.key === 'Enter' || event.key === ' ') {
			event.preventDefault();
			sidebar.toggle();
		}
	}
</script>

<!-- A focusable separator with a value is ARIA's window splitter: interactive, as it should be. -->
<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
<div
	role="separator"
	aria-orientation="vertical"
	aria-label="Sidebar width: drag to resize"
	aria-valuemin={MIN_WIDTH}
	aria-valuemax={MAX_WIDTH}
	aria-valuenow={sidebarWidth.px}
	tabindex="0"
	title={sidebar.state === 'collapsed'
		? 'Expand the sidebar'
		: 'Drag to resize, double-click for the default width'}
	data-resizing={sidebarWidth.resizing || undefined}
	class="absolute inset-y-0 -right-2 z-20 hidden w-4 touch-none outline-none select-none after:absolute after:inset-y-0 after:left-1/2 after:w-[2px] after:-translate-x-1/2 after:transition-colors hover:after:bg-sidebar-border focus-visible:after:bg-ring data-resizing:after:bg-ring sm:block {sidebar.state ===
	'collapsed'
		? 'cursor-e-resize'
		: 'cursor-col-resize'}"
	{onpointerdown}
	ondblclick={reset}
	{onkeydown}
></div>
