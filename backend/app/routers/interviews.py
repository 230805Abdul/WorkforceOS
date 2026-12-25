"""Interview scheduling and feedback.

* Recruiting staff (interviews:read / interviews:manage) schedule, reschedule, cancel and complete interviews for an
  application under /api/interviews, and read every interviewer's feedback.
* Interviewers can be any active user. They see the interviews they are on, and give their own feedback, under
  /api/me/interviews (interviews:feedback); they never see the other interviewers' feedback there, so nobody is swayed.
* Times are stored in UTC; the browser shows them in local time. An interviewer can't be booked into two scheduled
  interviews that overlap.
* Scheduling an interview for an application that is still "applied" or "screening" moves it to "interview".
* The interviewers, and the candidate unless `notify_candidate` is false, are e-mailed when an interview is scheduled,
  moved or cancelled. Internal notes are never sent to the candidate.
"""
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app import email as mail
from app.audit import actor_from, record_event
from app.auth.dependencies import Auth, require
from app.auth.models import User
from app.db import get_db
from app.errors import ApiError
from app.ids import parse_id, public_id
from app.models import Application, Candidate, Interview, InterviewPanelist, Job, utcnow
from app.schemas import FeedbackIn, InterviewCancelIn, InterviewerOut, InterviewIn, InterviewOut, Page
from app.services import PageParams, empty_result, field_error, get_application_or_404, like, log_activity, paginate
from app.validation import SearchQuery

router = APIRouter(tags=["interviews"])

SCHEDULABLE = {"applied", "screening", "interview"}  # an application in offer/hired/rejected needs no more interviews
MAX_AHEAD = timedelta(days=366)


def _as_utc(value: datetime) -> datetime:
    return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _query():
    return select(Interview).options(
        selectinload(Interview.application).selectinload(Application.candidate),
        selectinload(Interview.application).selectinload(Application.job),
        selectinload(Interview.panel))


def _names(db: Session, interviews: list[Interview]) -> dict[int, str]:
    ids = {p.user_id for i in interviews for p in i.panel}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()) if ids else {}


def _dict(i: Interview, names: dict[int, str], *, only_user: int | None = None) -> dict:
    """`only_user`: an interviewer's own view, where the other interviewers' feedback is hidden."""
    a = i.application
    starts = _as_utc(i.starts_at)
    panel = []
    for p in i.panel:
        row = {"user_id": public_id("user", p.user_id), "name": names.get(p.user_id, "Unknown user")}
        if only_user is None or p.user_id == only_user:
            row |= {"rating": p.rating, "recommendation": p.recommendation, "feedback": p.feedback, "submitted_at": p.submitted_at}
        panel.append(row)
    return {
        "id": public_id("interview", i.id), "application_id": public_id("application", a.id),
        "candidate_id": public_id("candidate", a.candidate_id), "candidate_name": a.candidate.full_name,
        "job_id": public_id("job", a.job_id), "job_title": a.job.title, "application_status": a.status,
        "kind": i.kind, "starts_at": starts, "ends_at": starts + timedelta(minutes=i.duration_minutes),
        "duration_minutes": i.duration_minutes, "location": i.location, "notes": i.notes, "status": i.status,
        "cancel_reason": i.cancel_reason, "panel": panel,
        "feedback_count": sum(1 for p in i.panel if p.submitted_at is not None),
        "created_at": i.created_at, "updated_at": i.updated_at,
    }


def _out(db: Session, i: Interview, *, only_user: int | None = None) -> dict:
    i = db.scalars(_query().where(Interview.id == i.id).execution_options(populate_existing=True)).one()
    return _dict(i, _names(db, [i]), only_user=only_user)


def _get_or_404(db: Session, interview_id: str, *, lock: bool = False) -> Interview:
    pk = parse_id("interview", interview_id)
    stmt = select(Interview).where(Interview.id == pk)
    i = db.scalar(stmt.with_for_update() if lock else stmt) if pk else None
    if i is None:
        raise ApiError(404, "Interview not found")
    return i


def _interviewers(db: Session, ids: list[str]) -> list[User]:
    pks = []
    for value in ids:
        pk = parse_id("user", value)
        if pk is None:
            raise field_error("interviewer_ids", f"Unknown interviewer '{value}'")
        if pk not in pks:
            pks.append(pk)
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(pks), User.status == "active"))}
    if missing := [public_id("user", pk) for pk in pks if pk not in users]:
        raise field_error("interviewer_ids", f"Not an active user: {', '.join(missing)}")
    return [users[pk] for pk in pks]


