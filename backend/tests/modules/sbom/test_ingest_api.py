"""Tests for POST /api/sbom/ingest."""

import gzip
import json
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB, ProjectStatus
from app.modules.sbom.api import ingest as ingest_api
from app.modules.sbom.models import (
    SbomComponentDB,
    SbomDocumentDB,
    SbomDocumentProjectDB,
    SbomRepositoryDB,
)
from app.modules.sbom.services import ingest_service, storage
from app.modules.sbom.services.oidc import OidcClaims, OidcError

FIXTURE = Path(__file__).parent / "fixtures" / "syft_small.cdx.json"
URL = "/api/sbom/ingest"
REPO = "acme/widget"
REPO_ID = 5550
DIGEST_A = "sha256:" + "a" * 64
DIGEST_B = "sha256:" + "b" * 64


def _claims(**overrides: Any) -> OidcClaims:
    values: dict[str, Any] = {
        "repository": REPO,
        "repository_id": REPO_ID,
        "repository_owner_id": 1,
        "sha": "c" * 40,
        "ref": "refs/heads/main",
        "environment": "production",
        "run_id": "77",
    }
    values.update(overrides)
    return OidcClaims(**values)


class _Recorder:
    def __init__(self) -> None:
        self.claims: OidcClaims | Exception = _claims()
        self.puts: dict[str, bytes] = {}
        self.events: list[tuple[str, dict[str, Any]]] = []

    def reasons(self) -> list[str]:
        return [kw["reason"] for event, kw in self.events if event == "sbom_rejected"]


class _Logger:
    def __init__(self, recorder: _Recorder) -> None:
        self._recorder = recorder

    def _record(self, event: str, **kw: Any) -> None:
        self._recorder.events.append((event, kw))

    info = warning = error = exception = _record


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> _Recorder:
    recorder = _Recorder()

    async def fake_verify(token: str) -> OidcClaims:
        assert token == "good-token"
        if isinstance(recorder.claims, Exception):
            raise recorder.claims
        return recorder.claims

    def fake_put(key: str, gz_bytes: bytes) -> None:
        recorder.puts[key] = gz_bytes

    monkeypatch.setattr(ingest_api, "verify_github_oidc", fake_verify)
    monkeypatch.setattr(storage, "put_sbom", fake_put)
    monkeypatch.setattr(ingest_api, "logger", _Logger(recorder))
    monkeypatch.setattr(ingest_service, "logger", _Logger(recorder))
    return recorder


