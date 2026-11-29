# Notifications

losscape tells you when runs start and end: finished, failed, stopped (killed or aborted), or
crashed, which is a run that stopped sending news for 2 minutes, without saying it ended.

## Where they show

- **The bell**, at the top of every page: the latest notifications, the unread ones counted on
  it and marked with a dot. Click one to open its run; **Mark all read** clears the count.
- **A message** in the corner of an open tab, as they arrive (within about 20 seconds).
- **Your system's notifications**, if you turn them on: see [On this
  computer](#on-this-computer).
- **Email** and **a webhook** (Slack, Mattermost, Discord, or a service of yours), if the server
  is set up for them: see [By email](#by-email) and [To a webhook](#to-a-webhook).

They're kept 30 days.

## Which runs

By default, only **your runs**: the ones started with your API key (or your `losscape login`).
For each project, you choose, in its settings, under **Notifications**:

| | You hear about |
|---|---|
| **Your runs** (the default) | The runs you started |
| **All runs** | Every run of the project, whoever started it |
| **None** | Nothing from this project |

It's your choice only: everyone in the project chooses for themselves, guests included.

To stop hearing about one run, open it and click **Mute** (at the top right); **Muted** again
to hear about it again. A muted run is silent for you whatever the project's setting.

A run uploaded long after it ran (offline, then `losscape sync`) isn't announced as started; its
end is. A run that comes back after crashing (resumed, or its connection restored) is announced
again when it ends, or crashes again.

## Where they reach you

In your account settings, **Settings**, **Notifications**: one section per way. The bell and the
messages in an open tab are always on.

### On this computer

Choose **Show them with my system**; your browser asks whether this site may show notifications:
say yes. It's for this browser only, and they show while a tab of the server is open but not in
view (when it's in view, the message in the tab is enough).

If the choice is grayed out, the browser blocks notifications for the site: allow them in its
settings for the site (usually the icon left of the address), then choose again.

### By email

Enter your address and **Send a code**: a six-digit code is mailed to it, to check the address
is yours. Enter it within 30 minutes, and email is on: one email per notification, with a link to
the run. **Off** stops them and keeps the address; **Use another address** forgets it.

Grayed out, the server doesn't send email: its administrator sets it up (see
[Notifications](../server/settings.md#notifications) in the server settings).

### To a webhook

Paste a URL and choose its format, then **Save**: notifications are posted to it, one each.

| Format | For |
|---|---|
| **Slack or Mattermost** | An incoming webhook of a channel: a message in it |
| **Discord** | A channel's webhook: a message in it |
| **JSON** | A service of yours |

**Send a test** posts an example now, and says what went wrong if it can't. A webhook that fails
is tried again for about an hour, then given up.

The JSON format posts:

```json
{
  "event": "run.failed",
  "kind": "failed",
  "text": "brave-falcon-12 failed in mnist",
  "project": "mnist",
  "run": { "id": "0192…", "name": "brave-falcon-12", "url": "https://losscape.example.com/p/mnist/r/0192…" },
  "at_ms": 1764412800000
}
```

`kind` is `started`, `finished`, `failed`, `killed` or `crashed`; `url` is there when the server
knows its own address. Every post, whatever its format, carries a header
`X-Losscape-Signature: sha256=<hex>`: the HMAC-SHA256 of the body, keyed with your webhook's
**Secret** (shown under it). Compute it on your side and compare, to know a post came from your
server. **New secret** replaces it; the old one stops working.

The server only posts to public addresses, not to machines of its own network (unless its
administrator allows some), so a webhook can't be used to reach what's behind it. Grayed out,
the server doesn't call webhooks at all.
