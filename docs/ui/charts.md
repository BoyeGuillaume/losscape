# Charts and metrics

Every metric a run logs with `run.log()` gets a chart: on a run's page, under a project's runs
table, on the Overview and Compare tabs. How metrics are logged is in
[Logging](../sdk/logging.md). This page is about reading them, and about the project's
**Metrics** tab, where you decide how each one shows.

## Charts

Charts are grouped by the first part of the metric's name: `train/loss` and `train/lr` under
**train**, `val/acc` under **val**. Metrics marked important come first, in a section of their
own, and hidden ones aren't charted. Click a section's name to fold it.

Each chart shows its metric's display name (hover it for the full name and description), and
the latest value. The name links to the metric's page on the Metrics tab. A computed metric is
marked **ƒ**.

Hover a chart to read the values at that step, in every line: the other charts mark the same
step. Lines are drawn from points downsampled to the chart's width; where several steps fall
together, the **range band** shows their lowest and highest values. Every line of a chart is
averaged the same way, whatever its run's length: on a step axis, each point stands for the
same number of steps in every run; on a time axis, each run has as many points per pixel as the
others. A short run doesn't look noisier than a long one just for being short. Zooming in
brings back the detail.

### The bar above the charts

These apply to every chart of the page:

- **Metrics (regex)**: only the charts whose name matches. A regular expression, or plain text
  if it isn't one: `loss`, `^val/`, `acc|f1`.
- **X**: what the x-axis is. **Step** (the default), **Wall time** (the clock), **Relative time**
  (since the run started), or any other metric, to plot one against the other at the steps both
  were logged.
- **Smoothing**: an exponential moving average, from 0 (off) to 0.99. It looks the same at
  every zoom level. The unsmoothed line stays, faded, behind.