def _check_time(starts: datetime, *, now: datetime) -> None:
    if starts <= now:
        raise field_error("starts_at", "Choose a time in the future")
    if starts > now + MAX_AHEAD:
        raise field_error("starts_at", "Interviews can be scheduled up to a year ahead")


def _check_conflicts(db: Session, users: list[User], starts: datetime, minutes: int, ignore_pk: int | None = None) -> None:
    """No interviewer may be in two scheduled interviews at once."""
    ends = starts + timedelta(minutes=minutes)
    stmt = (select(InterviewPanelist.user_id, Interview.starts_at, Interview.duration_minutes)
            .join(Interview, Interview.id == InterviewPanelist.interview_id)
            .where(InterviewPanelist.user_id.in_([u.id for u in users]), Interview.status == "scheduled",
                   Interview.starts_at < ends, Interview.starts_at > starts - timedelta(minutes=480)))
    if ignore_pk is not None:
        stmt = stmt.where(Interview.id != ignore_pk)
    busy = {uid for uid, s, d in db.execute(stmt).all() if _as_utc(s) + timedelta(minutes=d) > starts}
    if busy:
        names = ", ".join(u.full_name for u in users if u.id in busy)
        raise ApiError(409, "Please fix the highlighted fields.",
                       {"interviewer_ids": f"Already in another interview at that time: {names}"})


def _emails(i: Interview, a: Application, users: list[User], event: Literal["scheduled", "updated", "cancelled"], *,
            candidate: bool, removed: list[User] = ()) -> list[mail.Email]:
    """The interviewers', and optionally the candidate's, notification for one change."""
    starts = _as_utc(i.starts_at)
    details = {"candidate_name": a.candidate.full_name, "job_title": a.job.title, "kind": i.kind, "starts_at": starts,
               "minutes": i.duration_minutes, "location": i.location}
    messages = [mail.interview_notice(u.email, u.full_name, event, for_candidate=False, **details) for u in users]
    messages += [mail.interview_notice(u.email, u.full_name, "cancelled", for_candidate=False, removed=True, **details)
                 for u in removed]
    if candidate:
        messages.append(mail.interview_notice(a.candidate.email, a.candidate.full_name, event, for_candidate=True,
                                              reason=i.cancel_reason if event == "cancelled" else None, **details))
    return messages


# ---------- recruiting staff ----------
@router.get("/interviews", response_model=list[InterviewOut] | Page[InterviewOut],
            dependencies=[Depends(require("interviews:read"))])
def list_interviews(
    when: Literal["upcoming", "past", "all"] = "all",
    status: Literal["scheduled", "completed", "cancelled"] | None = None,
    application_id: str | None = Query(None, max_length=40),
    search: SearchQuery = None,
    paging: PageParams = Depends(),
    db: Session = Depends(get_db),
):
    stmt = _query().join(Interview.application).join(Application.candidate).join(Application.job)
    if application_id:
        if (pk := parse_id("application", application_id)) is None:
            return empty_result(paging)
        stmt = stmt.where(Interview.application_id == pk)
    if status:
        stmt = stmt.where(Interview.status == status)
    now = utcnow()
    if when == "upcoming":
        stmt = stmt.where(Interview.starts_at >= now - timedelta(hours=1)).order_by(Interview.starts_at, Interview.id)
    else:
        if when == "past":
            stmt = stmt.where(Interview.starts_at < now)
        stmt = stmt.order_by(Interview.starts_at.desc(), Interview.id.desc())
    if search and search.strip():
        stmt = stmt.where(or_(like(Candidate.full_name, search.strip()), like(Job.title, search.strip())))
    result = paginate(db, stmt, paging, lambda i: i, scalars=True)
    rows = result["items"] if isinstance(result, dict) else result
    names = _names(db, rows)
    items = [_dict(i, names) for i in rows]
    return result | {"items": items} if isinstance(result, dict) else items


@router.get("/interviews/interviewers", response_model=list[InterviewerOut],
            dependencies=[Depends(require("interviews:manage"))])
