// Lines of heavy charts (many runs, long ones), made off the page: see lines-cache.svelte.ts.

import { collect, type Collected, type CollectOptions, type RunInput } from './lines.js';

export type LinesJob = { key: string; runs: RunInput[]; options: CollectOptions };
export type LinesResult = { key: string; collected: Collected };

self.onmessage = (event: MessageEvent<{ jobs: LinesJob[] }>) => {
	const results: LinesResult[] = event.data.jobs.map((job) => ({
		key: job.key,
		collected: collect(job.runs, job.options)
	}));
	self.postMessage({ results });
};
