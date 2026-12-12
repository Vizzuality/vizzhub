"""Daily refresh of the POL09 catalog: support windows and prohibited-library candidates."""

from datetime import UTC, datetime
from typing import Any

import httpx
import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notifications.public import AlertDefinitionDB, AlertService, SlackService
from app.modules.sbom.models.policy_catalog import SbomPolicyCandidateDB
from app.modules.sbom.policy.candidates import detect_candidates
from app.modules.sbom.policy.window_refresh import WindowRefreshResult, refresh_support_windows
from app.utils.slack import get_slack_bot_token, get_slack_leadership_channel
from app.worker.utils import complete_job_run, complete_with_error, start_job_run

logger = structlog.get_logger()

JOB_NAME = "refresh_sbom_policy_catalog"
ALERT_NAME = "sbom_policy_candidate"
HUB_BASE_URL = "https://hub.vizzuality.com"
HTTP_TIMEOUT_SECONDS = 20.0
MAX_LISTED_NAMES = 10
FALLBACK_TEMPLATE = ":mag: SBOM policy: {summary} <{catalog_url}|Review>"


def summarize_candidates(candidates: list[SbomPolicyCandidateDB]) -> str:
    names = [f"{c.display_name} ({c.ecosystem})" for c in candidates]
    listed = ", ".join(names[:MAX_LISTED_NAMES])
    if len(names) > MAX_LISTED_NAMES:
        listed += f" and {len(names) - MAX_LISTED_NAMES} more"
    return f"{len(names)} new prohibited-library candidate(s): {listed}"


async def _enabled_alert(db: AsyncSession) -> AlertDefinitionDB | None:
    return (
        await db.execute(
            select(AlertDefinitionDB).where(
                AlertDefinitionDB.name == ALERT_NAME,
                AlertDefinitionDB.is_enabled.is_(True),
            )
        )
    ).scalar_one_or_none()


async def _notify(db: AsyncSession, candidates: list[SbomPolicyCandidateDB]) -> int:
    """Post one message to the alert's channel; returns how many were sent."""
    if not candidates:
        return 0
    alert = await _enabled_alert(db)
    if alert is None:
        return 0
    bot_token = await get_slack_bot_token(db)
    # The channel picked in the alert admin, else the leadership channel.
    channel = (alert.config_json or {}).get(
        "recipient_slack_channel_id"
    ) or await get_slack_leadership_channel(db)
    if not bot_token or not channel:
        logger.warning("sbom_candidate_notice_skipped", reason="slack not configured")
        return 0
    template = await AlertService.get_template(db, alert.id, "initial") or FALLBACK_TEMPLATE
    message = AlertService.render_template(
        template,
        {
            "summary": summarize_candidates(candidates),
            "catalog_url": f"{HUB_BASE_URL}/sbom/compliance/candidates",
        },
    )
    response = await SlackService.send_message(bot_token, channel, message)
    if response.get("ok"):
        logger.info("sbom_candidate_notified", channel_id=channel, candidates=len(candidates))
        return 1
    logger.error("alert_send_failed", alert_type=ALERT_NAME, error=response.get("error"))
    return 0


async def _windows_step(
    db: AsyncSession, client: httpx.AsyncClient, now: datetime
) -> tuple[WindowRefreshResult, str | None]:
    """Run the windows step; the second item names the exception when the step failed."""
    try:
        result = await refresh_support_windows(db, client, now)
        await db.commit()
        return result, None
    except Exception as exc:
        await db.rollback()
        logger.error("sbom_catalog_refresh_failed", step="windows", error_type=type(exc).__name__)
        return WindowRefreshResult(), type(exc).__name__


async def _candidates_step(
    db: AsyncSession, client: httpx.AsyncClient, now: datetime
) -> tuple[list[SbomPolicyCandidateDB], str | None]:
    """Run the candidates step; the second item names the exception when the step failed."""
    try:
        found = await detect_candidates(db, client, now)
        await db.commit()
        return found, None
    except Exception as exc:
        await db.rollback()
        logger.error(
            "sbom_catalog_refresh_failed", step="candidates", error_type=type(exc).__name__
        )
        return [], type(exc).__name__


def _error_message(
    windows: WindowRefreshResult, windows_error: str | None, candidates_error: str | None
) -> str | None:
    parts: list[str] = []
    if windows_error:
        parts.append(f"windows: {windows_error}")
    elif windows.failed_components:
        parts.append("windows: " + ", ".join(f"{c} failed" for c in windows.failed_components))
    if candidates_error:
        parts.append(f"candidates: {candidates_error}")
    return "; ".join(parts) or None


async def refresh_sbom_policy_catalog(ctx: dict) -> dict[str, Any]:
    db: AsyncSession = ctx["db"]
    job_run = await start_job_run(db, JOB_NAME)
    logger.info("job_started", job_name=JOB_NAME, job_run_id=str(job_run.id))

    try:
        now = datetime.now(UTC)
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as client:
            windows, windows_error = await _windows_step(db, client, now)
            candidates, candidates_error = await _candidates_step(db, client, now)

        alerts_sent = 0
        try:
            alerts_sent = await _notify(db, candidates)
        except Exception as exc:
            await db.rollback()
            logger.error("sbom_candidate_notify_failed", error_type=type(exc).__name__)

        error_message = _error_message(windows, windows_error, candidates_error)
        await db.refresh(job_run)
        job_run.alerts_sent = alerts_sent
        summary: dict[str, Any] = {
            "job_run_id": job_run.id,
            "windows_added": windows.added,
            "windows_changed": windows.changed,
            "failed_components": windows.failed_components,
            "new_candidates": len(candidates),
            "alerts_sent": alerts_sent,
        }
        if windows_error or candidates_error:
            await complete_with_error(db, job_run, error_message or "")
            return {**summary, "status": "error", "error": error_message}

        job_run.error_message = error_message
        await complete_job_run(db, job_run)
        logger.info(
            "job_completed",
            job_name=JOB_NAME,
            windows_added=windows.added,
            windows_changed=windows.changed,
            failed_components=len(windows.failed_components),
            new_candidates=len(candidates),
            alerts_sent=alerts_sent,
            error=error_message,
        )
        return {**summary, "status": "completed", "error": error_message}
    except Exception as e:
        logger.exception("job_failed", job_name=JOB_NAME)
        await db.rollback()
        return await complete_with_error(db, job_run, str(e))
