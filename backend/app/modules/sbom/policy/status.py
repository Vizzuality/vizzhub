"""Effective status of a POL09 finding: the stored status plus the states derived at read time.

Overdue and excepted are never stored. The API, the coverage count and the notification
state of the daily job all derive them here, so they can never disagree.
"""

from datetime import datetime
from typing import Literal

from app.modules.sbom.models.policy import SbomPolicyExceptionDB, SbomPolicyFindingDB

type EffectiveStatus = Literal["upcoming", "open", "overdue", "excepted", "resolved"]

STATUS_UPCOMING = "upcoming"
STATUS_OPEN = "open"
STATUS_RESOLVED = "resolved"
STATE_OVERDUE = "overdue"
STATE_EXCEPTED = "excepted"

EXCEPTION_PENDING = "pending"
EXCEPTION_APPROVED = "approved"
EXCEPTION_REJECTED = "rejected"


def is_active(exception: SbomPolicyExceptionDB | None, now: datetime) -> bool:
    return (
        exception is not None
        and exception.status == EXCEPTION_APPROVED
        and exception.expires_at is not None
        and exception.expires_at > now
    )


def effective_status(
    finding: SbomPolicyFindingDB, exception: SbomPolicyExceptionDB | None, now: datetime
) -> EffectiveStatus:
    """An active exception wins over open and overdue; once it expires the original deadline
    applies again."""
    if finding.status == STATUS_RESOLVED:
        return STATUS_RESOLVED
    if is_active(exception, now):
        return STATE_EXCEPTED
    # Upcoming is a matter of time, not of the stored status: a project whose check keeps
    # failing still moves to open once the effective date passes.
    if now < finding.effective_at:
        return STATUS_UPCOMING
    return STATE_OVERDUE if finding.deadline_at < now else STATUS_OPEN
