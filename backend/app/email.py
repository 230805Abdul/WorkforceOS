"""Outgoing e-mail: password-reset and invitation links, leave notifications.

Pick a delivery method with EMAIL_BACKEND:

    console   development default: prints each message (including its links) to the server log
    smtp      any SMTP server (SMTP_HOST, SMTP_PORT, SMTP_USERNAME, SMTP_PASSWORD, SMTP_SECURITY)
    resend    Resend's HTTPS API (EMAIL_API_KEY)
    brevo     Brevo's HTTPS API (EMAIL_API_KEY)
    disabled  production default: nothing is sent and the app works as before (admins copy links by hand)
    memory    tests only: messages are kept in `outbox`

Use an HTTPS API (resend/brevo) on hosts that block outgoing SMTP ports, as some free hosting plans do.

Sending never breaks a request: messages go out after the response (FastAPI BackgroundTasks), and a failure is
logged, never raised. Secrets (API key, SMTP password) are never logged.
"""
import html
import json
import logging
import smtplib
import ssl
import urllib.request
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import parseaddr

from fastapi import BackgroundTasks

from app.config import (EMAIL_API_KEY, EMAIL_BACKEND, EMAIL_FROM, PUBLIC_APP_URL, SMTP_HOST, SMTP_PASSWORD, SMTP_PORT,
                        SMTP_SECURITY, SMTP_USERNAME)

log = logging.getLogger("workforceos.email")

APP_NAME = "WorkforceOS"
TIMEOUT_SECONDS = 15


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    text: str
    html: str


outbox: list[Email] = []  # the "memory" backend's messages (tests read and clear it)


def enabled() -> bool:
    """True when messages actually reach people (or the dev console), so the UI can offer 'Forgot password?'."""
    return EMAIL_BACKEND != "disabled"


# ---------- backends ----------
def _smtp(msg: Email) -> None:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = EMAIL_FROM, msg.to, msg.subject
    m.set_content(msg.text)
    m.add_alternative(msg.html, subtype="html")
    context = ssl.create_default_context()
    if SMTP_SECURITY == "ssl":
        server = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=TIMEOUT_SECONDS, context=context)
    else:
        server = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=TIMEOUT_SECONDS)
    with server:
        if SMTP_SECURITY == "starttls":
            server.starttls(context=context)
        if SMTP_USERNAME:
            server.login(SMTP_USERNAME, SMTP_PASSWORD)
        server.send_message(m)


def _post_json(url: str, headers: dict, body: dict) -> None:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Accept": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as res:  # nosec B310 # fixed https:// URLs only
        if res.status >= 300:
            raise RuntimeError(f"HTTP {res.status}")


def _resend(msg: Email) -> None:
    _post_json("https://api.resend.com/emails", {"Authorization": f"Bearer {EMAIL_API_KEY}"},
               {"from": EMAIL_FROM, "to": [msg.to], "subject": msg.subject, "text": msg.text, "html": msg.html})


def _brevo(msg: Email) -> None:
    name, address = parseaddr(EMAIL_FROM)
    _post_json("https://api.brevo.com/v3/smtp/email", {"api-key": EMAIL_API_KEY},
               {"sender": {"email": address, **({"name": name} if name else {})}, "to": [{"email": msg.to}],
                "subject": msg.subject, "textContent": msg.text, "htmlContent": msg.html})


def _console(msg: Email) -> None:
    log.info("E-mail (console backend, not really sent)\nTo: %s\nSubject: %s\n\n%s", msg.to, msg.subject, msg.text)


def _memory(msg: Email) -> None:
    outbox.append(msg)


_BACKENDS = {"smtp": _smtp, "resend": _resend, "brevo": _brevo, "console": _console, "memory": _memory}


def deliver(msg: Email) -> bool:
    """Send one message now. Returns False (and logs why) instead of raising."""
    backend = _BACKENDS.get(EMAIL_BACKEND)
    if backend is None:
        return False
    try:
        backend(msg)
        log.info("E-mail sent backend=%s subject=%r", EMAIL_BACKEND, msg.subject)
        return True
    except Exception as exc:  # noqa: BLE001 - a mail outage must never break the app
        log.error("E-mail could not be sent backend=%s subject=%r error=%s", EMAIL_BACKEND, msg.subject, type(exc).__name__)
        return False


def send_later(background: BackgroundTasks, *messages: Email) -> bool:
    """Queue messages to go out after the response. Returns whether e-mail is enabled (i.e. anything was queued)."""
    if not enabled():
        return False
    for msg in messages:
        background.add_task(deliver, msg)
    return bool(messages)


