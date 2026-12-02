"""
pr_review - Pull Request review metrics

== SPEC ==

Formula:
    pr_review_ratio = prs_with_review / total_merged_prs
    prs_without_review = total_merged_prs - prs_with_review

Definition:
    Measures code review coverage by counting merged PRs that had
    at least one review vs those merged without any review.

    Only counts PRs merged to target branches (dev, develop, main, master).

Data Source:
    GitHub API:
    - GET /repos/{owner}/{repo}/pulls?state=closed (list merged PRs)
    - GET /repos/{owner}/{repo}/pulls/{pr_number}/reviews (check reviews)

Target:
    PR_noReview_t from config DB (default: 0.02 = max 2% without review)

Normalization:
    Lower is better for prs_without_review ratio

Edge Cases:
    - No merged PRs: ratio = None (neutral)
    - API error: return None values

== END SPEC ==
"""

from datetime import date
from typing import TYPE_CHECKING

from app.modules.scorecard.services.collectors.github.pr_details import PrDetails, get_pr_details
from app.modules.scorecard.services.collectors.github.utils import (
    filter_target_branch_prs,
    get_merged_prs,
)

if TYPE_CHECKING:
    from app.modules.scorecard.services.collectors.github.client import GitHubClient


async def collect_pr_review(
    client: "GitHubClient",
    repo_slug: str,
    period_start: date | None = None,
    period_end: date | None = None,
    prs: list[dict] | None = None,
    details: dict[int, PrDetails] | None = None,
) -> dict:
    """
    Collect PR review metrics from GitHub.

    Args:
        client: Authenticated GitHubClient instance
        repo_slug: Repository in "owner/repo" format
        period_start: Optional start date for punctual filtering (inclusive)
        period_end: Optional end date to filter PRs merged by this date
        prs: Merged PRs already listed by the caller (fetched when omitted)
        details: Per-PR details already fetched by the caller (fetched when omitted)

    Returns:
        dict with prs_without_review, total_merged_prs, pr_review_ratio
    """
    owner, repo = client.validate_repo_slug(repo_slug)

    if prs is None:
        prs = await get_merged_prs(
            client, owner, repo, max_results=500, period_start=period_start, period_end=period_end
        )
    target_prs = filter_target_branch_prs(prs)

    if not target_prs:
        return {
            "prs_without_review": 0,
            "total_merged_prs": 0,
            "pr_review_ratio": None,
        }

    if details is None:
        details = await get_pr_details(client, owner, repo, target_prs)

    total = len(target_prs)
    # An unreadable review list counts as unreviewed, as it always has.
    with_review = sum(1 for pr in target_prs if details[pr["number"]].reviewed)
    return {
        "prs_without_review": total - with_review,
        "total_merged_prs": total,
        "pr_review_ratio": with_review / total,
    }
