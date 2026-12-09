from datetime import UTC, date, datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models.policy_catalog import (
    SbomPolicyProhibitedLibraryDB,
    SbomPolicySupportWindowDB,
)
from app.modules.sbom.policy.catalog import Catalog, catalog_from_rows, load_catalog
from app.modules.sbom.policy.catalog_seed import seed_catalog_rows
from app.modules.sbom.policy.evaluate import Observation, evaluate

TODAY = date(2026, 12, 8)


def test_evaluate_uses_catalog_prohibited() -> None:
    obs = [Observation("package", "npm", "left-pad", "1.3.0", "web", "repository")]
    catalog = Catalog(prohibited={("npm", "left-pad"): "left-pad"})
    assert [(v.rule, v.subject) for v in evaluate(obs, TODAY, catalog)] == [
        ("prohibited_library", "left-pad")
    ]
    assert evaluate(obs, TODAY, Catalog()) == []


def test_line_without_date_is_never_flagged() -> None:
    catalog = Catalog(windows={"node": {"26": None, "20": date(2026, 4, 30)}})
    obs = [Observation("runtime", "node", "node", "26.1.0", "Dockerfile", "repository")]
    assert evaluate(obs, TODAY, catalog) == []
    old = [Observation("runtime", "node", "node", "20.1.0", "Dockerfile", "repository")]
    assert [v.subject for v in evaluate(old, TODAY, catalog)] == ["node"]


def test_older_than_oldest_uses_oldest_dated_line() -> None:
    from app.modules.sbom.policy.rules import end_of_support

    windows = {"node": {"26": None, "20": date(2026, 4, 30)}}
    assert end_of_support(windows, "node", "14") == date(2026, 4, 30)
    assert end_of_support(windows, "node", "26") is None


def test_catalog_from_seed_rows() -> None:
    catalog = catalog_from_rows(*seed_catalog_rows())
    assert ("npm", "crypto-js") in catalog.prohibited
    assert catalog.windows["node"]["20"] == date(2026, 4, 30)


@pytest.mark.asyncio
async def test_removed_library_is_not_loaded(db_session: AsyncSession) -> None:
    db_session.add_all(
        [
            SbomPolicyProhibitedLibraryDB(
                ecosystem="npm",
                name="left-pad",
                display_name="left-pad",
                replacement="String.prototype.padStart",
                reason="test",
                origin="manual",
            ),
            SbomPolicyProhibitedLibraryDB(
                ecosystem="npm",
                name="old-lib",
                display_name="old-lib",
                replacement="x",
                reason="test",
                origin="manual",
                removed_at=datetime.now(UTC),
            ),
            SbomPolicySupportWindowDB(
                component="node", line="26", end_of_support=None, source="manual"
            ),
        ]
    )
    await db_session.commit()
    catalog = await load_catalog(db_session)
    assert catalog.prohibited == {("npm", "left-pad"): "left-pad"}
    assert catalog.windows == {"node": {"26": None}}
