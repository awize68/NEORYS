"""Notifications de l'espace Vie de classe (lot VC1).

- `notify(...)` enregistre une notification : elle est aussitôt visible dans l'application.
- L'e-mail part ensuite (`send_pending`), dans la langue du destinataire, sauf s'il l'a coupé pour ce type
  d'événement ou s'il n'a pas d'adresse. Pendant les heures calmes et les jours de repos de l'établissement,
  il attend la fin de la période (`deliver_after`).
- Le texte n'est pas enregistré : seules les valeurs le sont (`params`), le texte est produit dans la langue de
  la personne qui le lit.
"""
from __future__ import annotations

import logging
import smtplib
import ssl
import threading
import uuid
from datetime import UTC, datetime, time, timedelta
from email.message import EmailMessage
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.config import get_settings
from app.i18n.locales import user_locale
from app.i18n.messages import tr, ui_language
from app.tenancy import settings as st

log = logging.getLogger(__name__)

EMAIL_KINDS = ("grade.published", "remediation.done")
"""Types d'événements dont la personne peut couper l'e-mail (la notification dans l'application reste)."""


# --------------------------------------------------------------------------- heures calmes
def _tz(inst: m.Institution | None) -> ZoneInfo:
    try:
        return ZoneInfo(inst.timezone) if inst and inst.timezone else ZoneInfo("UTC")
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def _hm(text: str) -> time:
    h, _, mi = str(text).partition(":")
    return time(int(h) % 24, int(mi or 0) % 60)


def next_delivery(db: Session, institution_id: uuid.UUID | None, now: datetime) -> datetime:
    """Premier instant, à partir de `now`, hors des heures calmes et des jours de repos de l'établissement."""
    inst = db.get(m.Institution, institution_id) if institution_id else None
    values = st.resolve_all(db, institution_id, keys=["notifications.quiet_hours", "notifications.rest_days"])
    quiet = values["notifications.quiet_hours"].value or []
    rest = {int(d) for d in (values["notifications.rest_days"].value or [])}
    tz = _tz(inst)
    local = now.astimezone(tz)
    for _ in range(9):  # au plus une semaine de jours de repos, plus la nuit
        if local.isoweekday() in rest:
            local = datetime.combine(local.date() + timedelta(days=1), _hm(quiet[1]) if len(quiet) == 2 else time(0),
                                     tz)
            continue
        if len(quiet) == 2:
            start, end = _hm(quiet[0]), _hm(quiet[1])
            t = local.timetz().replace(tzinfo=None)
            in_quiet = (start <= t or t < end) if start > end else (start <= t < end)
            if in_quiet:
                day = local.date() + timedelta(days=1) if start > end and t >= start else local.date()
                local = datetime.combine(day, end, tz)
                continue
        break
    return local.astimezone(UTC)


# --------------------------------------------------------------------------- création
def notify(db: Session, user: m.User, kind: str, params: dict[str, Any], *, link: str = "",
           student: m.User | None = None, now: datetime | None = None) -> m.Notification:
    now = now or datetime.now(UTC)
    inst_id = (student.institution_id if student is not None else None) or user.institution_id
    email = bool(user.email) and email_wanted(db, user, kind)
    n = m.Notification(user_id=user.id, institution_id=inst_id, kind=kind, params=params, link=link,
                       student_id=student.id if student is not None else None,
                       email_status="pending" if email else "none",
                       deliver_after=next_delivery(db, inst_id, now) if email else None)
    db.add(n)
    db.flush()
    return n


def email_wanted(db: Session, user: m.User, kind: str) -> bool:
    pref = db.get(m.NotificationPref, (user.id, kind))
    return pref is None or pref.email


def guardians_of(db: Session, student: m.User, *, grades: bool = False) -> list[m.User]:
    q = select(m.User).join(m.Guardianship, m.Guardianship.guardian_id == m.User.id) \
        .where(m.Guardianship.student_id == student.id, m.User.deleted_at.is_(None))
    if grades:
        q = q.where(m.Guardianship.receives_grades.is_(True))
    return list(db.scalars(q))


