# Search and shortcuts

## The command palette

Press **Ctrl K** (**⌘ K** on a Mac), or click **Search** at the top of any page. Type, then pick
a result with the arrow keys and **Enter**; **Esc** closes it.

It finds:

- **Projects** you're a member of, by part of their name.
- **Runs** of those projects, by part of their name, an alias (`champion`), the start of their id
  (at least 4 characters, as shown on the run's page), or an exact tag (`baseline`). The exact
  name comes first, then names and aliases that start with what you typed, then names containing
  it, newest first. Archived runs come last.
- **Pages** of the app: Projects, Account settings, API keys, Appearance, Administration (for the
  administrator), Docs, About, and, inside a project, its parts.
- **These docs**, section by section: every word you type must start a word of the section.

Nobody finds runs of projects they aren't a member of. In the docs, signed out, it searches the
docs only.

## Links

The views you'd want to share keep their state in their address: a project's runs with their
filter, sort, columns, grouping and selection; a comparison and its runs; a run's tab, its charts
and their zoom, and the checkpoint open. Copy the address to share what you see; whoever opens
it needs access to the project.
