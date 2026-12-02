# Setting it up by hand

Without Docker, or with the databases on machines of their own. The parts, and what each must
reach:

```
browsers, SDKs ──443──▶ reverse proxy ──▶ losscape-server ──▶ Postgres    (5432)
                                                          └──▶ ClickHouse  (8123, or 8443 with TLS)
```

Only the proxy's port 443 needs to be reachable by users. The server needs to be reached by the
proxy only, and each database by the server only. Everything that crosses a network is
encrypted, and checked: each end verifies the other's certificate.

## The server

From the published image (a Linux with glibc 2.36 or newer: Debian 12, Ubuntu 24.04...):

```sh
id=$(docker create madproton/losscape:0.5.2)
sudo docker cp $id:/usr/local/bin/losscape-server /usr/local/bin/
sudo mkdir -p /opt/losscape && sudo docker cp $id:/app/web /opt/losscape/web
docker rm $id
```

Or built from source, with Rust and Node 24: `cargo build --release -p losscape-server`, and
`npm ci && npm run build` in `web/` (the result is `web/build`).

Settings go in a file ([Server settings](settings.md) describes them all), secrets in the
environment. A user of its own, and a systemd unit:

```sh
sudo useradd --system --home /var/lib/losscape --shell /usr/sbin/nologin losscape
sudo mkdir -p /etc/losscape/tls
sudo cp deploy/losscape.example.toml /etc/losscape/losscape.toml   # then edit it
sudo install -m 600 /dev/null /etc/losscape/secrets.env            # DATABASE_URL, CLICKHOUSE_PASSWORD...
```

```ini
# /etc/systemd/system/losscape.service
[Unit]
Description=losscape server
Wants=network-online.target
After=network-online.target postgresql.service clickhouse-server.service

[Service]
User=losscape
ExecStart=/usr/local/bin/losscape-server --config /etc/losscape/losscape.toml
EnvironmentFile=/etc/losscape/secrets.env
Restart=on-failure
TimeoutStopSec=30
# Checkpoints, if kept on disk: storage = "/var/lib/losscape/checkpoints"
StateDirectory=losscape
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
PrivateDevices=true
CapabilityBoundingSet=
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX

[Install]
WantedBy=multi-user.target
```

```sh
sudo systemctl daemon-reload && sudo systemctl enable --now losscape
journalctl -u losscape -f
```

With the proxy on the same machine, have the server listen there only, `listen =
"127.0.0.1:8080"`, with `trusted_proxies = ["127.0.0.1"]` and `web_dir = "/opt/losscape/web"`.
The proxy's configuration is the one in [With your own reverse proxy](https.md#with-your-own-reverse-proxy).

### With the proxy on another machine

Then the hop between them crosses the network: the server serves HTTPS itself, and accepts only
the proxy.

```toml
listen = "10.0.0.4:8443"
trusted_proxies = ["10.0.0.3"]           # the proxy

[tls]
cert = "/etc/losscape/tls/app.pem"     # for the name the proxy uses: app.internal
key = "/etc/losscape/tls/app.key"
```

The files are read again when they change, so a renewed certificate needs no restart. The server
answers plain HTTP on that port with an error. The proxy checks the server's certificate against
your CA. With Caddy:

```caddy
losscape.example.com {
	reverse_proxy https://app.internal:8443 {
		flush_interval -1
		transport http {
			tls_trust_pool file /etc/caddy/tls/ca.pem
		}
	}
}
```

With nginx, in the `location` above:

```nginx
proxy_pass https://app.internal:8443;
proxy_ssl_verify on;
proxy_ssl_trusted_certificate /etc/nginx/tls/ca.pem;
proxy_ssl_name app.internal;
proxy_ssl_server_name on;
```

And at the firewall, port 8443 of the server open to the proxy only (below).

## A private CA

Certificates for names on internal DNS, for the server, the databases, and losscape as a client
of them, all from an authority of your own. With `openssl`, in an empty folder (`bash`):

