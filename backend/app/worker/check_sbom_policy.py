"""Daily POL09 crypto-policy check: reconcile findings per live project and notify changes."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx
import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB
from app.core.services.integration_token_service import IntegrationTokenService
from app.modules.notifications.public import AlertDefinitionDB, AlertService, SlackService
from app.modules.sbom.policy.catalog import Catalog, load_catalog
from app.modules.sbom.policy.deployed_source import deployed_observations
from app.modules.sbom.policy.evaluate import BASE_SYSTEMS, Observation, evaluate, merge_sources
from app.modules.sbom.policy.findings_service import (
    StateChange,
    advance_notification_states,
    reconcile_project,
    record_project_status,
)
from app.modules.sbom.policy.github_source import (
    RepositoryCheckError,
    RepositoryRateLimitedError,
    repository_observations,
)
from app.modules.sbom.policy.observed_packages import record_observed_packages
from app.modules.sbom.policy.status import STATE_EXCEPTED, STATE_OVERDUE
from app.modules.sbom.scope import sbom_project_scope
from app.utils.slack import get_slack_bot_token, get_slack_leadership_channel
from app.worker.utils import complete_job_run, complete_with_error, start_job_run

logger = structlog.get_logger()

JOB_NAME = "check_sbom_policy"
ALERT_NAME = "sbom_policy_finding"
HUB_BASE_URL = "https://hub.vizzuality.com"
GITHUB_API = "https://api.github.com"
GITHUB_TIMEOUT_SECONDS = 30.0
FALLBACK_TEMPLATE = ":lock: *{project_name}* · SBOM policy: {summary} <{policy_url}|Details>"
DEADLINE_STATES = frozenset({"upcoming", "open"})
BASE_SYSTEM_SUBJECT = "base system"


@dataclass(frozen=True)
class _Project:
    id: UUID
    name: str
    github_repo: str
    slack_channel_id: str | None


@dataclass
class _Outcome:
    ok: bool
    changes: list[StateChange]
    rate_limited: bool = False


def _describe(change: StateChange) -> str:
    label = (
        f"{change.subject} {change.detected_version}" if change.detected_version else change.subject
    )
    if change.new_state in DEADLINE_STATES:
        return f"{label}: {change.new_state}, deadline {change.deadline_at.date().isoformat()}"
    return f"{label}: {change.new_state}"


def summarize(changes: list[StateChange]) -> str:
    return "; ".join(_describe(c) for c in changes)


async def _live_projects(db: AsyncSession) -> list[_Project]:
    rows = await db.execute(
        select(ProjectDB.id, ProjectDB.name, ProjectDB.github_repo, ProjectDB.slack_channel_id)
        .where(
            sbom_project_scope(), ProjectDB.github_repo.is_not(None), ProjectDB.github_repo != ""
        )
        .order_by(ProjectDB.name)
    )
    return [_Project(*row) for row in rows.all()]


def _uncovered(
    undetermined: list[dict[str, Any]], deployed: list[Observation]
) -> list[dict[str, Any]]:
    """Drop what the repository could not tell but the production SBOM already shows."""
    covered = {o.ecosystem_or_component for o in deployed if o.kind == "runtime"}
    if covered & BASE_SYSTEMS:
        covered.add(BASE_SYSTEM_SUBJECT)
    return [entry for entry in undetermined if entry.get("subject") not in covered]


async def _remember_packages(
    db: AsyncSession, project: _Project, observations: list[Observation], now: datetime
) -> None:
    """Candidate-detection input only: a failure here must not block the policy check."""
    try:
        async with db.begin_nested():
            await record_observed_packages(db, project.id, observations, now)
    except Exception:
        logger.exception("sbom_observed_packages_record_failed", project_id=str(project.id))


async def _check_project(
    db: AsyncSession,
    client: httpx.AsyncClient,
    token: str,
    project: _Project,
    now: datetime,
    catalog: Catalog,
) -> _Outcome:
    deployed = await deployed_observations(db, project.id)
    try:
        repository, undetermined = await repository_observations(client, token, project.github_repo)
    except RepositoryCheckError as exc:
        await record_project_status(
            db, project.id, ok=False, error=exc.reason, undetermined=[], now=now
        )
        # A failed check resolves nothing, but deadlines still pass.
        changes = await advance_notification_states(db, project.id, now)
        await db.commit()
        logger.warning("sbom_policy_check_failed", project_id=str(project.id), reason=exc.reason)
        return _Outcome(
            ok=False,
            changes=changes,
            rate_limited=isinstance(exc, RepositoryRateLimitedError),
        )

    merged = merge_sources(deployed, repository)
    violations = evaluate(merged, now.astimezone(UTC).date(), catalog)
    await _remember_packages(db, project, merged, now)
    changes = await reconcile_project(db, project.id, violations, now)
    await record_project_status(
        db,
        project.id,
        ok=True,
        error=None,
        undetermined=_uncovered(undetermined, deployed),
        now=now,
    )
    await db.commit()
    return _Outcome(ok=True, changes=changes)


async def _advance_only(db: AsyncSession, project: _Project, now: datetime) -> list[StateChange]:
    """Notification transitions of a project whose check did not run or did not finish."""
    try:
        changes = await advance_notification_states(db, project.id, now)
        await db.commit()
    except Exception:
        await db.rollback()
        logger.exception("sbom_policy_advance_failed", project_id=str(project.id))
        return []
    return changes


async def _record_unexpected_failure(db: AsyncSession, project: _Project, now: datetime) -> None:
    await db.rollback()
    logger.exception(
        "sbom_policy_check_failed", project_id=str(project.id), reason="internal error"
    )
    try:
        await record_project_status(
            db, project.id, ok=False, error="internal error", undetermined=[], now=now
        )
        await db.commit()
    except Exception:
        await db.rollback()
        logger.exception("sbom_policy_status_failed", project_id=str(project.id))


async def _enabled_alert(db: AsyncSession) -> AlertDefinitionDB | None:
    return (
        await db.execute(
            select(AlertDefinitionDB).where(
                AlertDefinitionDB.name == ALERT_NAME,
                AlertDefinitionDB.is_enabled.is_(True),
            )
        )
    ).scalar_one_or_none()


async def _send(
    db: AsyncSession,
    alert_id: int,
    bot_token: str,
    channel_id: str,
    project: _Project,
    changes: list[StateChange],
) -> bool:
    template = await AlertService.get_template(db, alert_id, "initial") or FALLBACK_TEMPLATE
    message = AlertService.render_template(
        template,
        {
            "project_name": project.name,
            "summary": summarize(changes),
            "policy_url": f"{HUB_BASE_URL}/projects/{project.id}/sbom",
        },
    )
    response = await SlackService.send_message(bot_token, channel_id, message)
    ok = bool(response.get("ok"))
    await AlertService.log_notification(
        db=db,
        project_id=project.id,
        alert_definition_id=alert_id,
        channel_id=channel_id,
        message=message,
        status="sent" if ok else "failed",
        error_message=None if ok else response.get("error"),
        metadata={"finding_ids": [str(c.finding_id) for c in changes]},
    )
    # One commit per send: a later failure must not roll back the record of a sent message.
    await db.commit()
    if ok:
        logger.info(
            "sbom_policy_notified",
            project_id=str(project.id),
            channel_id=channel_id,
            changes=len(changes),
        )
    else:
        logger.error(
            "alert_send_failed",
            alert_type=ALERT_NAME,
            project_id=str(project.id),
            error=response.get("error"),
        )
    return ok


async def _notify(db: AsyncSession, project: _Project, changes: list[StateChange]) -> int:
    """Post the project's changes; returns how many messages were sent.

    Entering an exception is recorded but not announced; its expiry is.
    """
    notifiable = [c for c in changes if c.new_state != STATE_EXCEPTED]
    if not notifiable:
        return 0
    alert = await _enabled_alert(db)
    if alert is None:
        return 0
    bot_token = await get_slack_bot_token(db)
    if not bot_token:
        return 0
    leadership = await get_slack_leadership_channel(db)
    channel = project.slack_channel_id or leadership

    deliveries: list[tuple[str, list[StateChange]]] = []
    # A project silence mutes its own channel only; overdue escalations always reach leadership.
    if channel and not await AlertService.is_silenced(db, project.id, alert.id):
        deliveries.append((channel, notifiable))
    overdue = [c for c in notifiable if c.new_state == STATE_OVERDUE]
    if overdue and leadership and leadership not in {ch for ch, _ in deliveries}:
        deliveries.append((leadership, overdue))
    sent = 0
    for channel_id, batch in deliveries:
        if await _send(db, alert.id, bot_token, channel_id, project, batch):
            sent += 1
    return sent


async def check_sbom_policy(ctx: dict) -> dict[str, Any]:
    db: AsyncSession = ctx["db"]
    job_run = await start_job_run(db, JOB_NAME)
    logger.info("job_started", job_name=JOB_NAME, job_run_id=str(job_run.id))

    try:
        token = await IntegrationTokenService.get_token(db, "github")
        if not token:
            return await complete_with_error(db, job_run, "GitHub integration token not configured")

        now = datetime.now(UTC)
        projects = await _live_projects(db)
        catalog = await load_catalog(db)
        checked = failed = skipped = changes = alerts_sent = 0
        rate_limited = False
        async with httpx.AsyncClient(base_url=GITHUB_API, timeout=GITHUB_TIMEOUT_SECONDS) as client:
            for index, project in enumerate(projects):
                if rate_limited:
                    # Not checked this run: the status row stays as it was, but time-based
                    # transitions are still notified.
                    skipped += 1
                    outcome = _Outcome(ok=False, changes=await _advance_only(db, project, now))
                else:
                    try:
                        outcome = await _check_project(db, client, token, project, now, catalog)
                    except Exception:
                        await _record_unexpected_failure(db, project, now)
                        outcome = _Outcome(ok=False, changes=await _advance_only(db, project, now))
                    if outcome.ok:
                        checked += 1
                    else:
                        failed += 1
                    if outcome.rate_limited:
                        rate_limited = True
                        logger.warning(
                            "sbom_policy_rate_limited",
                            project_id=str(project.id),
                            skipped=len(projects) - index - 1,
                        )
                changes += len(outcome.changes)
                if not outcome.changes:
                    continue
                try:
                    alerts_sent += await _notify(db, project, outcome.changes)
                except Exception:
                    await db.rollback()
                    logger.exception("sbom_policy_notify_failed", project_id=str(project.id))

        await db.refresh(job_run)
        job_run.projects_checked = checked
        job_run.alerts_sent = alerts_sent
        await complete_job_run(db, job_run)
        logger.info(
            "job_completed",
            job_name=JOB_NAME,
            projects_checked=checked,
            projects_failed=failed,
            projects_skipped=skipped,
            changes=changes,
            alerts_sent=alerts_sent,
        )
        return {
            "status": "completed",
            "job_run_id": job_run.id,
            "projects_checked": checked,
            "projects_failed": failed,
            "projects_skipped": skipped,
            "changes": changes,
            "alerts_sent": alerts_sent,
        }
    except Exception as e:
        logger.exception("job_failed", job_name=JOB_NAME)
        await db.rollback()
        return await complete_with_error(db, job_run, str(e))
