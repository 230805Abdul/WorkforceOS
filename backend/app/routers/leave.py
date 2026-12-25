"""Leave management: leave types, requests, approvals and balances.

* Employees request and cancel their OWN leave under /api/me/leave (no employee id in the URL, like /api/me/employee).
* HR (leave:read / leave:manage) sees everyone's requests and approves or rejects them under /api/leave.
* `days` counts working days (Monday-Friday) between the start and end dates, both included. Public holidays are not
  modelled yet. A request must stay within one calendar year, so each year's balance is simply the sum of its requests.
* Balance = the leave type's yearly allowance - approved days - pending days. Pending days count too, so nobody can
  queue up more requests than their allowance.
"""
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, contains_eager

from app.auth.dependencies import Auth, require, require_any
from app import email as mail
from app.auth.models import Permission, RolePermission, User, UserRole
from app.audit import actor_from, field_changes, record_event
from app.db import get_db
from app.errors import ApiError
from app.ids import parse_id, public_id
from app.models import Employee, LeaveRequest, LeaveType, utcnow
from app.schemas import (LeaveBalance, LeaveDecisionIn, LeaveRequestIn, LeaveRequestOut, LeaveStatus, LeaveTypeIn, LeaveTypeOut,
                         MyLeave, Page)
from app.services import PageParams, empty_result, field_error, get_employee_or_404, like, log_activity, order_by, paginate
from app.validation import SearchQuery

router = APIRouter(tags=["leave"])

ACTIVE = (LeaveStatus.pending.value, LeaveStatus.approved.value)  # statuses that occupy days and count against balances
MAX_DAYS_PER_REQUEST = 60


def working_days(start: date, end: date) -> int:
    """Monday-Friday days from start to end, both included."""
    if end < start:
        return 0
    total = (end - start).days + 1
    weeks, extra = divmod(total, 7)
    days = weeks * 5
    for i in range(extra):
        if (start + timedelta(days=weeks * 7 + i)).weekday() < 5:
            days += 1
    return days


# ---------- response builders ----------
def _requests_query():
    return (select(LeaveRequest, User.full_name)
            .join(LeaveRequest.employee).join(Employee.department).join(LeaveRequest.leave_type)
            .outerjoin(User, User.id == LeaveRequest.decided_by_user_id)
            .options(contains_eager(LeaveRequest.employee).contains_eager(Employee.department), contains_eager(LeaveRequest.leave_type)))


def _request_dict(r: LeaveRequest, decided_by: str | None) -> dict:
    e = r.employee
    return {
        "id": public_id("leave_request", r.id), "employee_id": public_id("employee", e.id),
        "employee_name": f"{e.first_name} {e.last_name}", "employee_code": e.employee_code, "department": e.department.name,
        "leave_type_id": public_id("leave_type", r.leave_type_id), "leave_type": r.leave_type.name,
        "start_date": r.start_date, "end_date": r.end_date, "days": r.days, "reason": r.reason, "status": r.status,
        "decided_by": decided_by, "decided_at": r.decided_at, "decision_note": r.decision_note, "created_at": r.created_at,
    }


def _request_out(db: Session, r: LeaveRequest) -> dict:
    row = db.execute(_requests_query().where(LeaveRequest.id == r.id).execution_options(populate_existing=True)).one()
    return _request_dict(*row)


def _type_dict(t: LeaveType) -> dict:
    return {"id": public_id("leave_type", t.id), "name": t.name, "code": t.code, "days_per_year": t.days_per_year,
            "is_paid": t.is_paid, "is_active": t.is_active, "created_at": t.created_at}


def _days_taken(db: Session, employee_id: int, year: int) -> dict[int, dict[str, int]]:
    """{leave_type_id: {"approved": n, "pending": n}} for one employee and calendar year."""
    rows = db.execute(
        select(LeaveRequest.leave_type_id, LeaveRequest.status, func.sum(LeaveRequest.days))
        .where(LeaveRequest.employee_id == employee_id, LeaveRequest.status.in_(ACTIVE),
               LeaveRequest.start_date >= date(year, 1, 1), LeaveRequest.start_date <= date(year, 12, 31))
        .group_by(LeaveRequest.leave_type_id, LeaveRequest.status)).all()
    taken: dict[int, dict[str, int]] = {}
    for type_id, status, days in rows:
        taken.setdefault(type_id, {"approved": 0, "pending": 0})[status] = int(days or 0)
    return taken