```sh
# The authority: it signs the others. Keep ca.key offline once they're made.
openssl req -x509 -new -noenc -newkey ec -pkeyopt ec_paramgen_curve:P-256 -days 3650 \
  -subj "/CN=losscape private CA" -keyout ca.key -out ca.pem \
  -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign"

# cert FILE USAGE [NAME]: FILE.pem and FILE.key, for a server (by its DNS name) or a client.
cert() {
  openssl req -new -noenc -newkey ec -pkeyopt ec_paramgen_curve:P-256 \
    -subj "/CN=${3:-$1}" -keyout "$1.key" -out "$1.csr"
  openssl x509 -req -in "$1.csr" -CA ca.pem -CAkey ca.key -days 825 -out "$1.pem" -extfile <(
    echo "basicConstraints=critical,CA:FALSE"
    echo "keyUsage=critical,digitalSignature"
    echo "extendedKeyUsage=$2"
    echo "subjectKeyIdentifier=hash"
    echo "authorityKeyIdentifier=keyid"
    if [ -n "$3" ]; then echo "subjectAltName=DNS:$3"; fi
  )
  rm "$1.csr"
}

cert app serverAuth app.internal       # the server, for its proxy
cert db serverAuth db.internal         # the database machine
cert losscape clientAuth               # losscape, as a client of the databases
```

Copy each `.pem` and its `.key` where it's used, with `ca.pem`, readable only by the service
that uses it (`chmod 600` the keys). Renew them before 825 days, the same way.

## Databases on the same machine

Nothing to encrypt: nothing leaves the machine. Only make sure they aren't reachable from
elsewhere.

**Postgres**, over its Unix socket, where it knows who connects without a password (peer
authentication): the `losscape` system user is the `losscape` role, and nobody else is.

```sh
sudo -u postgres createuser losscape
sudo -u postgres createdb -O losscape losscape
```

```
# pg_hba.conf, before the other lines
local   losscape   losscape   peer
```

```sh
DATABASE_URL=postgres:///losscape?host=/run/postgresql&user=losscape
```

`listen_addresses = 'localhost'` in `postgresql.conf`, the default, or `''` to listen on the
socket only.

**ClickHouse** listens on this machine only by default; to be sure, in
`/etc/clickhouse-server/config.d/listen.xml`:

```xml
<clickhouse>
    <listen_host>127.0.0.1</listen_host>
</clickhouse>
```

And a user of its own, that can only connect from here, in
`/etc/clickhouse-server/users.d/losscape.xml` (`openssl rand -hex 32` for the password, and
`echo -n "$password" | sha256sum` for its hash):

```xml
<clickhouse>
    <users>
        <losscape>
            <password_sha256_hex>…</password_sha256_hex>
            <networks><ip>127.0.0.1</ip><ip>::1</ip></networks>
            <profile>default</profile>
            <quota>default</quota>
        </losscape>
    </users>
</clickhouse>
```

```sh
CLICKHOUSE_URL=http://127.0.0.1:8123
CLICKHOUSE_USER=losscape
CLICKHOUSE_PASSWORD=…
```

## Databases on another machine

