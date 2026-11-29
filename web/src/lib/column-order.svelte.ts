// Reordering a table's columns: by dragging a header onto another (a line shows where it
// lands), or Move left / Move right for the keyboard. The same for every table.

/** `list` with `id` moved next to `target`: after it, or before. */
export function moveIn(list: string[], id: string, target: string, after: boolean): string[] {
	const rest = list.filter((c) => c !== id);
	const at = rest.indexOf(target);
	if (at < 0 || id === target) return list;
	rest.splice(after ? at + 1 : at, 0, id);
	return rest;
}

/** `ids` in the order of `order` (those it names, first), the others after, as they were. */
export function ordered(ids: string[], order: string[] | null): string[] {
	if (!order?.length) return ids;
	const placed = order.filter((id) => ids.includes(id));
	return [...placed, ...ids.filter((id) => !placed.includes(id))];
}

/** Drag-and-drop between a table's headers. */
export class ColumnDrag {
	dragging = $state<string | null>(null);
	dropAt = $state<{ id: string; after: boolean } | null>(null);

	constructor(
		private onMove: (id: string, target: string, after: boolean) => void,
		/** Whether `a` may go next to `b` (pinned columns stay among themselves). */
		private together: (a: string, b: string) => boolean = () => true
	) {}

	start(event: DragEvent, id: string) {
		if (!event.dataTransfer) return;
		this.dragging = id;
		event.dataTransfer.effectAllowed = 'move';
		event.dataTransfer.setData('text/plain', id);
	}

	over(event: DragEvent, id: string) {
		const from = this.dragging;
		if (!from || from === id || !this.together(from, id)) return;
		event.preventDefault();
		if (event.dataTransfer) event.dataTransfer.dropEffect = 'move';
		const box = (event.currentTarget as HTMLElement).getBoundingClientRect();
		this.dropAt = { id, after: event.clientX > box.left + box.width / 2 };
	}

	leave(id: string) {
		if (this.dropAt?.id === id) this.dropAt = null;
	}

	drop(event: DragEvent) {
		event.preventDefault();
		if (this.dragging && this.dropAt) {
			this.onMove(this.dragging, this.dropAt.id, this.dropAt.after);
		}
		this.end();
	}

	end() {
		this.dragging = null;
		this.dropAt = null;
	}

	/** A header's look while dragging: faded when moved, a line on the side it would land. */
	classes(id: string): string {
		if (this.dragging === id) return 'opacity-40';
		if (this.dropAt?.id !== id) return '';
		return this.dropAt.after
			? 'shadow-[inset_-2px_0_0_var(--primary)]'
			: 'shadow-[inset_2px_0_0_var(--primary)]';
	}

	/** The headers' event handlers, to spread on each. */
	handlers(id: string) {
		return {
			draggable: 'true' as const,
			ondragstart: (e: DragEvent) => this.start(e, id),
			ondragover: (e: DragEvent) => this.over(e, id),
			ondragleave: () => this.leave(id),
			ondrop: (e: DragEvent) => this.drop(e),
			ondragend: () => this.end()
		};
	}
}

/** The column `by` places from `id` in `list`, among those `together` with it; null at an end. */
export function neighbour(
	list: string[],
	id: string,
	by: -1 | 1,
	together: (a: string, b: string) => boolean = () => true
): string | null {
	const side = list.filter((c) => together(c, id));
	return side[side.indexOf(id) + by] ?? null;
}
