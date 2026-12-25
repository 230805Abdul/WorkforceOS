"""Pydantic models = request validation + response shapes. (Database tables live in models.py.)"""
from datetime import date, datetime, timedelta
from enum import Enum
from typing import Annotated, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

from app.validation import STRICT, text

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    """One page of a list. Returned instead of a plain list when the request has a `page` parameter."""
    items: list[T]
    total: int      # matching rows across ALL pages (after search and filters)
    page: int       # 1-based
    page_size: int


class JobStatus(str, Enum):
    draft = "draft"
    open = "open"
    closed = "closed"
    archived = "archived"


class EmploymentType(str, Enum):
    full_time = "full_time"
    part_time = "part_time"
    contract = "contract"
    internship = "internship"


class InterviewKind(str, Enum):
    phone = "phone"
    video = "video"
    onsite = "onsite"
    technical = "technical"
    final = "final"


class InterviewStatus(str, Enum):
    scheduled = "scheduled"
    completed = "completed"
    cancelled = "cancelled"


class Recommendation(str, Enum):
    strong_yes = "strong_yes"
    yes = "yes"
    no = "no"
    strong_no = "strong_no"


class ApplicationStatus(str, Enum):
    applied = "applied"
    screening = "screening"
    interview = "interview"
    offer = "offer"
    hired = "hired"
    rejected = "rejected"


class CandidateSource(str, Enum):
    careers_page = "careers_page"
    referral = "referral"
    linkedin = "linkedin"
    agency = "agency"
    other = "other"


class EmploymentStatus(str, Enum):
    active = "active"
    on_leave = "on_leave"
    terminated = "terminated"


class LeaveStatus(str, Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    cancelled = "cancelled"


# Same rules as the original project's state machine: only forward moves, or reject.
VALID_TRANSITIONS: dict[str, list[str]] = {
    "applied": ["screening", "rejected"],
    "screening": ["interview", "rejected"],
    "interview": ["offer", "rejected"],
    "offer": ["hired", "rejected"],
    "hired": [],
    "rejected": [],
}

Str = text  # bounded, trimmed, no control characters (app/validation.py)
Phone = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9+()\-\s]{7,20}$")]


def _blank_to_none(v):
    return None if isinstance(v, str) and not v.strip() else v


# ---------- Departments ----------
class DepartmentIn(BaseModel):
    model_config = STRICT

    name: Str(2, 80)
    code: Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9]{2,10}$")]
    description: Str(1, 500, multiline=True) | None = None

    _blank = field_validator("description", mode="before")(_blank_to_none)


class DepartmentOut(DepartmentIn):
    model_config = ConfigDict(extra="ignore")  # responses: inherit the fields, not the strictness

    id: str
    is_sample: bool
    employees_count: int
    active_employees_count: int
    jobs_count: int
    created_at: datetime
    updated_at: datetime


# ---------- Jobs ----------
class JobIn(BaseModel):
    model_config = STRICT

    title: Str(3, 120)
    department_id: Str(1, 40)
    location: Str(1, 100)
    employment_type: EmploymentType = EmploymentType.full_time
    status: JobStatus = JobStatus.draft
    openings: int = Field(default=1, ge=1, le=50)
    description: Str(10, 4000, multiline=True)


class JobOut(JobIn):
    model_config = ConfigDict(extra="ignore")  # responses: inherit the fields, not the strictness

    id: str
    department: str  # the department's name, for display
    is_sample: bool
    created_at: datetime
    updated_at: datetime
    applications_count: int
    hired_count: int


# ---------- Candidates ----------
class CandidateIn(BaseModel):
    model_config = STRICT

    full_name: Str(2, 120)
    email: EmailStr
    phone: Phone | None = None
    source: CandidateSource = CandidateSource.other

    _blank = field_validator("phone", mode="before")(_blank_to_none)


class ApplicationOut(BaseModel):
    id: str
    candidate_id: str
    candidate_name: str
    candidate_email: str
    job_id: str
    job_title: str
    department_id: str
    department: str
    status: ApplicationStatus
    allowed_next: list[ApplicationStatus]
    employee_id: str | None  # set once the hired candidate has been turned into an employee
    created_at: datetime
    updated_at: datetime


class CandidateOut(CandidateIn):
    model_config = ConfigDict(extra="ignore")  # responses: inherit the fields, not the strictness

    id: str
    is_sample: bool
    created_at: datetime
    applications_count: int


class CandidateDetail(CandidateOut):
    applications: list[ApplicationOut]


# ---------- Applications ----------
class ApplicationIn(BaseModel):
    model_config = STRICT

    candidate_id: Str(1, 40)
    job_id: Str(1, 40)


class ApplicationStatusUpdate(BaseModel):
    model_config = STRICT

    status: ApplicationStatus


