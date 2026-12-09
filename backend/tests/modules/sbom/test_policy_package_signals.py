from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.sbom.policy.package_signals import (
    CACHE_TTL,
    PackageMeta,
    cache_ttl,
    cached_meta,
    fetch_meta,
    signals,
)

NOW = datetime(2026, 12, 9, 6, 0, tzinfo=UTC)
OLD = datetime(2014, 6, 20, tzinfo=UTC)
DEPRECATED_TEXT = "Active development of CryptoJS has been discontinued."

ROUTES: dict[str, Any] = {
    "/v3/systems/npm/packages/crypto-js": {
        "versions": [
            {
                "versionKey": {"system": "NPM", "name": "crypto-js", "version": "4.1.1"},
                "publishedAt": "2022-01-01T00:00:00Z",
            },
            {
                "versionKey": {"system": "NPM", "name": "crypto-js", "version": "4.2.0"},
                "publishedAt": "2023-10-24T22:20:29Z",
                "isDefault": True,
            },
        ]
    },
    "/v3/systems/npm/packages/crypto-js/versions/4.2.0": {
        "isDeprecated": True,
        "deprecatedReason": DEPRECATED_TEXT,
        "relatedProjects": [
            {"projectKey": {"id": "github.com/brix/crypto-js"}, "relationType": "SOURCE_REPO"}
        ],
    },
    "/v3/projects/github.com%2Fbrix%2Fcrypto-js": {
        "scorecard": {"checks": [{"name": "Maintained", "score": 0}]}
    },
    "/crypto-js/latest": {
        "description": "JavaScript library of crypto standards.",
        "keywords": ["security", "crypto"],
    },
}


def _client(routes: dict[str, Any], seen: list[str] | None = None) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.raw_path.decode().split("?")[0]
        if seen is not None:
            seen.append(path)
        if path in routes:
            return httpx.Response(200, json=routes[path])
        return httpx.Response(404, json={})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_deprecated_npm_package() -> None:
    async with _client(ROUTES) as client:
        meta = await fetch_meta(client, "npm", "crypto-js")

    assert meta.deprecated == DEPRECATED_TEXT
    assert meta.maintained_score == 0
    assert meta.source_project == "github.com/brix/crypto-js"
    assert "keyword: crypto" in meta.evidence
    found = signals(meta, NOW, "npm", "crypto-js")
    assert [s["kind"] for s in found] == ["deprecated", "unmaintained"]
    assert found[0]["url"] == "https://deps.dev/npm/crypto-js"


@pytest.mark.asyncio
async def test_npm_deprecation_wins_and_pypi_classifiers() -> None:
    routes = {
        **ROUTES,
        "/crypto-js/latest": {"deprecated": "use something else", "keywords": []},
        "/pypi/pycrypto/json": {
            "info": {"summary": "x", "keywords": "", "classifiers": ["Topic :: Security"]}
        },
        "/v3/systems/pypi/packages/pycrypto": {
            "versions": [
                {
                    "versionKey": {"version": "2.6.1"},
                    "publishedAt": "2014-06-20T08:10:20Z",
                    "isDefault": True,
                }
            ]
        },
        "/v3/systems/pypi/packages/pycrypto/versions/2.6.1": {
            "isDeprecated": False,
            "relatedProjects": [],
        },
    }
    async with _client(routes) as client:
        npm = await fetch_meta(client, "npm", "crypto-js")
        pypi = await fetch_meta(client, "pypi", "pycrypto")

    assert npm.deprecated == "use something else"
    assert pypi.deprecated is None
    assert pypi.source_project is None
    assert pypi.evidence == ["classifier: Topic :: Security"]
    assert [s["kind"] for s in signals(pypi, NOW)] == ["unmaintained"]
    assert (
        "no release since 2014-06-20; no linked source project" == signals(pypi, NOW)[0]["detail"]
    )


