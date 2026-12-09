"""Observed packages recorded by the daily POL09 check."""

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB, ProjectStatus
from app.modules.sbom.models.policy import SbomPolicyProjectStatusDB
from app.modules.sbom.models.policy_catalog import SbomPolicyObservedPackageDB
from app.modules.sbom.policy.catalog import load_catalog
from app.modules.sbom.policy.evaluate import Observation
from app.modules.sbom.policy.github_source import RepositoryCheckError
from app.modules.sbom.policy.observed_packages import observed_packages, record_observed_packages
from app.worker import check_sbom_policy as job


def _pkg(ecosystem: str, name: str, source: str = "repository") -> Observation:
    return Observation("package", ecosystem, name, "1.0.0", "lock", source)


async def _project(db: AsyncSession, code: str, name: str, status: str) -> ProjectDB:
    project = ProjectDB(
        name=name, code=code, status=status, github_repo="acme/widget", slack_channel_id="C1"
    )
    db.add(project)
    await db.commit()
    return project


async def _all(db: AsyncSession) -> list[SbomPolicyObservedPackageDB]:
    db.expire_all()
    return list((await db.execute(select(SbomPolicyObservedPackageDB))).scalars().all())


async def _rows(db: AsyncSession) -> dict[tuple[str, str], SbomPolicyObservedPackageDB]:
    db.expire_all()
    rows = (await db.execute(select(SbomPolicyObservedPackageDB))).scalars().all()
    return {(r.ecosystem, r.name): r for r in rows}


@pytest.mark.asyncio
async def test_records_npm_and_pypi_only(db_session: AsyncSession, default_program: str) -> None:
    project = await _project(db_session, "OB1", "alpha", ProjectStatus.LIVE.value)
    now = datetime.now(UTC)
    await record_observed_packages(
        db_session,
        project.id,
        [
            _pkg("npm", "Left_Pad"),
            _pkg("npm", "left-pad", "deployed"),
            _pkg("pypi", "Some.Lib"),
            _pkg("deb", "libssl"),
            _pkg("apk", "musl"),
            Observation("runtime", "python", "python", "3.9", "Dockerfile", "repository"),
        ],
        now,
    )
    await db_session.commit()
    rows = await _rows(db_session)
    assert set(rows) == {("npm", "left-pad"), ("pypi", "some-lib")}
    assert rows[("npm", "left-pad")].display_name == "Left_Pad"
    assert rows[("npm", "left-pad")].last_seen_at == now


@pytest.mark.asyncio
async def test_drops_packages_no_longer_seen(
    db_session: AsyncSession, default_program: str
) -> None:
    project = await _project(db_session, "OB2", "alpha", ProjectStatus.LIVE.value)
    other = await _project(db_session, "OB3", "beta", ProjectStatus.LIVE.value)
    project_id = project.id
    now = datetime.now(UTC)
    await record_observed_packages(
        db_session, project.id, [_pkg("npm", "a"), _pkg("npm", "b")], now
    )
    await record_observed_packages(db_session, other.id, [_pkg("npm", "a")], now)
    await db_session.commit()
    later = now + timedelta(days=1)
    await record_observed_packages(db_session, project.id, [_pkg("npm", "a")], later)
    await db_session.commit()
    everything = await _all(db_session)
    assert len(everything) == 2
    mine = [r for r in everything if r.project_id == project_id]
    assert [(r.name, r.last_seen_at) for r in mine] == [("a", later)]


