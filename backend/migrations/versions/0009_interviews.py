"""interview scheduling: interviews, interview_panelists, interviews:* permissions

Frozen copies of the values at the time of writing (migrations must never import app code).
The new permissions are granted to the BUILT-IN roles only; custom roles are left for an administrator to adjust.
"""
import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

PERMISSIONS = [
    ("interviews:read", "Recruiting", "View all interviews and the interviewers' feedback"),
    ("interviews:manage", "Recruiting", "Schedule, reschedule, cancel and complete interviews"),
    ("interviews:feedback", "Self-service", "See the interviews you are on and give your feedback"),
]
ALL = ["interviews:read", "interviews:manage", "interviews:feedback"]
GRANTS = {"super_admin": ALL, "hr_admin": ALL, "hr_manager": ALL, "recruiter": ALL, "employee": ["interviews:feedback"]}


def upgrade() -> None:
    op.create_table(
        "interviews",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("application_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("location", sa.String(length=300), nullable=True),
        sa.Column("notes", sa.String(length=1000), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("cancel_reason", sa.String(length=500), nullable=True),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("duration_minutes BETWEEN 15 AND 480", name=op.f("ck_interviews_duration_range")),
        sa.CheckConstraint("kind IN ('phone', 'video', 'onsite', 'technical', 'final')", name=op.f("ck_interviews_kind_valid")),
        sa.CheckConstraint("status IN ('scheduled', 'completed', 'cancelled')", name=op.f("ck_interviews_status_valid")),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"], name=op.f("fk_interviews_application_id_applications"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], name=op.f("fk_interviews_created_by_user_id_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_interviews")),
    )
    op.create_index(op.f("ix_interviews_application_id"), "interviews", ["application_id"], unique=False)
    op.create_index(op.f("ix_interviews_starts_at"), "interviews", ["starts_at"], unique=False)
    op.create_index(op.f("ix_interviews_status"), "interviews", ["status"], unique=False)
    op.create_table(
        "interview_panelists",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("interview_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=True),
        sa.Column("recommendation", sa.String(length=20), nullable=True),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("rating IS NULL OR rating BETWEEN 1 AND 5", name=op.f("ck_interview_panelists_rating_range")),
        sa.CheckConstraint("recommendation IS NULL OR recommendation IN ('strong_yes', 'yes', 'no', 'strong_no')",
                           name=op.f("ck_interview_panelists_recommendation_valid")),
        sa.ForeignKeyConstraint(["interview_id"], ["interviews.id"], name=op.f("fk_interview_panelists_interview_id_interviews"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_interview_panelists_user_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_interview_panelists")),
        sa.UniqueConstraint("interview_id", "user_id", name="uq_interview_panelists_interview_user"),
    )
    op.create_index(op.f("ix_interview_panelists_user_id"), "interview_panelists", ["user_id"], unique=False)

    bind = op.get_bind()
    permissions = sa.table("permissions", sa.column("id", sa.Integer), sa.column("code", sa.String),
                           sa.column("group", sa.String), sa.column("description", sa.String))
    roles = sa.table("roles", sa.column("id", sa.Integer), sa.column("name", sa.String), sa.column("is_system", sa.Boolean))
    links = sa.table("role_permissions", sa.column("role_id", sa.Integer), sa.column("permission_id", sa.Integer))
    op.bulk_insert(permissions, [{"code": c, "group": g, "description": d} for c, g, d in PERMISSIONS])
    perm_ids = dict(bind.execute(sa.select(permissions.c.code, permissions.c.id).where(permissions.c.code.like("interviews:%"))).all())
    role_ids = dict(bind.execute(sa.select(roles.c.name, roles.c.id).where(roles.c.is_system.is_(True))).all())
    rows = [{"role_id": role_ids[name], "permission_id": perm_ids[code]} for name, codes in GRANTS.items() if name in role_ids for code in codes]
    if rows:
        op.bulk_insert(links, rows)


def downgrade() -> None:
    op.execute("DELETE FROM permissions WHERE code IN ('interviews:read', 'interviews:manage', 'interviews:feedback')")
    op.drop_table("interview_panelists")
    op.drop_table("interviews")
