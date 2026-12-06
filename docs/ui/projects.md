# Projects, members and settings

A project holds the runs of one experiment or model, and the people who work on it. Runs log to
a project by its name, `lsc.init(project="mnist-baselines")`, and only to one that exists:
projects are created here, in the web interface, so that a typo doesn't start a new one.

## Your projects

**Projects**, the home page, lists the projects you're a member of, most active first. Each
shows how many of its runs are running now, and its activity over the last six months, as a
calendar: a square per day, a column per week (today last), darker the more runs started that
day. Hover a day to see how many. A project without runs shows how to start one.
Below: your role, how many runs it has and when it was last active. The sidebar lists them too.

Inside a project, the sidebar is the project's: its name at the top (click it to switch to
another project, or go back to all of them), then its parts: **Overview**, **Runs**,
**Compare**, **Metrics**, **Tags** and **Settings**, with how many runs it has and how many
are picked to compare. Under them, its latest runs, a dot for each one's state: click one to
open it.

To find a project or a run by name from anywhere, use [search](search.md).

## Creating a project

**New project**, on the home page or in the sidebar. Give it a name: letters, digits, `.`, `_`
and `-`, up to 100 characters. You own it, and can add members in its settings.

The server's operator decides who creates projects (see
[Server settings](../server/settings.md)):

- **Anyone signed in**, by default.
- **With an administrator's approval**, with `LOSSCAPE_PROJECTS=approval`. The dialog becomes
  **Ask for a project**, with a note on what it's for. The request shows in your sidebar,
  marked "asked", until an administrator answers: accepted, the project is created and you own
  it; rejected, it shows as such, with the reason if one was given, until you dismiss it. The
  administrator creates projects directly.
- **Nobody**, when projects take approval and there can be no administrator
  (`LOSSCAPE_ADMIN=forbidden`): the dialog says new projects are locked. Existing projects work
  as usual; the operator adds new ones by restarting the server with an administrator allowed.

## The Overview board

A project opens on its **Overview**. At the top, the project at a glance: your role, when it
was created and when its last run started, then a strip with each part of the project and
what's in it (runs, and how many are running or failed this week; runs picked to compare;
metrics, and how many are important; tags): click one to go there. Under it, a calendar of
the runs started each day over six months. Click a day to show only the runs started that day
on the board (it adds `created:` and the day to its filter); click it again to show them all.
Drag across days to show the runs of all of them (`created:2026-11-10..2026-11-18`), or
shift-click a day to stretch the picked days up to it. For members who can't change the
board, it opens the Runs tab filtered to those days.

Below, the **Leaderboard**: a board of its best runs, the same for every member. What it shows
is saved with the project: editors and owners change it, the others read it.

At the top, which runs it lists:

