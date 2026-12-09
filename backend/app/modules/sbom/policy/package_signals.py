"""Deprecation and maintenance signals for npm and PyPI packages."""

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

import httpx
import structlog
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.models.policy_catalog import SbomPolicyPackageMetaDB
from app.modules.sbom.policy.catalog import CatalogSourceError
from app.modules.sbom.policy.classify import classify

logger = structlog.get_logger()

DEPS_DEV = "https://api.deps.dev/v3"
NPM_REGISTRY = "https://registry.npmjs.org"
PYPI = "https://pypi.org/pypi"
DEPS_DEV_SYSTEMS = {"npm": "npm", "pypi": "pypi"}
CACHE_TTL = timedelta(days=7)
CACHE_TTL_JITTER_MINUTES = 24 * 60
DEPRECATED_PROJECT_STATUSES = frozenset({"archived", "deprecated"})
UNMAINTAINED_AFTER = timedelta(days=730)


@dataclass(frozen=True)
class PackageMeta:
    deprecated: str | None = None
    latest_published_at: datetime | None = None
    maintained_score: int | None = None
    source_project: str | None = None
    evidence: list[str] = field(default_factory=list)


async def _get_json(client: httpx.AsyncClient, url: str) -> Any | None:
    """GET a JSON document; a 404 is `None`, any other failure is a source error."""
    try:
        response = await client.get(url, timeout=20)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        host = httpx.URL(url).host
        raise CatalogSourceError(f"package metadata request to {host} failed") from exc


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


async def _deps_dev_signals(
    client: httpx.AsyncClient, ecosystem: str, name: str
) -> tuple[str | None, datetime | None, int | None, str | None]:
    base = f"{DEPS_DEV}/systems/{DEPS_DEV_SYSTEMS[ecosystem]}/packages/{quote(name, safe='')}"
    package = _as_dict(await _get_json(client, base))
    versions = package.get("versions")
    default = next(
        (v for v in versions or [] if isinstance(v, dict) and v.get("isDefault")),
        None,
    )
    if default is None:
        return None, None, None, None
    published = _parse_time(default.get("publishedAt"))
    version = _as_dict(default.get("versionKey")).get("version")
    if not isinstance(version, str):
        return None, published, None, None

    detail = _as_dict(await _get_json(client, f"{base}/versions/{quote(version, safe='')}"))
    deprecated: str | None = None
    if detail.get("isDeprecated"):
        reason = detail.get("deprecatedReason")
        deprecated = reason if isinstance(reason, str) and reason else "Marked as deprecated"

    related = detail.get("relatedProjects")
    source_project: str | None = None
    if isinstance(related, list) and related:
        project_id = _as_dict(_as_dict(related[0]).get("projectKey")).get("id")
        source_project = project_id if isinstance(project_id, str) else None

    score: int | None = None
    if source_project:
        project = _as_dict(
            await _get_json(client, f"{DEPS_DEV}/projects/{quote(source_project, safe='')}")
        )
        checks = _as_dict(project.get("scorecard")).get("checks")
        for check in checks if isinstance(checks, list) else []:
            if isinstance(check, dict) and check.get("name") == "Maintained":
                raw = check.get("score")
                score = raw if isinstance(raw, int) else None
    return deprecated, published, score, source_project


async def _npm_metadata(
    client: httpx.AsyncClient, name: str
) -> tuple[str | None, list[str], list[str], str | None]:
    data = _as_dict(await _get_json(client, f"{NPM_REGISTRY}/{quote(name, safe='')}/latest"))
    keywords = [k for k in data.get("keywords") or [] if isinstance(k, str)]
    description = data.get("description")
    deprecated = data.get("deprecated")
    return (
        description if isinstance(description, str) else None,
        keywords,
        [],
        deprecated if isinstance(deprecated, str) and deprecated else None,
    )


def _pypi_project_status(data: dict[str, Any], info: dict[str, Any]) -> str | None:
    """PEP 792 status ("archived", "deprecated"...), read defensively from either spelling."""
    for container in (info, data):
        for key in ("project_status", "project-status"):
            raw = container.get(key)
            if isinstance(raw, str) and raw:
                return raw
            if isinstance(raw, dict):
                value = raw.get("status")
                if isinstance(value, str) and value:
                    reason = raw.get("reason")
                    return f"{value} ({reason})" if isinstance(reason, str) and reason else value
    return None


def _pypi_deprecation(data: dict[str, Any], info: dict[str, Any]) -> str | None:
    if info.get("yanked") is True:
        reason = info.get("yanked_reason")
        return (
            f"Latest release yanked: {reason}"
            if isinstance(reason, str) and reason
            else "Latest release yanked"
        )
    status = _pypi_project_status(data, info)
    if status and status.split(" ", 1)[0] in DEPRECATED_PROJECT_STATUSES:
        return f"Project status: {status}"
    return None


