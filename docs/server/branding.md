# Your own name and look

In `.env`, with any images in a `branding/` folder next to `compose.yaml`:

```sh
LOSSCAPE_APP_NAME=Acme Experiments
LOSSCAPE_FAVICON=/branding/favicon.svg           # browser tabs, and next to the name
LOSSCAPE_AUTH_BACKGROUND=/branding/background.jpg  # behind the sign-in and sign-up forms
```

Images can be png, jpg, webp, avif, gif, svg or ico, up to 16 MB. They're read at startup, and a
wrong path stops the server with an error saying which setting is wrong. To apply a change:
`docker compose up -d --force-recreate losscape`.

The name is the interface's. The Python package, the `losscape` command and the SDK's messages
keep theirs, and the About page says what it runs on.