# ---------- templates ----------
def _render(to: str, subject: str, greeting: str, paragraphs: list[str], *, button: tuple[str, str] | None = None,
            footer: str | None = None) -> Email:
    """One plain-text and one simple HTML version of the same message. All values are escaped in the HTML."""
    text = [greeting, "", *(p for para in paragraphs for p in (para, ""))]
    if button:
        text += [f"{button[0]}: {button[1]}", ""]
    if footer:
        text += [footer, ""]
    text += [f"— {APP_NAME}"]
    e = html.escape
    body = "".join(f"<p style=\"margin:0 0 14px\">{e(p)}</p>" for p in paragraphs)
    if button:
        body += (f"<p style=\"margin:20px 0\"><a href=\"{e(button[1], quote=True)}\" style=\"background:#4f46e5;color:#fff;"
                 f"padding:10px 18px;border-radius:8px;text-decoration:none;font-weight:600\">{e(button[0])}</a></p>"
                 f"<p style=\"margin:0 0 14px;font-size:13px;color:#555\">Or paste this link into your browser:<br>"
                 f"<span style=\"word-break:break-all\">{e(button[1])}</span></p>")
    if footer:
        body += f"<p style=\"margin:20px 0 0;font-size:13px;color:#777\">{e(footer)}</p>"
    page = (f"<div style=\"font-family:system-ui,-apple-system,Segoe UI,sans-serif;font-size:15px;line-height:1.5;color:#1f2937;"
            f"max-width:560px\"><p style=\"margin:0 0 14px\">{e(greeting)}</p>{body}"
            f"<p style=\"margin:24px 0 0;color:#777\">— {APP_NAME}</p></div>")
    return Email(to=to, subject=subject, text="\n".join(text), html=page)


def _first(name: str) -> str:
    return (name.split() or ["there"])[0]


def _when(expires_at) -> str:
    return expires_at.strftime("%d %b %Y, %H:%M UTC")


def invitation(to: str, name: str, url: str, expires_at, invited_by: str) -> Email:
    return _render(to, f"You're invited to {APP_NAME}", f"Hi {_first(name)},",
                   [f"{invited_by} has created a {APP_NAME} account for you.", "Choose your password to sign in."],
                   button=("Choose your password", url),
                   footer=f"This link works once, until {_when(expires_at)}. If you weren't expecting it, ignore this e-mail.")


def password_reset(to: str, name: str, url: str, expires_at) -> Email:
    return _render(to, f"Reset your {APP_NAME} password", f"Hi {_first(name)},",
                   ["Someone (hopefully you) asked to reset your password."],
                   button=("Choose a new password", url),
                   footer=f"This link works once, until {_when(expires_at)}. If you didn't ask for it, ignore this e-mail: "
                          "your password stays the same.")


def leave_requested(to: str, approver: str, employee: str, leave_type: str, start, end, days: int, reason: str | None) -> Email:
    paragraphs = [f"{employee} has requested {days} working day{'s' if days != 1 else ''} of {leave_type.lower()}, "
                  f"from {start:%a %d %b %Y} to {end:%a %d %b %Y}."]
    if reason:
        paragraphs.append(f"Reason: {reason}")
    return _render(to, f"Leave request from {employee}", f"Hi {_first(approver)},", paragraphs,
                   button=("Review leave requests", f"{PUBLIC_APP_URL}/leave/requests"))


def leave_decided(to: str, name: str, status: str, leave_type: str, start, end, days: int, decided_by: str,
                  note: str | None) -> Email:
    paragraphs = [f"Your {leave_type.lower()} from {start:%a %d %b %Y} to {end:%a %d %b %Y} "
                  f"({days} working day{'s' if days != 1 else ''}) was {status} by {decided_by}."]
    if note:
        paragraphs.append(f"Note: {note}")
    return _render(to, f"Your leave request was {status}", f"Hi {_first(name)},", paragraphs,
                   button=("View my leave", f"{PUBLIC_APP_URL}/leave"))



KIND_LABELS = {"phone": "phone interview", "video": "video interview", "onsite": "on-site interview",
               "technical": "technical interview", "final": "final interview"}


def interview_notice(to: str, name: str, event: str, *, for_candidate: bool, candidate_name: str, job_title: str, kind: str,
                     starts_at, minutes: int, location: str | None, removed: bool = False, reason: str | None = None) -> Email:
    """An interview was scheduled, updated or cancelled. Times are shown in UTC; the app shows them in local time."""
    what = KIND_LABELS.get(kind, "interview")
    when = f"{starts_at:%a %d %b %Y, %H:%M} UTC ({minutes} minutes)"
    about = f"your {what} for the {job_title} role" if for_candidate else f"the {what} with {candidate_name} ({job_title})"
    if event == "cancelled":
        subject = f"Cancelled: {what} for {job_title}" if for_candidate else f"Cancelled: interview with {candidate_name}"
        lead = (f"You've been removed from {about} on {when}." if removed
                else f"We're sorry: {about} on {when} has been cancelled.")
        paragraphs = [lead] + ([f"Reason: {reason}"] if reason else [])
        if for_candidate:
            paragraphs.append("We'll be in touch about next steps.")
        button = None
    else:
        verb = "scheduled" if event == "scheduled" else "updated"
        subject = (f"{'Interview' if event == 'scheduled' else 'Updated interview'}: {job_title}" if for_candidate
                   else f"{'Interview' if event == 'scheduled' else 'Updated'}: {candidate_name}, {job_title}")
        paragraphs = [f"{about[0].upper()}{about[1:]} has been {verb}.", f"When: {when}"]
        if location:
            paragraphs.append(f"Where: {location}")
        if for_candidate:
            paragraphs.append("If this time doesn't work for you, please reply to let us know.")
            button = None
        else:
            button = ("Open my interviews", f"{PUBLIC_APP_URL}/me/interviews")
    return _render(to, subject, f"Hi {_first(name)},", paragraphs, button=button)
