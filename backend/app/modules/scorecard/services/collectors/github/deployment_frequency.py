"""
deployment_frequency - Deployment frequency metrics (DORA)

== SPEC ==

Formula:
    deployment_frequency = production deploys in period / days in period

Definition:
    A production deploy is a commit landing on a production environment on a
    given day, read from the GitHub Deployments API. Vercel, Railway,
    Flightcontrol and workflow jobs with `environment:` all record deployments
    there; GitHub Releases were dropped because few teams publish them.

Production environment:
    Name contains "prod" (case-insensitive) and is not a per-PR preview
    ("<project>-pr-123").

Deduplication:
    Distinct (commit sha, UTC day). One commit can produce several deployment
    records: a frontend on Vercel plus a backend on Railway, or one per job in a
    workflow whose jobs declare the environment. They are one deploy.

Data Source:
    GitHub API:
    - GET /repos/{owner}/{repo}/environments
    - GET /repos/{owner}/{repo}/deployments?environment=<name>

Target:
    deployment_freq_t from config (default: 1 per day)

Edge Cases:
    - No production environment or deployments: 0
    - Environments not readable (no access): None, so the indicator is excluded

DORA Benchmarks:
    - Elite: Multiple per day (>1)
    - High: Weekly-daily (0.14-1)
    - Medium: Monthly-weekly (0.03-0.14)
    - Low: Monthly+ (<0.03)

== END SPEC ==
"""

import re
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING

import structlog

from app.modules.scorecard.services.collectors.utils import parse_iso_datetime

if TYPE_CHECKING:
    from app.modules.scorecard.services.collectors.github.client import GitHubClient

logger = structlog.get_logger()

LOOKBACK_DAYS = 90
PER_PAGE = 100
MAX_PAGES = 10

_PRODUCTION = re.compile(r"prod", re.IGNORECASE)
_PR_PREVIEW = re.compile(r"-pr-\d+$", re.IGNORECASE)


def is_production_environment(name: str) -> bool:
    """Whether a GitHub environment name denotes production, not a PR preview."""
    return bool(_PRODUCTION.search(name)) and not _PR_PREVIEW.search(name)


async def _production_environments(http_client, owner: str, repo: str) -> list[str] | None:
    response = await http_client.get(
        f"/repos/{owner}/{repo}/environments", params={"per_page": PER_PAGE}
    )
    if response.status_code != 200:
        logger.warning(
            "github_environments_unavailable",
            owner=owner,
            repo=repo,
            status_code=response.status_code,
        )
        return None
    names = [env["name"] for env in response.json().get("environments", [])]
    return [n for n in names if is_production_environment(n)]


async def _deploy_days(
    http_client, owner: str, repo: str, environment: str, start: date, end: date
) -> set[tuple[str, date]]:
    """(sha, day) pairs deployed to one environment within [start, end]."""
    found: set[tuple[str, date]] = set()
    for page in range(1, MAX_PAGES + 1):
        response = await http_client.get(
            f"/repos/{owner}/{repo}/deployments",
            params={"environment": environment, "per_page": PER_PAGE, "page": page},
        )
        if response.status_code != 200:
            break
        items = response.json()
        for item in items:
            created = parse_iso_datetime(item["created_at"]).date()
            if start <= created <= end:
                found.add((item["sha"], created))
        # Newest first: once a page reaches before the period, older pages cannot match.
        if len(items) < PER_PAGE or parse_iso_datetime(items[-1]["created_at"]).date() < start:
            break
    return found


async def collect_deployment_frequency(
    client: "GitHubClient",
    repo_slug: str,
    period_start: date | None = None,
    period_end: date | None = None,
) -> dict:
    """
    Collect deployment frequency from production deployments on GitHub.

    Args:
        client: Authenticated GitHubClient instance
        repo_slug: Repository in "owner/repo" format
        period_start: Start of the period (inclusive); defaults to LOOKBACK_DAYS before end
        period_end: End of the period (inclusive); defaults to today

    Returns:
        dict with deployment_frequency (deploys per day) and release_count_90d
        (production deploys in the period; the name predates the switch from releases)
    """
    owner, repo = client.validate_repo_slug(repo_slug)
    end = period_end or datetime.now(UTC).date()
    start = period_start or end - timedelta(days=LOOKBACK_DAYS - 1)
    days = (end - start).days + 1

    http_client = await client.get_client()
    environments = await _production_environments(http_client, owner, repo)
    if environments is None:
        return {"deployment_frequency": None, "release_count_90d": 0}

    deploys: set[tuple[str, date]] = set()
    for environment in environments:
        deploys |= await _deploy_days(http_client, owner, repo, environment, start, end)

    return {
        "deployment_frequency": round(len(deploys) / days, 4) if days > 0 else 0.0,
        "release_count_90d": len(deploys),
    }