async def _pypi_metadata(
    client: httpx.AsyncClient, name: str
) -> tuple[str | None, list[str], list[str], str | None]:
    data = _as_dict(await _get_json(client, f"{PYPI}/{quote(name, safe='')}/json"))
    info = _as_dict(data.get("info"))
    raw_keywords = info.get("keywords")
    keywords = raw_keywords.replace(",", " ").split() if isinstance(raw_keywords, str) else []
    classifiers = [c for c in info.get("classifiers") or [] if isinstance(c, str)]
    summary = info.get("summary")
    return (
        summary if isinstance(summary, str) else None,
        keywords,
        classifiers,
        _pypi_deprecation(data, info),
    )


async def fetch_meta(client: httpx.AsyncClient, ecosystem: str, name: str) -> PackageMeta:
    """Registry metadata first; deps.dev is only asked about security-related packages."""
    registry = _npm_metadata if ecosystem == "npm" else _pypi_metadata
    description, keywords, classifiers, registry_deprecated = await registry(client, name)
    evidence = classify(description, keywords, classifiers)
    if not evidence:
        return PackageMeta(deprecated=registry_deprecated, evidence=[])
    deprecated, published, score, source_project = await _deps_dev_signals(client, ecosystem, name)
    return PackageMeta(
        deprecated=registry_deprecated or deprecated,
        latest_published_at=published,
        maintained_score=score,
        source_project=source_project,
        evidence=evidence,
    )


def cache_ttl(ecosystem: str, name: str) -> timedelta:
    """Seven days give or take one, fixed per package, so cached entries don't expire together."""
    digest = hashlib.sha256(f"{ecosystem}:{name}".encode()).digest()
    span = 2 * CACHE_TTL_JITTER_MINUTES + 1
    offset = int.from_bytes(digest[:4], "big") % span - CACHE_TTL_JITTER_MINUTES
    return CACHE_TTL + timedelta(minutes=offset)


def _to_meta(row: SbomPolicyPackageMetaDB) -> PackageMeta:
    return PackageMeta(
        deprecated=row.deprecated,
        latest_published_at=row.latest_published_at,
        maintained_score=row.maintained_score,
        source_project=row.source_project,
        evidence=list(row.evidence or []),
    )


async def read_cached_meta(
    db: AsyncSession, ecosystem: str, name: str, now: datetime
) -> PackageMeta | None:
    """The cached metadata when it is still fresh, otherwise `None`."""
    row = await db.get(SbomPolicyPackageMetaDB, (ecosystem, name))
    if row is not None and now - row.fetched_at < cache_ttl(ecosystem, name):
        return _to_meta(row)
    return None


async def write_cached_meta(
    db: AsyncSession, ecosystem: str, name: str, meta: PackageMeta, now: datetime
) -> None:
    values = {
        "fetched_at": now,
        "deprecated": meta.deprecated,
        "latest_published_at": meta.latest_published_at,
        "maintained_score": meta.maintained_score,
        "source_project": meta.source_project,
        "evidence": meta.evidence,
    }
    statement = insert(SbomPolicyPackageMetaDB).values(ecosystem=ecosystem, name=name, **values)
    await db.execute(
        statement.on_conflict_do_update(index_elements=["ecosystem", "name"], set_=values)
    )
    await db.flush()


async def cached_meta(
    db: AsyncSession, client: httpx.AsyncClient, ecosystem: str, name: str, now: datetime
) -> PackageMeta:
    cached = await read_cached_meta(db, ecosystem, name, now)
    if cached is not None:
        return cached
    meta = await fetch_meta(client, ecosystem, name)
    await write_cached_meta(db, ecosystem, name, meta, now)
    return meta


def signals(
    meta: PackageMeta,
    now: datetime,
    ecosystem: str | None = None,
    name: str | None = None,
) -> list[dict[str, str | None]]:
    """Turn stored metadata into the signals a candidate proposal cites."""
    url = f"https://deps.dev/{ecosystem}/{quote(name, safe='')}" if ecosystem and name else None
    found: list[dict[str, str | None]] = []
    if meta.deprecated:
        found.append({"kind": "deprecated", "detail": meta.deprecated, "url": url})
    published = meta.latest_published_at
    if published is not None:
        if published.tzinfo is None:
            published = published.replace(tzinfo=UTC)
        no_source = meta.source_project is None
        if now - published > UNMAINTAINED_AFTER and (meta.maintained_score == 0 or no_source):
            reason = "no linked source project" if no_source else "maintenance score 0"
            found.append(
                {
                    "kind": "unmaintained",
                    "detail": f"no release since {published.date().isoformat()}; {reason}",
                    "url": url,
                }
            )
    return found
