# Comparing runs

A project's **Compare** tab puts runs side by side: their main metrics, their configs key by
key, and their charts. It compares two runs or more, up to 40.

Under the picked runs, three views of them:

- **Side by side** (the first): their [metrics](#metrics), [config](#config) and
  [charts](#charts).
- **Effects**: which settings a metric goes with. See [Effects](#effects).
- **System**: their CPU, memory, disk, network and GPU use. See [System](#system).

The view is in the page's address, like the rest of it: a link opens the same one.

## Picking runs

Compare shows the runs picked in the project, the same selection as the Runs tab. To pick them:

- Tick them in the [runs table](runs.md#picking-runs), then **Compare**.
- **Add to compare** on a run's page.
- On the Overview board, **Compare these N**, for the runs it shows.
- On the Compare tab itself, with a filter.

The filter box at the top takes the [runs table's syntax](runs.md#filtering), suggestions
included:

```text
config.model.name = "emb1" and tag:candidate
```

Below it, how many runs match, then:

- **Add** adds the matching runs to the picked ones.
- **Replace** picks exactly the matching runs.
- **Remove** takes the matching runs out.

The picked runs are listed below, each in the color of its line on the charts. The cross
removes one; **Clear** removes them all. With more than 40 picked, the first 40 are compared
and the others are faded. Archived runs are left out.

The selection stays in this browser. The page's address names the runs too: copy it to show
someone the same comparison.

## The reference

The first run picked is the **reference**: the others are measured against it. The flag on
another run makes it the reference instead.

## Metrics

A table of one row per run, the reference first, and one column per metric. It shows the
metrics marked important; if none is, the six numeric metrics most of the runs have. Hidden metrics are
left out. Mark metrics important on the Metrics tab to choose them (see
[Charts and metrics](charts.md#the-metrics-tab)).

Each value is the run's summary, in the metric's unit. Below it, the difference to the
reference. For metrics where higher or lower is better, ★ marks the best value, and the
difference is green when better than the reference, red when worse. Click a metric's name for
its page.

To reorder the columns, drag a metric's header onto another, or use the arrows that show beside
its name on hover (‹ and ›, reachable with the keyboard). The order is part of the page's
address: a shared link shows it too.

## Config

Every config key of the compared runs, nested keys joined by dots (`optimizer.lr`), with each
run's value next to the reference's. Values that differ from the reference are highlighted in
amber; a run that doesn't set a key shows `—`.

- **Different** lists only the keys that aren't the same in every run (the default), **All**
  every key. Each shows how many there are.
- **Find a key** narrows the list.

## Charts

The compared runs' metrics, each run in its color, with the same tools as anywhere else:
smoothing, x-axis, log scale, zoom, export. See [Charts and metrics](charts.md#charts). Charts
of running runs follow them live.

## Effects

Which settings a metric goes with, among those that differ between the compared runs: what
made the better runs better, in a sweep say. Pick the metric at the top right (important ones
first, marked ★).

A line says what's looked at: how many runs have the metric, how many settings differ, how
many combinations of them were tried, and how many more than once. Then the settings,
strongest first, a row each:

- **How closely the metric follows it**, from 0 to 1: strong (0.7 and up), moderate (0.4 and
  up) or weak; **few runs** when it was tried in fewer than four combinations, too few to
  tell. For numbers, it's a rank correlation: whether the metric rises (or falls) with the
  value, in a straight line or not. When the metric doesn't go one way (a learning rate, best
  in the middle), and some values were run more than once, it's also how far apart the values'
  results are against the spread of runs at one value: the score is the higher of the two,
  and the row says where it's best instead of which way it goes (where it's lowest and
  highest, without a better direction set for the metric). For other values (an optimizer's name, say), it's how far
  apart their results are against all the spread.
- **The setting**. Settings always changed together (a learning rate and its warmup, say) are
  one row, marked **together**: nothing in these runs can tell their effects apart.
- **What it does**: for numbers, which way the metric goes as the value rises (green when
  that's better, red when worse, once the metric's
  [better direction](charts.md#metric-settings) is set), and the metric's mean at the lowest and
  highest value; for others, the mean at each value, the best in bold.
- **How many runs** that's from.

Runs that differ only by their seed (a config key named `seed`, or ending in `.seed`, `_seed`,
`-seed` or `/seed`) are repeats of one combination: they count once, as their mean, so the
noise between seeds isn't taken for an effect.

Click a row to plot the metric against that setting below, a dot per run (click one to open
it), with a line through the mean at each value.

It shows what goes together, not what causes what: when other settings changed at the same
time, one of them may be the cause.

### All at once

The settings that go most with the metric (up to seven, strongest first), side by side, and
the metric last: an axis each, a line per run, the stronger its color the better the run.
Runs without a setting skip its axis.

- Drag along an axis to keep the runs in that range: the others fade. Ranges on several axes
  keep the runs in all of them. Click an axis to let its range go, or **Show all**.
- **Compare only these** narrows the picked runs to the ones kept.
- Hover a line to see its run and value; click it to open the run.

## System

The compared runs' CPU, memory, disk, network and GPU use, against each run's time since its
start, with chart settings of their own. Each run's GPUs are one line, their mean, with their
spread as a band.
