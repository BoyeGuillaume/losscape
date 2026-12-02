# Runs

A project's **Runs** tab lists its runs in a table, and charts the ones you pick below it. Each
run opens on a page of its own. Runs come from the Python SDK: see
[the quickstart](../getting-started/quickstart.md) for the first one, and
[Logging](../sdk/logging.md) for what a run records.

What you see depends on your role in the project: guests and viewers read, editors also tag,
archive and abort runs. See [roles](projects.md#members-and-roles).

## The runs table

Above the table: how many runs the project has, how many are running, and how many match the
filter. The **Runs** and **Archived** buttons switch between the project's runs and its
archived ones.

### Columns

The first two columns are always there: a checkbox, and the run's name (with its aliases, like
`@best`). The others, by default:

- **State**, **Created** (how long ago), **Runtime** and **Steps** (the last step logged, plus
  one).
- **Checkpoints**, when a run of the project has some: how many, and their size.
- **Tags**.
- Up to six summary values: the metrics marked important on the Metrics tab, then the numeric
  ones most runs have. Hidden metrics are left out. See
  [Charts and metrics](charts.md#metric-settings).

**Columns** adds or removes any of them: run fields (**Group** among them), the described
model's figures (**Model**: Parameters, Trainable parameters, FLOPs, Model size, from
`run.describe_model()`), every config key, and every summary value, with nested keys joined by
dots (`optimizer.lr`). Type in it to find one, by key or by name. **Reset to defaults** goes
back to the default columns.

Hover a column's header for its menu (the three dots): **Sort ascending**, **Sort descending**,
**Pin to the left** (it stays in view as you scroll sideways), **Hide column**, and **Move
left** or **Move right**.

To reorder columns, drag a header onto another: a line shows which side it goes. Pinned columns
move among the pinned ones, the others among the others. The order is part of the page's
address, like the columns themselves: a shared link shows them in the same order.

