"""
pr_size - Pull Request size metrics

== SPEC ==

Formula:
    pr_size_median = median(pr.additions + pr.deletions) for merged PRs

Definition:
    Measures the typical size of pull requests by calculating the median
    total lines changed (additions + deletions) across merged PRs.

    Only counts PRs merged to target branches (dev, develop, main, master).

Data Source:
    GitHub API:
    - GET /repos/{owner}/{repo}/pulls?state=closed (list merged PRs)
    - GET /repos/{owner}/{repo}/pulls/{number} (get PR details with size)

Target:
    PR_size_t from config (default: 400 lines)

Normalization:
    Lower is better → min(1, 400 / value)

Edge Cases:
    - No merged PRs: return None (neutral 0.5)
    - Single PR: that PR's size
    - PRs without size data: skip

Industry Benchmarks:
    - Elite: <200 lines
    - High: 200-400 lines
    - Medium: 400-800 lines
    - Low: >800 lines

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


async def collect_pr_size(
    client: "GitHubClient",
    repo_slug: str,
    period_start: date | None = None,
    period_end: date | None = None,
    prs: list[dict] | None = None,
    details: dict[int, PrDetails] | None = None,
) -> dict:
    """
    Collect PR size metrics from GitHub.

    Args:
        client: Authenticated GitHubClient instance
        repo_slug: Repository in "owner/repo" format
        period_start: Optional start date for punctual filtering (inclusive)
        period_end: Optional end date to filter PRs merged by this date
        prs: Merged PRs already listed by the caller (fetched when omitted)
        details: Per-PR details already fetched by the caller (fetched when omitted)

    Returns:
        dict with pr_size_median
    """
    owner, repo = client.validate_repo_slug(repo_slug)

    if prs is None:
        prs = await get_merged_prs(
            client, owner, repo, period_start=period_start, period_end=period_end
        )
    target_prs = filter_target_branch_prs(prs)

    if not target_prs:
        return {"pr_size_median": None}

    if details is None:
        details = await get_pr_details(client, owner, repo, target_prs)

    sizes = [details[pr["number"]].size for pr in target_prs]
    sizes = [s for s in sizes if s is not None]
    if not sizes:
        return {"pr_size_median": None}

    return {"pr_size_median": round(statistics.median(sizes), 1)}
