# External sign-in

Register an application with the provider, with this redirect URI, where `<id>` is the name you
give it:

```
<LOSSCAPE_PUBLIC_URL>/api/v1/auth/oauth/<id>/callback
```

Then in `.env`:

```sh
LOSSCAPE_PUBLIC_URL=https://losscape.example.com
LOSSCAPE_OAUTH=google,github

# Any OpenID Connect provider: Google, Microsoft, GitLab, Keycloak, Authentik, Okta...
LOSSCAPE_OAUTH_GOOGLE_ISSUER=https://accounts.google.com
LOSSCAPE_OAUTH_GOOGLE_CLIENT_ID=...
LOSSCAPE_OAUTH_GOOGLE_CLIENT_SECRET=...
LOSSCAPE_OAUTH_GOOGLE_NAME=Google        # on the button; optional

# GitHub; for GitHub Enterprise add _URL and _API_URL
LOSSCAPE_OAUTH_GITHUB_CLIENT_ID=...
LOSSCAPE_OAUTH_GITHUB_CLIENT_SECRET=...
```

A provider is `oidc` unless its id is `github`, or `LOSSCAPE_OAUTH_<ID>_TYPE` says otherwise.
Leave `LOSSCAPE_OAUTH` unset and the sign-in page shows no such buttons.
