"""Schema and seed tests for the POL09 policy catalog tables."""

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cerebro_access import NOT_GRANTED
from app.modules.sbom.models.policy_catalog import (
    SbomPolicyCandidateDB,
    SbomPolicyCatalogChangeDB,
    SbomPolicyObservedPackageDB,
    SbomPolicyPackageMetaDB,
    SbomPolicyProhibitedLibraryDB,
    SbomPolicySupportWindowDB,
)
from app.modules.sbom.policy.catalog_seed import seed_catalog_rows

MIGRATION = Path(__file__).parents[3] / "alembic" / "versions" / "118_sbom_policy_catalog.py"

CATALOG_MODELS = (
    SbomPolicyProhibitedLibraryDB,
    SbomPolicySupportWindowDB,
    SbomPolicyCandidateDB,
    SbomPolicyCatalogChangeDB,
    SbomPolicyObservedPackageDB,
    SbomPolicyPackageMetaDB,
)


@pytest.mark.asyncio
async def test_seeded_catalog_matches_annexes(db_session: AsyncSession) -> None:
    libraries, windows = seed_catalog_rows()
    db_session.add_all(SbomPolicyProhibitedLibraryDB(**row) for row in libraries)
    db_session.add_all(SbomPolicySupportWindowDB(**row) for row in windows)
    await db_session.flush()

    stored = (await db_session.execute(select(SbomPolicyProhibitedLibraryDB))).scalars().all()
    assert {(r.ecosystem, r.name) for r in stored} == {
        ("pypi", "pycrypto"),
        ("pypi", "python-jose"),
        ("npm", "crypto-js"),
        ("npm", "bcrypt-nodejs"),
    }
    assert {r.origin for r in stored} == {"seed"}
    node_20 = (
        await db_session.execute(
            select(SbomPolicySupportWindowDB).where(
                SbomPolicySupportWindowDB.component == "node",
                SbomPolicySupportWindowDB.line == "20",
            )
        )
    ).scalar_one()
    assert node_20.end_of_support == date(2026, 4, 30)
    assert node_20.source == "seed"
    all_windows = (await db_session.execute(select(SbomPolicySupportWindowDB))).scalars().all()
    assert len(all_windows) == 41


def test_catalog_tables_are_classified() -> None:
    for model in CATALOG_MODELS:
        assert model.__tablename__ in NOT_GRANTED


def test_migration_seed_matches_seed_module() -> None:
    text = MIGRATION.read_text()
    libraries, windows = seed_catalog_rows()
    for row in libraries:
        literal = (
            f"('{row['ecosystem']}', '{row['name']}', '{row['display_name']}', "
            f"'{row['replacement']}', '{row['reason']}', '{row['origin']}')"
        )
        assert literal in text
    for row in windows:
        literal = f"('{row['component']}', '{row['line']}', '{row['end_of_support']}', 'seed')"
        assert literal in text