def grade_published(db: Session, rec: m.GradeRecord, item: m.GradeItem, course: m.Course,
                    pass_mark: float, scale_max: float) -> int:
    """Nouvelle note : l'élève et ses parents sont prévenus ; sous le seuil, le parcours du tuteur est annoncé."""
    student = db.get(m.User, rec.student_id)
    if student is None:
        return 0
    params = {"name": item.name, "course": course.label, "score": rec.score, "max": scale_max,
              "below": rec.score < pass_mark, "student": student.display_name, "record": str(rec.id)}
    notify(db, student, "grade.published", params, link=f"/moi/notes/{rec.id}", student=student)
    sent = 1
    for parent in guardians_of(db, student, grades=True):
        notify(db, parent, "grade.published", params, link=f"/famille/enfants/{student.id}", student=student)
        sent += 1
    return sent


def remediation_done(db: Session, rec: m.GradeRecord, item: m.GradeItem) -> int:
    student = db.get(m.User, rec.student_id)
    if student is None:
        return 0
    params = {"name": item.name, "student": student.display_name}
    parents = guardians_of(db, student, grades=True)
    for parent in parents:
        notify(db, parent, "remediation.done", params, link=f"/famille/enfants/{student.id}", student=student)
    return len(parents)


# --------------------------------------------------------------------------- texte, dans la langue du lecteur
def _num(x: Any) -> str:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return str(x)
    from app.i18n.messages import ui_locale

    s = f"{v:g}"
    return s.replace(".", ",") if ui_locale() == "fr" else s


def render(n: m.Notification, reader: m.User) -> dict[str, str]:
    """Titre et texte dans la langue courante (celle de la requête, ou celle posée par `ui_language`)."""
    p = dict(n.params or {})
    who = "parent" if reader.role == "parent" else "student"
    if n.kind == "grade.published":
        values = {**p, "score": _num(p.get("score")), "max": _num(p.get("max"))}
        title = tr("notif.grade.title", **values)
        body = tr(f"notif.grade.body.{who}", **values)
        if p.get("below"):
            body += " " + tr(f"notif.grade.below.{who}", **values)
    elif n.kind == "remediation.done":
        title = tr("notif.remediation.title", **p)
        body = tr("notif.remediation.body", **p)
    elif n.kind.startswith("attendance."):
        from app.services.attendance import fmt_day

        values = {**p, "day": fmt_day(p["day"]) if p.get("day") else ""}
        sub = n.kind.split(".", 1)[1]
        title = tr(f"notif.attendance.{sub}.title", **values)
        if sub == "reviewed":
            body = tr(f"notif.attendance.reviewed.{p.get('decision', 'accepted')}", **values)
            if p.get("comment"):
                body += " " + tr("notif.attendance.reviewed.comment", **values)
        else:
            body = tr(f"notif.attendance.{sub}.body", **values)
            if sub == "late" and p.get("minutes"):
                body += " " + tr("notif.attendance.late.minutes", **values)
    elif n.kind == "account.created":
        title = tr("notif.account.title", **p)
        body = tr("notif.account.body", **p)
    else:
        title, body = str(p.get("title", "")), str(p.get("body", ""))
    return {"title": title, "body": body}


def out(n: m.Notification, reader: m.User) -> dict[str, Any]:
    return {"id": str(n.id), "kind": n.kind, "link": n.link, "at": n.created_at, "read": n.read_at is not None,
            "student_id": str(n.student_id) if n.student_id else None, **render(n, reader)}


# --------------------------------------------------------------------------- e-mail
def smtp_ready() -> bool:
    s = get_settings()
    return bool(s.smtp_host and s.smtp_from)


def _send(msg: EmailMessage) -> None:
    s = get_settings()
    ctx = ssl.create_default_context()
    if s.smtp_security == "ssl":
        server: smtplib.SMTP = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, context=ctx, timeout=30)
    else:
        server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30)
    with server:
        if s.smtp_security == "starttls":
            server.starttls(context=ctx)
        if s.smtp_username:
            server.login(s.smtp_username, s.smtp_password)
        server.send_message(msg)


def build_email(db: Session, n: m.Notification, user: m.User) -> EmailMessage:
    s = get_settings()
    locale, _ = user_locale(db, user)
    inst = db.get(m.Institution, n.institution_id) if n.institution_id else None
    with ui_language(locale):
        text = render(n, user)
        school = inst.name if inst else "NEORYS"
        link = f"{s.public_url.rstrip('/')}{n.link}" if s.public_url and n.link else ""
        lines = [text["body"], ""]
        if link:
            lines += [tr("email.open", link=link), ""]
        lines += ["—", tr("email.footer", school=school)]
        msg = EmailMessage()
        msg["Subject"] = f"{school} · {text['title']}"
    msg["From"] = s.smtp_from
    msg["To"] = user.email
    msg.set_content("\n".join(lines))
    return msg