def balances(db: Session, employee_id: int, year: int) -> list[dict]:
    taken = _days_taken(db, employee_id, year)
    out = []
    for t in db.scalars(select(LeaveType).order_by(func.lower(LeaveType.name))).all():
        used, pending = taken.get(t.id, {}).get("approved", 0), taken.get(t.id, {}).get("pending", 0)
        if not t.is_active and not used and not pending:
            continue  # retired types only show up while they still matter for this year
        remaining = None if t.days_per_year is None else t.days_per_year - used - pending
        out.append({"leave_type_id": public_id("leave_type", t.id), "leave_type": t.name, "is_paid": t.is_paid,
                    "allowance": t.days_per_year, "used": used, "pending": pending, "remaining": remaining})
    return out


# ---------- shared rules ----------
def _get_type_or_404(db: Session, type_id: str) -> LeaveType:
    pk = parse_id("leave_type", type_id)
    t = db.get(LeaveType, pk) if pk else None
    if t is None:
        raise ApiError(404, "Leave type not found")
    return t


def _get_request_or_404(db: Session, request_id: str, *, lock: bool = False) -> LeaveRequest:
    pk = parse_id("leave_request", request_id)
    r = db.get(LeaveRequest, pk, with_for_update=lock) if pk else None
    if r is None:
        raise ApiError(404, "Leave request not found")
    return r


def _check_overlap(db: Session, employee_id: int, start: date, end: date, ignore_pk: int | None = None) -> None:
    stmt = select(LeaveRequest).where(LeaveRequest.employee_id == employee_id, LeaveRequest.status.in_(ACTIVE),
                                      LeaveRequest.start_date <= end, LeaveRequest.end_date >= start)
    if ignore_pk is not None:
        stmt = stmt.where(LeaveRequest.id != ignore_pk)
    clash = db.scalars(stmt.limit(1)).first()
    if clash is not None:
        raise ApiError(409, f"These dates overlap your {clash.status} leave from {clash.start_date:%d %b %Y} to {clash.end_date:%d %b %Y}.",
                       {"start_date": "Overlaps another leave request"}, code="leave_overlap")


def _check_balance(db: Session, employee_id: int, leave_type: LeaveType, year: int, days: int, *, count_pending: bool) -> None:
    if leave_type.days_per_year is None:
        return
    taken = _days_taken(db, employee_id, year).get(leave_type.id, {})
    already = taken.get("approved", 0) + (taken.get("pending", 0) if count_pending else 0)
    left = leave_type.days_per_year - already
    if days > left:
        raise ApiError(422, f"Not enough {leave_type.name.lower()} left for {year}: {days} day{'s' if days != 1 else ''} "
                            f"requested, {max(left, 0)} available.", {"end_date": "More days than your remaining balance"},
                       code="insufficient_balance")


def _own_employee(db: Session, auth: Auth, *, lock: bool = False) -> Employee:
    employee = db.get(Employee, auth.user.employee_id, with_for_update=lock) if auth.user.employee_id else None
    if employee is None:
        raise ApiError(404, "No employee record is linked to your account yet. Ask HR or an administrator to link it.",
                       code="no_employee_record")
    return employee


# ---------- e-mail notifications ----------
MAX_APPROVER_EMAILS = 20


def _approvers(db: Session, exclude_employee_id: int) -> list[User]:
    """Active accounts that may approve leave (leave:manage), except the requester's own account."""
    return db.scalars(
        select(User).join(UserRole, UserRole.user_id == User.id)
        .join(RolePermission, RolePermission.role_id == UserRole.role_id)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(Permission.code == "leave:manage", User.status == "active",
               or_(User.employee_id.is_(None), User.employee_id != exclude_employee_id))
        .distinct().order_by(User.id).limit(MAX_APPROVER_EMAILS)).all()


def _employee_address(db: Session, employee: Employee) -> tuple[str, str]:
    """Where to tell an employee about their leave: their account's e-mail if they have one, else the HR record's."""
    account = db.scalar(select(User).where(User.employee_id == employee.id, User.status == "active"))
    return (account.email, account.full_name) if account else (employee.email, f"{employee.first_name} {employee.last_name}")


