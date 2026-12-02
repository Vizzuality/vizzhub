"""Deployment frequency counts production deployments from the GitHub Deployments API."""

from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.modules.scorecard.services.collectors.github.deployment_frequency import (
    LOOKBACK_DAYS,
    collect_deployment_frequency,
    is_production_environment,
)


def _deployment(sha: str, created: datetime) -> dict:
    return {"sha": sha, "created_at": created.isoformat().replace("+00:00", "Z")}


def _http(environments: list[str], deployments: dict[str, list[dict]]) -> AsyncMock:
    async def get(url: str, params: dict | None = None) -> MagicMock:
        if url.endswith("/environments"):
            body = {"environments": [{"name": n} for n in environments]}
            return MagicMock(status_code=200, json=lambda: body)
        if url.endswith("/deployments"):
            page = (params or {}).get("page", 1)
            items = deployments.get(params["environment"], []) if page == 1 else []
            return MagicMock(status_code=200, json=lambda: items)
        return MagicMock(status_code=404, json=lambda: {})

    http = AsyncMock()
    http.get.side_effect = get
    return http


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("production", True),
        ("Production", True),
        ("PROD-forest-innovation-platform", True),
        ("CRIB / production", True),
        ("staging", False),
        ("Preview", False),
        ("FACT (FHWPC) / fhwpc-platform-pr-1289", False),
        ("CRIB / climate_risk_index_for_bio-pr-83", False),
    ],
)
def test_production_environment_detection(name: str, expected: bool) -> None:
    assert is_production_environment(name) is expected


@pytest.mark.asyncio
async def test_counts_each_commit_once_across_platforms_and_jobs(mock_github_client) -> None:
    # The same commit lands on Vercel and Railway, and a workflow with several
    # environment jobs records one deployment per job: one deploy, not five.
    day = datetime(2026, 11, 10, 10, tzinfo=UTC)
    http = _http(
        ["Production", "CRIB / production", "staging"],
        {
            "Production": [_deployment("aaa", day), _deployment("bbb", day + timedelta(days=2))],
            "CRIB / production": [
                _deployment("aaa", day),
                _deployment("aaa", day + timedelta(minutes=3)),
                _deployment("aaa", day + timedelta(minutes=5)),
            ],
            "staging": [_deployment("zzz", day)],
        },
    )
    mock_github_client.get_client = AsyncMock(return_value=http)

    result = await collect_deployment_frequency(
        mock_github_client, "owner/repo", date(2026, 11, 1), date(2026, 11, 30)
    )

    assert result["release_count_90d"] == 2
    assert result["deployment_frequency"] == pytest.approx(2 / 30, rel=0.01)


@pytest.mark.asyncio
async def test_redeploying_a_commit_on_another_day_counts_again(mock_github_client) -> None:
    day = datetime(2026, 11, 10, tzinfo=UTC)
    http = _http(
        ["production"],
        {"production": [_deployment("aaa", day), _deployment("aaa", day + timedelta(days=4))]},
    )
    mock_github_client.get_client = AsyncMock(return_value=http)

    result = await collect_deployment_frequency(
        mock_github_client, "owner/repo", date(2026, 11, 1), date(2026, 11, 30)
    )

    assert result["release_count_90d"] == 2


@pytest.mark.asyncio
async def test_ignores_deployments_outside_the_period(mock_github_client) -> None:
    http = _http(
        ["production"],
        {
            "production": [
                _deployment("new", datetime(2026, 12, 2, tzinfo=UTC)),
                _deployment("in", datetime(2026, 11, 15, tzinfo=UTC)),
                _deployment("old", datetime(2026, 10, 31, tzinfo=UTC)),
            ]
        },
    )
    mock_github_client.get_client = AsyncMock(return_value=http)

    result = await collect_deployment_frequency(
        mock_github_client, "owner/repo", date(2026, 11, 1), date(2026, 11, 30)
    )

    assert result["release_count_90d"] == 1


@pytest.mark.asyncio
async def test_without_start_uses_a_lookback_window(mock_github_client) -> None:
    now = datetime.now(UTC)
    http = _http(
        ["production"],
        {
            "production": [
                _deployment("a", now - timedelta(days=10)),
                _deployment("b", now - timedelta(days=LOOKBACK_DAYS + 5)),
            ]
        },
    )
    mock_github_client.get_client = AsyncMock(return_value=http)

    result = await collect_deployment_frequency(mock_github_client, "owner/repo")

    assert result["release_count_90d"] == 1
    assert result["deployment_frequency"] == pytest.approx(1 / LOOKBACK_DAYS, rel=0.01)


@pytest.mark.asyncio
async def test_repo_without_production_environment_scores_zero(mock_github_client) -> None:
    http = _http(["staging", "Preview"], {})
    mock_github_client.get_client = AsyncMock(return_value=http)

    result = await collect_deployment_frequency(
        mock_github_client, "owner/repo", date(2026, 11, 1), date(2026, 11, 30)
    )

    assert result == {"deployment_frequency": 0.0, "release_count_90d": 0}


@pytest.mark.asyncio
async def test_unreadable_repo_leaves_the_indicator_missing(mock_github_client) -> None:
    http = AsyncMock()
    http.get.return_value = MagicMock(status_code=404, json=lambda: {})
    mock_github_client.get_client = AsyncMock(return_value=http)

    result = await collect_deployment_frequency(
        mock_github_client, "owner/repo", date(2026, 11, 1), date(2026, 11, 30)
    )

    assert result["deployment_frequency"] is None
