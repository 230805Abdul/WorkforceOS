"""Interview scheduling: schedule, conflicts, reschedule, cancel, complete, feedback, privacy and e-mails."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import update

from app import email as mail
from app.ids import parse_id
from app.models import Interview
from tests.conftest import USERS


@pytest.fixture(autouse=True)
def empty_outbox():
    mail.outbox.clear()
    yield
    mail.outbox.clear()


def _at(days: int = 3, hour: int = 10) -> str:
    t = (datetime.now(timezone.utc) + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)
    return t.isoformat()


def _user_ids(client) -> dict[str, str]:
    by_email = {u["email"]: u["id"] for u in client.get("/api/interviews/interviewers").json()}
    return {role: by_email[email] for role, (email, _, _) in USERS.items()}


def _application(client, status: str = "screening") -> dict:
    return next(a for a in client.get("/api/applications").json() if a["status"] == status)


def _schedule(client, app_id: str, interviewers: list[str], **extra):
    body = {"application_id": app_id, "kind": "video", "starts_at": _at(), "duration_minutes": 60,
            "location": "https://meet.example.com/abc", "notes": "Focus on system design", "interviewer_ids": interviewers} | extra
    return client.post("/api/interviews", json=body)


def _start_in_past(db, interview_id: str):
    db.execute(update(Interview).where(Interview.id == parse_id("interview", interview_id))
               .values(starts_at=datetime.now(timezone.utc) - timedelta(hours=2)))
    db.commit()


def test_schedule_moves_application_and_emails_everyone(client):
    ids = _user_ids(client)
    app = _application(client, "applied")
    r = _schedule(client, app["id"], [ids["hr_manager"], ids["employee"]])
    assert r.status_code == 201, r.text
    i = r.json()
    assert i["status"] == "scheduled" and i["application_status"] == "interview" and i["id"].startswith("INT-")
    assert [p["name"] for p in i["panel"]] == ["Hugo Manager", "Aisha Rahman"] and i["feedback_count"] == 0
    assert client.get(f"/api/applications?candidate_id={app['candidate_id']}").json()[0]["status"] == "interview"

    to = {m.to: m for m in mail.outbox}
    assert set(to) == {USERS["hr_manager"][0], USERS["employee"][0], app["candidate_email"]}
    candidate_mail = to[app["candidate_email"]]
    assert "https://meet.example.com/abc" in candidate_mail.text and "UTC" in candidate_mail.text
    assert "system design" not in candidate_mail.text  # internal notes never reach the candidate
    assert "/me/interviews" in to[USERS["employee"][0]].text


def test_validation(client):
    ids = _user_ids(client)
    app = _application(client)
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    assert _schedule(client, app["id"], [ids["recruiter"]], starts_at=past).json()["errors"]["starts_at"]
    assert _schedule(client, app["id"], [ids["recruiter"]], starts_at="2030-01-01T10:00:00").status_code == 422  # no zone
    assert _schedule(client, app["id"], [ids["recruiter"]], duration_minutes=5).status_code == 422
    assert _schedule(client, app["id"], []).status_code == 422
    assert "USR-999999" in _schedule(client, app["id"], ["USR-999999"]).json()["errors"]["interviewer_ids"]
    hired = _application(client, "hired")
    assert "hired" in _schedule(client, hired["id"], [ids["recruiter"]]).json()["errors"]["application_id"]


def test_interviewers_cannot_be_double_booked(client):
    ids = _user_ids(client)
    apps = [a for a in client.get("/api/applications").json() if a["status"] in ("screening", "interview")]
    assert _schedule(client, apps[0]["id"], [ids["recruiter"]], starts_at=_at(5, 10)).status_code == 201
    r = _schedule(client, apps[1]["id"], [ids["employee"], ids["recruiter"]], starts_at=_at(5, 10) .replace(":00:00", ":30:00"))
    assert r.status_code == 409 and "Remy Recruiter" in r.json()["errors"]["interviewer_ids"]
    # back-to-back is fine
    assert _schedule(client, apps[1]["id"], [ids["recruiter"]], starts_at=_at(5, 11)).status_code == 201


def test_reschedule_and_cancel(client):
    ids = _user_ids(client)
    app = _application(client)
    i = _schedule(client, app["id"], [ids["recruiter"], ids["hr_manager"]]).json()
    mail.outbox.clear()

    body = {"kind": "onsite", "starts_at": _at(4, 14), "duration_minutes": 90, "location": "Room 2",
            "interviewer_ids": [ids["recruiter"], ids["employee"]]}
    r = client.put(f"/api/interviews/{i['id']}", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["kind"] == "onsite" and [p["name"] for p in r.json()["panel"]] == ["Remy Recruiter", "Aisha Rahman"]
    subjects = {m.to: m.subject for m in mail.outbox}
    assert subjects[USERS["hr_manager"][0]].startswith("Cancelled")  # removed from the panel
    assert subjects[app["candidate_email"]].startswith("Updated interview")

    mail.outbox.clear()
    r = client.post(f"/api/interviews/{i['id']}/cancel", json={"reason": "Role on hold", "notify_candidate": False})
    assert r.json()["status"] == "cancelled" and r.json()["cancel_reason"] == "Role on hold"
    assert app["candidate_email"] not in {m.to for m in mail.outbox} and len(mail.outbox) == 2
    assert client.put(f"/api/interviews/{i['id']}", json=body).status_code == 409
    assert client.post(f"/api/interviews/{i['id']}/cancel").status_code == 409


def test_feedback_is_private_to_each_interviewer_until_hr_reads_it(client, as_role, db):
    ids = _user_ids(client)
    i = _schedule(client, _application(client)["id"], [ids["employee"], ids["hr_manager"]]).json()
    emp, mgr = as_role("employee"), as_role("hr_manager")
    feedback = {"rating": 4, "recommendation": "yes", "feedback": "Strong on fundamentals."}

    assert [x["id"] for x in emp.get("/api/me/interviews").json()] == [i["id"]]
    assert emp.put(f"/api/me/interviews/{i['id']}/feedback", json=feedback).status_code == 409  # not started yet
    assert client.post(f"/api/interviews/{i['id']}/complete").status_code == 409

    _start_in_past(db, i["id"])
    assert emp.put(f"/api/me/interviews/{i['id']}/feedback", json=feedback).status_code == 200
    mine = mgr.get("/api/me/interviews?when=past").json()[0]
    assert all(p["feedback"] is None for p in mine["panel"])  # Hugo can't see Aisha's feedback in his own view
    # someone not on the panel can't see or answer it
    assert as_role("recruiter").put(f"/api/me/interviews/{i['id']}/feedback", json=feedback).status_code == 404

    full = mgr.get(f"/api/interviews/{i['id']}").json()  # HR's view has everything
    assert full["feedback_count"] == 1 and full["panel"][0]["rating"] == 4
    assert client.post(f"/api/interviews/{i['id']}/complete").json()["status"] == "completed"
    # feedback can still be given or corrected after the interview is marked complete
    assert mgr.put(f"/api/me/interviews/{i['id']}/feedback", json=feedback | {"rating": 3}).status_code == 200


def test_permissions(as_role, client):
    ids = _user_ids(client)
    emp = as_role("employee")
    assert emp.get("/api/interviews").status_code == 403
    assert emp.get("/api/interviews/interviewers").status_code == 403
    assert _schedule(emp, _application(client)["id"], [ids["employee"]]).status_code == 403
    assert as_role("recruiter").get("/api/interviews?page=1").json()["total"] == 0


def test_list_filters_and_paging(client):
    ids = _user_ids(client)
    app = _application(client)
    _schedule(client, app["id"], [ids["recruiter"]], starts_at=_at(2))
    _schedule(client, app["id"], [ids["recruiter"]], starts_at=_at(9))
    upcoming = client.get("/api/interviews?when=upcoming&page=1&page_size=1").json()
    assert upcoming["total"] == 2 and upcoming["items"][0]["starts_at"] < _at(3)
    assert len(client.get(f"/api/interviews?application_id={app['id']}").json()) == 2
    assert client.get(f"/api/interviews?search={app['candidate_name'][:4]}").json()
    assert client.get("/api/interviews?application_id=bogus").json() == []
    assert client.get("/api/interviews?status=cancelled").json() == []


def test_deleting_the_application_deletes_its_interviews(client):
    ids = _user_ids(client)
    app = _application(client)
    i = _schedule(client, app["id"], [ids["recruiter"]]).json()
    assert client.delete(f"/api/applications/{app['id']}").status_code == 204
    assert client.get(f"/api/interviews/{i['id']}").status_code == 404
