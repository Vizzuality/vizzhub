"""Automatic proposals for the POL09 prohibited-library list."""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models.policy_catalog import (
    SbomPolicyCandidateDB,
    SbomPolicyPackageMetaDB,
    SbomPolicyProhibitedLibraryDB,
)
from app.modules.sbom.policy import candidates as module
from app.modules.sbom.policy.candidates import detect_candidates
from app.modules.sbom.policy.catalog import CatalogSourceError
from app.modules.sbom.policy.observed_packages import ObservedPackage
from app.modules.sbom.policy.package_signals import PackageMeta

NOW = datetime(2026, 12, 9, tzinfo=UTC)
ALPHA = (uuid4(), "alpha")
BETA = (uuid4(), "beta")
STALE = NOW - timedelta(days=3000)


def _patch(
    monkeypatch: pytest.MonkeyPatch,
    observed: dict[tuple[str, str], ObservedPackage],
    metas: dict[str, PackageMeta | Exception],
) -> list[str]:
    calls: list[str] = []

    async def fake_observed(db: AsyncSession) -> dict[tuple[str, str], ObservedPackage]:
        return observed

    async def fake_meta(client: httpx.AsyncClient, ecosystem: str, name: str) -> PackageMeta:
        calls.append(name)
        result = metas[name]
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(module, "observed_packages", fake_observed)
    monkeypatch.setattr(module, "fetch_meta", fake_meta)
    return calls


async def _run(db: AsyncSession) -> list[SbomPolicyCandidateDB]:
    async with httpx.AsyncClient() as client:
        return await detect_candidates(db, client, NOW)


async def _all(db: AsyncSession) -> dict[str, SbomPolicyCandidateDB]:
    db.expire_all()
    rows = (await db.execute(select(SbomPolicyCandidateDB))).scalars().all()
    return {r.name: r for r in rows}


def _deprecated() -> PackageMeta:
    return PackageMeta(deprecated="use something else", evidence=["keyword: crypto"])


