"""Per-PR size and review details: fetched once, then served from github_pr_cache."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.scorecard.services.collectors.github.pr_details import get_pr_details

NOW = datetime.now(UTC)


def _pr(number: int, merged_days_ago: int) -> dict:
    created = NOW - timedelta(days=merged_days_ago + 1)
    return {
        "number": number,
        "created_at": created.isoformat(),
        "merged_at": (NOW - timedelta(days=merged_days_ago)).isoformat(),
    }


def _client(db, pulls: dict | None = None, reviews: list | None = None, status: int = 200):
    async def get(url: str, params: dict | None = None) -> MagicMock:
        if url.endswith("/reviews"):
            return MagicMock(status_code=status, json=lambda: reviews or [])
        return MagicMock(status_code=status, json=lambda: pulls or {})

    http = AsyncMock()
    http.get.side_effect = get
    client = MagicMock()
    client.db = db
    client.get_client = AsyncMock(return_value=http)
    return client, http


@pytest.mark.asyncio
async def test_size_review_and_turnaround_come_from_two_calls() -> None:
    pr = _pr(1, 30)
    review_at = datetime.fromisoformat(pr["created_at"]) + timedelta(hours=5)
    client, http = _client(
        None,
        pulls={"additions": 150, "deletions": 50},
        reviews=[
            {"submitted_at": (review_at + timedelta(hours=2)).isoformat()},
            {"submitted_at": review_at.isoformat()},
            {"submitted_at": (review_at - timedelta(days=3)).isoformat()},  # before creation
        ],
    )

    details = await get_pr_details(client, "owner", "repo", [pr])

    d = details[1]
    assert (d.size, d.reviewed) == (200, True)
    assert d.first_review_hours == pytest.approx(5)
    assert http.get.await_count == 2


@pytest.mark.asyncio
async def test_failed_fetch_leaves_values_unknown() -> None:
    client, _ = _client(None, status=404)

    details = await get_pr_details(client, "owner", "repo", [_pr(1, 30)])

    assert (details[1].size, details[1].reviewed, details[1].first_review_hours) == (
        None,
        None,
        None,
    )


@pytest.mark.asyncio
async def test_settled_prs_are_cached_and_not_fetched_again(db_session: AsyncSession) -> None:
    old, recent = _pr(1, 30), _pr(2, 2)
    client, http = _client(db_session, pulls={"additions": 10, "deletions": 5}, reviews=[])
    await get_pr_details(client, "owner", "repo", [old, recent])
    assert http.get.await_count == 4

    http.get.reset_mock()
    details = await get_pr_details(client, "owner", "repo", [old, recent])

    # Only the PR merged in the last week is fetched again: a late review may land.
    assert http.get.await_count == 2
    assert {c.args[0] for c in http.get.await_args_list} == {
        "/repos/owner/repo/pulls/2",
        "/repos/owner/repo/pulls/2/reviews",
    }
    assert (details[1].size, details[1].reviewed) == (15, False)


@pytest.mark.asyncio
async def test_failed_fetch_is_not_cached(db_session: AsyncSession) -> None:
    client, http = _client(db_session, status=403)
    await get_pr_details(client, "owner", "repo", [_pr(1, 30)])

    http.get.reset_mock()
    await get_pr_details(client, "owner", "repo", [_pr(1, 30)])

    assert http.get.await_count == 2


@pytest.mark.asyncio
async def test_collector_lists_prs_once_and_fetches_each_pr_once() -> None:
    import re

    from app.modules.scorecard.services.collectors.github.collector import GitHubCollector

    prs = [
        {**_pr(n, 30), "updated_at": NOW.isoformat(), "base": {"ref": "main"}} for n in (1, 2, 3)
    ]
    calls: list[str] = []

    async def get(url: str, params: dict | None = None) -> MagicMock:
        calls.append(url)
        if url.endswith("/pulls"):
            return MagicMock(status_code=200, json=lambda: prs)
        if url.endswith("/reviews"):
            return MagicMock(status_code=200, json=lambda: [])
        if re.search(r"/pulls/\d+$", url):
            return MagicMock(status_code=200, json=lambda: {"additions": 1, "deletions": 1})
        if url.endswith("/environments"):
            return MagicMock(status_code=200, json=lambda: {"environments": []})
        return MagicMock(status_code=200, json=lambda: [])

    http = AsyncMock()
    http.get.side_effect = get
    collector = GitHubCollector(db=None)
    collector._client.get_client = AsyncMock(return_value=http)

    metrics = await collector.collect("owner/repo")

    assert calls.count("/repos/owner/repo/pulls") == 1
    for n in (1, 2, 3):
        assert calls.count(f"/repos/owner/repo/pulls/{n}") == 1
        assert calls.count(f"/repos/owner/repo/pulls/{n}/reviews") == 1
    assert (metrics.total_merged_prs, metrics.pr_size_median) == (3, 2)
