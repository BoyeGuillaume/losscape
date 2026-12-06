/** Page details the shell shows (breadcrumb), set by the page that knows them. */
export const nav = $state({
	runName: null as string | null,
	/** The run list's query (filter, sort, …) per project, for links back to it. */
	runsQuery: {} as Record<string, string>
});