def send_welcome(db: Session, user: m.User, code: str, school: str, *, sender=None) -> bool:  # noqa: ANN001
    """Identifiant et code de connexion envoyés tout de suite au parent. Le code n'est jamais enregistré en clair :
    sans SMTP, il reste à remettre sur la carte imprimée."""
    sender = sender or _send
    if not user.email or (sender is _send and not smtp_ready()):
        return False
    s = get_settings()
    locale, _ = user_locale(db, user)
    with ui_language(locale):
        lines = [tr("email.welcome.body", name=user.display_name, school=school), "",
                 tr("email.welcome.username", username=user.username), tr("email.welcome.code", code=code), ""]
        if s.public_url:
            lines += [tr("email.open", link=f"{s.public_url.rstrip('/')}/connexion?u={user.username}"), ""]
        lines += [tr("email.welcome.change"), "", "—", tr("email.footer", school=school)]
        msg = EmailMessage()
        msg["Subject"] = f"{school} · {tr('email.welcome.subject')}"
    msg["From"], msg["To"] = s.smtp_from, user.email
    msg.set_content("\n".join(lines))
    try:
        sender(msg)
    except Exception as exc:  # noqa: BLE001
        log.warning("E-mail de bienvenue non envoyé à %s : %s", user.username, exc)
        return False
    return True


def send_pending(db: Session, now: datetime | None = None, *, sender=None, limit: int = 200) -> dict[str, int]:  # noqa: ANN001
    """Envoie les e-mails dont l'heure est venue. Sans SMTP configuré, ils sont marqués « non envoyés »."""
    now = now or datetime.now(UTC)
    sender = sender or _send
    report = {"sent": 0, "failed": 0, "skipped": 0}
    rows = list(db.scalars(select(m.Notification).where(m.Notification.email_status == "pending",
                                                        m.Notification.deliver_after <= now)
                           .order_by(m.Notification.deliver_after).limit(limit)))
    ready = sender is not _send or smtp_ready()
    for n in rows:
        user = db.get(m.User, n.user_id)
        if not ready or user is None or not user.email or user.deleted_at is not None \
                or not email_wanted(db, user, n.kind):
            n.email_status, n.email_error = "skipped", None if ready else "SMTP non configuré"
            report["skipped"] += 1
            continue
        try:
            sender(build_email(db, n, user))
        except Exception as exc:  # noqa: BLE001  (serveur injoignable, adresse refusée…)
            n.email_status, n.email_error = "failed", str(exc)[:500]
            report["failed"] += 1
            log.warning("E-mail non envoyé à %s : %s", user.username, exc)
            continue
        n.email_status, n.email_sent_at = "sent", datetime.now(UTC)
        report["sent"] += 1
    db.flush()
    return report


def start_sender_loop() -> threading.Thread | None:
    """Envoi des e-mails par le serveur lui-même, toutes les `notify_interval_seconds` (si SMTP est configuré)."""
    s = get_settings()
    if s.notify_interval_seconds <= 0 or not smtp_ready():
        return None
    from app.db import session_factory

    stop = threading.Event()

    def run() -> None:
        while not stop.wait(s.notify_interval_seconds):
            try:
                with session_factory()() as db:
                    send_pending(db)
                    db.commit()
            except Exception:  # noqa: BLE001
                log.exception("Envoi des notifications")

    th = threading.Thread(target=run, name="neorys-notify", daemon=True)
    th.start()
    return th


# --------------------------------------------------------------------------- lecture
def for_user(db: Session, user: m.User, limit: int = 50) -> list[m.Notification]:
    return list(db.scalars(select(m.Notification).where(m.Notification.user_id == user.id)
                           .order_by(m.Notification.created_at.desc()).limit(limit)))


def unread_count(db: Session, user: m.User) -> int:
    from sqlalchemy import func

    return db.scalar(select(func.count()).select_from(m.Notification)
                     .where(m.Notification.user_id == user.id, m.Notification.read_at.is_(None))) or 0


def prefs(db: Session, user: m.User) -> dict[str, bool]:
    return {k: email_wanted(db, user, k) for k in EMAIL_KINDS}


def set_pref(db: Session, user: m.User, kind: str, email: bool) -> None:
    if kind not in EMAIL_KINDS:
        raise ValueError(kind)
    pref = db.get(m.NotificationPref, (user.id, kind))
    if pref is None:
        db.add(m.NotificationPref(user_id=user.id, kind=kind, email=email))
    else:
        pref.email = email
    db.flush()
