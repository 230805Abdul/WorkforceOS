"""leave management: leave_types, leave_requests, default leave types, leave:* permissions

DATA MIGRATION as well. Frozen copies of the values at the time of writing (migrations must never import app code).
The new permissions are granted to the BUILT-IN roles only; custom roles are left for an administrator to adjust.
"""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

PERMISSIONS = [
    ("leave:read", "Leave", "View everyone's leave requests and balances"),
    ("leave:manage", "Leave", "Approve or reject leave requests and manage leave types"),
    ("leave:request", "Self-service", "Request and cancel your own leave and see your own balances"),
]
GRANTS = {
    "super_admin": ["leave:read", "leave:manage", "leave:request"],
    "hr_admin": ["leave:read", "leave:manage", "leave:request"],
    "hr_manager": ["leave:read", "leave:manage", "leave:request"],
    "recruiter": ["leave:request"],
    "employee": ["leave:request"],
}
LEAVE_TYPES = [  # name, code, days_per_year (None = no limit), is_paid
    ("Annual leave", "ANNUAL", 20, True),
    ("Sick leave", "SICK", 10, True),
    ("Unpaid leave", "UNPAID", None, False),
]


def upgrade() -> None:
    op.create_table(
        "leave_types",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column("days_per_year", sa.Integer(), nullable=True),
        sa.Column("is_paid", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("days_per_year IS NULL OR days_per_year BETWEEN 0 AND 365", name=op.f("ck_leave_types_days_per_year_range")),
        sa.CheckConstraint("code = upper(code)", name=op.f("ck_leave_types_code_uppercase")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_leave_types")),
        sa.UniqueConstraint("code", name=op.f("uq_leave_types_code")),
    )
    op.create_index("uq_leave_types_name_lower", "leave_types", [sa.text("lower(name)")], unique=True)
    op.create_table(
        "leave_requests",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("employee_id", sa.Integer(), nullable=False),
        sa.Column("leave_type_id", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("days", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("decided_by_user_id", sa.Integer(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("end_date >= start_date", name=op.f("ck_leave_requests_dates_ordered")),
        sa.CheckConstraint("days >= 1", name=op.f("ck_leave_requests_days_positive")),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected', 'cancelled')", name=op.f("ck_leave_requests_status_valid")),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name=op.f("fk_leave_requests_employee_id_employees"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["leave_type_id"], ["leave_types.id"], name=op.f("fk_leave_requests_leave_type_id_leave_types"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["decided_by_user_id"], ["users.id"], name=op.f("fk_leave_requests_decided_by_user_id_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_leave_requests")),
    )
    op.create_index("ix_leave_requests_employee_dates", "leave_requests", ["employee_id", "start_date"], unique=False)
    op.create_index(op.f("ix_leave_requests_leave_type_id"), "leave_requests", ["leave_type_id"], unique=False)
    op.create_index(op.f("ix_leave_requests_status"), "leave_requests", ["status"], unique=False)

    now = datetime.now(timezone.utc)
    leave_types = sa.table("leave_types", sa.column("name", sa.String), sa.column("code", sa.String), sa.column("days_per_year", sa.Integer),
                           sa.column("is_paid", sa.Boolean), sa.column("is_active", sa.Boolean),
                           sa.column("created_at", sa.DateTime), sa.column("updated_at", sa.DateTime))
    op.bulk_insert(leave_types, [{"name": n, "code": c, "days_per_year": d, "is_paid": p, "is_active": True, "created_at": now, "updated_at": now}
                                 for n, c, d, p in LEAVE_TYPES])

    bind = op.get_bind()
    permissions = sa.table("permissions", sa.column("id", sa.Integer), sa.column("code", sa.String),
                           sa.column("group", sa.String), sa.column("description", sa.String))
    roles = sa.table("roles", sa.column("id", sa.Integer), sa.column("name", sa.String), sa.column("is_system", sa.Boolean))
    links = sa.table("role_permissions", sa.column("role_id", sa.Integer), sa.column("permission_id", sa.Integer))
    op.bulk_insert(permissions, [{"code": c, "group": g, "description": d} for c, g, d in PERMISSIONS])
    perm_ids = dict(bind.execute(sa.select(permissions.c.code, permissions.c.id).where(permissions.c.code.like("leave:%"))).all())
    role_ids = dict(bind.execute(sa.select(roles.c.name, roles.c.id).where(roles.c.is_system.is_(True))).all())
    rows = [{"role_id": role_ids[name], "permission_id": perm_ids[code]} for name, codes in GRANTS.items() if name in role_ids for code in codes]
    if rows:
        op.bulk_insert(links, rows)


def downgrade() -> None:
    op.execute("DELETE FROM permissions WHERE code IN ('leave:read', 'leave:manage', 'leave:request')")  # role links CASCADE
    op.drop_table("leave_requests")
    op.drop_index("uq_leave_types_name_lower", table_name="leave_types")
    op.drop_table("leave_types")