Metric values show in their unit (see [units](charts.md#units)); hover a cell for the exact
value. When a metric has a direction (higher or lower is better), its best value in the table
is in bold.

### Sorting

Click a column's header to sort by it, and again to reverse. The first click on a metric with a
direction puts the best values first; on text (name, state, group, tags), A to Z; on anything
else, the largest first. Runs missing the value go last either way. By default, the newest runs
come first.

### Filtering

Type in the filter box to show only some runs. It suggests field names, then their values, as
you type (Tab or Enter takes one). A mistake shows below the box, with where it is, and the
table keeps the last valid result meanwhile. The **?** next to it sums up the syntax.

```text
config.lr < 1e-3 and tag:baseline and not state:crashed
```

A condition is a field, an operator and a value:

| Operator | Means |
|---|---|
| `:` | contains, for text; equals, for numbers; for tags and aliases, one of them is the value |
| `=` `!=` | equals, differs |
| `<` `<=` `>` `>=` | numbers only |
| `~` | matches a regular expression |

The fields:

| Field | Is |
|---|---|
| `name` | the run's name |
| `state` | `running`, `finished`, `failed`, `crashed` or `killed` |
| `tag` | one of its tags |
| `alias` | one of its aliases, without the `@` |
| `group` | its group |
| `id` | its id, without dashes |
| `steps` | steps logged |
| `created` | when it started, in your time zone, as `2026-11-12 14:05` |
| `config.<key>` | a config value: `config.optimizer.lr` |
| `summary.<key>` | a summary value: `summary.val/acc` |

Any other name is looked up in the config, then in the summary: `lr < 1e-3` works when the
config has `lr`. A summary holds each metric's last value, so the figures of a model described
with `run.describe_model()` can be filtered on by name: `model/params`, `model/trainable_params`,
`model/flops` and `model/size_bytes` (`model/<name>/params` and so on, for a model given a
name). Suggestions list them with the range of their values among the runs.

- Text comparisons ignore case, and so do regular expressions: `name ~ "^bert"`.
- Values are numbers, `true`, `false`, `null`, words, or "quoted text" (`\"` for a quote
  inside). Compared with a number, a value can be written short: `k` thousands, `M` millions,
  `B` (or `G`) billions, `T` trillions. `model/params > 1.5B` keeps the runs of models over
  1.5 billion parameters; compared with text, `7B` is text (`name:7B`).
- `tag:x` and `tag=x` mean one of the run's tags is `x`; `tag!=x` means none is.
- Dates compare: `created:2026-11-12` is the runs started that day (`created:2026-11` that
  month), `created:2026-11-10..2026-11-18` those started from one day to the other (both
  included), and `created >= 2026-11-01` those since. A time has a space, so it goes in quotes:
  `created < "2026-11-12 14:00"`.
- A run without the field doesn't match, except with `!=`. `config.seed = null` finds the runs
  without it.
- A word alone searches names, groups, tags and aliases: `falcon`.
- Combine with `and`, `or`, `not` and parentheses. Conditions side by side mean `and`:
  `tag:baseline (state:finished or state:running)`.

Summary values are the ones shown: renamed and computed metrics included.

### Live updates

The table refreshes by itself every 10 seconds (30 with more than 5,000 runs), and so do states,
steps and summaries. Charts of running runs follow them as points arrive. If the connection to
the server drops, a banner says so, and the page catches up once it's back.

The filter, sort, columns, grouping and chart settings are kept in the page's address: copy it
to share the same view.

### Saved views

**Views**, at the end of the bar above the table, lists the project's saved views: a name for
the page as it was (filter, sort, columns, grouping, charts), the same for every member. Pick
one to see the runs that way; the button then shows its name.

Editors save the page as it is with **Save as view…** (or **Update or save as…**, on a view):
a view of the same name is replaced. **Delete a view** removes one. A project keeps up to 100.

There's no export of the table itself; each chart saves its data as CSV (see
[Exporting a chart](charts.md#exporting-a-chart)).

## Picking runs

Tick runs to chart them below the table and act on them. Without any ticked, the first five
runs of the table are charted. At most 40 are charted; a colored dot next to a run's name shows
it's on the charts, in that color. The header's checkbox ticks every run shown.

With runs ticked, the bar above the table offers:

- **Compare**, for two runs or more: see [Comparing runs](compare.md).
- **Tags**, **Abort** and **Archive** (**Restore** in the archived view), for editors.
- **Clear selection**.

The picked runs are the same on the Runs, Overview and Compare tabs, and stay picked in this
browser when you come back.

## Tags

Tags label runs: `baseline`, `candidate`. Runs get them from the SDK (`lsc.init(tags=[...])`),
or here: tick runs, then **Tags**. Type to find a tag, or a new name and Enter to add it. Each
tag in the menu is ticked when every picked run has it; click to add it to all of them, or
remove it.

Click a tag in the table to add it to the filter. On a run's page, click it to see the
project's runs with that tag. Tag colors and descriptions are set on the project's
[Tags tab](projects.md#tags).

## Groups

**No grouping** (next to the filter) groups the table's runs by a value: their **Group** (set in
the SDK with `group=`), their **State**, their **Tags** (runs with exactly the same tags), or
any config value. Each group has a header row, which folds and unfolds it, with the number of
runs and the mean of each numeric column (shown as ⌀).

Charts then draw one line per group: the mean of its runs, with their spread as a band
(**Groups**, in the chart settings: mean ± standard deviation, or min to max). The first five
groups are charted, unless you tick runs.

## Aliases

An alias names one run of the project: `@best`, `@prod`. On a run's page, **Add alias**, type
the name, then **Set**. A name has letters, digits, `.`, `_` and `-`, up to 64 characters;
spaces become `-` as you type. An alias belongs to one run at a time: setting it on a run moves
it from the run that had it.

A run opens by its alias too: `/p/<project>/r/@best`. Filters find it with `alias:best`, and
checkpoint links can name a run by it (see [Checkpoints](../sdk/checkpoints.md)). The cross next
to an alias removes it. Setting and removing aliases is for editors.

## States

| State | Means |
|---|---|
| Running | The script is going, and its SDK reports to the server. |
| Finished | It ended normally. |
| Failed | It ended with an error (an uncaught exception, or a non-zero exit code). |
| Killed | It was interrupted: Ctrl-C, or **Abort**. |
| Crashed | It was running, and the server has heard nothing from it for two minutes. |

Crashed is only what the server can tell: a script that was cut off from the server, and gets
back in touch, shows as running again. Runs logged offline, or left behind by a killed process,
are uploaded with `losscape sync` (see [The CLI](../sdk/cli.md)).

## Aborting a run

Editors can stop running runs from the browser: tick them and **Abort**, or **Abort** on the run's
page. The script gets an interrupt within a few seconds, as if you pressed Ctrl-C, and the run
ends as killed. Everything it logged is kept. A script that doesn't stop within a minute is
terminated. Until it ends, the button shows **Aborting…**.

## Archiving and deleting runs

Archive runs to take them out of the project: tick them, then **Archive**, or **Archive** on
the run's page. They move to the **Archived** view, where each shows when it will be deleted.
**Undo**, in the message that follows, brings them back at once; later, tick them in the
archived view and **Restore**.

An archived run is deleted for good, with its metrics, logs and checkpoints, once it has been
archived longer than the project keeps archived runs: 30 days unless its owner changed it (see
[Archived runs](projects.md#archived-runs)). There's no other way to delete a single run.
Deleting the project deletes all of them.

## A run's page

Click a run's name to open it. The top of the page shows its name and state, when it started
and how long it ran. Beside its tabs, a column about the run:

- **Results**: its important metrics.
- **Tags and aliases**. Editors add tags with the tag button and remove one with its cross,
  and add aliases.
- **Run**: when it started and ended (or was last heard from, while it runs), steps, exit
  code, group, checkpoints.
- **Machine**: host, GPUs, Python and SDK versions.
- **Code**: git branch, commit (**changed** when there were uncommitted changes) and
  repository.
- **Notes**, if it has any.

On a narrow screen, that column is under the tabs' content.

At the top right:

- **Add to compare** picks the run for the Compare tab (**In compare** once picked).
- **Mute** stops [notifications](notifications.md) about this run, for you (**Muted** once it
  is).
- **Abort**, while it runs, and **Archive** or **Restore**, for editors.
- The run's id: click to copy it.

### Charts

The run's metrics, each on its own chart, grouped by the first part of their name (`train/`,
`val/`). See [Charts and metrics](charts.md). Editors can rename a metric in this run from a
chart's settings menu: see [Renaming metrics](charts.md#renaming-metrics). If the run has
checkpoints, their steps are marked on the charts: click one to open it on the Checkpoints tab.

### System

CPU, memory, disk, network and GPU use, sampled every 5 seconds while the run is going. They're
charted against time since the start, and have their own chart settings. Each GPU measure is one
chart with a line per GPU (see [Families](charts.md#families)). A run started with
`system_metrics=False` (or `LOSSCAPE_SYSTEM_METRICS=0`) has none.

### Logs

What the script printed, stdout and stderr together, as in a terminal: colors, and lines
rewritten in place. Lines from stderr have a red edge; hover a line for when it was printed.
While the run goes on, the log follows new lines; scroll up to stop, **Follow** to go back.
Progress bars still moving show pinned below the log.

**Search output** finds lines on the server (up to 500): click one to see it in context.
**Download** saves the whole log, as plain text or with its color codes. When nothing was
recorded, the tab says why: capture turned off with `console=False`, or a notebook, for
instance.

### Config

The run's config as a tree (sections fold and unfold), or as YAML. **Search** finds keys, values
and paths (`optimizer.lr`). The download button saves the whole config as a YAML file.

### Model

What the SDK recorded about the run's models, from PyTorch or JAX: parameters (and how many are
trainable), size in memory, data types and devices, an estimate of FLOPs when it was given an
input, and the input and output shapes. With several models, buttons above choose one. Weights
are never uploaded. Then:

- **Flow**: every module in the order it ran, those inside another drawn inside it, with the
  shapes passed between them and each one's FLOPs (or parameters). Identical blocks show once
  (`× 21`). Click a module to show it by share.
- **Modules by share**, in FLOPs or parameters:
  - **Tree**: the modules as rows of boxes, each as wide as its share, what's in it below it.
    Click one to look inside; the path above goes back.
  - **Class**: the same, grouped by class of module (`Linear`, `LlamaAttention`, `RMSNorm`...),
    as a bar and a table. Each class counts what its modules do themselves: the linear layers
    inside an attention block count as `Linear`, and the attention keeps its own matrix products.
    So the classes add up to the whole model.

  Colours follow classes: the classes doing the most get the chart's colours, everywhere.
- **Modules**: the tree as a table, with shapes, parameters and FLOPs (`each`, for repeated
  blocks) and share of the model. Identical blocks show as one (`× 12`): **Every layer** lists
  each. **Find a module** searches the tree.
- **Computation**: the graph of what ran in the forward pass and what fed what, left to right in
  the order it ran. Wires go around what's in their way, into an open module through its left
  side and out through its right. Something feeding many things far away (a rotary embedding
  into every layer) is drawn next to each as a reference, `↳ rotary_emb`: click it to go to it. Innermost modules are boxes, with their output shape and
  FLOPs. The operations between them are nodes of their own: additions (`+`), products (`×`,
  `@` for matrix products), concatenations, softmax, attention... Reshapes and type casts pass
  their input on and aren't shown.
  - Modules start closed or open, as much as stays readable. Click one to open it: what's in it
    is drawn in a box, whose title closes it again. **Open all** opens everything, **Reset**
    goes back.
  - Identical blocks one after another (a transformer's layers) are one node, `× 21`: clicking
    it opens the first and leaves the others as a chain after it; **each of them** shows them
    all.
  - Scroll or drag to move, Ctrl (⌘ on a Mac) + scroll or pinch to zoom. The buttons at the
    bottom left zoom, fit the graph, and make it fullscreen. **Shapes** writes each tensor's
    shape on its edge.

  The graph is recorded when the model is described with an input. Python loops over a sequence
  can make it very long: past 20,000 nodes, only the first are kept.

FLOPs are those of one forward pass for the input the model was described with, a multiply-add
counting 2: a training step costs about three times that. Runs whose model was described by an
older SDK have FLOPs in total only, so only parameters are broken down.

### Checkpoints

The run's checkpoints, newest first, with a chart of a metric marking where each was saved.
Click one to see it: its files, its download link, and the values of the important metrics at
its step. Guests can't see checkpoints; viewers can download them; editors can also mark them
important, delete them, or clean up a run with **Clean up**. How to save them, and what the links
are, is in [Checkpoints](../sdk/checkpoints.md). How long a project keeps them is set in its
[settings](projects.md#checkpoint-retention).

### Environment

All that was recorded about the run:

- **Renamed metrics**, if it has any: logged name, shown name, and factor.
- **Run**: id, created and finished times, exit code, group, aliases and notes.
- **System**: machine, operating system, CPU, memory, GPUs and driver, container.
- **Software**: the command, Python, PyTorch and SDK versions.
- **Code**: git remote, branch, commit, whether there were uncommitted changes, untracked
  files. **Uncommitted diff** shows `git diff HEAD` as it was when the run started.
- **Slurm job**, for runs started by Slurm.
- **Packages** installed, with a filter.
- **Environment variables**: the ones the SDK records, like `CUDA_*`, `NCCL_*`, `HF_*` and
  `RANK`.

To find a run in any project by name, use [search](search.md).
