"""Outgoing e-mail: invitations, reset links, "Forgot password?", leave notifications, and the delivery backends."""
import json
from datetime import date, datetime, timedelta, timezone

import pytest
from app import email as mail
from tests.conftest import USERS

YEAR = date.today().year + 1


@pytest.fixture(autouse=True)
def empty_outbox():
    mail.outbox.clear()
    yield
    mail.outbox.clear()


def _sent_to(address: str) -> list[mail.Email]:
    return [m for m in mail.outbox if m.to == address]


def _link(message: mail.Email) -> str:
    return next(word for word in message.text.split() if "/reset-password?token=" in word)


def _user_id(client, address: str) -> str:
    return next(u["id"] for u in client.get("/api/users").json() if u["email"] == address)


# ---------- account e-mails ----------
def test_invitation_is_emailed(client):
    r = client.post("/api/users", json={"full_name": "Ivy Invitee", "email": "ivy@example.org"})
    assert r.status_code == 201
    invite = r.json()["invite"]
    assert invite["emailed_to"] == "ivy@example.org"
    [message] = _sent_to("ivy@example.org")
    assert message.subject == "You're invited to WorkforceOS" and invite["url"] in message.text and "Root Admin" in message.text


def test_admin_reset_link_is_emailed(client):
    address = USERS["recruiter"][0]
    link = client.post(f"/api/users/{_user_id(client, address)}/reset-link").json()
    assert link["emailed_to"] == address
    assert _link(_sent_to(address)[0]) == link["url"]


def test_forgot_password_sends_a_working_link(anon):
    address = USERS["employee"][0]
    r = anon.post("/api/auth/forgot-password", json={"email": address.upper()})
    assert r.status_code == 202 and "If an account exists" in r.json()["detail"]
    [message] = _sent_to(address)
    token = _link(message).split("token=")[1]
    r = anon.post("/api/auth/reset-password", json={"token": token, "new_password": "A-Brand-New-Passphrase-77",
                                                     "new_password_confirm": "A-Brand-New-Passphrase-77"})
    assert r.status_code == 204
    assert anon.post("/api/auth/login", json={"email": address, "password": "A-Brand-New-Passphrase-77"}).status_code == 200


def test_forgot_password_does_not_reveal_who_has_an_account(anon, client):
    known = anon.post("/api/auth/forgot-password", json={"email": USERS["recruiter"][0]})
    unknown = anon.post("/api/auth/forgot-password", json={"email": "nobody@example.org"})
    assert known.status_code == unknown.status_code == 202 and known.json() == unknown.json()
    assert _sent_to("nobody@example.org") == []
    # disabled accounts get nothing either
    address = USERS["hr_manager"][0]
    assert client.patch(f"/api/users/{_user_id(client, address)}/status", json={"status": "disabled"}).status_code == 200
    assert anon.post("/api/auth/forgot-password", json={"email": address}).status_code == 202
    assert _sent_to(address) == []


def test_forgot_password_is_rate_limited_per_address(anon):
    address = USERS["recruiter"][0]
    for _ in range(3):
        assert anon.post("/api/auth/forgot-password", json={"email": address}).status_code == 202
    assert anon.post("/api/auth/forgot-password", json={"email": address}).status_code == 429
    assert len(_sent_to(address)) == 3


def test_without_email_everything_still_works(monkeypatch, client, anon):
    monkeypatch.setattr(mail, "EMAIL_BACKEND", "disabled")
    assert anon.get("/api/auth/config").json()["email_enabled"] is False
    r = anon.post("/api/auth/forgot-password", json={"email": USERS["recruiter"][0]})
    assert r.status_code == 404 and r.json()["code"] == "email_disabled"
    invite = client.post("/api/users", json={"full_name": "Ned Nomail", "email": "ned@example.org"}).json()["invite"]
    assert invite["emailed_to"] is None and invite["url"]
    assert mail.outbox == []


# ---------- leave e-mails ----------
def test_leave_request_notifies_approvers_and_decision_notifies_employee(as_role):
    emp, hr = as_role("employee"), as_role("hr_manager")
    types = {t["code"]: t["id"] for t in emp.get("/api/leave/types").json()}
    start = date.fromisocalendar(YEAR, 10, 1)
    req = emp.post("/api/me/leave", json={"leave_type_id": types["ANNUAL"], "start_date": start.isoformat(),
                                          "end_date": (start + timedelta(days=4)).isoformat(), "reason": "Family trip"}).json()
    recipients = {m.to for m in mail.outbox}
    assert recipients == {USERS["super_admin"][0], USERS["hr_admin"][0], USERS["hr_manager"][0]}  # leave:manage, not the requester
    message = _sent_to(USERS["hr_manager"][0])[0]
    assert message.subject == "Leave request from Aisha Rahman" and "5 working days" in message.text and "Family trip" in message.text

    mail.outbox.clear()
    hr.post(f"/api/leave/requests/{req['id']}/approve", json={"note": "Enjoy!"})
    [message] = mail.outbox
    assert message.to == USERS["employee"][0] and message.subject == "Your leave request was approved"
    assert "Hugo Manager" in message.text and "Enjoy!" in message.text


