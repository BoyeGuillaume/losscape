# What's new

What changed in each version, for people using a server. Upgrading is in
[Upgrades and backups](../server/backups.md).

## 0.6.0

### Families, defined like any metric

A family is a group of metrics charted together: a metric per layer, per head, per threshold.
It used to be found on its own from the names; it's now made, like a computed metric, and has a
page of its own. See [Families](../ui/charts.md#families).

- **+ Family** in the Metrics tab, or **Create** on one of those **Found in the metric names**
  (metrics differing only by a number, wherever it is).
- Its metrics are **a pattern** (`layers/{k}/grad_norm`) or **picked one by one**, in an order
  of your choice and each with a label (`classif.` for `loss/cls`).
- **Hide** a metric from the family's charts with its eye: it stays in the family, with a chart
  of its own.
- **Two units**: the values' (in the settings, as for any metric) and the varying part's
  (**Unit of k**: `16 px`).
- **Settings** like any metric: display name, direction, summary, unit, range. Its metrics take
  them unless they set their own. **★ Important**: its charts first, and a default column.
- **Charted** as lines, a **heatmap** (a row per metric, color the value), **small multiples**
  (a chart per metric), or **against** the varying part (last value, best, or at a step; log
  axis). Its page shows it the same way.
- A **column** in the run tables: its metrics as small bars.
- A chart title links to the family's page. The bin in the list deletes a family, with an undo.

### Back goes where you were, links open the same page

- The **←** of a run's or a metric's page goes back to the page before, as it was left
  (filters, zoom, scroll), and says which: a run, the Overview, the run list.
- A run's tabs and Compare's views are steps of the browser's history: its back button goes
  from one to the other.
- More of a page is in its address, so a copied link opens it the same for anyone who can see
  the project: the System charts' settings, the charts' settings on Compare, the Overview and a
  metric's page, the Overview's value modes, the Metrics list's search. See
  [Links and going back](../ui/projects.md#links-and-going-back).

### And

- **Archive** on the Overview, for the runs selected there.

## 0.5

- **Model compute**: the computation graph of a model's forward pass on its Model tab, FLOPs
  per module, Flax, Equinox and other JAX models described like PyTorch ones. Parameters, FLOPs
  and model size as filters and columns.
- **Saved views**, shared by a project's members: of the run list, and boards of the Overview.
- **Charts** don't freeze the page any more on load, selection or scroll, with many runs or very
  long ones; zoomed in between two points, lines follow the curve.
- **An empty project** shows its first steps across the page.
- **Background**: the sign-in screen's contour lines, faint, behind every page (Appearance).