@pytest.mark.asyncio
async def test_observed_packages_scope_and_order(
    db_session: AsyncSession, default_program: str
) -> None:
    zed = await _project(db_session, "OB4", "zed", ProjectStatus.LIVE.value)
    abe = await _project(db_session, "OB5", "abe", ProjectStatus.LIVE.value)
    gone = await _project(db_session, "OB6", "gone", ProjectStatus.FINISHED.value)
    now = datetime.now(UTC)
    await record_observed_packages(db_session, zed.id, [_pkg("npm", "Foo_Bar")], now)
    await record_observed_packages(db_session, abe.id, [_pkg("npm", "foo-bar")], now)
    await record_observed_packages(db_session, gone.id, [_pkg("npm", "foo-bar")], now)
    await db_session.commit()
    result = await observed_packages(db_session)
    package = result[("npm", "foo-bar")]
    assert package.projects == [(abe.id, "abe"), (zed.id, "zed")]
    assert package.display_name == "Foo_Bar"


@pytest.mark.asyncio
async def test_failed_check_keeps_previous_rows(
    db_session: AsyncSession, default_program: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = await _project(db_session, "OB7", "alpha", ProjectStatus.LIVE.value)
    now = datetime.now(UTC)
    await record_observed_packages(db_session, project.id, [_pkg("npm", "kept")], now)
    await db_session.commit()

    async def failing(
        client: httpx.AsyncClient, token: str, repo: str
    ) -> tuple[list[Observation], list[dict[str, Any]]]:
        raise RepositoryCheckError("boom")

    monkeypatch.setattr(job, "repository_observations", failing)
    catalog = await load_catalog(db_session)
    outcome = await job._check_project(
        db_session,
        None,  # type: ignore[arg-type]
        "t",
        job._Project(project.id, project.name, "acme/widget", None),
        now,
        catalog,
    )
    assert outcome.ok is False
    assert ("npm", "kept") in await _rows(db_session)


@pytest.mark.asyncio
async def test_successful_check_records_merged_packages(
    db_session: AsyncSession, default_program: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = await _project(db_session, "OB8", "alpha", ProjectStatus.LIVE.value)

    async def repo(
        client: httpx.AsyncClient, token: str, repo: str
    ) -> tuple[list[Observation], list[dict[str, Any]]]:
        return [_pkg("npm", "fresh")], []

    monkeypatch.setattr(job, "repository_observations", repo)
    catalog = await load_catalog(db_session)
    await job._check_project(
        db_session,
        None,  # type: ignore[arg-type]
        "t",
        job._Project(project.id, project.name, "acme/widget", None),
        datetime.now(UTC),
        catalog,
    )
    assert ("npm", "fresh") in await _rows(db_session)


@pytest.mark.asyncio
async def test_records_thousands_of_packages(
    db_session: AsyncSession, default_program: str
) -> None:
    project = await _project(db_session, "OB9", "alpha", ProjectStatus.LIVE.value)
    now = datetime.now(UTC)
    await record_observed_packages(
        db_session, project.id, [_pkg("npm", f"old-{i}") for i in range(10)], now
    )
    await db_session.commit()
    big = [_pkg("npm", f"pkg-{i}") for i in range(7000)]
    await record_observed_packages(db_session, project.id, big, now)
    await db_session.commit()
    names = {r.name for r in await _all(db_session)}
    assert len(names) == 7000
    assert not any(n.startswith("old-") for n in names)


@pytest.mark.asyncio
async def test_recording_failure_does_not_block_check(
    db_session: AsyncSession, default_program: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = await _project(db_session, "OB10", "alpha", ProjectStatus.LIVE.value)

    async def repo(
        client: httpx.AsyncClient, token: str, repo: str
    ) -> tuple[list[Observation], list[dict[str, Any]]]:
        return [_pkg("npm", "crypto-js")], []

    async def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(job, "repository_observations", repo)
    monkeypatch.setattr(job, "record_observed_packages", boom)
    catalog = await load_catalog(db_session)
    outcome = await job._check_project(
        db_session,
        None,  # type: ignore[arg-type]
        "t",
        job._Project(project.id, project.name, "acme/widget", None),
        datetime.now(UTC),
        catalog,
    )
    assert outcome.ok is True
    db_session.expire_all()
    status = (await db_session.execute(select(SbomPolicyProjectStatusDB))).scalar_one()
    assert status.ok is True
