"""Leave management: requests, approvals, balances, leave types and who may do what."""
from datetime import date, timedelta

import pytest

from app.routers.leave import working_days

YEAR = date.today().year + 1  # next year: always requestable, never "in the past", whatever day the suite runs


def monday(week: int) -> date:
    """The Monday of ISO week `week` of next year."""
    return date.fromisocalendar(YEAR, week, 1)


def _types(c) -> dict[str, str]:
    return {t["code"]: t["id"] for t in c.get("/api/leave/types").json()}


def _request(c, start: date, end: date, code: str = "ANNUAL", **extra):
    return c.post("/api/me/leave", json={"leave_type_id": _types(c)[code], "start_date": start.isoformat(),
                                         "end_date": end.isoformat(), **extra})


def _balance(c, code: str = "ANNUAL", year: int = YEAR) -> dict:
    body = c.get(f"/api/me/leave?year={year}").json()
    return next(b for b in body["balances"] if b["leave_type"].upper().startswith(code[:4]))


@pytest.mark.parametrize("start,end,expected", [
    (date(2027, 3, 1), date(2027, 3, 5), 5),     # Mon-Fri
    (date(2027, 3, 1), date(2027, 3, 1), 1),     # one day
    (date(2027, 3, 6), date(2027, 3, 7), 0),     # weekend only
    (date(2027, 3, 5), date(2027, 3, 8), 2),     # Fri-Mon
    (date(2027, 3, 1), date(2027, 3, 14), 10),   # two full weeks
    (date(2027, 3, 3), date(2027, 3, 2), 0),     # reversed
])
def test_working_days(start, end, expected):
    assert working_days(start, end) == expected


def test_default_leave_types_exist(as_role):
    assert set(_types(as_role("employee"))) == {"ANNUAL", "SICK", "UNPAID"}


def test_employee_requests_leave_and_hr_approves(as_role):
    emp, hr = as_role("employee"), as_role("hr_manager")
    r = _request(emp, monday(10), monday(10) + timedelta(days=4), reason="Family trip")
    assert r.status_code == 201, r.text
    req = r.json()
    assert req["status"] == "pending" and req["days"] == 5 and req["employee_name"] == "Aisha Rahman" and req["id"].startswith("LVR-")
    assert _balance(emp) == {**_balance(emp), "allowance": 20, "used": 0, "pending": 5, "remaining": 15}

    pending = hr.get("/api/leave/requests?status=pending").json()
    assert [p["id"] for p in pending] == [req["id"]]
    r = hr.post(f"/api/leave/requests/{req['id']}/approve", json={"note": "Enjoy!"})
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert r.json()["decided_by"] == "Hugo Manager" and r.json()["decision_note"] == "Enjoy!"
    assert _balance(emp)["used"] == 5 and _balance(emp)["pending"] == 0 and _balance(emp)["remaining"] == 15
    assert hr.post(f"/api/leave/requests/{req['id']}/approve").status_code == 409  # decided once only