# ---------- leave types ----------
@router.get("/leave/types", response_model=list[LeaveTypeOut], dependencies=[Depends(require_any("leave:request", "leave:read"))])
def list_leave_types(include_inactive: bool = False, db: Session = Depends(get_db)):
    stmt = select(LeaveType).order_by(func.lower(LeaveType.name))
    if not include_inactive:
        stmt = stmt.where(LeaveType.is_active.is_(True))
    return [_type_dict(t) for t in db.scalars(stmt).all()]


def _ensure_unique_type(db: Session, payload: LeaveTypeIn, ignore_pk: int | None = None) -> None:
    errors = {}
    for field, column, value, message in (("name", func.lower(LeaveType.name), payload.name.lower(), "A leave type with this name already exists"),
                                          ("code", LeaveType.code, payload.code, "A leave type with this code already exists")):
        stmt = select(LeaveType.id).where(column == value)
        if ignore_pk is not None:
            stmt = stmt.where(LeaveType.id != ignore_pk)
        if db.scalar(stmt) is not None:
            errors[field] = message
    if errors:
        raise ApiError(409, "Please fix the highlighted fields.", errors)


@router.post("/leave/types", response_model=LeaveTypeOut, status_code=201, dependencies=[Depends(require("leave:manage"))])
def create_leave_type(payload: LeaveTypeIn, request: Request, db: Session = Depends(get_db)):
    _ensure_unique_type(db, payload)
    t = LeaveType(**payload.model_dump())
    db.add(t)
    db.flush()
    log_activity(db, "leave", f"Leave type '{t.name}' was created")
    db.commit()
    record_event("leave_type.created", category="employee", actor=actor_from(request), target=("leave_type", public_id("leave_type", t.id)),
                 metadata=payload.model_dump())
    return _type_dict(t)


@router.put("/leave/types/{type_id}", response_model=LeaveTypeOut, dependencies=[Depends(require("leave:manage"))])
def update_leave_type(type_id: str, payload: LeaveTypeIn, request: Request, db: Session = Depends(get_db)):
    t = _get_type_or_404(db, type_id)
    _ensure_unique_type(db, payload, ignore_pk=t.id)
    before = {field: getattr(t, field) for field in payload.model_dump()}
    for field, value in payload.model_dump().items():
        setattr(t, field, value)
    t.updated_at = utcnow()
    log_activity(db, "leave", f"Leave type '{t.name}' was updated")
    db.commit()
    changes = field_changes(before, payload.model_dump())
    if changes["fields"]:
        record_event("leave_type.updated", category="employee", actor=actor_from(request),
                     target=("leave_type", public_id("leave_type", t.id)), metadata=changes)
    return _type_dict(t)


@router.delete("/leave/types/{type_id}", status_code=204, dependencies=[Depends(require("leave:manage"))])
def delete_leave_type(type_id: str, request: Request, db: Session = Depends(get_db)):
    t = _get_type_or_404(db, type_id)
    used = db.scalar(select(func.count()).select_from(LeaveRequest).where(LeaveRequest.leave_type_id == t.id))
    if used:
        raise ApiError(409, f"Cannot delete '{t.name}': {used} leave request{'s' if used != 1 else ''} use it. Deactivate it instead.")
    target, name = ("leave_type", public_id("leave_type", t.id)), t.name
    log_activity(db, "leave", f"Leave type '{name}' was deleted")
    db.delete(t)
    db.commit()
    record_event("leave_type.deleted", category="employee", actor=actor_from(request), target=target, metadata={"name": name})
    return Response(status_code=204)


# ---------- self-service ----------
def _year(year: int | None) -> int:
    return year or date.today().year


@router.get("/me/leave", response_model=MyLeave)
def my_leave(year: int | None = Query(None, ge=2000, le=2100), auth: Auth = Depends(require("leave:request")),
             db: Session = Depends(get_db)):
    employee = _own_employee(db, auth)
    y = _year(year)
    rows = db.execute(_requests_query().where(LeaveRequest.employee_id == employee.id)
                      .order_by(LeaveRequest.start_date.desc(), LeaveRequest.id.desc())).all()
    return {"year": y, "employee_id": public_id("employee", employee.id), "balances": balances(db, employee.id, y),
            "requests": [_request_dict(*row) for row in rows]}


