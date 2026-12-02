"""
review_turnaround - Review turnaround time metrics

== SPEC ==

Formula:
    review_turnaround_hours = median(first_review.submitted_at - pr.created_at) in hours

Definition:
    Measures how quickly PRs receive their first review by calculating
    the median time between PR creation and first review submission.

    Only counts PRs merged to target branches (dev, develop, main, master).

Data Source:
    GitHub API:
    - GET /repos/{owner}/{repo}/pulls?state=closed (created_at)
    - GET /repos/{owner}/{repo}/pulls/{pr}/reviews (submitted_at)

Target:
    review_turnaround_t from config (default: 24 hours)

Normalization:
    Lower is better → min(1, 24 / value)

Edge Cases:
    - PR without reviews: skip PR
    - No PRs with reviews: return None (neutral)
    - Review before PR creation: skip (data error)

Industry Benchmarks:
    - Elite: <4 hours
    - High: 4-24 hours
    - Medium: 24-72 hours
    - Low: >72 hours

== END SPEC ==
"""

import statistics
from datetime import date
from typing import TYPE_CHECKING

from app.modules.scorecard.services.collectors.github.pr_details import PrDetails, get_pr_details
from app.modules.scorecard.services.collectors.github.utils import (
    filter_target_branch_prs,
    get_merged_prs,
)

if TYPE_CHECKING:
    from app.modules.scorecard.services.collectors.github.client import GitHubClient


async def collect_review_turnaround(
    client: "GitHubClient",
    repo_slug: str,
    period_start: date | None = None,
    period_end: date | None = None,
    prs: list[dict] | None = None,
    details: dict[int, PrDetails] | None = None,
) -> dict:
    """
    Collect review turnaround time metrics from GitHub.

    Args:
        client: Authenticated GitHubClient instance
        repo_slug: Repository in "owner/repo" format
        period_start: Optional start date for punctual filtering (inclusive)
        period_end: Optional end date to filter PRs merged by this date
        prs: Merged PRs already listed by the caller (fetched when omitted)
        details: Per-PR details already fetched by the caller (fetched when omitted)

    Returns:
        dict with review_turnaround_hours
    """
    owner, repo = client.validate_repo_slug(repo_slug)

    if prs is None:
        prs = await get_merged_prs(
            client, owner, repo, period_start=period_start, period_end=period_end
        )
    target_prs = filter_target_branch_prs(prs)

    if not target_prs:
        return {"review_turnaround_hours": None}

    if details is None:
        details = await get_pr_details(client, owner, repo, target_prs)

    hours = [details[pr["number"]].first_review_hours for pr in target_prs]
    hours = [h for h in hours if h is not None]
    if not hours:
        return {"review_turnaround_hours": None}

    return {"review_turnaround_hours": round(statistics.median(hours), 1)}