What crosses the network is encrypted with TLS, and the two ends check each other with
certificates from [your CA](#a-private-ca) (mutual TLS):

- The server checks the database's certificate, so it can't be talking to an impostor that
  would collect its password and data.
- The database checks the server's (`losscape.pem`), so a connection without it is refused
  before any sign-in: a stolen or guessed password isn't enough, and nobody else gets to try.
- The password stays, as a second factor.
- The firewall lets only the server's address in.

That's stronger than a password alone (a pre-shared secret): anyone who can reach the port
could try it, and without a checked certificate, an impostor would just be handed it. A
WireGuard tunnel between the two machines (keys, plus its optional pre-shared key) is as good,
if you'd rather run one tunnel than manage certificates; the database then listens on the
tunnel's address only.

Below, the server is `10.0.0.4`, the database machine `db.internal` (`10.0.0.5`), with `db.pem`
and `db.key`, and `ca.pem`, in each service's `tls` folder.

**Postgres** speaks TLS itself. In `postgresql.conf`:

```
listen_addresses = '10.0.0.5'
ssl = on
ssl_cert_file = '/etc/postgresql/tls/db.pem'
ssl_key_file = '/etc/postgresql/tls/db.key'
ssl_ca_file = '/etc/postgresql/tls/ca.pem'
ssl_min_protocol_version = 'TLSv1.3'
```

In `pg_hba.conf`, the only line for this database: over TLS, from the server, with a password
and a client certificate whose name is the role's (`CN=losscape`, as made above):

```
hostssl   losscape   losscape   10.0.0.4/32   scram-sha-256   clientcert=verify-full
```

And on the losscape server:

```sh
DATABASE_URL=postgres://losscape:PASSWORD@db.internal:5432/losscape?sslmode=verify-full&sslrootcert=/etc/losscape/tls/ca.pem&sslcert=/etc/losscape/tls/losscape.pem&sslkey=/etc/losscape/tls/losscape.key
```

`verify-full` checks that the certificate is from your CA and for `db.internal`.

**ClickHouse** behind a reverse proxy on its own machine: ClickHouse listens on `127.0.0.1`
only (as on the same machine, above), and the proxy takes TLS connections, from clients with a
certificate of your CA only. With Caddy:

```caddy
{
	auto_https disable_redirects
}

https://db.internal:8443 {
	tls /etc/caddy/tls/db.pem /etc/caddy/tls/db.key {
		protocols tls1.3
		client_auth {
			mode require_and_verify
			trust_pool file /etc/caddy/tls/ca.pem
		}
	}
	reverse_proxy 127.0.0.1:8123 {
		flush_interval -1
	}
}
```

Or with nginx:

```nginx
server {
    listen 10.0.0.5:8443 ssl;
    server_name db.internal;
    ssl_certificate        /etc/nginx/tls/db.pem;
    ssl_certificate_key    /etc/nginx/tls/db.key;
    ssl_protocols          TLSv1.3;
    ssl_client_certificate /etc/nginx/tls/ca.pem;
    ssl_verify_client      on;

    location / {
        proxy_pass http://127.0.0.1:8123;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_buffering off;
        proxy_request_buffering off;
        proxy_read_timeout 300s;
        client_max_body_size 0;  # inserts can be large; only losscape gets this far
    }
}
```

ClickHouse can also serve HTTPS itself (`https_port`, with its `openSSL` settings) if you'd
rather not run a proxy. Either way, on the losscape server:

```sh
CLICKHOUSE_URL=https://db.internal:8443
CLICKHOUSE_USER=losscape
CLICKHOUSE_PASSWORD=…
CLICKHOUSE_CA_CERT=/etc/losscape/tls/ca.pem
CLICKHOUSE_CLIENT_CERT=/etc/losscape/tls/losscape.pem
CLICKHOUSE_CLIENT_KEY=/etc/losscape/tls/losscape.key
```

With `CLICKHOUSE_CA_CERT`, only certificates from that CA are trusted (not the public ones);
without it, the public ones are.

**The firewall** of the database machine, with `ufw` for instance (or the same in `nftables`, or
your cloud's security groups):

```sh
sudo ufw default deny incoming
sudo ufw allow from 10.0.0.4 to any port 5432,8443 proto tcp
sudo ufw allow from <your admin network> to any port 22 proto tcp
sudo ufw enable
```

## Check what's open

On each machine, what listens, and on which address (`0.0.0.0` and `*` are every address):

```sh
sudo ss -ltnup
```

From another machine: `nmap -Pn -p- losscape.example.com` should show 443 only. With Docker,
published ports bypass `ufw`: what's open is what `docker compose ps` lists under PORTS, which
with `deploy/compose.https.yaml` is 443 only.
