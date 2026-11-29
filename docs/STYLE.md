# Writing the docs

These pages are shown by every losscape server at `/docs`, published as a public site, and
readable on GitHub. They're written by hand: this is how.

## Where things go

| Folder | Section | For |
|---|---|---|
| `getting-started/` | Getting started | Everyone, first |
| `sdk/` | Using the SDK | People logging runs from Python |
| `ui/` | The web interface | People looking at runs |
| `server/` | Running a server | Whoever deploys and operates it |
| `reference/` | Reference | Looking things up |
| `design/` | (not published) | Design notes for developers |

The order of the pages, and of the sections, is in `web/src/lib/docs/pages.ts`. A page not listed
there isn't shown.

## Markdown

What renders:

- One `# Title` per page, first line. `##` sections and `###` subsections appear in the page's
  table of contents; go no deeper than `####`.
- Paragraphs, bullet and numbered lists (nested too), tables, `> quotes`, `---`.
- `**bold**`, `*italics*`, `` `code` ``, links.
- Code blocks with a language: `python`, `sh` (commands), `toml`, `yaml`, `json`, `ini`, `xml`,
  `nginx`, `rust`, or `text`. A block's first line can name a file, as a comment
  (`# losscape.toml`), but don't count on it being shown specially.

No HTML: it's shown as text. No images for now.

Links between pages are relative paths to the `.md` file, with an anchor if needed:
`[HTTPS](../server/https.md#your-own-certificate)`. They work on GitHub as well as in the app.
An anchor is the heading in lowercase, punctuation dropped and spaces as `-`, as on GitHub:
`## Your own certificate, for internal DNS` is `#your-own-certificate-for-internal-dns`.

The server in examples is `https://losscape.example.com`. On the SDK and web interface pages,
the app shows the address of the server being read instead, so commands can be copied as they
are.

## Voice

- Short sentences, plain words. Say what to do, then why, if it isn't obvious.
- Second person ("you"). No "simply", "just", "easy": it's never easy for who's stuck.
- Lead with the common case; the options and exceptions after.
- Every example works as written: real names, real settings, real output.
- Each page stands alone: someone arriving from search reads it without the previous one. Link to
  what it relies on rather than repeating it.
- What's described must be true of the code: check it there, not from memory.