# ---------- Employees ----------
class EmployeeIn(BaseModel):
    model_config = STRICT

    employee_code: Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{1,19}$")]
    first_name: Str(1, 60)
    last_name: Str(1, 60)
    email: EmailStr
    phone: Phone | None = None
    job_title: Str(2, 120)
    department_id: Str(1, 40)
    employment_status: EmploymentStatus = EmploymentStatus.active
    joining_date: date

    _blank = field_validator("phone", mode="before")(_blank_to_none)

    @field_validator("joining_date")
    @classmethod
    def sensible_date(cls, v: date) -> date:
        if v < date(1950, 1, 1) or v > date.today() + timedelta(days=366):
            raise ValueError("Enter a realistic joining date")
        return v


class EmployeeCreate(EmployeeIn):
    candidate_id: Str(1, 40) | None = None  # only when turning a hired candidate into an employee


class EmployeeOut(EmployeeIn):
    model_config = ConfigDict(extra="ignore")  # responses: inherit the fields, not the strictness

    id: str
    full_name: str
    department: str
    candidate_id: str | None
    is_sample: bool
    created_at: datetime
    updated_at: datetime


# ---------- Leave ----------
class LeaveTypeIn(BaseModel):
    model_config = STRICT

    name: Str(2, 60)
    code: Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9_]{2,20}$")]
    days_per_year: int | None = Field(default=None, ge=0, le=365)  # None: no yearly limit
    is_paid: bool = True
    is_active: bool = True


class LeaveTypeOut(LeaveTypeIn):
    model_config = ConfigDict(extra="ignore")

    id: str
    created_at: datetime


class LeaveRequestIn(BaseModel):
    model_config = STRICT

    leave_type_id: Str(1, 40)
    start_date: date
    end_date: date
    reason: Str(1, 500, multiline=True) | None = None

    _blank = field_validator("reason", mode="before")(_blank_to_none)


class LeaveDecisionIn(BaseModel):
    model_config = STRICT

    note: Str(1, 500, multiline=True) | None = None

    _blank = field_validator("note", mode="before")(_blank_to_none)


class LeaveRequestOut(BaseModel):
    id: str
    employee_id: str
    employee_name: str
    employee_code: str
    department: str
    leave_type_id: str
    leave_type: str
    start_date: date
    end_date: date
    days: int
    reason: str | None
    status: LeaveStatus
    decided_by: str | None
    decided_at: datetime | None
    decision_note: str | None
    created_at: datetime


class LeaveBalance(BaseModel):
    leave_type_id: str
    leave_type: str
    is_paid: bool
    allowance: int | None   # None: no yearly limit
    used: int               # approved working days this year
    pending: int            # requested, not decided yet
    remaining: int | None   # allowance - used - pending


class MyLeave(BaseModel):
    year: int
    employee_id: str
    balances: list[LeaveBalance]
    requests: list[LeaveRequestOut]


# ---------- Interviews ----------
class InterviewIn(BaseModel):
    """Schedule (POST, with application_id) or reschedule (PUT, application_id ignored) an interview.
    `starts_at` must include a time zone (the browser sends its local time with the offset); it is stored in UTC."""
    model_config = STRICT

    application_id: Str(1, 40) | None = None
    kind: InterviewKind
    starts_at: datetime
    duration_minutes: int = Field(ge=15, le=480)
    location: Str(1, 300) | None = None
    notes: Str(1, 1000, multiline=True) | None = None
    interviewer_ids: list[Str(1, 40)] = Field(min_length=1, max_length=6)
    notify_candidate: bool = True

    _blank = field_validator("location", "notes", "application_id", mode="before")(_blank_to_none)

    @field_validator("starts_at")
    @classmethod
    def _aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("Include the time zone, e.g. 2027-03-01T14:00:00+01:00")
        return v


class InterviewCancelIn(BaseModel):
    model_config = STRICT

    reason: Str(1, 500, multiline=True) | None = None
    notify_candidate: bool = True

    _blank = field_validator("reason", mode="before")(_blank_to_none)


class FeedbackIn(BaseModel):
    model_config = STRICT

    rating: int = Field(ge=1, le=5)
    recommendation: Recommendation
    feedback: Str(1, 5000, multiline=True)


class PanelistOut(BaseModel):
    user_id: str
    name: str
    rating: int | None = None
    recommendation: Recommendation | None = None
    feedback: str | None = None
    submitted_at: datetime | None = None


class InterviewOut(BaseModel):
    id: str
    application_id: str
    candidate_id: str
    candidate_name: str
    job_id: str
    job_title: str
    application_status: ApplicationStatus
    kind: InterviewKind
    starts_at: datetime
    ends_at: datetime
    duration_minutes: int
    location: str | None
    notes: str | None
    status: InterviewStatus
    cancel_reason: str | None
    panel: list[PanelistOut]
    feedback_count: int
    created_at: datetime
    updated_at: datetime


class InterviewerOut(BaseModel):
    id: str
    name: str
    email: str
