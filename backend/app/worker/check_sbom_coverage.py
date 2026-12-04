"""Flags production deploys without an SBOM and notifies the configured Slack channel."""

from datetime import UTC, datetime
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notifications.public import AlertDefinitionDB, AlertService, SlackService
from app.modules.sbom.services.deploy_check import (
    MissingSbom,
    check_pending_deploys,
    unnotified_missing,
)
from app.utils.slack import get_slack_bot_token, get_slack_leadership_channel
from app.worker.utils import complete_job_run, complete_with_error, start_job_run

logger = structlog.get_logger()

ALERT_NAME = "sbom_missing_on_deploy"
HUB_BASE_URL = "https://hub.vizzuality.com"
COVERAGE_URL = f"{HUB_BASE_URL}/sbom/coverage"
SHORT_SHA_LENGTH = 7
FALLBACK_TEMPLATE = (
    ":warning: Production deploy without SBOM: *{repository}* ({environment}) "
    "commit {commit_short} · project *{project_name}* · missing: {missing_components}. "
    "<{coverage_url}|SBOM coverage>"
)


async def _notify(
    db: AsyncSession,
    alert_id: int,
    bot_token: str,
    channel_id: str,
    item: MissingSbom,
) -> bool:
    event = item.event
    template = await AlertService.get_template(db, alert_id, "initial") or FALLBACK_TEMPLATE
    message = AlertService.render_template(
        template,
        {
            "repository": event.repository_full_name,
            "environment": event.environment,
            "commit_short": event.commit_sha[:SHORT_SHA_LENGTH],
            "project_name": ", ".join(item.project_names),
            "missing_components": ", ".join(event.missing_components or []) or "every component",
            "coverage_url": COVERAGE_URL,
        },
    )
    response = await SlackService.send_message(bot_token, channel_id, message)
    ok = bool(response.get("ok"))
    await AlertService.log_notification(
        db=db,
        project_id=item.project_ids[0],
        alert_definition_id=alert_id,
        channel_id=channel_id,
        message=message,
        status="sent" if ok else "failed",
        error_message=None if ok else response.get("error"),
        metadata={"deployment_id": event.deployment_id},
    )
    if ok:
        event.notified_at = datetime.now(UTC)
        logger.info(
            "sbom_missing_notified",
            repository=event.repository_full_name,
            environment=event.environment,
            deployment_id=event.deployment_id,
        )
    else:
        logger.error("alert_send_failed", alert_type=ALERT_NAME, error=response.get("error"))
    return ok


async def _enabled_alert(db: AsyncSession) -> AlertDefinitionDB | None:
    return (
        await db.execute(
            select(AlertDefinitionDB).where(
                AlertDefinitionDB.name == ALERT_NAME,
                AlertDefinitionDB.is_enabled.is_(True),
            )
        )
    ).scalar_one_or_none()


async def _resolve_alert_config(
    db: AsyncSession, alert_definition: AlertDefinitionDB
) -> tuple[int, str, str] | None:
    bot_token = await get_slack_bot_token(db)
    if not bot_token:
        return None
    # The channel picked in the alert admin, else the leadership channel.
    channel_id = (alert_definition.config_json or {}).get(
        "recipient_slack_channel_id"
    ) or await get_slack_leadership_channel(db)
    if not channel_id:
        return None
    return alert_definition.id, bot_token, channel_id


async def _notify_item(
    db: AsyncSession,
    alert_id: int,
    bot_token: str,
    channel_id: str,
    item: MissingSbom,
    deployment_id: int,
) -> bool:
    try:
        # A rollback after an earlier failure expires every loaded row.
        await db.refresh(item.event)
        sent = await _notify(db, alert_id, bot_token, channel_id, item)
        await db.commit()
        return sent
    except Exception:
        await db.rollback()
        logger.exception("sbom_notify_failed", deployment_id=deployment_id)
        return False


async def _notify_missing(db: AsyncSession, to_notify: list[MissingSbom], now: datetime) -> int:
    """Alert each missing SBOM; returns how many alerts were sent."""
    alert_definition = await _enabled_alert(db)
    if alert_definition is None:
        # Not queued while the alert is off: enabling it later must not flush a
        # backlog of old deploys. A Slack misconfiguration, instead, retries.
        for item in to_notify:
            item.event.notified_at = now
        await db.commit()
        logger.info("sbom_missing_suppressed", count=len(to_notify))
        return 0
    config = await _resolve_alert_config(db, alert_definition)
    if config is None:
        return 0
    alert_id, bot_token, channel_id = config
    # Read ids up front: a rollback expires every loaded row.
    deployment_ids = [(i, i.event.deployment_id) for i in to_notify]
    sent = 0
    for item, deployment_id in deployment_ids:
        if await _notify_item(db, alert_id, bot_token, channel_id, item, deployment_id):
            sent += 1
    return sent


async def check_sbom_coverage(ctx: dict) -> dict[str, Any]:
    db: AsyncSession = ctx["db"]
    job_run = await start_job_run(db, "check_sbom_coverage")
    logger.info("job_started", job_name="check_sbom_coverage", job_run_id=str(job_run.id))

    try:
        now = datetime.now(UTC)
        check = await check_pending_deploys(db, now)
        # Commit statuses first: the coverage view must reflect them even with the alert off.
        await db.commit()

        to_notify = await unnotified_missing(db, now)
        alerts_sent = await _notify_missing(db, to_notify, now) if to_notify else 0

        await db.refresh(job_run)
        job_run.projects_checked = check.checked
        job_run.alerts_sent = alerts_sent
        await complete_job_run(db, job_run)
        logger.info(
            "job_completed",
            job_name="check_sbom_coverage",
            checked=check.checked,
            expired=check.expired,
            missing=len(to_notify),
            alerts_sent=alerts_sent,
        )
        return {
            "status": "completed",
            "job_run_id": job_run.id,
            "checked": check.checked,
            "missing": len(to_notify),
            "alerts_sent": alerts_sent,
        }
    except Exception as e:
        logger.exception("job_failed")
        await db.rollback()
        return await complete_with_error(db, job_run, str(e))
