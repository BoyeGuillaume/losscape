# Comparing runs

A project's **Compare** tab puts runs side by side: their main metrics, their configs key by
key, and their charts. It compares two runs or more, up to 40.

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

**System**, below them and closed until opened, charts the runs' CPU, memory, disk, network and
GPU use against each run's time since its start, with settings of its own. Each run's GPUs are
one line, their mean, with their spread as a band.
