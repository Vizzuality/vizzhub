"""Observations from a GitHub repository: dependency graph, Dockerfiles and runtime pins."""

import fnmatch
import posixpath
from typing import Any
from urllib.parse import quote

import httpx
import structlog

from app.modules.sbom.policy.dockerfile import final_base_image, image_subjects
from app.modules.sbom.policy.evaluate import BASE_SYSTEMS, Observation
from app.modules.sbom.policy.runtime_files import node_version_from, python_version_from

logger = structlog.get_logger()

TIMEOUT_SECONDS = 30
MAX_DOCKERFILES = 10
API_VERSION = "2022-11-28"
PACKAGE_ECOSYSTEMS = frozenset({"pypi", "npm", "deb", "apk"})
GRAPH_LOCATION = "dependency graph"
NODE_FILES = (".nvmrc", ".node-version", "package.json")
PYTHON_FILES = (".python-version", "pyproject.toml", "runtime.txt")
BLOCKING_STATUSES = frozenset({401, 403, 404})
RATE_LIMIT_STATUSES = frozenset({403, 429})


class RepositoryCheckError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class RepositoryRateLimitedError(RepositoryCheckError):
    """GitHub refused the request for rate limiting; every later request would fail too."""


def _is_rate_limited(response: httpx.Response) -> bool:
    if response.status_code == 429:
        return True
    return response.status_code in RATE_LIMIT_STATUSES and (
        response.headers.get("x-ratelimit-remaining") == "0" or "retry-after" in response.headers
    )


async def _get(
    client: httpx.AsyncClient, token: str, url: str, what: str, accept: str | None = None
) -> httpx.Response:
    headers = {
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": API_VERSION,
        "Accept": accept or "application/vnd.github+json",
    }
    try:
        response = await client.get(url, headers=headers, timeout=TIMEOUT_SECONDS)
    except httpx.HTTPError as exc:
        logger.warning("policy_repository_request_failed", what=what, error=type(exc).__name__)
        raise RepositoryCheckError(f"{what} unavailable (request failed)") from exc
    if _is_rate_limited(response):
        logger.warning("policy_repository_rate_limited", what=what, status=response.status_code)
        raise RepositoryRateLimitedError(f"{what} unavailable (rate limited)")
    if response.status_code != 200:
        logger.warning("policy_repository_request_rejected", what=what, status=response.status_code)
        raise RepositoryCheckError(f"{what} unavailable ({response.status_code})")
    return response


def _graph_observations(payload: dict[str, Any]) -> list[Observation]:
    observations: list[Observation] = []
    for package in payload.get("sbom", {}).get("packages", []):
        for ref in package.get("externalRefs", []):
            purl = ref.get("referenceLocator", "")
            if ref.get("referenceType") != "purl" or not purl.startswith("pkg:"):
                continue
            ecosystem = purl[4:].split("/", 1)[0].lower()
            if ecosystem not in PACKAGE_ECOSYSTEMS:
                continue
            name = package.get("name", "").split(":", 1)[-1]
            observations.append(
                Observation(
                    "package",
                    ecosystem,
                    name,
                    package.get("versionInfo"),
                    GRAPH_LOCATION,
                    "repository",
                )
            )
    return observations


def _is_dockerfile(path: str) -> bool:
    base = posixpath.basename(path)
    return (
        base == "Dockerfile"
        or fnmatch.fnmatch(base, "Dockerfile.*")
        or base.endswith(".Dockerfile")
    )


async def _read(client: httpx.AsyncClient, token: str, repo: str, branch: str, path: str) -> str:
    url = f"/repos/{repo}/contents/{quote(path)}?ref={quote(branch)}"
    response = await _get(client, token, url, f"file {path}", "application/vnd.github.raw")
    return response.text


def _json(response: httpx.Response, what: str) -> Any:
    try:
        return response.json()
    except ValueError as exc:
        raise RepositoryCheckError(f"{what} unavailable (malformed response)") from exc


def _runtime(component: str, version: str, location: str) -> Observation:
    return Observation("runtime", component, component, version, location, "repository")


async def repository_observations(
    client: httpx.AsyncClient, token: str, repo: str
) -> tuple[list[Observation], list[dict[str, Any]]]:
    graph = await _get(client, token, f"/repos/{repo}/dependency-graph/sbom", "dependency graph")
    try:
        observations = _graph_observations(_json(graph, "dependency graph"))
        info = await _get(client, token, f"/repos/{repo}", "repository")
        branch = _json(info, "repository")["default_branch"]
        if not isinstance(branch, str) or not branch:
            raise TypeError("default_branch")
        tree_response = await _get(
            client, token, f"/repos/{repo}/git/trees/{quote(branch)}?recursive=1", "file tree"
        )
        tree = _json(tree_response, "file tree")
        if tree.get("truncated"):
            raise RepositoryCheckError("file tree truncated")
        paths = sorted(e["path"] for e in tree["tree"] if e["type"] == "blob")
    except (KeyError, TypeError, AttributeError) as exc:
        raise RepositoryCheckError("repository data unavailable (malformed response)") from exc
    dockerfiles = [p for p in paths if _is_dockerfile(p)][:MAX_DOCKERFILES]

    base_looked: list[str] = []
    base_found = node_found = python_found = False
    for path in dockerfiles:
        content = await _read(client, token, repo, branch, path)
        image = final_base_image(content)
        hits = image_subjects(image) if image else []
        base_looked.append(path)
        components = {h.component for h in hits}
        base_found = base_found or bool(components & BASE_SYSTEMS)
        node_found = node_found or "node" in components
        python_found = python_found or "python" in components
        observations.extend(_runtime(h.component, h.version, path) for h in hits)

    directories = sorted({""} | {posixpath.dirname(p) for p in dockerfiles})
    node_looked: list[str] = []
    python_looked: list[str] = []
    for directory in directories:
        files = {
            name: posixpath.join(directory, name)
            for name in (*NODE_FILES, *PYTHON_FILES)
            if posixpath.join(directory, name) in paths
        }
        contents = {
            name: await _read(client, token, repo, branch, path) for name, path in files.items()
        }
        node_looked.extend(files[n] for n in NODE_FILES if n in files)
        python_looked.extend(files[n] for n in PYTHON_FILES if n in files)
        node_pin = contents.get(".nvmrc") or contents.get(".node-version")
        node = node_version_from(node_pin, contents.get("package.json"))
        if node:
            node_found = True
            name = ".nvmrc" if contents.get(".nvmrc") else ".node-version"
            observations.append(
                _runtime(
                    "node", node, files[name if node_pin and node_pin.strip() else "package.json"]
                )
            )
        python_pin = contents.get(".python-version")
        python = python_version_from(
            python_pin, contents.get("pyproject.toml"), contents.get("runtime.txt")
        )
        if python:
            python_found = True
            if python_pin and python_pin.strip():
                name = ".python-version"
            elif python_version_from(None, contents.get("pyproject.toml"), None):
                name = "pyproject.toml"
            else:
                name = "runtime.txt"
            observations.append(_runtime("python", python, files[name]))

    undetermined: list[dict[str, Any]] = []
    if dockerfiles and not base_found:
        undetermined.append({"subject": "base system", "looked_at": base_looked})
    if "package.json" in paths and not node_found:
        undetermined.append({"subject": "node", "looked_at": node_looked})
    if "pyproject.toml" in paths and not python_found:
        undetermined.append({"subject": "python", "looked_at": python_looked})
    logger.info("policy_repository_read", repo=repo, observations=len(observations))
    return observations, undetermined