def list_interviewers(db: Session = Depends(get_db)):
    """Everyone who can be put on an interview panel: active users."""
    users = db.scalars(select(User).where(User.status == "active").order_by(User.full_name, User.id)).all()
    return [{"id": public_id("user", u.id), "name": u.full_name, "email": u.email} for u in users]


@router.get("/interviews/{interview_id}", response_model=InterviewOut, dependencies=[Depends(require("interviews:read"))])
def get_interview(interview_id: str, db: Session = Depends(get_db)):
    return _out(db, _get_or_404(db, interview_id))


@router.post("/interviews", response_model=InterviewOut, status_code=201)
def schedule_interview(payload: InterviewIn, request: Request, background: BackgroundTasks,
                       auth: Auth = Depends(require("interviews:manage")), db: Session = Depends(get_db)):
    if not payload.application_id:
        raise field_error("application_id", "Choose an application")
    a = get_application_or_404(db, payload.application_id, lock=True)
    if a.status not in SCHEDULABLE:
        raise field_error("application_id", f"This application is '{a.status}': no more interviews can be scheduled")
    starts, now = _as_utc(payload.starts_at), utcnow()
    _check_time(starts, now=now)
    users = _interviewers(db, payload.interviewer_ids)
    _check_conflicts(db, users, starts, payload.duration_minutes)

    i = Interview(application_id=a.id, kind=payload.kind.value, starts_at=starts, duration_minutes=payload.duration_minutes,
                  location=payload.location, notes=payload.notes, status="scheduled", created_by_user_id=auth.user.id,
                  created_at=now, updated_at=now, panel=[InterviewPanelist(user_id=u.id) for u in users])
    db.add(i)
    moved = a.status != "interview"
    if moved:
        a.status, a.updated_at = "interview", now
    db.flush()
    log_activity(db, "application", f"{a.candidate.full_name}: {payload.kind.value} interview scheduled for '{a.job.title}'")
    db.commit()
    record_event("interview.scheduled", category="application", actor=actor_from(request),
                 target=("interview", public_id("interview", i.id)),
                 metadata={"application": public_id("application", a.id), "interviewers": len(users),
                           "application_moved_to_interview": moved})
    mail.send_later(background, *_emails(i, a, users, "scheduled", candidate=payload.notify_candidate))
    return _out(db, i)


@router.put("/interviews/{interview_id}", response_model=InterviewOut)
def reschedule_interview(interview_id: str, payload: InterviewIn, request: Request, background: BackgroundTasks,
                         auth: Auth = Depends(require("interviews:manage")), db: Session = Depends(get_db)):
    i = _get_or_404(db, interview_id, lock=True)
    if i.status != "scheduled":
        raise ApiError(409, f"This interview is {i.status} and can't be changed")
    starts, now = _as_utc(payload.starts_at), utcnow()
    if starts != _as_utc(i.starts_at):
        _check_time(starts, now=now)
    users = _interviewers(db, payload.interviewer_ids)
    _check_conflicts(db, users, starts, payload.duration_minutes, ignore_pk=i.id)

    kept = {u.id for u in users}
    removed_ids = [p.user_id for p in i.panel if p.user_id not in kept]
    if any(p.submitted_at for p in i.panel if p.user_id in removed_ids):
        raise field_error("interviewer_ids", "An interviewer who has already given feedback can't be removed")
    removed = list(db.scalars(select(User).where(User.id.in_(removed_ids)))) if removed_ids else []
    moved = starts != _as_utc(i.starts_at) or payload.duration_minutes != i.duration_minutes or payload.location != i.location
    existing = {p.user_id for p in i.panel}
    i.panel = [p for p in i.panel if p.user_id in kept] + [InterviewPanelist(user_id=u.id) for u in users if u.id not in existing]
    i.kind, i.starts_at, i.duration_minutes = payload.kind.value, starts, payload.duration_minutes
    i.location, i.notes, i.updated_at = payload.location, payload.notes, now
    a = i.application
    db.commit()
    record_event("interview.rescheduled", category="application", actor=actor_from(request),
                 target=("interview", public_id("interview", i.id)),
                 metadata={"time_or_place_changed": moved, "interviewers_removed": len(removed)})
    # Everyone still on the panel hears about a change; the candidate only when the time or place changed.
    mail.send_later(background, *_emails(i, a, users, "updated", candidate=payload.notify_candidate and moved, removed=removed))
    return _out(db, i)


