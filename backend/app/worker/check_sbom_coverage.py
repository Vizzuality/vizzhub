"""Flags production deploys without an SBOM and notifies the leadership channel."""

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
    "commit {commit_short} · project *{project_name}*. <{coverage_url}|SBOM coverage>"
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
        alerts_sent = 0
        if to_notify:
            alert_definition = (
                await db.execute(
                    select(AlertDefinitionDB).where(
                        AlertDefinitionDB.name == ALERT_NAME,
                        AlertDefinitionDB.is_enabled.is_(True),
                    )
                )
            ).scalar_one_or_none()
            bot_token = await get_slack_bot_token(db) if alert_definition else None
            channel_id = await get_slack_leadership_channel(db) if bot_token else None

            alert_id = alert_definition.id if alert_definition else None
            if alert_id is not None and bot_token and channel_id:
                deployment_ids = [(i, i.event.deployment_id) for i in to_notify]
                for item, deployment_id in deployment_ids:
                    try:
                        # A rollback after an earlier failure expires every loaded row.
                        await db.refresh(item.event)
                        if await _notify(db, alert_id, bot_token, channel_id, item):
                            alerts_sent += 1
                        await db.commit()
                    except Exception:
                        await db.rollback()
                        logger.exception("sbom_notify_failed", deployment_id=deployment_id)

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