@pytest.mark.asyncio
async def test_detects_deprecated_security_package(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    observed = {("npm", "crypto-js"): ObservedPackage("crypto-js", [ALPHA, BETA])}
    _patch(monkeypatch, observed, {"crypto-js": _deprecated()})
    proposed = await _run(db_session)
    assert [c.name for c in proposed] == ["crypto-js"]
    row = (await _all(db_session))["crypto-js"]
    assert row.status == "pending"
    assert row.projects == [
        {"project_id": str(ALPHA[0]), "project_name": "alpha"},
        {"project_id": str(BETA[0]), "project_name": "beta"},
    ]
    assert row.signals[0]["kind"] == "deprecated"
    assert row.evidence == ["keyword: crypto"]


@pytest.mark.asyncio
async def test_ignores_non_security_deprecated(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    observed = {("npm", "request"): ObservedPackage("request", [ALPHA])}
    _patch(monkeypatch, observed, {"request": PackageMeta(deprecated="old", evidence=[])})
    assert await _run(db_session) == []
    assert await _all(db_session) == {}


@pytest.mark.asyncio
async def test_skips_already_prohibited(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_session.add(
        SbomPolicyProhibitedLibraryDB(
            ecosystem="npm",
            name="crypto-js",
            display_name="crypto-js",
            replacement="x",
            reason="y",
            origin="seed",
        )
    )
    await db_session.flush()
    observed = {("npm", "crypto-js"): ObservedPackage("crypto-js", [ALPHA])}
    calls = _patch(monkeypatch, observed, {"crypto-js": _deprecated()})
    assert await _run(db_session) == []
    assert calls == []


@pytest.mark.asyncio
async def test_dismissed_candidate_returns_only_with_new_signal(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_session.add(
        SbomPolicyCandidateDB(
            ecosystem="npm",
            name="crypto-js",
            display_name="crypto-js",
            signals=[{"kind": "unmaintained", "detail": "old", "url": None}],
            evidence=["keyword: crypto"],
            projects=[],
            status="dismissed",
            first_seen_at=NOW,
            last_seen_at=NOW,
            decided_at=NOW,
            note="fine",
        )
    )
    await db_session.flush()
    observed = {("npm", "crypto-js"): ObservedPackage("crypto-js", [ALPHA])}
    unmaintained = PackageMeta(
        latest_published_at=STALE, maintained_score=0, source_project="a/b", evidence=["k"]
    )
    _patch(monkeypatch, observed, {"crypto-js": unmaintained})
    assert await _run(db_session) == []
    assert (await _all(db_session))["crypto-js"].status == "dismissed"

    both = PackageMeta(
        deprecated="gone",
        latest_published_at=STALE,
        maintained_score=0,
        source_project="a/b",
        evidence=["k"],
    )
    await db_session.execute(delete(SbomPolicyPackageMetaDB))
    _patch(monkeypatch, observed, {"crypto-js": both})
    proposed = await _run(db_session)
    assert [c.name for c in proposed] == ["crypto-js"]
    row = (await _all(db_session))["crypto-js"]
    assert row.status == "pending"
    assert row.decided_at is None and row.decided_by_id is None and row.note is None


@pytest.mark.asyncio
async def test_pending_refreshed_and_approved_untouched(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = NOW - timedelta(days=5)
    for name, status in (("pend-lib", "pending"), ("appr-lib", "approved")):
        db_session.add(
            SbomPolicyCandidateDB(
                ecosystem="npm",
                name=name,
                display_name=name,
                signals=[],
                evidence=["e"],
                projects=[],
                status=status,
                first_seen_at=old,
                last_seen_at=old,
            )
        )
    await db_session.flush()
    observed = {
        ("npm", "pend-lib"): ObservedPackage("pend-lib", [ALPHA]),
        ("npm", "appr-lib"): ObservedPackage("appr-lib", [ALPHA]),
    }
    _patch(monkeypatch, observed, {"pend-lib": _deprecated(), "appr-lib": _deprecated()})
    assert await _run(db_session) == []
    rows = await _all(db_session)
    assert rows["pend-lib"].last_seen_at == NOW
    assert rows["pend-lib"].signals[0]["kind"] == "deprecated"
    assert len(rows["pend-lib"].projects) == 1
    assert rows["appr-lib"].last_seen_at == old
    assert rows["appr-lib"].signals == []


@pytest.mark.asyncio
async def test_one_lookup_failure_does_not_stop_others(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    observed: dict[tuple[str, str], ObservedPackage] = {
        ("npm", "aaa"): ObservedPackage("aaa", [ALPHA]),
        ("npm", "bbb"): ObservedPackage("bbb", [ALPHA]),
    }
    metas: dict[str, Any] = {"aaa": CatalogSourceError("down"), "bbb": _deprecated()}
    _patch(monkeypatch, observed, metas)
    proposed = await _run(db_session)
    assert [c.name for c in proposed] == ["bbb"]
    assert "sbom_candidate_lookup_failed" in caplog.text


@pytest.mark.asyncio
async def test_misses_fetched_concurrently_within_limit(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = [f"lib{i:02d}" for i in range(20)]
    observed = {("npm", n): ObservedPackage(n, [ALPHA]) for n in names}
    state = {"active": 0, "peak": 0}

    async def slow_meta(client: httpx.AsyncClient, ecosystem: str, name: str) -> PackageMeta:
        state["active"] += 1
        state["peak"] = max(state["peak"], state["active"])
        await asyncio.sleep(0.01)
        state["active"] -= 1
        return _deprecated()

    async def fake_observed(db: AsyncSession) -> dict[tuple[str, str], ObservedPackage]:
        return observed

    monkeypatch.setattr(module, "observed_packages", fake_observed)
    monkeypatch.setattr(module, "fetch_meta", slow_meta)
    proposed = await _run(db_session)
    assert len(proposed) == 20
    assert 1 < state["peak"] <= 8


@pytest.mark.asyncio
async def test_cache_is_keyed_by_normalized_name(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    observed = {("pypi", "pycryptodome"): ObservedPackage("PyCryptodome", [ALPHA])}
    calls = _patch(monkeypatch, observed, {"PyCryptodome": _deprecated()})
    await _run(db_session)
    assert calls == ["PyCryptodome"]
    names = (await db_session.scalars(select(SbomPolicyPackageMetaDB.name))).all()
    assert names == ["pycryptodome"]

    renamed = {("pypi", "pycryptodome"): ObservedPackage("pycryptodome", [ALPHA])}
    calls = _patch(monkeypatch, renamed, {})
    await _run(db_session)
    assert calls == []


@pytest.mark.asyncio
async def test_non_security_packages_are_cached(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    observed = {("npm", "left-pad"): ObservedPackage("left-pad", [ALPHA])}
    calls = _patch(monkeypatch, observed, {"left-pad": PackageMeta(evidence=[])})
    assert await _run(db_session) == []
    assert calls == ["left-pad"]
    calls = _patch(monkeypatch, observed, {})
    assert await _run(db_session) == []
    assert calls == []


@pytest.mark.asyncio
async def test_cache_writes_are_committed_in_batches(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = [f"lib{i}" for i in range(5)]
    observed = {("npm", n): ObservedPackage(n, [ALPHA]) for n in names}
    metas: dict[str, Any] = {n: PackageMeta(evidence=[]) for n in names}
    metas["lib4"] = TimeoutError("job timeout")
    _patch(monkeypatch, observed, metas)
    monkeypatch.setattr(module, "CACHE_COMMIT_BATCH", 2)

    with pytest.raises(TimeoutError):
        await _run(db_session)
    await db_session.rollback()

    cached = (await db_session.scalars(select(SbomPolicyPackageMetaDB.name))).all()
    assert sorted(cached) == ["lib0", "lib1", "lib2", "lib3"]
