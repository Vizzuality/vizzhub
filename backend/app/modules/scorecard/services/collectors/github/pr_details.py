"""
pr_details - Size and review facts of merged PRs, fetched once and cached

PR size, PR review ratio and review turnaround all need two calls per PR
(`/pulls/{n}` and `/pulls/{n}/reviews`). A cumulative snapshot covers every PR
since the project started, so without a cache each capture re-fetched them all.

A PR merged more than STABLE_AFTER ago is stored in `github_pr_cache` and never
fetched again; younger PRs are re-fetched in case a late review lands.
"""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.scorecard.models.github_pr_cache import GitHubPrCacheDB
from app.modules.scorecard.services.collectors.github.utils import (
    MAX_CONCURRENT_REQUESTS,
    parse_github_datetime,
)

if TYPE_CHECKING:
    from app.modules.scorecard.services.collectors.github.client import GitHubClient

logger = structlog.get_logger()

STABLE_AFTER = timedelta(days=7)


@dataclass(frozen=True)
class PrDetails:
    """What the PR collectors need from one PR.

    `reviewed` is None when the reviews could not be fetched.
    """

    size: int | None
    reviewed: bool | None
    first_review_hours: float | None


async def get_pr_details(
    client: "GitHubClient", owner: str, repo: str, prs: list[dict]
) -> dict[int, PrDetails]:
    """Details of each PR by number: cached when known, fetched otherwise."""
    if not prs:
        return {}
    repo_slug = f"{owner}/{repo}"
    db = client.db if isinstance(client.db, AsyncSession) else None
    details = await _load_cached(db, repo_slug, [pr["number"] for pr in prs])

    missing = [pr for pr in prs if pr["number"] not in details]
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

    async def fetch(pr: dict) -> tuple[dict, PrDetails]:
        async with semaphore:
            return pr, await _fetch_pr_details(client, owner, repo, pr)

    fetched = await asyncio.gather(*[fetch(pr) for pr in missing])
    for pr, pr_details in fetched:
        details[pr["number"]] = pr_details
    await _store_stable(db, repo_slug, fetched)
    return details


async def _load_cached(
    db: AsyncSession | None, repo_slug: str, numbers: list[int]
) -> dict[int, PrDetails]:
    if db is None:
        return {}
    rows = (
        await db.execute(
            select(GitHubPrCacheDB).where(
                GitHubPrCacheDB.repo == repo_slug, GitHubPrCacheDB.number.in_(numbers)
            )
        )
    ).scalars()
    return {row.number: PrDetails(row.size, row.reviewed, row.first_review_hours) for row in rows}


async def _store_stable(
    db: AsyncSession | None, repo_slug: str, fetched: list[tuple[dict, PrDetails]]
) -> None:
    if db is None:
        return
    cutoff = datetime.now(UTC) - STABLE_AFTER
    rows = []
    for pr, d in fetched:
        merged_at = parse_github_datetime(pr.get("merged_at"))
        # A failed fetch must not be cached, or the gap would never heal.
        if merged_at is None or merged_at > cutoff or d.reviewed is None or d.size is None:
            continue
        rows.append(
            {
                "repo": repo_slug,
                "number": pr["number"],
                "size": d.size,
                "reviewed": d.reviewed,
                "first_review_hours": d.first_review_hours,
                "merged_at": merged_at,
            }
        )
    if rows:
        await db.execute(insert(GitHubPrCacheDB).values(rows).on_conflict_do_nothing())
        await db.flush()


async def _fetch_pr_details(client: "GitHubClient", owner: str, repo: str, pr: dict) -> PrDetails:
    http_client = await client.get_client()
    number = pr["number"]
    base = f"/repos/{owner}/{repo}/pulls/{number}"

    # Each call fails on its own: a missing size must not lose the reviews.
    size = None
    body = await _get_json(http_client, base, None, number, owner, repo)
    if isinstance(body, dict) and body.get("additions") is not None:
        if body.get("deletions") is not None:
            size = body["additions"] + body["deletions"]

    reviewed = first_review_hours = None
    reviews = await _get_json(
        http_client, f"{base}/reviews", {"per_page": 100}, number, owner, repo
    )
    if isinstance(reviews, list):
        reviewed = len(reviews) > 0
        first_review_hours = _first_review_hours(pr, reviews)
    return PrDetails(size, reviewed, first_review_hours)


async def _get_json(http_client, url: str, params: dict | None, number: int, owner: str, repo: str):
    try:
        response = (
            await http_client.get(url, params=params) if params else await http_client.get(url)
        )
        if response.status_code == 200:
            return response.json()
    except Exception as e:
        logger.warning(
            "pr_details_fetch_failed", pr_number=number, owner=owner, repo=repo, error=str(e)
        )
    return None


def _first_review_hours(pr: dict, reviews: list[dict]) -> float | None:
    """Hours from PR creation to its first review; reviews before creation are bad data."""
    created = parse_github_datetime(pr.get("created_at"))
    if created is None:
        return None
    times = [
        t
        for t in (parse_github_datetime(r.get("submitted_at")) for r in reviews)
        if t is not None and t > created
    ]
    if not times:
        return None
    return (min(times) - created).total_seconds() / 3600
