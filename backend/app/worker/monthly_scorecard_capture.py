"""Monthly scorecard capture cron job.

Runs on the 5th of each month at 2 AM UTC. Captures the previous month's
metrics for all live projects with has_scorecard enabled, then recalculates
that month's global scores from the fresh snapshots.
"""

import asyncio
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB
from app.modules.notifications.models.slack import ScheduledJobRunDB
from app.modules.scorecard.api.capture import (
    _build_metrics_data,
    _collect_from_github,
    _collect_from_jira,
    _first_day_of_month,
    _last_day_of_month,
)
from app.modules.scorecard.models.metrics import SnapshotType
from app.modules.scorecard.services.global_metrics_service import GlobalMetricsService
from app.modules.scorecard.services.metrics_service import MetricsService
from app.modules.tracker.public import inject_evm_into_preserved
from app.worker.utils import complete_job_run, start_job_run

if TYPE_CHECKING:
    from app.config import ScoringConfig

logger = structlog.get_logger()


async def _get_scorecard_projects(db: AsyncSession) -> list[ProjectDB]:
    """Get all live projects with scorecard enabled."""
    result = await db.execute(
        select(ProjectDB).where(
            ProjectDB.status == "live",
            ProjectDB.has_scorecard.is_(True),
        )
    )
    return list(result.scalars().all())


async def _recalculate_global(
    db: AsyncSession, config: "ScoringConfig", year: int, month: int
) -> bool:
    """Recompute the month's global scores; a failure must not fail the capture."""
    try:
        record = await GlobalMetricsService(config).calculate_and_store(db, year, month)
    except Exception:
        await db.rollback()
        logger.exception("global_metrics_recalc_failed", year=year, month=month)
        return False
    logger.info(
        "global_metrics_recalculated",
        year=year,
        month=month,
        project_count=record.project_count,
    )
    return True


async def monthly_scorecard_capture(ctx: dict) -> dict:
    """Capture current month metrics for all scorecard-enabled projects."""
    from app.config import read_scoring_config

    db: AsyncSession = ctx["db"]
    score_cache = ctx.get("score_cache")
    # The worker never runs the API startup that loads the global config, so
    # get_scoring_config() here was an empty config (all weights 0).
    config = await read_scoring_config(db)

    job_run = await start_job_run(db, "monthly_scorecard_capture")
    # Hold the PK as a plain int so the outer except can use it even after a
    # rollback expires the ORM instance.
    job_run_id = job_run.id
    logger.info("job_started", job_name="monthly_scorecard_capture", job_run_id=str(job_run_id))

    try:
        today = date.today()
        year, month = today.year, today.month

        if today.day <= 5:
            month -= 1
            if month < 1:
                month = 12
                year -= 1

        month_start = _first_day_of_month(year, month)
        month_end = _last_day_of_month(year, month)

        projects = await _get_scorecard_projects(db)
        not_started = [p for p in projects if p.start_date and p.start_date > month_end]
        if not_started:
            # A project that goes live after the month closes has nothing to measure
            # yet; capturing it would store a cumulative range that ends before it starts.
            logger.info(
                "capture_skipped_not_started",
                projects=[p.name for p in not_started],
                year=year,
                month=month,
            )
            projects = [p for p in projects if p not in not_started]
        logger.info(
            "capture_started",
            project_count=len(projects),
            year=year,
            month=month,
        )

        captured = 0
        errors = []

        for project in projects:
            try:
                project_start = project.start_date or month_start

                preserved = await MetricsService.get_manual_fields_for_historical_capture(
                    db, project.id, year, month
                )

                # Inject budget_total and tracker EVM fields
                budget = float(project.budget) if project.budget is not None else None
                await inject_evm_into_preserved(
                    preserved,
                    project.id,
                    db,
                    budget,
                    project.start_date,
                    project.end_date,
                    as_of=month_end,
                )

                punctual_jira = await _collect_from_jira(db, project, month_start, month_end)
                punctual_github = await _collect_from_github(db, project, month_start, month_end)
                punctual_data = _build_metrics_data(
                    month_start, month_end, punctual_jira, punctual_github, preserved
                )

                await MetricsService.upsert_metrics(
                    db, project.id, year, month, SnapshotType.PUNCTUAL, config, punctual_data
                )

                cumulative_jira = await _collect_from_jira(db, project, project_start, month_end)
                cumulative_github = await _collect_from_github(
                    db, project, project_start, month_end
                )
                cumulative_data = _build_metrics_data(
                    project_start, month_end, cumulative_jira, cumulative_github, preserved
                )

                await MetricsService.upsert_metrics(
                    db, project.id, year, month, SnapshotType.CUMULATIVE, config, cumulative_data
                )

                # Commit per project: the except below rolls back, and without a
                # commit that would also discard every project captured before it.
                await db.commit()
                if score_cache:
                    await score_cache.invalidate(str(project.id))

                captured += 1
                logger.info("project_captured", project=project.name)

            except Exception as e:
                # Rollback so the session is usable for the next project.
                # Without this, SQLAlchemy raises PendingRollbackError on every
                # subsequent operation and one bad row poisons the whole run.
                await db.rollback()
                errors.append({"project": project.name, "error": str(e)})
                logger.error("project_capture_failed", project=project.name, error=str(e))

            await asyncio.sleep(5)

        logger.info(
            "capture_completed",
            captured=captured,
            errors=len(errors),
        )

        global_recalculated = await _recalculate_global(db, config, year, month)

        job_run.projects_checked = len(projects)
        job_run.alerts_sent = captured
        await complete_job_run(db, job_run)

        return {
            "status": "completed",
            "job_run_id": str(job_run_id),
            "year": year,
            "month": month,
            "captured": captured,
            "errors": len(errors),
            "error_details": errors,
            "global_recalculated": global_recalculated,
        }

    except Exception as e:
        logger.exception("job_failed")
        # Rollback any half-finished transaction, then write the error status
        # via a raw UPDATE rather than via the ORM instance — `job_run` may be
        # in an inconsistent state after the failed flush. Without this dual
        # safeguard, a poisoned session leaves the row stuck in `running`.
        await db.rollback()
        await db.execute(
            update(ScheduledJobRunDB)
            .where(ScheduledJobRunDB.id == job_run_id)
            .values(
                status="error",
                completed_at=datetime.now(UTC),
                error_message=str(e)[:2000],
            )
        )
        await db.commit()

        return {
            "status": "error",
            "job_run_id": str(job_run_id),
            "error": str(e),
        }