def test_unmaintained_requires_two_conditions() -> None:
    def kinds(published: datetime, score: int | None, project: str | None) -> list[str]:
        meta = PackageMeta(None, published, score, project)
        return [s["kind"] or "" for s in signals(meta, NOW)]

    assert kinds(OLD, 3, "github.com/a/b") == []
    assert kinds(OLD, 0, "github.com/a/b") == ["unmaintained"]
    assert kinds(OLD, None, None) == ["unmaintained"]
    assert kinds(NOW - timedelta(days=30), 0, "github.com/a/b") == []


@pytest.mark.asyncio
async def test_scoped_npm_name_is_encoded() -> None:
    seen: list[str] = []
    async with _client({}, seen) as client:
        await fetch_meta(client, "npm", "@scope/pkg")

    assert any("%40scope%2Fpkg" in path for path in seen)


@pytest.mark.asyncio
async def test_unknown_package_is_not_an_error() -> None:
    async with _client({}) as client:
        meta = await fetch_meta(client, "npm", "no-such-package")

    assert signals(meta, NOW) == []
    assert meta.evidence == []


@pytest.mark.asyncio
async def test_server_error_raises() -> None:
    from app.modules.sbom.policy.catalog import CatalogSourceError

    transport = httpx.MockTransport(lambda request: httpx.Response(503))
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(CatalogSourceError):
            await fetch_meta(client, "npm", "crypto-js")


@pytest.mark.asyncio
async def test_cache_reused_within_a_week(db_session: AsyncSession) -> None:
    seen: list[str] = []
    async with _client(ROUTES, seen) as client:
        first = await cached_meta(db_session, client, "npm", "crypto-js", NOW)
        calls = len(seen)
        second = await cached_meta(db_session, client, "npm", "crypto-js", NOW + timedelta(days=5))
        assert len(seen) == calls
        assert second.deprecated == first.deprecated
        assert second.evidence == first.evidence

        await cached_meta(db_session, client, "npm", "crypto-js", NOW + timedelta(days=9))
        assert len(seen) == calls * 2


def test_cache_ttl_is_jittered_per_package() -> None:
    ttls = {cache_ttl("npm", f"pkg{i}") for i in range(50)}
    assert len(ttls) > 10
    assert all(CACHE_TTL - timedelta(days=1) <= t <= CACHE_TTL + timedelta(days=1) for t in ttls)
    assert cache_ttl("npm", "crypto-js") == cache_ttl("npm", "crypto-js")


@pytest.mark.asyncio
async def test_non_security_package_skips_deps_dev() -> None:
    seen: list[str] = []
    routes = {"/left-pad/latest": {"description": "String left pad", "deprecated": "use padStart"}}
    async with _client(routes, seen) as client:
        meta = await fetch_meta(client, "npm", "left-pad")

    assert seen == ["/left-pad/latest"]
    assert meta == PackageMeta(deprecated="use padStart", evidence=[])


def _pypi(info: dict[str, Any], **top: Any) -> dict[str, Any]:
    return {
        "/pypi/oldcrypt/json": {
            "info": {"summary": "x", "classifiers": ["Topic :: Security"], **info},
            **top,
        }
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (
            _pypi({"yanked": True, "yanked_reason": "Broken key derivation"}),
            "Latest release yanked: Broken key derivation",
        ),
        (_pypi({"yanked": True, "yanked_reason": None}), "Latest release yanked"),
        (
            _pypi({"project_status": {"status": "archived", "reason": "Unmaintained"}}),
            "Project status: archived (Unmaintained)",
        ),
        (_pypi({"project_status": "deprecated"}), "Project status: deprecated"),
        (_pypi({}, **{"project-status": {"status": "archived"}}), "Project status: archived"),
        (_pypi({"project_status": {"status": "active"}, "yanked": False}), None),
        (_pypi({"project_status": ["weird"]}), None),
    ],
)
async def test_pypi_native_deprecation(payload: dict[str, Any], expected: str | None) -> None:
    seen: list[str] = []
    async with _client(payload, seen) as client:
        meta = await fetch_meta(client, "pypi", "oldcrypt")

    assert meta.deprecated == expected
    assert [s["kind"] for s in signals(meta, NOW)] == (["deprecated"] if expected else [])
    assert not any("pypi.org" in p and p != "/pypi/oldcrypt/json" for p in seen)
