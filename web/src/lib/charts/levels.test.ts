import { describe, expect, it } from 'vitest';

import { sharedLevels } from './levels.js';
import { levelFor } from './tiles.svelte.js';

describe('every line of a chart is averaged the same way', () => {
	it('along steps: one level, whatever each run’s length', () => {
		const levels = sharedLevels(
			[
				{ id: 'long', window: [0, 100_000] },
				{ id: 'short', window: [0, 10_000] }
			],
			600,
			false,
			null
		);
		expect(levels.get('short')).toBe(levels.get('long'));
		expect(levels.get('long')).toBe(levelFor(100_001, 600));
		// What each would have had on its own: the short run 8 times finer.
		expect(levelFor(10_001, 600)).toBe(levelFor(100_001, 600) - 3);
	});

	it('zoomed along steps: from the view, also for a run ending inside it', () => {
		const levels = sharedLevels(
			[
				{ id: 'a', window: [40_000, 60_000] },
				{ id: 'b', window: [40_000, 45_000] }
			],
			600,
			false,
			[40_000, 60_000]
		);
		expect(levels.get('a')).toBe(levels.get('b'));
		expect(levels.get('a')).toBe(levelFor(20_001, 600));
	});

	it('along time: as many buckets per pixel for runs logging at different paces', () => {
		// Same hour on the axis; one logs 10 times as many steps.
		const levels = sharedLevels(
			[
				{ id: 'fast', window: [0, 100_000], x: [0, 3600] },
				{ id: 'slow', window: [0, 10_000], x: [0, 3600] },
				// Half the time, half the steps of the fast one: same pace as it.
				{ id: 'half', window: [0, 50_000], x: [0, 1800] }
			],
			600,
			true,
			null
		);
		expect(levels.get('half')).toBe(levels.get('fast'));
		expect(levels.get('slow')).toBe(levels.get('fast')! - 3);
	});
});