- A filter, in the [runs table's syntax](runs.md#filtering): `tag:candidate`, say.
- What they're sorted by, and which way: choosing an important metric puts the best first.
- **Columns**, as on the Runs tab, reordered the same way: drag a header, or Move left / Move
  right in its menu. The order is saved with the board.
- **Show**: how many runs, 1 to 40.

Below, a figure for each important metric: its best value among the matching runs, which run
has it, and, for metrics where higher or lower is better, how far ahead it is of the
runner-up. Then the leaderboard, a runs table whose
default columns are the important metrics, the config keys that tell the runs apart, the tags
and when they were created.

The flag next to a run's name (editors) makes it the **baseline**: it stays at the top of the
leaderboard, every metric shows its change against it (in points for percentages, relative
otherwise; green when better, red when worse), and the figures compare to it rather than to
the runner-up. Click the flag again to stop.

The charts below are described in
[Charts and metrics](charts.md#the-overview-boards-charts). They need important metrics: mark
some with a star on the Metrics tab.

Ticked runs can be compared, or **Compare these N** compares the ones the board shows (see
[Comparing runs](compare.md)). If two people change the board at once, the second is told,
and sees the first one's version.

### Views of the board

**Views**, beside the Leaderboard's heading, lists boards saved under a name: what runs they
list, sorted how, how many, the baseline, Explore's setting and the columns. Editors save the
board as it is with **Save as view…**.

Opening a view shows its board to you, without changing the board everyone sees: a bar says
which view it is. Change it as you like (anyone can: it's only your page), then **Back to the
board**; editors can also **Make it the board**, for everyone. A view's board is in the page's
address, so a link to it shows the same board to whoever opens it.

## Links and going back

What a page shows is in its address: a run's tab, the filter, sort and columns, the charts'
settings and zoom, the view of Compare, the Overview's value modes. Copied, the link opens the
same page for anyone who can see the project (a guest doesn't see checkpoints). Signed out, it
opens there once signed in.

The **←** at the top of a run's or a metric's page goes back to the page before it in this tab,
as it was left (say a run, from one of its charts, or the Overview), and says which. Opened from a
link or reloaded, it goes to the page's parent: the run list, or Metrics. A run's tabs and
Compare's views are entries of the browser's history: its back button goes from tab to tab.

## Tags

The **Tags** tab lists the project's tags, with how many runs have each: click that number to
see the runs. Editors set each tag's color with its swatch, **Auto** (one that follows from its
name) or one of ten, and a description, shown when hovering the tag anywhere in the project. Tags themselves are
added to runs on the Runs tab, on a run's page, or from the SDK: see
[Tags](runs.md#tags).

## Project settings

The **Settings** tab. Everyone in the project sees it; what each part needs is said below.

### Archived runs

How long archived runs are kept before they're deleted for good: 30 days by default, 1 to 3650.
Runs archived longer than that are deleted within the hour. Owners change it. See [Archiving and deleting runs](runs.md#archiving-and-deleting-runs).

## Checkpoint retention

How long the project keeps the checkpoints its runs upload. The **Checkpoints** card, in the
project's settings; owners change it. Checkpoints need the server to have storage for them
(`LOSSCAPE_STORAGE`, see [Server settings](../server/settings.md)); how runs save and use
them is in [Checkpoints](../sdk/checkpoints.md).

**A run's best checkpoint**: pick a metric, and each run's best checkpoint is the one where
that metric's value is the best of the run. It's marked on the run's Checkpoints tab, and the
`<run>:best` link points to it. Only metrics with a direction are listed: set **Better** on a
metric's page first (see [Metric settings](charts.md#metric-settings)). **None** removes it.

Then, one of:

- **Keep every checkpoint until it's deleted**: the default. Checkpoints go only when someone
  deletes them.
- **Delete checkpoints N days after upload** (1 to 3650). **Even then, always keep**:
  - checkpoints marked important (the star on a run's Checkpoints tab), always;
  - **Each run's last checkpoint**, on by default;
  - **Each run's best checkpoint**, by the metric above.

Once saved, checkpoints already past it are deleted within a minute; their files are removed
from storage. A run's Checkpoints tab says, for each checkpoint, whether retention keeps it, or
when it will delete it. Editors can still delete checkpoints by hand, important ones
included.

## Members and roles

The **Members** card lists who can see the project and their role. The owner adds people by
username (they need an account on the server first) with a role, changes roles, and removes
members. Anyone but the owner can **Leave**.

| What | Guest | Viewer | Editor | Owner |
|---|---|---|---|---|
| Read runs, charts, metrics, logs, configs, models | yes | yes | yes | yes |
| Save charts and their data, see the board and members | yes | yes | yes | yes |
| See and download checkpoints | | yes | yes | yes |
| Log runs and upload checkpoints from the SDK | | | yes | yes |
| Tag, archive, restore and abort runs; set aliases | | | yes | yes |
| Metric settings, computed metrics, renames, tag colors | | | yes | yes |
| Change the Overview board | | | yes | yes |
| Mark checkpoints important, delete them | | | yes | yes |
| Members, archive and checkpoint retention | | | | yes |
| Transfer ownership, delete the project | | | | yes |

- **Guest** is for people who should see results but not files: checkpoints can be what's most
  worth protecting, the weights.
- A project has exactly one **owner**. Their role only changes by transferring ownership.
- The server's **administrator**, if there is one, acts as owner of every project, and sees
  them all in the list.

An API key acts as you, with your role in each project: see [API keys](#api-keys).

### Transferring ownership

In the **Danger zone**, at the bottom of the settings (owners only). **Transfer ownership**,
pick the new owner among the members (add them first), then what you become: editor, viewer,
guest, or not a member at all. You can't take it back yourself: the new owner decides.

### Deleting a project

**Delete project**, in the danger zone (owners only). Type the project's name to confirm. All
its runs, archived ones included, with their metrics, logs and files, are deleted for good,
and its members lose access. It can't be undone.

## Your account

**Settings and API keys**, in your menu at the bottom of the sidebar. The settings have three
tabs: **Account**, **Appearance**, and, for the administrator, **Administration**.

### Profile

How other members see you: a **Display name** (empty shows your username) and a picture (PNG,
JPEG or WebP under 15 MB, cropped to a square). Without a picture, your initials show on a
color picked from your name.

### API keys

The SDK signs in with an API key. Name a key after where it's used (laptop, cluster, CI), then
**Create key**. It's shown once: copy it then. The dialog shows how to use it where you train:

```sh
losscape login https://losscape.example.com   # then paste the key
```

or, for batch jobs and CI, `LOSSCAPE_SERVER` and `LOSSCAPE_API_KEY` in the environment (see
[The CLI](../sdk/cli.md)).

A key acts as you: it logs runs to every project where you're an editor or owner. The list
shows each key's first characters, when it was created and last used. Revoke one with the
trash button if it leaks: anything using it stops at once. The server keeps only a hash of
each key. More in [Security](../server/security.md).

### Password

**Change password** asks for the current one and the new one twice, with an estimate of its
strength as you type. Changing it signs out your other browsers **and revokes all your API
keys**: running jobs keep what they log, and upload it once they have a new key. An account
created through an external sign-in has no password: **Set a password** gives it one.

### Linked accounts

Sign in with an external account (GitHub, or your organization's single sign-on) instead of a
password: **Link** next to it. Only the providers the server's operator configured are listed.

### Becoming administrator

When the server allows an administrator and has none, the Account page shows **This server has
no administrator**. Enter the setup token from the server's log (or its
`LOSSCAPE_SETUP_TOKEN`) to become it. Without the token, nobody can. See
[Server settings](../server/settings.md).

## Appearance

How the interface and charts look. **Your account** applies everywhere you sign in; **This
browser** overrides it here only, for a small laptop screen, say (**Same as account** follows
the account again).

| Setting | Choices |
|---|---|
| Mode | System (follows your device), Light, Dark |
| Colors | Teal (the default), Neutral, Slate, Stone, Ocean, Forest, Rose, Violet: of the interface; lines keep theirs |
| Height | Small, Medium, Large: of every chart |
| Per row | Auto, 1 to 4 charts on a wide screen; fewer where they wouldn't fit |
| Lines | Straight, or Curved through every point (unlike smoothing, values stay as logged) |
| Points as dots | Hidden or Shown, when a line has fewer than 100 points in view |
| Checkpoints | Shown or Hidden: a run's checkpoints as lines on its charts |

## Administration

For the server's administrator: **Settings**, **Administration**.

### Project requests

With `LOSSCAPE_PROJECTS=approval`, the projects people asked for, oldest first, with who
asked, when, and their note. The sidebar shows how many are waiting.

- **Accept** creates the project, owned by who asked for it.
- **Reject** asks for a reason (optional). They see the request was rejected, with your reason,
  until they dismiss it.

Without approval, anyone signed in creates projects, and the page says so.

### Users

Every account on the server, newest first: its name, username and email, when it joined, when it
was last seen (its latest sign-in, or use of an API key), how many projects it's in (and which it
owns), and how many runs it started. Badges mark the administrator, you, accounts that sign in
with an external provider, and accounts that can't sign in. Type in the box to find one by name
or email.

The bin deletes an account, for good, once you type its username to confirm:

- **Gone at once:** its sessions (it's signed out everywhere), its API keys (jobs using them stop
  uploading, and keep their data locally), its linked external sign-ins, memberships,
  notifications and settings.
- **Kept:** its runs and their checkpoints, in their projects, with no one as their creator.
- **Projects it owns become yours**: the dialog names them first. Transfer them to someone else
  afterwards from each project's settings.

Your own account can't be deleted there.