@router.post("/me/leave", response_model=LeaveRequestOut, status_code=201)
def request_leave(payload: LeaveRequestIn, background: BackgroundTasks, auth: Auth = Depends(require("leave:request")),
                  db: Session = Depends(get_db)):
    employee = _own_employee(db, auth, lock=True)  # row lock: two requests at once can't both pass the balance check
    if employee.employment_status == "terminated":
        raise ApiError(403, "Leave can't be requested for a terminated employee record.")
    leave_type = db.get(LeaveType, parse_id("leave_type", payload.leave_type_id) or 0)
    if leave_type is None or not leave_type.is_active:
        raise field_error("leave_type_id", "Choose an available leave type")
    start, end = payload.start_date, payload.end_date
    if end < start:
        raise field_error("end_date", "The end date can't be before the start date")
    if start.year != end.year:
        raise field_error("end_date", "A request can't cross into another year; split it into two requests")
    today = date.today()
    if start < today - timedelta(days=30):
        raise field_error("start_date", "Leave can only be requested up to 30 days back")
    if start.year > today.year + 1:
        raise field_error("start_date", "Leave can only be requested for this year and next year")
    days = working_days(start, end)
    if days == 0:
        raise field_error("end_date", "These dates contain no working days (Monday to Friday)")
    if days > MAX_DAYS_PER_REQUEST:
        raise field_error("end_date", f"One request can cover at most {MAX_DAYS_PER_REQUEST} working days")
    _check_overlap(db, employee.id, start, end)
    _check_balance(db, employee.id, leave_type, start.year, days, count_pending=True)
    r = LeaveRequest(employee_id=employee.id, leave_type_id=leave_type.id, start_date=start, end_date=end, days=days,
                     reason=payload.reason, status=LeaveStatus.pending.value)
    db.add(r)
    db.flush()
    log_activity(db, "leave", f"{employee.first_name} {employee.last_name} requested {days} day{'s' if days != 1 else ''} of {leave_type.name.lower()}")
    db.commit()
    record_event("leave.requested", category="employee", actor=auth.user, target=("leave_request", public_id("leave_request", r.id)),
                 metadata={"employee": public_id("employee", employee.id), "type": leave_type.code, "days": days,
                           "start": start.isoformat(), "end": end.isoformat()})
    name = f"{employee.first_name} {employee.last_name}"
    mail.send_later(background, *(mail.leave_requested(u.email, u.full_name, name, leave_type.name, start, end, days, payload.reason)
                                   for u in _approvers(db, employee.id)))
    return _request_out(db, r)


@router.post("/me/leave/{request_id}/cancel", response_model=LeaveRequestOut)
def cancel_my_leave(request_id: str, auth: Auth = Depends(require("leave:request")), db: Session = Depends(get_db)):
    employee = _own_employee(db, auth)
    r = _get_request_or_404(db, request_id, lock=True)
    if r.employee_id != employee.id:
        raise ApiError(404, "Leave request not found")  # someone else's request: don't reveal that it exists
    if r.status == LeaveStatus.pending.value or (r.status == LeaveStatus.approved.value and r.start_date > date.today()):
        previous = r.status
        r.status = LeaveStatus.cancelled.value
        r.updated_at = utcnow()
        log_activity(db, "leave", f"{employee.first_name} {employee.last_name} cancelled a leave request")
        db.commit()
        record_event("leave.cancelled", category="employee", actor=auth.user,
                     target=("leave_request", public_id("leave_request", r.id)), metadata={"previous_status": previous})
        return _request_out(db, r)
    if r.status == LeaveStatus.approved.value:
        raise ApiError(409, "Approved leave that has already started can't be cancelled. Ask HR to adjust it.")
    raise ApiError(409, f"This request is already {r.status}.")


# ---------- HR ----------
SortKey = Literal["start_date", "created_at", "employee", "days", "status"]


