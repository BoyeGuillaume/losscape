# The command line

The SDK installs a `losscape` command, for saving your server and API key once, checking them, and
uploading runs left on your machine.

```sh
losscape login https://losscape.example.com
losscape status
losscape sync
```

## losscape login

Saves a server and an API key, used from then on by `lsc.init()`, `lsc.Api()` and `losscape sync`
when none is given.

```sh
losscape login https://losscape.example.com
```

```text
Create a key at https://losscape.example.com/settings#api-keys, then paste it here.
API key:
Logged in to https://losscape.example.com as ada. Saved in /home/ada/.config/losscape/credentials.json.
```

Create the key in the web interface, under Settings, API keys. It's shown only once.

- **The server**: without it, `login` asks, offering the one in use. A name without `https://`
  gets it added (`losscape.example.com` is `https://losscape.example.com`), except `localhost`,
  `127.*` and `[::1]`, which get `http://`. A trailing `/` is dropped.
- **The key** is asked for without showing it. In a script, give it on standard input rather than
  as `--api-key`, which would stay in your shell's history:

  ```sh
  echo "$LOSSCAPE_API_KEY" | losscape login https://losscape.example.com
  ```

- **It's checked first**: a key the server doesn't take is not saved, and `login` exits with 1.
  If the server speaks another protocol version than this SDK, a warning says runs won't upload
  until one of them is upgraded.
- **One key per server**: logging in to a second server keeps the first's key, and makes the new
  server the one used when none is named. Pass `server=` (or `--server`, or set
  `LOSSCAPE_SERVER`) to use the other one, with its saved key.

With `LOSSCAPE_SERVER` or `LOSSCAPE_API_KEY` set in the shell, `login` says so: they win over what
it saved.

## losscape logout

Forgets the key saved for a server: the one in use, or the one named.

```sh
losscape logout
losscape logout https://losscape.example.com
```

```text
Forgot the key for https://losscape.example.com. It still works until revoked: https://losscape.example.com/settings#api-keys
```

The key itself still works: revoke it in the web interface if it could have leaked. If it was the
server used by default, another saved one becomes the default, if there is one. Without a key
saved for that server, `logout` exits with 1.

## losscape status

Says which server and key would be used, where each comes from, and whether they work:

```sh
losscape status
```

```text
server   https://losscape.example.com  (losscape login (/home/ada/.config/losscape/credentials.json))
API key  df_3kQ9…  (losscape login (/home/ada/.config/losscape/credentials.json))
SDK      0.2.2, protocol 1
user     ada
```

Only the start of the key is shown. Each comes from `argument`, an environment variable
(`LOSSCAPE_SERVER`, `LOSSCAPE_API_KEY`), `losscape login`, or, for the server, `default`
(`http://localhost:8080`). If the key doesn't work, the last line says why instead of the user,
and it exits with 1; it also exits with 1 when there's no key.

## losscape sync

Uploads the runs left in the local log: offline runs, runs whose server was down, runs of a
process that was killed.

```sh
losscape sync
losscape sync --dir /scratch/ada/.losscape
```

| Option | Default |
|---|---|
| `--dir` | `LOSSCAPE_DIR`, else `./.losscape` |
| `--server` | as for `lsc.init()`: below |
| `--api-key` | as for `lsc.init()`: below |

It prints a line per run, `uploaded`, `in_use` or `failed` with why, and exits with 1 if one
failed. What it does with each: [Uploading with losscape
sync](offline.md#uploading-with-losscape-sync).

`losscape --version` prints the SDK's version.

## Where the server and key come from

`lsc.init()`, `lsc.Api()` and `losscape sync` take the server, and the key, from the first of:

1. **An argument**: `server=` and `api_key=`, or `--server` and `--api-key`.
2. **The environment**: `LOSSCAPE_SERVER` and `LOSSCAPE_API_KEY`.
3. **What `losscape login` saved**: the default server, and the key saved for the server chosen
   above.
4. For the server only, `http://localhost:8080`.

The two are found separately: `LOSSCAPE_SERVER` with a key saved by `losscape login` for that
server works, as does a saved server with `LOSSCAPE_API_KEY`. Without a key, `lsc.init()` and
`lsc.Api()` raise `ValueError`, unless the run is offline or disabled.

On a shared or batch machine, where nobody runs `login`, set the environment variables in the job.

## Where credentials are saved

In `credentials.json`, in:

- `LOSSCAPE_CONFIG_DIR`, if set;
- else `%APPDATA%\losscape` on Windows;
- else `$XDG_CONFIG_HOME/losscape`, that is `~/.config/losscape` by default.

The file is readable by you only, and its folder too; it's never left half-written. It holds
each server's key and user name, and which server is the default:

```json
{
  "servers": {
    "https://losscape.example.com": {"api_key": "df_...", "user": "ada"}
  },
  "default": "https://losscape.example.com"
}
```

For a server with a certificate from your own CA, the machine must trust that CA: see
[HTTPS](../server/https.md).
