"""
GitHub API collector.

Orchestrates collection of all GitHub-sourced indicators.
Individual indicator logic is in separate modules within this package.
"""

from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.scorecard.services.collectors.github.change_failure_rate import (
    collect_change_failure_rate,
)
from app.modules.scorecard.services.collectors.github.client import GitHubClient
from app.modules.scorecard.services.collectors.github.deployment_frequency import (
    collect_deployment_frequency,
)
from app.modules.scorecard.services.collectors.github.pr_details import get_pr_details
from app.modules.scorecard.services.collectors.github.pr_review import collect_pr_review
from app.modules.scorecard.services.collectors.github.pr_size import collect_pr_size
from app.modules.scorecard.services.collectors.github.review_turnaround import (
    collect_review_turnaround,
)
from app.modules.scorecard.services.collectors.github.utils import (
    filter_target_branch_prs,
    get_merged_prs,
)
from app.modules.scorecard.services.collectors.github.vulnerabilities import collect_vulnerabilities
from app.modules.scorecard.services.collectors.models import GitHubCollectedMetrics

REVIEW_PR_LIMIT = 500
RECENT_PR_LIMIT = 100


class GitHubCollector:
    """Collects metrics from GitHub API."""

    def __init__(self, db: AsyncSession | None = None) -> None:
        self._client = GitHubClient(db=db)

    async def test_connection(self) -> bool:
        """Test if connection to GitHub is working."""
        return await self._client.test_connection()

    async def collect(self, repo_slug: str, **kwargs: Any) -> GitHubCollectedMetrics:
        """
        Collect raw metrics from GitHub for a repository.

        Args:
            repo_slug: Repository in "owner/repo" format
            period_start: Optional start date for filtering (inclusive)
            period_end: Optional end date for filtering (inclusive)

        Returns:
            Raw metrics data without interpretation.
        """
        self._client.validate_repo_slug(repo_slug)

        period_start: date | None = kwargs.get("period_start")
        period_end: date | None = kwargs.get("period_end")

        # The three PR indicators share one listing and one fetch of per-PR details;
        # review coverage looks at up to 500 PRs, size and turnaround at the latest 100.
        owner, repo = self._client.validate_repo_slug(repo_slug)
        prs = await get_merged_prs(
            self._client,
            owner,
            repo,
            max_results=REVIEW_PR_LIMIT,
            period_start=period_start,
            period_end=period_end,
        )
        recent_prs = prs[:RECENT_PR_LIMIT]
        details = await get_pr_details(self._client, owner, repo, filter_target_branch_prs(prs))

        pr_review_data = await collect_pr_review(self._client, repo_slug, prs=prs, details=details)
        pr_size_data = await collect_pr_size(
            self._client, repo_slug, prs=recent_prs, details=details
        )
        review_turnaround_data = await collect_review_turnaround(
            self._client, repo_slug, prs=recent_prs, details=details
        )
        deployment_freq_data = await collect_deployment_frequency(
            self._client, repo_slug, period_start=period_start, period_end=period_end
        )
        cfr_data = await collect_change_failure_rate(
            self._client, repo_slug, period_start=period_start, period_end=period_end
        )
        vuln_data = await collect_vulnerabilities(self._client, repo_slug)

        return GitHubCollectedMetrics(
            prs_without_review=pr_review_data["prs_without_review"],
            total_merged_prs=pr_review_data["total_merged_prs"],
            pr_review_ratio=pr_review_data["pr_review_ratio"],
            pr_size_median=pr_size_data["pr_size_median"],
            review_turnaround_hours=review_turnaround_data["review_turnaround_hours"],
            deployment_frequency=deployment_freq_data["deployment_frequency"],
            release_count_90d=deployment_freq_data["release_count_90d"],
            change_failure_rate=cfr_data["change_failure_rate"],
            total_releases=cfr_data["total_releases"],
            failed_releases=cfr_data["failed_releases"],
            high_severity_vulns=vuln_data["high_severity_vulns"],
            high_severity_vulns_total=vuln_data["high_severity_vulns_total"],
        )

    async def close(self) -> None:
        """Close the HTTP client."""
        await self._client.close()
