"""Database tables. If you change anything here, create a migration:  alembic revision --autogenerate -m "..."

Relationships at a glance (see docs/DATABASE.md for the diagram):

    departments 1 ──< jobs 1 ──< applications >── 1 candidates 1 ── 0..1 employees >── 1 departments

* Deleting a department that still has jobs or employees is RESTRICTED (the database refuses).
* Deleting a job or a candidate deletes their applications (CASCADE).
* Deleting a candidate who became an employee keeps the employee (the link is set to NULL).
"""
from datetime import date, datetime, timezone

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Index, Integer, String, Text, UniqueConstraint, false, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, UTCDateTime
from app.schemas import (ApplicationStatus, CandidateSource, EmploymentStatus, EmploymentType, InterviewKind, InterviewStatus,
                         JobStatus, LeaveStatus, Recommendation)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _one_of(column: str, enum_cls) -> str:
    return f"{column} IN ({', '.join(repr(m.value) for m in enum_cls)})"


def _sample_flag() -> Mapped[bool]:
    """True for records inserted by `python -m app.seed`, so they can always be told apart from real ones."""
    return mapped_column(Boolean, default=False, server_default=false())


class Department(Base):
    __tablename__ = "departments"
    __table_args__ = (CheckConstraint("code = upper(code)", name="code_uppercase"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    code: Mapped[str] = mapped_column(String(10), unique=True)
    description: Mapped[str | None] = mapped_column(String(500))
    is_sample: Mapped[bool] = _sample_flag()
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    # No cascade: the foreign keys use ON DELETE RESTRICT, and passive_deletes="all" stops SQLAlchemy
    # from trying to "helpfully" blank out children's department_id before the delete.
    jobs: Mapped[list["Job"]] = relationship(back_populates="department", passive_deletes="all")
    employees: Mapped[list["Employee"]] = relationship(back_populates="department", passive_deletes="all")


# Names are unique ignoring upper/lower case.
Index("uq_departments_name_lower", func.lower(Department.name), unique=True)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("openings BETWEEN 1 AND 50", name="openings_range"),
        CheckConstraint(_one_of("status", JobStatus), name="status_valid"),
        CheckConstraint(_one_of("employment_type", EmploymentType), name="employment_type_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="RESTRICT"), index=True)
    location: Mapped[str] = mapped_column(String(100))
    employment_type: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), index=True)
    openings: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(Text)
    is_sample: Mapped[bool] = _sample_flag()
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    department: Mapped[Department] = relationship(back_populates="jobs")
    # Deleting a job deletes its applications. The database does it (ON DELETE CASCADE);
    # passive_deletes tells SQLAlchemy not to load them first.
    applications: Mapped[list["Application"]] = relationship(back_populates="job", cascade="all, delete-orphan", passive_deletes=True)


class Candidate(Base):
    __tablename__ = "candidates"
    __table_args__ = (CheckConstraint(_one_of("source", CandidateSource), name="source_valid"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(20), index=True)
    is_sample: Mapped[bool] = _sample_flag()
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    applications: Mapped[list["Application"]] = relationship(back_populates="candidate", cascade="all, delete-orphan", passive_deletes=True)
    employee: Mapped["Employee | None"] = relationship(back_populates="candidate", uselist=False, passive_deletes=True)


# Email must be unique ignoring upper/lower case: "A@x.com" and "a@x.com" are the same person.
Index("uq_candidates_email_lower", func.lower(Candidate.email), unique=True)


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("candidate_id", "job_id", name="uq_applications_candidate_job"),  # one application per person per job
        CheckConstraint(_one_of("status", ApplicationStatus), name="status_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    candidate: Mapped[Candidate] = relationship(back_populates="applications")
    job: Mapped[Job] = relationship(back_populates="applications")


class Employee(Base):
    """A person who works here. Deliberately has NO login fields: in Phase 3 a separate `users` table will
    point at employees (users.employee_id, nullable), so not every employee needs an account."""

    __tablename__ = "employees"
    __table_args__ = (CheckConstraint(_one_of("employment_status", EmploymentStatus), name="employment_status_valid"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_code: Mapped[str] = mapped_column(String(20), unique=True)
    first_name: Mapped[str] = mapped_column(String(60))
    last_name: Mapped[str] = mapped_column(String(60))
    email: Mapped[str] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(20))
    job_title: Mapped[str] = mapped_column(String(120))
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="RESTRICT"), index=True)
    employment_status: Mapped[str] = mapped_column(String(20), index=True)
    joining_date: Mapped[date] = mapped_column(Date)
    # Set when the employee was created from a hired candidate. One candidate can become at most one employee.
    candidate_id: Mapped[int | None] = mapped_column(ForeignKey("candidates.id", ondelete="SET NULL"), unique=True)
    is_sample: Mapped[bool] = _sample_flag()
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    department: Mapped[Department] = relationship(back_populates="employees")
    candidate: Mapped[Candidate | None] = relationship(back_populates="employee")


Index("uq_employees_email_lower", func.lower(Employee.email), unique=True)


class LeaveType(Base):
    """A kind of leave (annual, sick...). `days_per_year` NULL means no yearly limit (e.g. unpaid leave).
    Inactive types stay for history but can't be requested any more."""

    __tablename__ = "leave_types"
    __table_args__ = (CheckConstraint("days_per_year IS NULL OR days_per_year BETWEEN 0 AND 365", name="days_per_year_range"),
                      CheckConstraint("code = upper(code)", name="code_uppercase"))

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    code: Mapped[str] = mapped_column(String(20), unique=True)
    days_per_year: Mapped[int | None] = mapped_column(Integer)
    is_paid: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


Index("uq_leave_types_name_lower", func.lower(LeaveType.name), unique=True)


class LeaveRequest(Base):
    """One leave request by one employee. `days` = working days (Mon-Fri) between start and end, both included.
    Deleting the employee deletes their requests; a leave type that has requests can't be deleted (deactivate it)."""

    __tablename__ = "leave_requests"
    __table_args__ = (CheckConstraint("end_date >= start_date", name="dates_ordered"),
                      CheckConstraint("days >= 1", name="days_positive"),
                      CheckConstraint(_one_of("status", LeaveStatus), name="status_valid"),
                      Index("ix_leave_requests_employee_dates", "employee_id", "start_date"))

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    leave_type_id: Mapped[int] = mapped_column(ForeignKey("leave_types.id", ondelete="RESTRICT"), index=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    days: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), index=True)
    # Who approved/rejected it. No relationship to users here: the auth package depends on this module, not the reverse.
    decided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    decision_note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    employee: Mapped[Employee] = relationship()
    leave_type: Mapped[LeaveType] = relationship()


class Interview(Base):
    """One interview for one application. Times are stored in UTC. Deleting the application deletes its interviews."""

    __tablename__ = "interviews"
    __table_args__ = (CheckConstraint("duration_minutes BETWEEN 15 AND 480", name="duration_range"),
                      CheckConstraint(_one_of("kind", InterviewKind), name="kind_valid"),
                      CheckConstraint(_one_of("status", InterviewStatus), name="status_valid"))

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    duration_minutes: Mapped[int] = mapped_column(Integer)
    location: Mapped[str | None] = mapped_column(String(300))  # a room, an address or a video-call link
    notes: Mapped[str | None] = mapped_column(String(1000))   # for the interviewers only, never sent to the candidate
    status: Mapped[str] = mapped_column(String(20), index=True)
    cancel_reason: Mapped[str | None] = mapped_column(String(500))
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    application: Mapped[Application] = relationship()
    panel: Mapped[list["InterviewPanelist"]] = relationship(back_populates="interview", cascade="all, delete-orphan",
                                                            order_by="InterviewPanelist.id")


class InterviewPanelist(Base):
    """One interviewer on one interview, with their feedback once they have given it."""

    __tablename__ = "interview_panelists"
    __table_args__ = (UniqueConstraint("interview_id", "user_id", name="uq_interview_panelists_interview_user"),
                      CheckConstraint("rating IS NULL OR rating BETWEEN 1 AND 5", name="rating_range"),
                      CheckConstraint(f"recommendation IS NULL OR {_one_of('recommendation', Recommendation)}",
                                      name="recommendation_valid"))

    id: Mapped[int] = mapped_column(primary_key=True)
    interview_id: Mapped[int] = mapped_column(ForeignKey("interviews.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    rating: Mapped[int | None] = mapped_column(Integer)
    recommendation: Mapped[str | None] = mapped_column(String(20))
    feedback: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    interview: Mapped[Interview] = relationship(back_populates="panel")


class ActivityLog(Base):
    """What the dashboard's 'Recent activity' feed shows."""

    __tablename__ = "activity_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
