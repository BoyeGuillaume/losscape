# Server settings

Every setting is an environment variable. Without containers, they can also go in a TOML file:
`losscape-server --config <file>`, or `LOSSCAPE_CONFIG=<file>`, with
[`deploy/losscape.example.toml`](../../deploy/losscape.example.toml) as a start. The environment
wins over the file, so secrets can stay out of it. An unknown key in the file stops the server
from starting, so a typo can't quietly leave a setting at its default.

With Docker Compose, settings go in `.env` next to `compose.yaml`:
[`deploy/env.example`](../../deploy/env.example) has them all, commented.

## Databases

| Variable | In the file | Default | |
|---|---|---|---|
| `DATABASE_URL` | `database.url` | required | Postgres. Encrypted with `?sslmode=verify-full&sslrootcert=…`, and `sslcert`, `sslkey` for a client certificate |
| `CLICKHOUSE_URL` | `clickhouse.url` | required | ClickHouse's HTTP interface, `http://` or `https://` |
| `CLICKHOUSE_USER` | `clickhouse.user` | `default` | |
| `CLICKHOUSE_PASSWORD` | `clickhouse.password` | empty | |
| `CLICKHOUSE_DATABASE` | `clickhouse.database` | `losscape` | Created if missing |
| `CLICKHOUSE_CA_CERT` | `clickhouse.ca_cert` | public CAs | The CA (PEM) ClickHouse's certificate must be from, instead of the public ones |
| `CLICKHOUSE_CLIENT_CERT`, `CLICKHOUSE_CLIENT_KEY` | `clickhouse.client_cert`, `clickhouse.client_key` | none | A client certificate and its key (PEM), for mutual TLS |

