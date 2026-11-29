# Before opening it to others

A new server listens on its own machine only. Before others can reach it:

1. **Create your account first.** The setup token keeps others from doing it before you, but
   there's no reason to leave it open. To choose the token instead of reading it from the log, for
   an automated deployment, set `LOSSCAPE_SETUP_TOKEN`.
2. **Set database passwords, before the very first start.** They're fixed when the databases
   are created. Copy [`deploy/env.example`](../../deploy/env.example) to `.env`, then `openssl rand -hex 32` for each of
   `LOSSCAPE_POSTGRES_PASSWORD` and `LOSSCAPE_CLICKHOUSE_PASSWORD`. The defaults are only
   protected by the databases being unreachable from outside.
3. **Use [HTTPS](https.md)**, or passwords and API keys cross the network in the clear.
4. **Decide who can sign up.** With `LOSSCAPE_SIGNUP=closed`, nobody can create an account
   after the first, except through a linked external sign-in. By default anyone who can reach
   the server can.
5. **Know the password policy.** Any non-empty password is accepted; people see a strength
   estimate and advice. If you need more than that, use external sign-in.
6. **Decide on an administrator.** It owns every project. With `LOSSCAPE_ADMIN=forbidden`
   there's none: the first account is like the others, and an administrator account from before
   can't sign in, nor use its sessions or API keys. Allowed again with no administrator, the
   server prints a setup token at startup (or takes `LOSSCAPE_SETUP_TOKEN`), and an account
   becomes administrator with it (Settings, Account): nobody does without it.
7. **Decide who creates projects.** Anyone signed in, by default. With
   `LOSSCAPE_PROJECTS=approval`, people ask for one, and the administrator accepts or rejects it
   (Settings, Administration); accepted, it's owned by who asked. With `LOSSCAPE_ADMIN=forbidden`
   too, projects are locked: nobody can create one. That's a way to lock a server down: create
   the administrator and the projects, then forbid admin; to add a project later, restart with
   `LOSSCAPE_ADMIN=allowed`, add it, and lock again.

Each of these is a setting: [Server settings](settings.md) lists them all.
