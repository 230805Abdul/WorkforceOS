"""self-service password reset: allow auth_attempts.kind = 'forgot' (rate limiting of "Forgot password?" requests)

Migrations are frozen snapshots: never import app code here.
"""
import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

_EMAIL_INDEX = "ix_auth_attempts_kind_email_created"


def _set_kinds(kinds: str) -> None:
    if op.get_bind().dialect.name == "sqlite":
        # SQLite can't alter a constraint: batch mode rebuilds the table. It can't reflect the expression index on
        # lower(email), so drop it first and put it back afterwards.
        op.drop_index(_EMAIL_INDEX, table_name="auth_attempts")
        with op.batch_alter_table("auth_attempts", recreate="always") as batch:
            batch.drop_constraint(op.f("ck_auth_attempts_kind_valid"), type_="check")
            batch.create_check_constraint(op.f("ck_auth_attempts_kind_valid"), f"kind IN ({kinds})")
        op.create_index(_EMAIL_INDEX, "auth_attempts", ["kind", sa.text("lower(email)"), "created_at"], unique=False)
    else:
        op.drop_constraint(op.f("ck_auth_attempts_kind_valid"), "auth_attempts", type_="check")
        op.create_check_constraint(op.f("ck_auth_attempts_kind_valid"), "auth_attempts", f"kind IN ({kinds})")


def upgrade() -> None:
    _set_kinds("'login', 'register', 'reset', 'forgot'")


def downgrade() -> None:
    op.execute("DELETE FROM auth_attempts WHERE kind = 'forgot'")
    _set_kinds("'login', 'register', 'reset'")
