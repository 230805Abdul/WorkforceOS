"""Create (or re-password) the restricted database user the running app connects as, on any PostgreSQL, including
hosted ones like Neon where there is no `sudo -u postgres`. Run it from your own computer:

    cd backend && source .venv/bin/activate
    DATABASE_URL='<owner connection string>' APP_ENV=development python -m app.setup_app_user

It connects as the database OWNER (MIGRATION_DATABASE_URL, else DATABASE_URL), creates the role `workforceos_app` with a new random
password, grants it only what the app needs (scripts/grant_app_privileges.sql), and prints the DATABASE_URL to give
the app. Safe to run again: it then just sets a new password and re-applies the grants (needed after migrations that
add special tables, like the audit log). Run `alembic upgrade head` first, so the tables exist.
"""
import argparse
import re
import secrets
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.engine import make_url

from app.config import MIGRATION_DATABASE_URL
from app.db import make_engine

GRANTS = Path(__file__).resolve().parents[1] / "scripts" / "grant_app_privileges.sql"
ROLE_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def grant_statements(db: str, owner: str, app: str) -> list[str]:
    """grant_app_privileges.sql with its psql variables (:"db", :"owner", :"app") filled in, one statement each."""
    sql = GRANTS.read_text()
    for var, value in (("db", db), ("owner", owner), ("app", app)):
        sql = sql.replace(f':"{var}"', quote_ident(value))
    lines = [line.split("--", 1)[0] for line in sql.splitlines() if not line.lstrip().startswith("\\")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--app-user", default="workforceos_app", help="name of the restricted role (default: %(default)s)")
    args = parser.parse_args()
    if not ROLE_NAME.match(args.app_user):
        parser.error("--app-user: use lowercase letters, digits and _ only")

    owner_url = make_url(MIGRATION_DATABASE_URL)
    if owner_url.get_backend_name() != "postgresql":
        parser.error("MIGRATION_DATABASE_URL must point to PostgreSQL")
    if owner_url.username == args.app_user:
        parser.error("MIGRATION_DATABASE_URL must be the database OWNER, not the app user")

    password = secrets.token_urlsafe(24)
    engine = make_engine(MIGRATION_DATABASE_URL)
    with engine.begin() as conn:
        if "audit_events" not in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars().all():
            raise SystemExit("The tables don't exist yet. Run `alembic upgrade head` first.")
        role = quote_ident(args.app_user)
        exists = conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": args.app_user}).scalar()
        # Passwords can't be bound parameters in CREATE/ALTER ROLE; token_urlsafe only produces [A-Za-z0-9_-].
        # Only a superuser may restate NOSUPERUSER etc., so an existing role just gets its new password.
        attributes = "" if exists else " NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION"
        try:
            conn.execute(text(f"{'ALTER' if exists else 'CREATE'} ROLE {role} WITH LOGIN PASSWORD '{password}'{attributes}"))
        except DBAPIError as exc:  # the database's reason only: the failed statement would show the password
            raise SystemExit(f"Could not {'update' if exists else 'create'} the role {args.app_user}: {exc.orig}") from None
        for statement in grant_statements(owner_url.database, owner_url.username, args.app_user):
            conn.execute(text(statement))

    app_url = owner_url.set(username=args.app_user, password=password).render_as_string(hide_password=False)
    print(f"{'Updated' if exists else 'Created'} the database user {args.app_user} and granted its privileges.\n")
    print("Give the app this DATABASE_URL (it contains a password: store it only as a secret, e.g. in Render):\n")
    print(f"  {app_url}\n")
    print("Keep MIGRATION_DATABASE_URL set to the owner's connection string (used only by `alembic`).")


if __name__ == "__main__":
    main()
