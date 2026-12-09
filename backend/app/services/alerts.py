"""Alert engine with state-change de-duplication and recovery notifications.

An alert is only generated when the state of a (website, category) pair *changes*,
so an outage that lasts an hour produces one CRITICAL alert and one recovery alert,
not one alert per check.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import log_event
from app.db.models import Alert, Website
from app.monitoring.evaluator import OK

LEVEL_BY_SEVERITY = {"OK": "INFO", "INFO": "INFO", "WARNING": "WARNING", "CRITICAL": "ERROR", "UNKNOWN": "WARNING"}


def last_alert(db: Session, website_id: int, category: str) -> Alert | None:
    return db.scalars(
        select(Alert)
        .where(Alert.website_id == website_id, Alert.category == category)
        .order_by(Alert.created_at.desc(), Alert.id.desc())
    ).first()


def current_state(db: Session, website_id: int, category: str) -> str:
    alert = last_alert(db, website_id, category)
    return alert.severity if alert else OK


def process_state(
    db: Session,
    website: Website,
    category: str,
    new_state: str,
    message: str,
    *,
    alert_on_recovery: bool = True,
    incident_id: int | None = None,
) -> Alert | None:
    """Create an alert if ``new_state`` differs from the last known state. Returns the alert."""
    previous = current_state(db, website.id, category)
    if new_state == previous:
        return None  # duplicate suppression: same ongoing condition
    is_recovery = new_state == OK
    if is_recovery and not alert_on_recovery:
        # Still record the state transition silently so the next failure alerts again.
        alert = Alert(
            website_id=website.id, category=category, severity=OK, previous_severity=previous,
            message=f"[silent] {message}", is_recovery=True, acknowledged=True,
        )
        db.add(alert)
        return None
    text = f"RECOVERY: {message}" if is_recovery else message
    alert = Alert(
        website_id=website.id,
        incident_id=incident_id,
        category=category,
        severity=new_state,
        previous_severity=previous,
        message=text,
        is_recovery=is_recovery,
        acknowledged=is_recovery,  # recoveries need no action
    )
    db.add(alert)
    db.flush()
    log_event(
        db,
        "alert.recovery" if is_recovery else "alert.raised",
        f"[{new_state}] {website.name} ({category}): {text}",
        LEVEL_BY_SEVERITY.get(new_state, "INFO"),
        website_id=website.id,
        website=website.url,
        severity=new_state,
        incident_id=incident_id,
        extra={"category": category, "previous_severity": previous, "alert_id": alert.id},
    )
    return alert