Encrypting both connections, and when it's worth it: [Databases on another
machine](manual.md#databases-on-another-machine).

## Listening

| Variable | In the file | Default | |
|---|---|---|---|
| `LOSSCAPE_LISTEN` | `listen` | `0.0.0.0:8080` | Address and port |
| `LOSSCAPE_PUBLIC_URL` | `public_url` | none | Where users reach the server. Required for external sign-in; `https://` makes cookies `Secure` and turns on HSTS |
| `LOSSCAPE_TLS_CERT`, `LOSSCAPE_TLS_KEY` | `tls.cert`, `tls.key` | none | Serve HTTPS only, with this certificate (and its chain) and key, PEM, read again when they change |
| `LOSSCAPE_TRUSTED_PROXIES` | `trusted_proxies` | none | Reverse proxies whose `X-Forwarded-For` is believed: addresses or networks, comma-separated |
| `LOSSCAPE_MAX_BODY_MB` | `max_body_mb` | `32` | Largest request |
| `LOSSCAPE_WEB_DIR` | `web_dir` | `web/build` | The built web interface; the API only, without it |

The server's own HTTPS is for the hop from a proxy on another machine: see [With the proxy on
another machine](manual.md#with-the-proxy-on-another-machine). For users, a reverse proxy serves
HTTPS: [HTTPS](https.md).

## Accounts

| Variable | In the file | Default | |
|---|---|---|---|
| `LOSSCAPE_SIGNUP` | `signup` | `open` | `closed`: nobody signs up after the first account, except through external sign-in |
| `LOSSCAPE_SETUP_TOKEN` | `setup_token` | printed at startup | What becoming administrator takes, while there's none |
| `LOSSCAPE_ADMIN` | `admin` | `allowed` | `forbidden`: no administrator account, ever; one from before can't be used |
| `LOSSCAPE_PROJECTS` | `projects` | `open` | `approval`: new projects take the administrator's approval. With admin forbidden too, none can be created |

What each choice means: [Before opening it to others](security.md).

## External sign-in

| Variable | In the file | Default | |
|---|---|---|---|
| `LOSSCAPE_OAUTH` | one `[oauth.<id>]` section each | none | Provider ids, comma-separated |
| `LOSSCAPE_OAUTH_<ID>_TYPE` | `oauth.<id>.type` | `oidc`, `github` for `github` | `oidc` or `github` |
| `LOSSCAPE_OAUTH_<ID>_ISSUER` | `oauth.<id>.issuer` | | OpenID Connect: the issuer URL |
| `LOSSCAPE_OAUTH_<ID>_CLIENT_ID`, `_CLIENT_SECRET` | `oauth.<id>.client_id`, `client_secret` | required | From the provider |
| `LOSSCAPE_OAUTH_<ID>_NAME` | `oauth.<id>.name` | the id, capitalized (`GitHub` for `github`) | On the button |
| `LOSSCAPE_OAUTH_<ID>_URL`, `_API_URL` | `oauth.<id>.url`, `api_url` | github.com | GitHub Enterprise |

Setting a provider up: [External sign-in](sign-in.md).

## Name and look

| Variable | In the file | Default | |
|---|---|---|---|
| `LOSSCAPE_APP_NAME` | `app_name` | `losscape` | The name shown in the interface |
| `LOSSCAPE_FAVICON` | `favicon` | built-in | Image file: browser tabs, and next to the name |
| `LOSSCAPE_AUTH_BACKGROUND` | `auth_background` | plain | Image file: behind the sign-in and sign-up forms |

## Checkpoints

| Variable | In the file | Default | |
|---|---|---|---|
| `LOSSCAPE_STORAGE` | `storage` | none (`/data/checkpoints` in `compose.yaml`) | Where checkpoints go: an absolute path, or `s3://bucket/prefix`. None: not kept |
| `LOSSCAPE_MAX_CHECKPOINT_GB` | `max_checkpoint_gb` | `100` | Largest checkpoint, all its files together |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION` | | | For `s3://` storage |
| `AWS_ENDPOINT` | | AWS | MinIO, R2 and other S3-compatible stores |

## Notifications

Run notifications show in the web interface without any setting. These let people also have
them by email and posted to webhooks.

| Variable | In the file | Default | |
|---|---|---|---|
| `LOSSCAPE_SMTP_URL` | `notifications.smtp_url` | none: no email | The mail server: `smtps://user:password@smtp.example.com:465`, or `smtp://user:password@smtp.example.com:587?tls=required` |
| `LOSSCAPE_EMAIL_FROM` | `notifications.email_from` | required with the above | The sender: `losscape <losscape@example.com>` |
| `LOSSCAPE_WEBHOOKS` | `notifications.webhooks` | `on` | `off`: nobody can have notifications posted to a URL |
| `LOSSCAPE_WEBHOOK_ALLOW` | `notifications.webhook_allow` | none | Networks webhooks may reach besides public addresses: `10.20.0.0/16` for a chat server on your network |

Users give their webhooks' URLs, so the server calls only public addresses: never itself, its
network (`10.0.0.0/8`, `192.168.0.0/16`...), or cloud metadata addresses (`169.254.169.254`),
whatever a name resolves to, and without following redirects. Allow only the networks that hold
what users should reach. Email addresses are confirmed with a code before anything is sent to
them. Notification emails and posts link to runs when `LOSSCAPE_PUBLIC_URL` is set.

## Ingest

How metrics are written. The defaults suit almost everyone.

| Variable | In the file | Default | |
|---|---|---|---|
| `LOSSCAPE_FLUSH_INTERVAL_MS` | `ingest.flush_interval_ms` | `250` | Longest a batch waits to be written |
| `LOSSCAPE_FLUSH_MAX_ROWS` | `ingest.flush_max_rows` | `200000` | Write as soon as this many points wait |
| `LOSSCAPE_INGEST_QUEUE` | `ingest.queue` | `4096` | Batches queued before requests wait |

## Logs

`RUST_LOG`: `info` by default; `debug` for more, or per part, such as
`RUST_LOG=info,losscape_server::ingest=debug`.

## Only with Docker Compose

In `.env`, for `compose.yaml` itself rather than the server:

| Variable | Default | |
|---|---|---|
| `LOSSCAPE_BIND` | `127.0.0.1` | The address the server's port is published on, without HTTPS |
| `LOSSCAPE_PORT` | `8080` | That port |
| `LOSSCAPE_POSTGRES_PASSWORD`, `LOSSCAPE_CLICKHOUSE_PASSWORD` | `losscape` | Set before the first start: fixed when the databases are created |
| `LOSSCAPE_IMAGE` | built here | An image to run instead, with `--no-build` |
| `COMPOSE_FILE` | `compose.yaml` | `compose.yaml:deploy/compose.https.yaml` for HTTPS |

With `deploy/compose.https.yaml`:

| Variable | Default | |
|---|---|---|
| `LOSSCAPE_DOMAIN` | required | The name Caddy serves |
| `LOSSCAPE_CERTIFICATE` | `acme` | `acme` (Let's Encrypt) or `files` (your own) |
| `LOSSCAPE_CERTS_DIR` | `./certs` | Where `cert.pem` and `key.pem` are, with `files` |
| `LOSSCAPE_HTTPS_BIND` | `0.0.0.0` | The address port 443 is published on |
