# Deploying WorkforceOS (Render + Neon, free plans)

One Docker image runs everything: FastAPI serves the API under `/api` and the built React app on every other path,
so the site and the API share one HTTPS address and the session cookie never crosses sites.

```
Browser ──HTTPS──► Render (load balancer) ──► container: uvicorn ── FastAPI ──► Neon PostgreSQL
                                                  /api/*  → API          (restricted app user)
                                                  /*      → React app
```

On every start the container runs `alembic upgrade head` (as the database owner), then the app (as the restricted
user). Render rebuilds and deploys on every push to `main`.

Free-plan limits: the service sleeps after 15 idle minutes (the next visit takes about a minute), and there are no
automatic backups. Check Render's and Neon's current terms when you sign up.

## 1. Neon: the database

1. Sign up at neon.com and create a project (PostgreSQL 16 or newer, the region nearest your users).
2. On the project's dashboard, open **Connect**, turn **Connection pooling off** (the app sets per-connection
   limits that the pooler doesn't pass on), and copy the connection string. It belongs to the database **owner**
   (`neondb_owner`). This is your **owner URL**; treat it like a password.

## 2. Your computer: schema, app user, first administrator

In `backend/`, with the virtual environment active (`source .venv/bin/activate`). Put the owner URL in single quotes.

```bash
export OWNER_URL='postgresql://neondb_owner:...@....neon.tech/neondb?sslmode=require'
```

Create the tables:

```bash
DATABASE_URL="$OWNER_URL" APP_ENV=development alembic upgrade head
```

Create the restricted user the app connects as. It prints the app's `DATABASE_URL`; keep it for step 3:

```bash
DATABASE_URL="$OWNER_URL" APP_ENV=development python -m app.setup_app_user
```

Create your Super Administrator account (it asks for a password):

```bash
DATABASE_URL="$OWNER_URL" APP_ENV=development python -m app.create_admin --email you@example.com --name "Your Name"
```

Generate the audit-log signing key, and keep it for step 3:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Then close the terminal, or run `unset OWNER_URL`, so the owner URL doesn't stay in your shell.

## 3. Render: the app

1. Sign up at render.com with GitHub, and give Render access to this repository.
2. **New → Blueprint**, pick the repository. Render reads `render.yaml` and creates the free web service
   `workforceos`. Its address is `https://workforceos.onrender.com` (or similar, if the name is taken).
3. Render asks for the secret values:

   | Variable | Value |
   |---|---|
   | `DATABASE_URL` | the URL printed by `app.setup_app_user` |
   | `MIGRATION_DATABASE_URL` | the owner URL |
   | `AUDIT_HMAC_KEY` | the key from step 2 |
   | `FRONTEND_ORIGINS` | the service address, e.g. `https://workforceos.onrender.com` (no trailing slash) |
   | `PUBLIC_APP_URL` | the same address |

   If you don't know the address yet, enter your best guess, then correct both values under **Environment** once
   the service exists. Saving restarts it.
4. Wait for the first deploy, open the address, and sign in with the account from step 2.

`render.yaml` also sets `APP_ENV=production`, `REGISTRATION_ENABLED=false` (invitations only) and
`FORWARDED_ALLOW_IPS=*`. The last one lets the app see visitors' real addresses for rate limits and the audit
log. It's safe on Render because only Render's load balancer can reach the container; anywhere else, set it to your
proxy's address instead.

If a setting is unsafe, the app refuses to start and the log says which one (`app/config.py`, `production_problems`).

## E-mail (optional)

Without e-mail the site works as before: administrators copy invitation and reset links by hand, and
**Forgot password?** tells people to ask an administrator. With e-mail, WorkforceOS also sends:

- invitations and administrator-made reset links (the link is still shown to the administrator, as a fallback);
- **Forgot password?** links, which people request themselves from the sign-in page (3 per address per hour);
- leave notifications: new requests to everyone who can approve leave, and the decision to the employee.

Set these under **Environment** in Render (empty `EMAIL_BACKEND` means no e-mail):

| Setting | Value |
|---|---|
| `EMAIL_BACKEND` | `resend` or `brevo` (HTTPS APIs, both have free tiers), or `smtp` |
| `EMAIL_FROM` | the sender, e.g. `WorkforceOS <hr@your-domain.com>`, on an address or domain the provider has verified |
| `EMAIL_API_KEY` | the provider's API key (`resend` / `brevo`) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_SECURITY` | for `smtp` only (`starttls`, `ssl` or `none`) |

Some free hosts block outgoing SMTP ports, which is why the HTTPS API options exist; prefer them on Render's free
plan. E-mails go out just after the page answers, so a slow or failing provider never breaks a request: failures
are logged (without the message) and the link the administrator sees still works. Check your provider's free-tier
limits and sender rules before relying on it.

## Updating

Merge into `main`: GitHub runs CI, Render builds the new image, migrations run on start, and the new version goes
live. A failed build or start leaves the previous version running, and **Rollback** in Render returns to an earlier
deploy (database changes are not rolled back).

After a migration that adds a special table (like the audit log), re-run `python -m app.setup_app_user` as in step 2,
then update `DATABASE_URL` in Render: the command sets a new password each time.

## Known limitations of this setup

* **The owner's password is in the running service**, because migrations run on start. Running migrations from CI
  instead keeps it out of the app; that's a planned improvement.
* **No backups** on the free plans. `backend/scripts/backup_db.sh` can back up Neon from your computer
  (`MIGRATION_DATABASE_URL` set to the owner URL); your `pg_dump` must be the same major version as Neon's
  PostgreSQL, or newer.
* **Rate limits are kept in memory**: correct for one instance, and they reset when the free service sleeps.
* **Sign-in needs memory**: each password check uses 64 MB (Argon2id). The free instance has 512 MB, so many
  simultaneous sign-ins could exhaust it.