- **Log y**: a logarithmic y-axis.
- **Range band**: on or off.
- **Best so far**: a line of the best value up to each step, for metrics where higher or lower
  is better (see [direction](#metric-settings)). Only offered when a metric has a direction.
- **Groups**, when lines are groups of runs: their band is mean ± standard deviation, or min to
  max.
- **Reset zoom**, once zoomed.

On the Runs tab and a run's page, they're kept in the page's address, with the zoom, so a link
opens the same view.

### A chart's own tools

Hover a chart for its tools, at its top right:

- **log**: log scale for this chart only. It's off for metrics with negative values; a chart
  on a log scale says how many points at 0 it can't show.
- **Ignore outliers** (scissors): fits the y-range to the middle 98% of values, so one spike
  doesn't flatten the curve.
- **Box zoom**: dragging zooms on both axes.
- **Back to the previous zoom**, and **Reset zoom**.
- **Full screen**: the chart alone, as large as the window.
- **Save this chart**: see [Exporting a chart](#exporting-a-chart).
- **Chart settings** (the sliders): **X axis**, **Smoothing** and **Range band** for this chart
  only. A dot on the button means this chart has its own. **Use the page's settings** drops
  them. On a run's page, editors also find **Rename in this run…** here.

The log scale, outliers and box zoom last while the chart is on screen. The page's settings, its
zoom and each chart's own are kept in the address, wherever there are charts (`sys.` for the
System charts'): a link opens them the same.

### Zooming

Drag across a chart to zoom on that range of steps; every chart of the page zooms with it (a
chart with its own x-axis zooms on its own). Hold Shift while dragging, or turn on box zoom, to
zoom on the values too. Double-click a chart to zoom out.

### Checkpoints on charts

On a run's page, the steps where it saved a checkpoint are dashed lines on its charts, when the
x-axis is the step and 100 or fewer are in view: zoom in to see more. Hover one for when it was
saved, its files and size; click it to open it on the Checkpoints tab. Turn them off in
[Appearance](projects.md#appearance). Checkpoints themselves are in
[Checkpoints](../sdk/checkpoints.md).

### Groups of runs

When the runs table is grouped (see [Groups](runs.md#groups)), each line is a group: the mean
of its runs at each step, with their spread as a band. **Groups** in the bar above chooses the
band: mean ± standard deviation, or min to max across the runs.

### Families

A family is metrics charted together, like those of a model's layers. The **Families** section
of the Metrics tab lists the project's; **+ Family** makes one, and clicking one opens its page,
where it's set up:

- **Name**: its charts' title (or its display name, below), and its page.
- **Its metrics**, either:
  - **by a pattern**: their name, with the part that varies written `{name}`:
    `layers/{i}/grad_norm`, `loss/{task}`. Metrics logged later that match it join it.
  - **picked one by one**: added by name, put in order, each with a label of its own for the
    charts (`classif.` for `loss/cls`). **Pick them one by one instead** turns a pattern's
    metrics into such a list, to add or drop some.

  Either way, the eye next to a metric hides it from the family's charts and column (it stays
  in the family, and has its own chart).
- **Unit of** what varies: `16` in `val/pck-16` as `16 px`, in the charts' labels and axes. The
  unit of the values is in the settings.
- **Charted, on run pages**: how (below). Its page shows it the same way.
- **Settings**, as for any metric: display name, description, which way is better, summary,
  unit, range. Its metrics take them, unless they set their own. The ★ marks it important:
  its charts come first, and it's a default column. **Hidden** leaves its metrics out of charts.

The bin next to a family in the list (or **Delete the family** on its page) deletes it, with an
undo: its metrics stay, each with its own chart. A built-in one can't be: changed, it can go
back to the built-in definition.

Under the list, **Found in the metric names** offers the families the names suggest: metrics
differing only by a number, wherever it is (at least three); **Create** makes one. A metric can
be in several families: it's in the charts of each.

For each family, pick any of these:

- **Lines**: its metrics share one chart, named by its pattern (`val/pck-{k}`), in place of a
  chart each. With one run, each metric is a line of its own; with several, each run is a line:
  the mean of its metrics, with their spread as a band (**Groups** chooses which spread).
- **Heatmap**: a row per metric, its steps across, its value as a colour, for one run (a menu
  picks which; a group shows its runs' mean). How per-layer metrics read over a training. The
  colours span the 2nd to the 98th percentile of the values, on a logarithmic scale when they
  span orders of magnitude. Hover for a value; drag to zoom, double-click to zoom out.
- **Small multiples**: a small chart per metric, every run in each, sharing the page's zoom and
  cursor. A family of more than 12 shows its first 12, the others on asking.
- **Against**: each run's value against the part that varies, one line per run, in a
  **Families** section above the other charts. Its menu picks which value: the **last**, the
  **best** (for metrics where lower or higher is better), or **at a step**, chosen with a slider
  or wherever the pointer is on another chart. Numbers that grow by multiples (4, 8, 16, 32) go
  on a logarithmic axis; **Log** switches it.

None of them: not together. On every chart of a family, its title links to its page, which
charts it the same way for the latest runs.

A family can also be a column of the run tables (**Columns**, **Families**): each run's values
as small bars, on one scale for the column, sorted by their mean. In place of a column each, it
is one of the default columns.

A machine's GPUs are families already: `system/gpu{i}/util`, `memory_usage`, `memory`, `power`
and `temp` are each in one chart, a line per GPU. Their pages change that; **Use the built-in
definition** goes back.

## Exporting a chart

**Save this chart** (the download button) saves:

- **Image (PNG)**.
- **Vector image (SVG)**: sharp at any size, and editable in a vector editor.
- **Data as shown (CSV)**: the downsampled points in view, as drawn. Columns: `series`, the
  x-axis (`step`, `time_utc`, `relative_seconds`, or the metric's name), `value`, plus
  `unsmoothed` when smoothed and `band_low`, `band_high` when the band is on.
- **Every logged point (CSV)**: every step of these runs, as logged. Columns: `run`, `run_id`,
  `metric`, `step`, `time_utc`, `value`.

Every logged point isn't offered for a computed metric, for one renamed with a factor (the
logged values aren't the ones shown), or for more than 500 runs at once.

## The Metrics tab

Lists the project's metrics, logged and computed, grouped by the first part of their name. The
buttons above show **All**, or only the **Important**, **Computed** or **Hidden** ones; **Find a
metric** searches them.

On each row:

- The star marks it **important**: charted first, a default column of the runs table, shown as
  a figure on a run's page, on the Overview board and in Compare.
- The eye **hides** it: left out of charts and default columns. It can still be filtered on,
  and added as a column.
- The trash removes a computed metric, or settings for a metric nothing has logged. Logged data
  is never changed.

Click a metric for its page. Click a group's name (`val/`) for settings that apply to every
metric in it. Changes are saved as you make them ("Saved" shows at the top). Anyone in the
project sees the Metrics tab; only editors and owners change it.

## A metric's page

The top has the star (important), the metric's name, and **Shown** or **Hidden**. Below:

- **Definition**, for a computed metric: see [Computed metrics](#computed-metrics).
- **Preview**: the five latest runs that have it, charted with the settings as they are.
- **Settings**: see below.
- **Runs**: how many have it, and the renames made to it, each with **Undo**.
- **Reset**: **Clear its settings**, so that it follows its group and the defaults again.

### Metric settings

Every setting has **Auto**: the metric then takes its group's setting (`val/*`), or the
default, shown in brackets. A metric's own setting wins over its group's.

- **Display name**: shown instead of the name, on charts and in tables.
- **Description**: shown when hovering its chart.
- **Better**: **↑ Higher** or **↓ Lower** is better. It sets the order of a first click on its
  column, bolds the best value in tables, stars it in Compare, and enables **Best so far**.
  Metrics have no direction until you give them one.
- **Summary**: the value a run shows in tables, **Last** logged, or **Best** (needs a
  direction).
- **Unit**: see [Units](#units).
- **Range**: fixes the y-axis, `0` to `1` say. Leave an end empty to keep it open.

### Units

A unit is a kind, then how the values were logged, so that the chart can show them in the
right unit whatever their size:

| Kind | Logged as |
|---|---|
| Number | plain (0.123), or compact (12.3k) |
| Percent | 0–1, or 0–100 |
| Bytes | B, KiB, MiB, GiB |
| Bytes/s | B/s, KiB/s, MiB/s, GiB/s |
| Bits/s | bit/s, kbit/s, Mbit/s |
| Flops | Flops |
| Power | W, mW, kW |
| Time | ms, s, min, h |
| Custom | a suffix of your own: `px`, `tok/s` |

A memory metric logged in MiB is set as Bytes, logged as MiB: it then reads `512 MiB` or
`1.5 GiB`, as fits. **other ×** takes any factor: the logged values times it are in the unit
(`1000` for values logged in thousands). Custom units and power choose their prefixes (none; k,
M, G; or µ to G). **Precision** fixes the decimals; Auto picks them.

System metrics (`system/...`) and model sizes come with their units already.

## Computed metrics

A computed metric is a formula over logged metrics, worked out step by step in the browser:
`val/f1` from `val/p` and `val/r`, accuracy in percent, the ratio of two losses. Nothing is
stored or logged; it shows on charts and in tables like any other metric.

To make one, **Computed metric** on the Metrics tab (editors). Its page opens: give it a
**Name** (a plain name, without `*` or `{`), and a **Formula**:

```text
2 * [val/p] * [val/r] / ([val/p] + [val/r])
```

It's saved as soon as it reads as a formula. As you type, it suggests metric names and
functions; a mistake shows below once you pause. A name that isn't logged in the project yet
is pointed out.

| Write | For |
|---|---|
| `[val/loss]` | a metric's value at each step: its name in brackets |
| `+ - * /`, `^` | arithmetic, and powers, with parentheses |
| `2.5`, `1e-3`, `pi`, `e` | numbers and constants |
| `min(...)`, `max(...)`, `hypot(...)` | of any number of values |
| `abs`, `sign`, `round`, `floor`, `ceil`, `trunc` | rounding and signs |
| `clamp(x, lo, hi)` | x kept between lo and hi |
| `pow(x, y)`, `sqrt`, `cbrt`, `exp`, `expm1` | powers and roots |
| `log`, `log2`, `log10`, `log1p` | logarithms (`log` is natural) |
| `sin`, `cos`, `tan`, `asin`, `acos`, `atan`, `atan2(y, x)` | trigonometry, in radians |
| `sinh`, `cosh`, `tanh` | hyperbolic functions |
| `lowest([m])`, `highest([m])`, `mean([m])`, `median([m])` | a metric over the whole run |

- A step has a value when every metric the formula reads step by step was logged at it.
- A metric logged once, like `model/params`, counts at every step.
- `[loss] / highest([loss])` compares each step with the whole run.
- Mean and median show on charts; tables leave them empty. Lowest and highest work in both.
- A result that isn't a finite number (a division by zero) is left out.

The **?** next to **Formula** lists all of it. **Delete** removes the computed metric. Its name
can be changed freely: nothing logged goes by it.

## Renaming metrics

A run can show a logged metric under another name: `pck-8` as `pck-8px`, or `acc` as `val/acc`
to line it up with other runs. Charts, tables and filters then use the new name; the logged
data keeps its own. A **Times** factor rescales it too: `0.01` for a percent logged as 0–100,
shown as 0–1.

- **In one run**: on its page, a chart's settings menu, **Rename in this run…**. The run's
  Environment tab lists its renames, to edit or undo.
- **In many runs**: on the metric's page, **Rename in runs…**: in the picked runs, every run
  that logged it, or the runs matching a filter (same syntax as the
  [runs table](runs.md#filtering)). **Undo in N runs** puts the logged name back.

Renaming is for editors. To change how a metric shows everywhere, without renaming it, give it
a display name in its [settings](#metric-settings) instead.

## The Overview board's charts

The project's [Overview](projects.md#the-overview-board) has charts of its own:

- **Progress over time**: one dot per matching run, by when it started, for each important
  metric, with a line of the best so far. Click a dot to open its run.
- **Explore**: each important metric against a config value or another metric, one dot per
  run. Numbers spread over orders of magnitude get a log scale.
- **Trajectory** (in Explore): the path of each charted run through two metrics as it trains,
  from ○ its start to ● where it has got to.
- **Training curves**: the important metrics of the first runs, as on the Runs tab. Important
  system metrics are among them, against each run's time since its start; a GPU measure marked
  important on any GPU brings its chart of all of them.

**Default**, **Last** and **Best** choose which value of each run is plotted: its summary as
set on the metric's page, its last value, or its best.