def _bom(components: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    data = json.loads(FIXTURE.read_text())
    if components is not None:
        data["components"] = components
    return data


def _headers(**overrides: str | None) -> dict[str, str]:
    headers: dict[str, str | None] = {
        "Authorization": "Bearer good-token",
        "Content-Encoding": "gzip",
        "Content-Type": "application/json",
        "X-Sbom-Image": "ghcr.io/acme/widget-api:1.2.3",
        "X-Sbom-Digest": DIGEST_A,
        "X-Sbom-Component": "api",
    }
    headers.update(overrides)
    return {k: v for k, v in headers.items() if v is not None}


async def _post(
    client: AsyncClient,
    body: bytes | None = None,
    bom: dict[str, Any] | None = None,
    **headers: str | None,
) -> Any:
    if body is None:
        body = gzip.compress(json.dumps(bom or _bom()).encode())
    return await client.post(URL, content=body, headers=_headers(**headers))


async def _project(
    db: AsyncSession,
    code: str,
    status: ProjectStatus = ProjectStatus.LIVE,
    github_repo: str = REPO,
) -> ProjectDB:
    project = ProjectDB(name=f"p-{code}", code=code, status=status.value, github_repo=github_repo)
    db.add(project)
    await db.flush()
    return project


async def _count(db: AsyncSession, model: Any) -> int:
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


async def _links(db: AsyncSession, project_id: UUID) -> dict[UUID, bool]:
    rows = await db.execute(
        select(SbomDocumentProjectDB.document_id, SbomDocumentProjectDB.is_current).where(
            SbomDocumentProjectDB.project_id == project_id
        )
    )
    return dict(rows.tuples().all())


@pytest.mark.asyncio
async def test_ingest_creates_document_components_and_current_link(
    client: AsyncClient, db_session: AsyncSession, default_program: str, env: _Recorder
) -> None:
    project = await _project(db_session, "SBI1")
    response = await _post(client)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["duplicate"] is False
    assert body["project_ids"] == [str(project.id)]
    document_id = UUID(body["document_id"])

    doc = await db_session.get(SbomDocumentDB, document_id)
    assert doc is not None
    assert doc.repository_id == REPO_ID
    assert doc.component == "api"
    assert doc.fidelity == "exact"
    assert doc.environment == "production"
    assert doc.digest == DIGEST_A
    assert doc.commit_sha == "c" * 40
    assert doc.image == "ghcr.io/acme/widget-api:1.2.3"
    assert doc.workflow_run_url == f"https://github.com/{REPO}/actions/runs/77"
    assert doc.generator == "syft 1.4.1"
    assert doc.spec_version == "1.5"
    assert doc.component_count == 11
    assert doc.counts_by_type["npm"] == 4
    assert doc.storage_key == f"sbom/{REPO_ID}/{document_id}.cdx.json.gz"
    assert doc.size_bytes == len(json.dumps(_bom()).encode())

    stored = env.puts[doc.storage_key]
    assert json.loads(gzip.decompress(stored)) == _bom()
    assert await _count(db_session, SbomComponentDB) == 11
    assert await _links(db_session, project.id) == {document_id: True}
    assert await db_session.get(SbomRepositoryDB, REPO_ID) is not None

    received = [kw for event, kw in env.events if event == "sbom_received"]
    assert received and received[0]["component_count"] == 11
    assert received[0]["repository"] == REPO
    assert received[0]["fidelity"] == "exact"


@pytest.mark.asyncio
async def test_ingest_stores_expected_components(
    client: AsyncClient, db_session: AsyncSession, default_program: str, env: _Recorder
) -> None:
    await _project(db_session, "SBI1E")
    response = await _post(client, **{"X-Sbom-Expected-Components": " worker,api, api ,"})

    assert response.status_code == 201, response.text
    doc = await db_session.get(SbomDocumentDB, UUID(response.json()["document_id"]))
    assert doc is not None
    assert doc.expected_components == ["api", "worker"]


@pytest.mark.asyncio
async def test_ingest_normalizes_environment_case(
    client: AsyncClient, db_session: AsyncSession, default_program: str, env: _Recorder
) -> None:
    await _project(db_session, "SBI1C")
    env.claims = _claims(environment="Production")
    response = await _post(client)

    assert response.status_code == 201, response.text
    doc = await db_session.get(SbomDocumentDB, UUID(response.json()["document_id"]))
    assert doc is not None and doc.environment == "production"


@pytest.mark.asyncio
async def test_ingest_is_idempotent(
    client: AsyncClient, db_session: AsyncSession, default_program: str, env: _Recorder
) -> None:
    project = await _project(db_session, "SBI2")
    first = await _post(client)
    second = await _post(client)

    assert first.status_code == 201
    assert second.status_code == 200, second.text
    assert second.json() == {
        "document_id": first.json()["document_id"],
        "duplicate": True,
        "project_ids": [str(project.id)],
    }
    assert await _count(db_session, SbomDocumentDB) == 1
    assert await _count(db_session, SbomComponentDB) == 11
    assert len(env.puts) == 1
    assert await _links(db_session, project.id) == {UUID(first.json()["document_id"]): True}
    assert not [kw for event, kw in env.events if kw.get("duplicate")]


@pytest.mark.asyncio
async def test_redeploy_of_previous_build_restores_current(
    client: AsyncClient, db_session: AsyncSession, default_program: str, env: _Recorder
) -> None:
    project = await _project(db_session, "SBI20")
    v1 = UUID((await _post(client)).json()["document_id"])
    env.claims = _claims(sha="d" * 40)
    v2 = UUID((await _post(client, **{"X-Sbom-Digest": DIGEST_B})).json()["document_id"])
    assert await _links(db_session, project.id) == {v1: False, v2: True}

    env.claims = _claims()
    rollback = await _post(client)

    assert rollback.status_code == 200, rollback.text
    assert rollback.json() == {
        "document_id": str(v1),
        "duplicate": True,
        "project_ids": [str(project.id)],
    }
    assert await _links(db_session, project.id) == {v1: True, v2: False}
    assert await _count(db_session, SbomDocumentDB) == 2
    assert len(env.puts) == 2


@pytest.mark.asyncio
async def test_duplicate_links_newly_live_project(
    client: AsyncClient, db_session: AsyncSession, default_program: str, env: _Recorder
) -> None:
    first = await _project(db_session, "SBI21")
    document_id = UUID((await _post(client)).json()["document_id"])
    first.status = ProjectStatus.FINISHED.value
    second = await _project(db_session, "SBI22")

    response = await _post(client)

    assert response.status_code == 200, response.text
    assert response.json()["duplicate"] is True
    assert sorted(response.json()["project_ids"]) == sorted([str(first.id), str(second.id)])
    assert await _links(db_session, first.id) == {document_id: True}
    assert await _links(db_session, second.id) == {document_id: True}
    assert await _count(db_session, SbomDocumentDB) == 1


@pytest.mark.asyncio
async def test_ingest_rejects_too_many_components(
    client: AsyncClient,
    db_session: AsyncSession,
    default_program: str,
    env: _Recorder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _project(db_session, "SBI23")
    monkeypatch.setattr(ingest_service, "MAX_COMPONENTS", 10)

    response = await _post(client)

    assert response.status_code == 413
    assert response.json()["detail"] == "too_many_components"
    assert env.reasons() == ["too_many_components"]
    assert await _count(db_session, SbomDocumentDB) == 0
    assert env.puts == {}


@pytest.mark.asyncio
async def test_new_deploy_replaces_current_per_component_and_environment(
    client: AsyncClient, db_session: AsyncSession, default_program: str, env: _Recorder
) -> None:
    project = await _project(db_session, "SBI3")
    api_v1 = UUID((await _post(client)).json()["document_id"])
    client_v1 = UUID((await _post(client, **{"X-Sbom-Component": "client"})).json()["document_id"])
    env.claims = _claims(environment="production-eu")
    api_eu = UUID((await _post(client)).json()["document_id"])

    env.claims = _claims(sha="d" * 40)
    response = await _post(client, **{"X-Sbom-Digest": DIGEST_B})
    assert response.status_code == 201
    api_v2 = UUID(response.json()["document_id"])

    assert await _links(db_session, project.id) == {
        api_v1: False,
        client_v1: True,
        api_eu: True,
        api_v2: True,
    }


@pytest.mark.asyncio
async def test_ingest_accepts_staging(
    client: AsyncClient, db_session: AsyncSession, default_program: str, env: _Recorder
) -> None:
    await _project(db_session, "SBI8")
    env.claims = _claims(environment="staging-eu")
    response = await _post(client)

    assert response.status_code == 201, response.text
    doc = await db_session.get(SbomDocumentDB, UUID(response.json()["document_id"]))
    assert doc is not None and doc.environment == "staging-eu"


@pytest.mark.asyncio
async def test_staging_does_not_replace_production_current(
    client: AsyncClient, db_session: AsyncSession, default_program: str, env: _Recorder
) -> None:
    project = await _project(db_session, "SBI9")
    prod = UUID((await _post(client)).json()["document_id"])
    env.claims = _claims(environment="staging", sha="d" * 40)
    staging = UUID((await _post(client, **{"X-Sbom-Digest": DIGEST_B})).json()["document_id"])

    assert await _links(db_session, project.id) == {prod: True, staging: True}


@pytest.mark.asyncio
async def test_ingest_keeps_finished_project_current(
    client: AsyncClient, db_session: AsyncSession, default_program: str, env: _Recorder
) -> None:
    old = await _project(db_session, "SBI4")
    delivered = UUID((await _post(client)).json()["document_id"])
    old.status = ProjectStatus.FINISHED.value
    successor = await _project(db_session, "SBI5")

    env.claims = _claims(sha="d" * 40)
    response = await _post(client, **{"X-Sbom-Digest": DIGEST_B})

    assert response.status_code == 201
    assert response.json()["project_ids"] == [str(successor.id)]
    new_doc = UUID(response.json()["document_id"])
    assert await _links(db_session, old.id) == {delivered: True}
    assert await _links(db_session, successor.id) == {new_doc: True}


@pytest.mark.asyncio
async def test_ingest_rejects_repo_without_live_project(
    client: AsyncClient, db_session: AsyncSession, default_program: str, env: _Recorder
) -> None:
    await _project(db_session, "SBI6", ProjectStatus.FINISHED)
    response = await _post(client)

    assert response.status_code == 404
    assert response.json()["detail"] == "unknown_repository"
    assert await _count(db_session, SbomDocumentDB) == 0
    assert await _count(db_session, SbomComponentDB) == 0
    assert env.puts == {}
    assert env.reasons() == ["unknown_repository"]


@pytest.mark.parametrize("environment", [None, "prod", "preview", "staging-", "dev"])
@pytest.mark.asyncio
async def test_ingest_rejects_unsupported_environment(
    client: AsyncClient,
    db_session: AsyncSession,
    default_program: str,
    env: _Recorder,
    environment: str | None,
) -> None:
    await _project(db_session, "SBI7")
    env.claims = _claims(environment=environment)
    response = await _post(client)

    assert response.status_code == 403
    assert response.json()["detail"] == "unsupported_environment"
    assert await _count(db_session, SbomDocumentDB) == 0
    assert env.reasons() == ["unsupported_environment"]


@pytest.mark.parametrize(
    ("headers", "reason"),
    [
        ({"X-Sbom-Digest": "sha256:" + "A" * 64}, "invalid_digest"),
        ({"X-Sbom-Digest": "md5:abc"}, "invalid_digest"),
        ({"X-Sbom-Digest": None}, "invalid_digest"),
        ({"X-Sbom-Component": "Api"}, "invalid_component"),
        ({"X-Sbom-Component": "-api"}, "invalid_component"),
        ({"X-Sbom-Component": "a" * 65}, "invalid_component"),
        ({"X-Sbom-Image": "x" * 513}, "invalid_image"),
        ({"X-Sbom-Image": None}, "invalid_image"),
        ({"Content-Encoding": "identity"}, "unsupported_encoding"),
        ({"Content-Encoding": None}, "unsupported_encoding"),
        ({"X-Sbom-Expected-Components": "api,Client"}, "invalid_expected_components"),
        (
            {"X-Sbom-Expected-Components": ",".join(f"c{i}" for i in range(101))},
            "invalid_expected_components",
        ),
    ],
)
@pytest.mark.asyncio
async def test_ingest_rejects_bad_digest_header(
    client: AsyncClient,
    db_session: AsyncSession,
    default_program: str,
    env: _Recorder,
    headers: dict[str, str | None],
    reason: str,
) -> None:
    await _project(db_session, "SBI8")
    response = await _post(client, **headers)

    assert response.status_code == 400
    assert response.json()["detail"] == reason
    assert env.reasons() == [reason]
    assert await _count(db_session, SbomDocumentDB) == 0


@pytest.mark.asyncio
async def test_ingest_rejects_gzip_bomb(
    client: AsyncClient, db_session: AsyncSession, default_program: str, env: _Recorder
) -> None:
    await _project(db_session, "SBI9")
    bomb = gzip.compress(b"\0" * (40 * 1024 * 1024))
    assert len(bomb) < ingest_service.MAX_COMPRESSED_BYTES

    response = await _post(client, body=bomb)

    assert response.status_code == 413
    assert response.json()["detail"] == "decompressed_too_large"
    assert env.reasons() == ["decompressed_too_large"]
    assert await _count(db_session, SbomDocumentDB) == 0


@pytest.mark.asyncio
async def test_ingest_rejects_compressed_body_over_limit(
    client: AsyncClient, db_session: AsyncSession, default_program: str, env: _Recorder
) -> None:
    await _project(db_session, "SBI10")
    response = await _post(client, body=b"\0" * (ingest_service.MAX_COMPRESSED_BYTES + 1))

    assert response.status_code == 413
    assert response.json()["detail"] == "body_too_large"


@pytest.mark.asyncio
async def test_streamed_body_over_limit_is_cut_without_content_length() -> None:
    # Level 0 keeps the gzip stream valid while making it as large as its input.
    compressor = zlib.compressobj(0, zlib.DEFLATED, 16 + zlib.MAX_WBITS)
    raw = b"\0" * (1024 * 1024)
    pulled = 0

    async def stream() -> Any:
        nonlocal pulled
        while True:
            pulled += 1
            yield compressor.compress(raw) + compressor.flush(zlib.Z_SYNC_FLUSH)

    with pytest.raises(ingest_service.IngestRejectedError) as exc:
        await ingest_service.read_gzip_body(stream(), content_length=None)
    assert exc.value.status_code == 413
    assert exc.value.reason == "body_too_large"
    assert pulled <= ingest_service.MAX_COMPRESSED_BYTES // len(raw) + 1


@pytest.mark.parametrize(
    ("body_factory", "reason"),
    [
        (lambda: b"not gzip at all", "invalid_gzip"),
        (lambda: gzip.compress(b"{}")[:-6], "invalid_gzip"),
        (lambda: gzip.compress(b"{}") + gzip.compress(b"{}"), "invalid_gzip"),
        (lambda: b"", "invalid_gzip"),
        (lambda: gzip.compress(b"{not json"), "invalid_json"),
        (lambda: gzip.compress(b"\xff\xfe"), "invalid_json"),
        (lambda: gzip.compress(b"[" * 100_000 + b"]" * 100_000), "invalid_json"),
        (lambda: gzip.compress(b'{"bomFormat": "SPDX"}'), "invalid_cyclonedx"),
        (lambda: gzip.compress(b"[1, 2]"), "invalid_cyclonedx"),
        (
            lambda: gzip.compress(
                json.dumps(_bom(components=[{"name": "a", "licenses": ["MIT"]}])).encode()
            ),
            "invalid_cyclonedx",
        ),
    ],
)
@pytest.mark.asyncio
async def test_ingest_rejects_malformed_body(
    client: AsyncClient,
    db_session: AsyncSession,
    default_program: str,
    env: _Recorder,
    body_factory: Callable[[], bytes],
    reason: str,
) -> None:
    await _project(db_session, "SBI11")
    response = await _post(client, body=body_factory())

    assert response.status_code == 400
    assert response.json()["detail"] == reason
    assert env.reasons() == [reason]
    assert await _count(db_session, SbomDocumentDB) == 0


@pytest.mark.parametrize("authorization", [None, "", "Basic abc", "Bearer", "Bearer "])
@pytest.mark.asyncio
async def test_ingest_requires_bearer(
    client: AsyncClient,
    db_session: AsyncSession,
    default_program: str,
    env: _Recorder,
    authorization: str | None,
) -> None:
    await _project(db_session, "SBI12")
    response = await _post(client, Authorization=authorization)

    assert response.status_code == 401
    assert response.json()["detail"] == "missing_token"
    assert env.reasons() == ["missing_token"]
    assert await _count(db_session, SbomDocumentDB) == 0


@pytest.mark.parametrize(
    ("reason", "status_code"),
    [
        ("invalid_token", 401),
        ("expired", 401),
        ("wrong_audience", 401),
        ("owner_not_allowed", 403),
        ("jwks_unavailable", 503),
    ],
)
@pytest.mark.asyncio
async def test_oidc_errors_map_to_status(
    client: AsyncClient,
    db_session: AsyncSession,
    default_program: str,
    env: _Recorder,
    reason: str,
    status_code: int,
) -> None:
    await _project(db_session, "SBI13")
    env.claims = OidcError(reason)
    response = await _post(client)

    assert response.status_code == status_code
    assert response.json()["detail"] == reason
    assert env.reasons() == [reason]


@pytest.mark.asyncio
async def test_ingest_rejects_repository_id_mismatch(
    client: AsyncClient, db_session: AsyncSession, default_program: str, env: _Recorder
) -> None:
    await _project(db_session, "SBI14")
    assert (await _post(client)).status_code == 201

    env.claims = _claims(repository_id=REPO_ID + 1, sha="d" * 40)
    response = await _post(client, **{"X-Sbom-Digest": DIGEST_B})

    assert response.status_code == 409
    assert response.json()["detail"] == "repository_mismatch"
    assert env.reasons() == ["repository_mismatch"]
    assert await _count(db_session, SbomDocumentDB) == 1
    rejected = [kw for event, kw in env.events if event == "sbom_rejected"][0]
    assert rejected["repository"] == REPO
    assert rejected["component"] == "api"


@pytest.mark.asyncio
async def test_ingest_bulk_inserts_thousands_of_components(
    client: AsyncClient, db_session: AsyncSession, default_program: str, env: _Recorder
) -> None:
    await _project(db_session, "SBI15")
    components = [
        {
            "name": f"pkg-{i}",
            "version": f"1.0.{i}",
            "purl": f"pkg:npm/pkg-{i}@1.0.{i}",
            "licenses": [{"license": {"id": "MIT"}}],
        }
        for i in range(6000)
    ]
    response = await _post(client, bom=_bom(components=components))

    assert response.status_code == 201, response.text
    assert await _count(db_session, SbomComponentDB) == 6000


@pytest.mark.asyncio
async def test_overlong_component_fields_are_truncated(
    client: AsyncClient, db_session: AsyncSession, default_program: str, env: _Recorder
) -> None:
    await _project(db_session, "SBI16")
    components = [{"name": "n" * 600, "version": "v" * 300, "type": "t" * 100}]
    response = await _post(client, bom=_bom(components=components))

    assert response.status_code == 201, response.text
    row = (await db_session.execute(select(SbomComponentDB))).scalar_one()
    assert len(row.name) == 512
    assert row.version is not None and len(row.version) == 255
    assert len(row.type) == 64
