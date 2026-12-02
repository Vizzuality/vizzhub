"""EVM for a past month uses only the tracker data known at that month's end."""

import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB
from app.core.models.user import UserDB
from app.modules.tracker.models import (
    ProgressReportDB,
    ReportDB,
    ReportingPeriodDB,
    ReportPartDB,
)
from app.modules.tracker.models.non_staff_cost import NonStaffCostDB
from app.modules.tracker.public import get_evm_from_tracker

START, END = dt.date(2026, 1, 1), dt.date(2026, 12, 31)


async def _project_with_two_months(db: AsyncSession, program_id: str) -> ProjectDB:
    project = ProjectDB(
        name="EVM", code="EVM", program_id=program_id, start_date=START, end_date=END
    )
    user = UserDB(email="evm@test.com", first_name="E", last_name="V", active=True)
    march = ReportingPeriodDB(date=dt.date(2026, 3, 1), status="finished")
    june = ReportingPeriodDB(date=dt.date(2026, 6, 1), status="finished")
    db.add_all([project, user, march, june])
    await db.flush()
    for period, cost, progress in ((march, "1000", "0.2000"), (june, "3000", "0.6000")):
        report = ReportDB(user_id=user.id, reporting_period_id=period.id, estimated=False)
        db.add(report)
        await db.flush()
        db.add_all(
            [
                ReportPartDB(
                    report_id=report.id,
                    project_id=project.id,
                    percentage=Decimal("0.5"),
                    cost=Decimal(cost),
                ),
                NonStaffCostDB(
                    project_id=project.id,
                    reporting_period_id=period.id,
                    cost=Decimal("100"),
                    cost_type="travel",
                ),
                ProgressReportDB(
                    project_id=project.id,
                    reporting_period_id=period.id,
                    percentage=Decimal(progress),
                ),
            ]
        )
    await db.flush()
    return project


@pytest.mark.asyncio
async def test_past_month_evm_ignores_later_periods(
    db_session: AsyncSession, default_program: str
) -> None:
    project = await _project_with_two_months(db_session, default_program)

    evm = await get_evm_from_tracker(project.id, db_session, START, END, as_of=dt.date(2026, 4, 30))

    assert evm.cost_to_date == pytest.approx(1100)
    assert evm.percent_completed == pytest.approx(0.2)
    assert evm.percent_planned == pytest.approx((dt.date(2026, 4, 30) - START).days / 364)


@pytest.mark.asyncio
async def test_without_as_of_evm_uses_everything_up_to_today(
    db_session: AsyncSession, default_program: str
) -> None:
    project = await _project_with_two_months(db_session, default_program)

    evm = await get_evm_from_tracker(project.id, db_session, START, END)

    assert evm.cost_to_date == pytest.approx(4200)
    assert evm.percent_completed == pytest.approx(0.6)


@pytest.mark.asyncio
async def test_history_capture_stores_the_evm_of_each_past_month(
    db_session: AsyncSession, default_program: str, scoring_config
) -> None:
    from sqlalchemy import select

    from app.core.models.job import JobType
    from app.core.services.job_service import JobService
    from app.modules.scorecard.models.metrics import MetricsDB
    from app.worker.tasks import capture_history_task

    project = await _project_with_two_months(db_session, default_program)
    project.has_scorecard = True
    job = await JobService.create_job(db_session, JobType.CAPTURE_HISTORY, "h", params={})
    await db_session.commit()

    await capture_history_task(
        {"db": db_session, "score_cache": None}, str(job.id), str(project.id), 2026, 4, 2026, 4
    )

    rows = (
        (await db_session.execute(select(MetricsDB).where(MetricsDB.project_id == project.id)))
        .scalars()
        .all()
    )
    assert rows
    for row in rows:
        assert float(row.cost_to_date) == pytest.approx(1100)
        assert float(row.percent_completed) == pytest.approx(0.2)