@router.post("/interviews/{interview_id}/cancel", response_model=InterviewOut)
def cancel_interview(interview_id: str, request: Request, background: BackgroundTasks, payload: InterviewCancelIn | None = None,
                     auth: Auth = Depends(require("interviews:manage")), db: Session = Depends(get_db)):
    payload = payload or InterviewCancelIn()
    i = _get_or_404(db, interview_id, lock=True)
    if i.status != "scheduled":
        raise ApiError(409, f"This interview is already {i.status}")
    i.status, i.cancel_reason, i.updated_at = "cancelled", payload.reason, utcnow()
    a = i.application
    log_activity(db, "application", f"{a.candidate.full_name}: interview for '{a.job.title}' cancelled")
    db.commit()
    record_event("interview.cancelled", category="application", actor=actor_from(request),
                 target=("interview", public_id("interview", i.id)))
    users = list(db.scalars(select(User).where(User.id.in_([p.user_id for p in i.panel]), User.status == "active")))
    upcoming = _as_utc(i.starts_at) > utcnow()
    if upcoming:  # nobody needs an e-mail about an interview whose time has passed
        mail.send_later(background, *_emails(i, a, users, "cancelled", candidate=payload.notify_candidate))
    return _out(db, i)


@router.post("/interviews/{interview_id}/complete", response_model=InterviewOut)
def complete_interview(interview_id: str, request: Request, auth: Auth = Depends(require("interviews:manage")),
                       db: Session = Depends(get_db)):
    i = _get_or_404(db, interview_id, lock=True)
    if i.status != "scheduled":
        raise ApiError(409, f"This interview is already {i.status}")
    if _as_utc(i.starts_at) > utcnow():
        raise ApiError(409, "This interview hasn't started yet")
    i.status, i.updated_at = "completed", utcnow()
    db.commit()
    record_event("interview.completed", category="application", actor=actor_from(request),
                 target=("interview", public_id("interview", i.id)))
    return _out(db, i)


# ---------- interviewers ----------
@router.get("/me/interviews", response_model=list[InterviewOut])
def my_interviews(when: Literal["upcoming", "past", "all"] = "upcoming", auth: Auth = Depends(require("interviews:feedback")),
                  db: Session = Depends(get_db)):
    stmt = _query().join(InterviewPanelist, InterviewPanelist.interview_id == Interview.id).where(
        InterviewPanelist.user_id == auth.user.id)
    now = utcnow()
    if when == "upcoming":
        stmt = stmt.where(Interview.status == "scheduled", Interview.starts_at >= now - timedelta(hours=1)).order_by(Interview.starts_at)
    else:
        if when == "past":
            stmt = stmt.where(or_(Interview.starts_at < now, Interview.status != "scheduled"))
        stmt = stmt.order_by(Interview.starts_at.desc())
    rows = db.scalars(stmt.limit(200)).all()
    names = _names(db, rows)
    return [_dict(i, names, only_user=auth.user.id) for i in rows]


@router.put("/me/interviews/{interview_id}/feedback", response_model=InterviewOut)
def give_feedback(interview_id: str, payload: FeedbackIn, request: Request, auth: Auth = Depends(require("interviews:feedback")),
                  db: Session = Depends(get_db)):
    i = _get_or_404(db, interview_id, lock=True)
    mine = next((p for p in i.panel if p.user_id == auth.user.id), None)
    if mine is None:
        raise ApiError(404, "Interview not found")  # not on the panel: don't reveal that it exists
    if i.status == "cancelled":
        raise ApiError(409, "This interview was cancelled")
    if _as_utc(i.starts_at) > utcnow():
        raise ApiError(409, "You can give feedback once the interview has started")
    first = mine.submitted_at is None
    mine.rating, mine.recommendation, mine.feedback = payload.rating, payload.recommendation.value, payload.feedback
    mine.submitted_at = utcnow()
    db.commit()
    record_event("interview.feedback_given" if first else "interview.feedback_updated", category="application",
                 actor=actor_from(request), target=("interview", public_id("interview", i.id)),
                 metadata={"rating": payload.rating, "recommendation": payload.recommendation.value})
    return _out(db, i, only_user=auth.user.id)