def test_reject_frees_the_days(as_role):
    emp, hr = as_role("employee"), as_role("hr_admin")
    req = _request(emp, monday(12), monday(12) + timedelta(days=4)).json()
    r = hr.post(f"/api/leave/requests/{req['id']}/reject", json={"note": "Release week"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert _balance(emp)["remaining"] == 20
    assert _request(emp, monday(12), monday(12) + timedelta(days=4)).status_code == 201  # same dates are free again


def test_overlapping_requests_are_refused(as_role):
    emp = as_role("employee")
    assert _request(emp, monday(14), monday(14) + timedelta(days=4)).status_code == 201
    r = _request(emp, monday(14) + timedelta(days=2), monday(15), code="SICK")
    assert r.status_code == 409 and r.json()["code"] == "leave_overlap"


def test_balance_cannot_be_exceeded_even_with_pending_requests(as_role):
    emp = as_role("employee")
    assert _request(emp, monday(20), monday(22) + timedelta(days=4)).status_code == 201   # 15 days pending
    r = _request(emp, monday(30), monday(31) + timedelta(days=4))                         # 10 more: only 5 left
    assert r.status_code == 422 and r.json()["code"] == "insufficient_balance"
    assert _request(emp, monday(30), monday(30) + timedelta(days=4)).status_code == 201   # exactly 5: fine
    assert _balance(emp)["remaining"] == 0


def test_unpaid_leave_has_no_limit(as_role):
    emp = as_role("employee")
    r = _request(emp, monday(2), monday(6) + timedelta(days=4), code="UNPAID")  # 25 days
    assert r.status_code == 201 and r.json()["days"] == 25
    assert _balance(emp, "UNPAID")["remaining"] is None


@pytest.mark.parametrize("start,end,field", [
    (lambda: monday(10) + timedelta(days=5), lambda: monday(10) + timedelta(days=6), "end_date"),   # weekend only
    (lambda: monday(10) + timedelta(days=4), lambda: monday(10), "end_date"),                       # reversed
    (lambda: date(YEAR, 12, 30), lambda: date(YEAR + 1, 1, 4), "end_date"),                         # crosses a year
    (lambda: date.today() - timedelta(days=60), lambda: date.today() - timedelta(days=59), "start_date"),  # too far back
    (lambda: date(YEAR + 1, 3, 1), lambda: date(YEAR + 1, 3, 2), "start_date"),                     # too far ahead
])
def test_invalid_dates_are_refused(as_role, start, end, field):
    r = _request(as_role("employee"), start(), end())
    assert r.status_code == 422 and field in r.json()["errors"], r.text


def test_cancel_own_request_only(as_role, client):
    emp, other = as_role("employee"), as_role("hr_manager")
    req = _request(emp, monday(16), monday(16) + timedelta(days=1)).json()
    assert other.post(f"/api/me/leave/{req['id']}/cancel").status_code == 404   # not theirs: looks like it doesn't exist
    r = emp.post(f"/api/me/leave/{req['id']}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert emp.post(f"/api/me/leave/{req['id']}/cancel").status_code == 409
    # approved future leave can still be cancelled by the employee
    req = _request(emp, monday(17), monday(17)).json()
    assert client.post(f"/api/leave/requests/{req['id']}/approve").status_code == 200
    assert emp.post(f"/api/me/leave/{req['id']}/cancel").json()["status"] == "cancelled"


def test_nobody_decides_their_own_request(as_role):
    hr_manager, hr_admin = as_role("hr_manager"), as_role("hr_admin")
    req = _request(hr_manager, monday(18), monday(18)).json()
    r = hr_manager.post(f"/api/leave/requests/{req['id']}/approve")
    assert r.status_code == 403 and r.json()["code"] == "own_request"
    assert hr_admin.post(f"/api/leave/requests/{req['id']}/approve").status_code == 200


def test_permissions(as_role):
    emp, recruiter = as_role("employee"), as_role("recruiter")
    req = _request(emp, monday(19), monday(19)).json()
    for c in (emp, recruiter):
        assert c.get("/api/leave/requests").status_code == 403
        assert c.post(f"/api/leave/requests/{req['id']}/approve").status_code == 403
        assert c.post("/api/leave/types", json={"name": "Study leave", "code": "STUDY"}).status_code == 403
    r = recruiter.get("/api/me/leave")  # may request leave, but has no linked employee record
    assert r.status_code == 404 and r.json()["code"] == "no_employee_record"


def test_hr_lists_filters_pages_and_sees_balances(as_role):
    emp, hr = as_role("employee"), as_role("hr_admin")
    req = _request(emp, monday(24), monday(24) + timedelta(days=2)).json()
    page = hr.get("/api/leave/requests?page=1&page_size=10&search=aisha").json()
    assert page["total"] == 1 and page["items"][0]["id"] == req["id"]
    assert hr.get("/api/leave/requests?status=approved").json() == []
    assert hr.get("/api/leave/requests?employee_id=nonsense").json() == []
    balances = hr.get(f"/api/leave/balances?employee_id={req['employee_id']}&year={YEAR}").json()
    annual = next(b for b in balances if b["leave_type"] == "Annual leave")
    assert annual["pending"] == 3 and annual["remaining"] == 17


def test_leave_type_management(as_role):
    hr, emp = as_role("hr_admin"), as_role("employee")
    r = hr.post("/api/leave/types", json={"name": "Study leave", "code": "study", "days_per_year": 3})
    assert r.status_code == 201 and r.json()["code"] == "STUDY"
    study = r.json()["id"]
    assert hr.post("/api/leave/types", json={"name": "study LEAVE", "code": "OTHER"}).status_code == 409
    req = _request(emp, monday(26), monday(26), code="STUDY").json()
    r = hr.delete(f"/api/leave/types/{study}")
    assert r.status_code == 409 and "Deactivate" in r.json()["detail"]
    r = hr.put(f"/api/leave/types/{study}", json={"name": "Study leave", "code": "STUDY", "days_per_year": 3, "is_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert "STUDY" not in _types(emp)
    assert _request(emp, monday(27), monday(27), code="ANNUAL").status_code == 201
    r = emp.post("/api/me/leave", json={"leave_type_id": study, "start_date": monday(28).isoformat(), "end_date": monday(28).isoformat()})
    assert r.status_code == 422 and "leave_type_id" in r.json()["errors"]
    assert req["leave_type"] == "Study leave"
    unused = hr.post("/api/leave/types", json={"name": "Jury duty", "code": "JURY"}).json()["id"]
    assert hr.delete(f"/api/leave/types/{unused}").status_code == 204


def test_decisions_are_audited(as_role, client):
    emp, hr = as_role("employee"), as_role("hr_admin")
    req = _request(emp, monday(32), monday(32)).json()
    hr.post(f"/api/leave/requests/{req['id']}/approve")
    events = client.get("/api/audit/events?page=1&page_size=50").json()
    actions = {e["action"] for e in (events["items"] if isinstance(events, dict) else events)}
    assert {"leave.requested", "leave.approved"} <= actions
