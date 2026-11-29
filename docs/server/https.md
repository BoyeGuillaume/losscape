# HTTPS

With `deploy/compose.https.yaml`, Caddy serves losscape on port 443, and nothing else is open:
plain HTTP isn't served at all (not even to redirect), the server's own port is closed, and the
databases were never reachable. Add to `.env`:

```sh
COMPOSE_FILE=compose.yaml:deploy/compose.https.yaml
LOSSCAPE_DOMAIN=losscape.example.com
LOSSCAPE_PUBLIC_URL=https://losscape.example.com
```

then choose where the certificate comes from, and start it as usual:

```sh
docker compose up -d --build --wait
```

It needs Docker Compose 2.24.4 or newer. With `COMPOSE_FILE` in `.env`, every `docker compose`
command (`logs`, `down`...) includes Caddy by itself. The `https` URL also makes browsers refuse
plain HTTP for that name from then on (HSTS), and session cookies `Secure`.

## A certificate from Let's Encrypt

The default (`LOSSCAPE_CERTIFICATE=acme`), for a public name. Point the domain at the machine and
open port 443 to the internet: Let's Encrypt checks it there (TLS-ALPN), so port 80 stays closed.
Caddy gets the certificate at the first start, and renews it.

## Your own certificate, for internal DNS

For a name only your network knows (`losscape.corp.internal`), Let's Encrypt can't help: use a
certificate from your organization's CA. Put it next to `compose.yaml`:

```
certs/cert.pem   # the certificate, then its chain (intermediates)
certs/key.pem    # its private key, unencrypted
```

```sh
LOSSCAPE_CERTIFICATE=files
LOSSCAPE_CERTS_DIR=./certs   # the default; anywhere else, absolute or from compose.yaml
```

The certificate must name `LOSSCAPE_DOMAIN` (subject alternative name), and every machine using
it, browsers and training machines alike, must trust your CA. That's usually already the case on
managed machines; for the SDK elsewhere, see [below](#training-machines-and-your-ca). After renewing
the files:

```sh
docker compose exec caddy caddy reload --config /etc/caddy/Caddyfile --force
```

No CA yet? [A private CA](manual.md#a-private-ca) makes one with `openssl`.

To listen on one interface only, rather than all of them: `LOSSCAPE_HTTPS_BIND=10.0.0.4`.

## Why Caddy

It gets and renews certificates by itself, over port 443 alone, in a configuration of a dozen
lines (`deploy/Caddyfile`), and serves HTTP/3. nginx does the job just as well behind; it needs
certbot (or another ACME client) and port 80 or DNS access for its certificates. Any proxy works:
see below.

## With your own reverse proxy

Leave `COMPOSE_FILE` out: the server then listens on `127.0.0.1:8080` of this machine, in plain
HTTP, for your proxy. Set `LOSSCAPE_PUBLIC_URL`, and tell the server who to believe about client
addresses. Failed sign-ins are limited per address: without this, all your users look like the
proxy and share one limit. With a proxy on the same machine as the containers, that's their
network's gateway:

```sh
LOSSCAPE_PUBLIC_URL=https://losscape.example.com
LOSSCAPE_TRUSTED_PROXIES=172.30.42.1
```

Only list your proxies: anyone else on the list could claim to be any address. The proxy must
set `X-Forwarded-For`, keep the `Host` header, and not buffer responses, since live updates are
a long-lived stream. For nginx, HTTPS only, with your own certificate:

```nginx
server {
    listen 443 ssl;
    listen [::]:443 ssl;
    http2 on;
    server_name losscape.example.com;
    ssl_certificate     /etc/nginx/tls/cert.pem;   # with its chain
    ssl_certificate_key /etc/nginx/tls/key.pem;
    ssl_protocols       TLSv1.2 TLSv1.3;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_buffering off;
        proxy_request_buffering off;
        proxy_read_timeout 1h;
        client_max_body_size 32m;  # LOSSCAPE_MAX_BODY_MB
    }
}
# No `listen 80` anywhere: plain HTTP isn't served.
```

## Training machines and your CA

The SDK trusts the certificates its machine trusts. With a certificate from your own CA, add the
CA to the system's store, on each machine that logs runs:

```sh
# Debian and Ubuntu
sudo cp ca.pem /usr/local/share/ca-certificates/my-ca.crt
sudo update-ca-certificates
```

Without root, point `SSL_CERT_FILE` at a file of the certificates to trust. It replaces the
system's, so include them:

```sh
cat /etc/ssl/certs/ca-certificates.crt ca.pem > ~/.config/trusted.pem
export SSL_CERT_FILE=~/.config/trusted.pem
```
