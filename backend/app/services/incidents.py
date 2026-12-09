"""Incident lifecycle management: open -> investigating -> resolved -> closed."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import log_event
from app.db.models import Incident, IncidentEvent, Website, utcnow

ACTIVE_STATUSES = ("open", "investigating")
ALL_STATUSES = ("open", "investigating", "resolved", "closed")
SEVERITY_BY_CATEGORY = {"availability": "critical", "ssl": "high", "latency": "medium"}

ALLOWED_TRANSITIONS = {
    "open": {"investigating", "resolved", "closed"},
    "investigating": {"open", "resolved", "closed"},
    "resolved": {"investigating", "closed", "open"},
    "closed": {"open"},  # re-open
}


class TransitionError(ValueError):
    pass


def find_active_incident(db: Session, website_id: int, category: str) -> Incident | None:
    return db.scalars(
        select(Incident)
        .where(
            Incident.website_id == website_id,
            Incident.category == category,
            Incident.status.in_(ACTIVE_STATUSES),
        )
        .order_by(Incident.started_at.desc())
    ).first()


def add_event(db: Session, incident: Incident, event_type: str, message: str, author: str = "system") -> IncidentEvent:
    ev = IncidentEvent(incident_id=incident.id, event_type=event_type, message=message, author=author)
    db.add(ev)
    incident.events.append(ev)
    return ev


def open_incident(
    db: Session,
    website: Website,
    category: str,
    title: str,
    description: str,
    severity: str | None = None,
) -> Incident:
    incident = Incident(
        website_id=website.id,
        title=title,
        description=description,
        category=category,
        severity=severity or SEVERITY_BY_CATEGORY.get(category, "medium"),
        status="open",
        auto_created=True,
    )
    db.add(incident)
    db.flush()
    add_event(db, incident, "created", f"Incident opened automatically: {description}")
    log_event(
        db,
        "incident.opened",
        f"Incident #{incident.id} opened for {website.name}: {title}",
        "ERROR",
        website_id=website.id,
        website=website.url,
        severity="CRITICAL",
        error=description,
        incident_id=incident.id,
        extra={"category": category, "incident_severity": incident.severity},
    )
    return incident


def auto_resolve(db: Session, incident: Incident, message: str) -> Incident:
    incident.status = "resolved"
    incident.resolved_at = utcnow()
    add_event(db, incident, "recovery", message)
    website = incident.website
    log_event(
        db,
        "incident.resolved",
        f"Incident #{incident.id} auto-resolved after {int(incident.duration_seconds)}s: {message}",
        "INFO",
        website_id=incident.website_id,
        website=website.url if website else None,
        severity="OK",
        incident_id=incident.id,
        extra={"duration_seconds": incident.duration_seconds, "category": incident.category},
    )
    return incident


def change_status(db: Session, incident: Incident, new_status: str, author: str = "operator", note: str | None = None) -> Incident:
    if new_status not in ALL_STATUSES:
        raise TransitionError(f"Unknown status '{new_status}'")
    if new_status == incident.status:
        return incident
    if new_status not in ALLOWED_TRANSITIONS[incident.status]:
        raise TransitionError(f"Cannot move incident from '{incident.status}' to '{new_status}'")
    old = incident.status
    now = utcnow()
    incident.status = new_status
    if new_status == "investigating" and incident.acknowledged_at is None:
        incident.acknowledged_at = now
    if new_status == "resolved":
        incident.resolved_at = incident.resolved_at or now
    if new_status == "closed":
        incident.resolved_at = incident.resolved_at or now
        incident.closed_at = now
    if new_status in ACTIVE_STATUSES:
        incident.resolved_at = None
        incident.closed_at = None
    msg = f"Status changed from {old} to {new_status}"
    if note:
        msg += f" — {note}"
    add_event(db, incident, "status_change", msg, author)
    log_event(
        db,
        "incident.status_changed",
        f"Incident #{incident.id}: {msg}",
        website_id=incident.website_id,
        incident_id=incident.id,
        extra={"from": old, "to": new_status, "author": author},
    )
    return incident