@router.get("/leave/requests", response_model=list[LeaveRequestOut] | Page[LeaveRequestOut], dependencies=[Depends(require("leave:read"))])
def list_leave_requests(
    status: LeaveStatus | None = None,
    employee_id: str | None = Query(None, max_length=40),
    leave_type_id: str | None = Query(None, max_length=40),
    search: SearchQuery = None,
    sort: SortKey = "start_date",
    order: Literal["asc", "desc"] = "desc",
    paging: PageParams = Depends(),
    db: Session = Depends(get_db),
):
    stmt = _requests_query()
    if status is not None:
        stmt = stmt.where(LeaveRequest.status == status.value)
    for kind, value, column in (("employee", employee_id, LeaveRequest.employee_id), ("leave_type", leave_type_id, LeaveRequest.leave_type_id)):
        if value:
            pk = parse_id(kind, value)
            if pk is None:
                return empty_result(paging)
            stmt = stmt.where(column == pk)
    if search and search.strip():
        q = search.strip()
        stmt = stmt.where(or_(like(Employee.first_name, q), like(Employee.last_name, q), like(Employee.employee_code, q),
                              like(Employee.first_name + " " + Employee.last_name, q)))
    sort_columns = {"start_date": [LeaveRequest.start_date], "created_at": [LeaveRequest.created_at],
                    "employee": [func.lower(Employee.last_name), func.lower(Employee.first_name)],
                    "days": [LeaveRequest.days], "status": [LeaveRequest.status]}
    stmt = stmt.order_by(*order_by(sort_columns[sort], order, LeaveRequest.id))
    return paginate(db, stmt, paging, _request_dict)


@router.get("/leave/balances", response_model=list[LeaveBalance], dependencies=[Depends(require("leave:read"))])
def employee_balances(employee_id: str = Query(..., max_length=40), year: int | None = Query(None, ge=2000, le=2100),
                      db: Session = Depends(get_db)):
    employee = get_employee_or_404(db, employee_id)
    return balances(db, employee.id, _year(year))


def _decide(request_id: str, payload: LeaveDecisionIn, auth: Auth, db: Session, approve: bool, background: BackgroundTasks) -> dict:
    r = _get_request_or_404(db, request_id, lock=True)
    if r.status != LeaveStatus.pending.value:
        raise ApiError(409, f"This request is already {r.status}.")
    if auth.user.employee_id is not None and r.employee_id == auth.user.employee_id:
        raise ApiError(403, "You can't approve or reject your own leave request.", code="own_request")
    if approve:
        db.get(Employee, r.employee_id, with_for_update=True)  # same lock as request_leave, so balances stay consistent
        _check_overlap(db, r.employee_id, r.start_date, r.end_date, ignore_pk=r.id)
        _check_balance(db, r.employee_id, r.leave_type, r.start_date.year, r.days, count_pending=False)
    r.status = (LeaveStatus.approved if approve else LeaveStatus.rejected).value
    r.decided_by_user_id, r.decided_at, r.decision_note = auth.user.id, utcnow(), payload.note
    r.updated_at = utcnow()
    e = r.employee
    log_activity(db, "leave", f"Leave for {e.first_name} {e.last_name} ({r.days} day{'s' if r.days != 1 else ''}) was {r.status}")
    db.commit()
    record_event(f"leave.{r.status}", category="employee", actor=auth.user, target=("leave_request", public_id("leave_request", r.id)),
                 metadata={"employee": public_id("employee", r.employee_id), "days": r.days})
    to, name = _employee_address(db, e)
    mail.send_later(background, mail.leave_decided(to, name, r.status, r.leave_type.name, r.start_date, r.end_date, r.days,
                                                     auth.user.full_name, payload.note))
    return _request_out(db, r)


@router.post("/leave/requests/{request_id}/approve", response_model=LeaveRequestOut)
def approve_leave(request_id: str, background: BackgroundTasks, payload: LeaveDecisionIn | None = None,
                  auth: Auth = Depends(require("leave:manage")), db: Session = Depends(get_db)):
    return _decide(request_id, payload or LeaveDecisionIn(), auth, db, approve=True, background=background)


@router.post("/leave/requests/{request_id}/reject", response_model=LeaveRequestOut)
def reject_leave(request_id: str, background: BackgroundTasks, payload: LeaveDecisionIn | None = None,
                  auth: Auth = Depends(require("leave:manage")), db: Session = Depends(get_db)):
    return _decide(request_id, payload or LeaveDecisionIn(), auth, db, approve=False, background=background)