def test_approvers_are_not_emailed_about_their_own_request(as_role):
    hr = as_role("hr_manager")
    types = {t["code"]: t["id"] for t in hr.get("/api/leave/types").json()}
    day = date.fromisocalendar(YEAR, 12, 2).isoformat()
    assert hr.post("/api/me/leave", json={"leave_type_id": types["SICK"], "start_date": day, "end_date": day}).status_code == 201
    assert USERS["hr_manager"][0] not in {m.to for m in mail.outbox} and mail.outbox


# ---------- templates and backends ----------
def test_html_is_escaped():
    m = mail.invitation("a@example.org", "<script>x</script> Name", "https://app.example.com/reset-password?token=a&b",
                        datetime(2027, 1, 1, tzinfo=timezone.utc), 'Eve "<b>"')
    assert "<script>" not in m.html and "&lt;script&gt;" in m.html and "<b>" not in m.html
    assert 'href="https://app.example.com/reset-password?token=a&amp;b"' in m.html


class _Response:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.mark.parametrize("backend,url,header,body_check", [
    ("resend", "https://api.resend.com/emails", ("Authorization", "Bearer key-123"),
     lambda b: b["to"] == ["to@example.org"] and b["from"] == "HR Team <hr@example.org>" and b["subject"] == "Hi"),
    ("brevo", "https://api.brevo.com/v3/smtp/email", ("Api-key", "key-123"),
     lambda b: b["to"] == [{"email": "to@example.org"}] and b["sender"] == {"email": "hr@example.org", "name": "HR Team"}),
])
def test_http_api_backends(monkeypatch, backend, url, header, body_check):
    calls = []
    monkeypatch.setattr(mail, "EMAIL_BACKEND", backend)
    monkeypatch.setattr(mail, "EMAIL_API_KEY", "key-123")
    monkeypatch.setattr(mail, "EMAIL_FROM", "HR Team <hr@example.org>")
    monkeypatch.setattr(mail.urllib.request, "urlopen", lambda req, timeout: calls.append(req) or _Response())
    assert mail.deliver(mail.Email("to@example.org", "Hi", "text", "<p>html</p>")) is True
    [req] = calls
    assert req.full_url == url and req.get_header(header[0]) == header[1]
    assert body_check(json.loads(req.data))


def test_smtp_backend(monkeypatch):
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent["server"] = (host, port)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def starttls(self, context):
            sent["tls"] = True

        def login(self, user, password):
            sent["login"] = user

        def send_message(self, m):
            sent["message"] = m

    monkeypatch.setattr(mail, "EMAIL_BACKEND", "smtp")
    monkeypatch.setattr(mail, "SMTP_HOST", "smtp.example.org")
    monkeypatch.setattr(mail, "SMTP_USERNAME", "apikey")
    monkeypatch.setattr(mail.smtplib, "SMTP", FakeSMTP)
    assert mail.deliver(mail.Email("to@example.org", "Hi", "text", "<p>html</p>")) is True
    assert sent["server"] == ("smtp.example.org", 587) and sent["tls"] and sent["login"] == "apikey"
    assert sent["message"]["To"] == "to@example.org" and sent["message"]["Subject"] == "Hi"


def test_a_mail_outage_never_breaks_a_request(monkeypatch, client):
    def boom(msg):
        raise OSError("connection refused")

    monkeypatch.setitem(mail._BACKENDS, "memory", boom)
    assert mail.deliver(mail.Email("to@example.org", "Hi", "t", "h")) is False
    r = client.post("/api/users", json={"full_name": "Olly Outage", "email": "olly@example.org"})
    assert r.status_code == 201  # the invitation link is still returned to the admin


def test_email_settings_are_checked_at_startup():
    from tests.test_reliability import _config_in

    r = _config_in({"EMAIL_BACKEND": "console"}, "1")  # production: would write sign-in links to the log
    assert r.returncode != 0 and "EMAIL_BACKEND=console is for development only" in r.stderr
    assert _config_in({"EMAIL_BACKEND": "resend", "EMAIL_FROM": "HR <hr@example.org>"}, "1").returncode != 0  # no key
    assert "needs SMTP_HOST" in _config_in({"EMAIL_BACKEND": "smtp"}, "1").stderr
    r = _config_in({"EMAIL_BACKEND": "brevo", "EMAIL_API_KEY": "k", "EMAIL_FROM": "HR <hr@example.org>"}, "c.EMAIL_BACKEND")
    assert r.stdout.strip() == "brevo"
    assert _config_in({}, "c.EMAIL_BACKEND").stdout.strip() == "disabled"
    assert _config_in({"EMAIL_BACKEND": ""}, "c.EMAIL_BACKEND").stdout.strip() == "disabled"  # empty in Render = off


def test_auth_config_reports_email(anon):
    assert anon.get("/api/auth/config").json()["email_enabled"] is True
