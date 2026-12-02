import { afterEach, describe, expect, it, vi } from 'vitest';

import { schedule } from './scheduler.js';

describe('charts drawn a few at a time', () => {
	afterEach(() => vi.useRealTimers());

	it('draws the most wanted first, each chart once with what it asked last', async () => {
		vi.useFakeTimers();
		const drawn: string[] = [];
		const ask = (name: string, priority: number) =>
			schedule(
				name,
				() => drawn.push(name),
				() => priority
			);
		ask('far', 1e6);
		ask('middle', 0);
		ask('near', 300);
		schedule(
			'near',
			() => drawn.push('near again'),
			() => 300
		);
		await vi.runAllTimersAsync();
		expect(drawn).toEqual(['middle', 'near again', 'far']);
	});

	it('leaves what goes over the budget for the next frames', async () => {
		vi.useFakeTimers();
		let clock = 0;
		const now = vi.spyOn(performance, 'now').mockImplementation(() => clock);
		const frames: number[] = [];
		let frame = 0;
		// Each takes 5 ms: about two fit in a frame's budget (8 ms).
		for (let i = 0; i < 6; i++) {
			schedule(
				`chart${i}`,
				() => {
					frames.push(frame);
					clock += 5;
				},
				() => i
			);
		}
		while (frames.length < 6 && frame < 10) {
			await vi.advanceTimersToNextTimerAsync();
			frame++;
		}
		now.mockRestore();
		expect(frames).toEqual([0, 0, 1, 1, 2, 2]);
	});
});
