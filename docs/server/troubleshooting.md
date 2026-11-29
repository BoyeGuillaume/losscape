# Troubleshooting

What goes wrong most often, and what to do. The server's log usually says more:
`docker compose logs losscape`, or `journalctl -u losscape` without Docker.

- **`address already in use`:** set another `LOSSCAPE_PORT` in `.env`.
- **`Pool overlaps with other one on this docker network`:** another network uses
  `172.30.42.0/24`. Change the subnet and the server's address in `compose.yaml`, Caddy's in
  `deploy/compose.https.yaml` (twice), and `LOSSCAPE_TRUSTED_PROXIES` if you set it.
- **`password authentication failed` after changing a database password:** it was fixed when the
  database was created. Change it in the database too, or start again with `docker compose down -v`,
  which deletes everything.
- **The setup token isn't accepted, or got lost:** a new one is printed at each start, while there
  is no administrator. Restart, and use the latest.
- **Everyone gets "too many attempts" behind a proxy:** the proxy isn't in `LOSSCAPE_TRUSTED_PROXIES`: see [With your own reverse proxy](https.md#with-your-own-reverse-proxy).
- **Charts stop updating live behind a proxy:** it's buffering. See the nginx example in [With your own reverse proxy](https.md#with-your-own-reverse-proxy).
- **`ports: !reset` isn't understood, or Caddy doesn't start:** `deploy/compose.https.yaml` needs
  Docker Compose 2.24.4 or newer (`docker compose version`).
- **The SDK says `invalid peer certificate: UnknownIssuer`:** the server's certificate is from a
  CA this machine doesn't trust. See [The Python SDK](https.md#training-machines-and-your-ca).
- **`HTTP client: builder error` from the SDK:** `SSL_CERT_FILE` is set, but empty or to a file
  that can't be read.
- **Sign-in with a provider says "redirect URI mismatch":** it must match
  `<LOSSCAPE_PUBLIC_URL>/api/v1/auth/oauth/<id>/callback` exactly.
