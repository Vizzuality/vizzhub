"""Schema tests for environment mapping, collector components and SBOM fidelity."""

from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB, ProjectStatus
from app.modules.sbom.models import (
    SbomCollectorComponentDB,
    SbomDeployEventDB,
    SbomDocumentDB,
    SbomEnvironmentNameDB,
    SbomRepositoryDB,
)
from app.modules.sbom.services.environments import (
    COLLECTION_MODES,
    FIDELITIES,
    MAPPING_TARGETS,
)


def test_constants() -> None:
    assert FIDELITIES == ("exact", "rebuilt", "approximated")
    assert MAPPING_TARGETS == ("production", "staging", "ignored")
    assert COLLECTION_MODES == ("action", "collector")


@pytest.mark.asyncio
async def test_collector_tables_round_trip(db_session: AsyncSession) -> None:
    project = ProjectDB(name="coll-1", code="CL1", status=ProjectStatus.LIVE.value)
    db_session.add(project)
    db_session.add(SbomRepositoryDB(repository_id=10, full_name="acme/app"))
    await db_session.flush()

    env_name = SbomEnvironmentNameDB(
        repository_id=10, repository_full_name="acme/app", name="prod-eu"
    )
    component = SbomCollectorComponentDB(project_id=project.id, name="api")
    event = SbomDeployEventDB(
        deployment_id=1,
        repository_id=10,
        repository_full_name="acme/app",
        environment="production",
        commit_sha="a" * 40,
        deployed_at=datetime.now(UTC),
    )
    document = SbomDocumentDB(
        repository_id=10,
        component="api",
        environment="production",
        image="ghcr.io/acme/app",
        digest="sha256:" + "b" * 64,
        commit_sha="a" * 40,
        ref="main",
        workflow_run_url="https://example.com/run/1",
        spec_version="1.5",
        storage_key="k",
        size_bytes=1,
        component_count=0,
        counts_by_type={},
        licenses=[],
    )
    db_session.add_all([env_name, component, event, document])
    await db_session.flush()
    await db_session.refresh(env_name)
    await db_session.refresh(component)
    await db_session.refresh(event)
    await db_session.refresh(document)

    assert env_name.mode == "action"
    assert env_name.target is None
    assert env_name.deploy_count == 0
    assert env_name.last_deployment_id is None
    assert env_name.first_seen_at is not None
    assert component.source == "rebuild"
    assert component.context == "."
    assert component.dockerfile == "Dockerfile"
    assert component.target is None
    assert event.collection_mode == "action"
    assert event.collector_attempts == {}
    assert event.raw_environment is None
    assert event.expected_components is None
    assert event.collector_error is None
    assert document.fidelity == "exact"


@pytest.mark.asyncio
async def test_environment_name_unique_per_repository(db_session: AsyncSession) -> None:
    db_session.add(
        SbomEnvironmentNameDB(repository_id=11, repository_full_name="acme/app", name="prod")
    )
    await db_session.flush()
    db_session.add(
        SbomEnvironmentNameDB(repository_id=11, repository_full_name="acme/app", name="prod")
    )
    with pytest.raises(IntegrityError):
        await db_session.flush()
