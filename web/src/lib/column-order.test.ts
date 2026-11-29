import { describe, expect, it } from 'vitest';

import { moveIn, neighbour, ordered } from './column-order.svelte.js';

describe('column order', () => {
	it('moves a column next to another', () => {
		expect(moveIn(['a', 'b', 'c', 'd'], 'd', 'a', false)).toEqual(['d', 'a', 'b', 'c']);
		expect(moveIn(['a', 'b', 'c', 'd'], 'a', 'c', true)).toEqual(['b', 'c', 'a', 'd']);
		expect(moveIn(['a', 'b'], 'a', 'a', true)).toEqual(['a', 'b']);
		expect(moveIn(['a', 'b'], 'a', 'zz', true)).toEqual(['a', 'b']);
	});

	it('keeps a chosen order, new columns after', () => {
		expect(ordered(['a', 'b', 'c'], ['c', 'a'])).toEqual(['c', 'a', 'b']);
		expect(ordered(['a', 'b'], ['gone', 'b'])).toEqual(['b', 'a']);
		expect(ordered(['a', 'b'], null)).toEqual(['a', 'b']);
	});

	it('finds neighbours on the same side', () => {
		const pinned = new Set(['p1', 'p2']);
		const same = (x: string, y: string) => pinned.has(x) === pinned.has(y);
		const list = ['p1', 'p2', 'a', 'b'];
		expect(neighbour(list, 'a', -1, same)).toBe(null);
		expect(neighbour(list, 'a', 1, same)).toBe('b');
		expect(neighbour(list, 'p2', -1, same)).toBe('p1');
	});
});
