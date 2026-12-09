"""Tests for projects API.

Tests cover:
- Jira project key uppercase conversion
- Pagination, filtering, sorting, lightweight mode
- Project manager filter and project-managers endpoint
"""

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import text

from tests.conftest import DEFAULT_PROGRAM_ID


@pytest.fixture(autouse=True)
def _seed_program(default_program: str) -> None:
    """Projects require a program on create; seed the shared one for every test."""


@pytest_asyncio.fixture
async def pm_user(db_session) -> dict:
    """Create a user to serve as project manager."""
    await db_session.execute(
        text(
            "INSERT INTO users (id, email, name, first_name, last_name, active) "
            "VALUES (gen_random_uuid(), 'pm@test.com', 'pm@test.com', 'Alice', 'Manager', true) "
            "RETURNING id"
        )
    )
    result = await db_session.execute(text("SELECT id FROM users WHERE email = 'pm@test.com'"))
    row = result.one()
    await db_session.commit()
    return {"id": str(row.id), "name": "Alice Manager"}


class TestJiraProjectKeyUppercase:
    """Test that jira_project_key is always uppercased via the API."""

    @pytest.mark.asyncio
    async def test_create_uppercases_key(self, client: AsyncClient) -> None:
        """POST /projects should uppercase jira_project_key."""
        response = await client.post(
            "/api/projects",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "Test",
                "code": "Test",
                "jira_project_key": "fip",
            },
        )
        assert response.status_code == 201
        assert response.json()["jira_project_key"] == "FIP"

    @pytest.mark.asyncio
    async def test_create_preserves_none(self, client: AsyncClient) -> None:
        """POST /projects should preserve None for jira_project_key."""
        response = await client.post(
            "/api/projects", json={"program_id": DEFAULT_PROGRAM_ID, "name": "Test", "code": "Test"}
        )
        assert response.status_code == 201
        assert response.json()["jira_project_key"] is None

    @pytest.mark.asyncio
    async def test_create_uppercases_mixed_case(self, client: AsyncClient) -> None:
        """POST /projects should uppercase mixed case keys."""
        for input_key, expected in [("Fip", "FIP"), ("fIp", "FIP"), ("proj-123", "PROJ-123")]:
            response = await client.post(
                "/api/projects",
                json={
                    "program_id": DEFAULT_PROGRAM_ID,
                    "name": f"Test {input_key}",
                    "code": f"T{input_key}",
                    "jira_project_key": input_key,
                },
            )
            assert response.json()["jira_project_key"] == expected, f"Failed for {input_key}"


class TestProjectPagination:
    """Test paginated list endpoint."""

    @pytest.mark.asyncio
    async def test_default_pagination_shape(self, client: AsyncClient) -> None:
        """Response has correct pagination envelope."""
        response = await client.get("/api/projects")
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert "total" in data
        assert "page" in data
        assert "page_size" in data
        assert "pages" in data
        assert data["page"] == 1
        assert data["page_size"] == 45

    @pytest.mark.asyncio
    async def test_pagination_navigation(self, client: AsyncClient) -> None:
        """Page navigation returns correct slices."""
        for i in range(5):
            await client.post(
                "/api/projects",
                json={"program_id": DEFAULT_PROGRAM_ID, "name": f"Project {i}", "code": f"P{i}"},
            )

        response = await client.get("/api/projects", params={"page_size": 2, "page": 1})
        data = response.json()
        assert data["total"] == 5
        assert len(data["items"]) == 2
        assert data["pages"] == 3

        response = await client.get("/api/projects", params={"page_size": 2, "page": 3})
        data = response.json()
        assert len(data["items"]) == 1

    @pytest.mark.asyncio
    async def test_search_case_insensitive(self, client: AsyncClient) -> None:
        """Search filters by name case-insensitively."""
        await client.post(
            "/api/projects",
            json={"program_id": DEFAULT_PROGRAM_ID, "name": "Alpha Bravo", "code": "Alpha Bravo"},
        )
        await client.post(
            "/api/projects",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "Charlie Delta",
                "code": "Charlie Delta",
            },
        )

        response = await client.get("/api/projects", params={"search": "alpha"})
        data = response.json()
        assert data["total"] == 1
        assert data["items"][0]["name"] == "Alpha Bravo"

    @pytest.mark.asyncio
    async def test_search_escapes_wildcards(self, client: AsyncClient) -> None:
        """Search with SQL wildcards should not match everything."""
        await client.post(
            "/api/projects",
            json={"program_id": DEFAULT_PROGRAM_ID, "name": "Alpha", "code": "Alpha"},
        )
        await client.post(
            "/api/projects",
            json={"program_id": DEFAULT_PROGRAM_ID, "name": "Bravo", "code": "Bravo"},
        )

        response = await client.get("/api/projects", params={"search": "%"})
        assert response.json()["total"] == 0

        response = await client.get("/api/projects", params={"search": "_"})
        assert response.json()["total"] == 0

    @pytest.mark.asyncio
    async def test_status_filter(self, client: AsyncClient) -> None:
        """Status filter returns only matching projects."""
        resp = await client.post(
            "/api/projects",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "Active",
                "code": "Active",
                "jira_project_key": "ACT",
                "github_repo": "org/active",
            },
        )
        pid = resp.json()["id"]
        await client.post(
            "/api/projects", json={"program_id": DEFAULT_PROGRAM_ID, "name": "Done", "code": "Done"}
        )
        await client.patch(f"/api/projects/{pid}", json={"status": "live"})

        response = await client.get("/api/projects", params={"status": "live"})
        data = response.json()
        for item in data["items"]:
            assert item["status"] == "live"

    @pytest.mark.asyncio
    async def test_date_range_filter(self, client: AsyncClient) -> None:
        """Date range filter returns matching projects."""
        await client.post(
            "/api/projects",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "Early",
                "code": "Early",
                "start_date": "2025-01-15",
            },
        )
        await client.post(
            "/api/projects",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "Late",
                "code": "Late",
                "start_date": "2025-06-15",
            },
        )

        response = await client.get(
            "/api/projects",
            params={"start_date_from": "2025-05-01"},
        )
        data = response.json()
        assert data["total"] == 1
        assert data["items"][0]["name"] == "Late"

    @pytest.mark.asyncio
    async def test_combined_filters(self, client: AsyncClient) -> None:
        """Multiple filters combine with AND logic."""
        await client.post(
            "/api/projects",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "Alpha Active",
                "code": "Alpha Active",
                "start_date": "2025-03-01",
            },
        )
        await client.post(
            "/api/projects",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "Alpha Old",
                "code": "Alpha Old",
                "start_date": "2024-01-01",
            },
        )
        await client.post(
            "/api/projects",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "Bravo Active",
                "code": "Bravo Active",
                "start_date": "2025-03-01",
            },
        )

        response = await client.get(
            "/api/projects",
            params={
                "search": "Alpha",
                "start_date_from": "2025-01-01",
            },
        )
        data = response.json()
        assert data["total"] == 1
        assert data["items"][0]["name"] == "Alpha Active"

    @pytest.mark.asyncio
    async def test_sort_asc(self, client: AsyncClient) -> None:
        """Sort by name ascending."""
        await client.post(
            "/api/projects", json={"program_id": DEFAULT_PROGRAM_ID, "name": "Zulu", "code": "Zulu"}
        )
        await client.post(
            "/api/projects",
            json={"program_id": DEFAULT_PROGRAM_ID, "name": "Alpha", "code": "Alpha"},
        )

        response = await client.get("/api/projects", params={"sort": "name", "order": "asc"})
        data = response.json()
        assert data["items"][0]["name"] == "Alpha"
        assert data["items"][1]["name"] == "Zulu"

    @pytest.mark.asyncio
    async def test_sort_desc(self, client: AsyncClient) -> None:
        """Sort by name descending."""
        await client.post(
            "/api/projects",
            json={"program_id": DEFAULT_PROGRAM_ID, "name": "Alpha", "code": "Alpha"},
        )
        await client.post(
            "/api/projects", json={"program_id": DEFAULT_PROGRAM_ID, "name": "Zulu", "code": "Zulu"}
        )

        response = await client.get("/api/projects", params={"sort": "name", "order": "desc"})
        data = response.json()
        assert data["items"][0]["name"] == "Zulu"
        assert data["items"][1]["name"] == "Alpha"

    @pytest.mark.asyncio
    async def test_invalid_sort_ignored(self, client: AsyncClient) -> None:
        """Invalid sort field falls back to created_at."""
        await client.post(
            "/api/projects", json={"program_id": DEFAULT_PROGRAM_ID, "name": "Test", "code": "Test"}
        )

        response = await client.get("/api/projects", params={"sort": "invalid_field"})
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_empty_results(self, client: AsyncClient) -> None:
        """Search with no matches returns empty items."""
        await client.post(
            "/api/projects",
            json={"program_id": DEFAULT_PROGRAM_ID, "name": "Alpha", "code": "Alpha"},
        )

        response = await client.get("/api/projects", params={"search": "nonexistent"})
        data = response.json()
        assert data["items"] == []
        assert data["total"] == 0
        assert data["pages"] == 1

    @pytest.mark.asyncio
    async def test_pagination_metadata(self, client: AsyncClient) -> None:
        """Pagination metadata is accurate."""
        for i in range(7):
            await client.post(
                "/api/projects",
                json={"program_id": DEFAULT_PROGRAM_ID, "name": f"Project {i}", "code": f"P{i}"},
            )

        response = await client.get("/api/projects", params={"page_size": 3, "page": 2})
        data = response.json()
        assert data["total"] == 7
        assert data["page"] == 2
        assert data["page_size"] == 3
        assert data["pages"] == 3
        assert len(data["items"]) == 3

    @pytest.mark.asyncio
    async def test_search_resets_pagination_context(self, client: AsyncClient) -> None:
        """Searching while on page 2 returns from beginning of results."""
        for i in range(5):
            await client.post(
                "/api/projects",
                json={"program_id": DEFAULT_PROGRAM_ID, "name": f"Project {i}", "code": f"P{i}"},
            )

        response = await client.get(
            "/api/projects", params={"search": "Project", "page": 1, "page_size": 2}
        )
        data = response.json()
        assert data["total"] == 5
        assert data["page"] == 1
        assert len(data["items"]) == 2


class TestLightweightMode:
    """Test lightweight=true returns ProjectSummary list."""

    @pytest.mark.asyncio
    async def test_lightweight_returns_summaries(self, client: AsyncClient) -> None:
        """Lightweight mode returns id and name only."""
        await client.post(
            "/api/projects",
            json={"program_id": DEFAULT_PROGRAM_ID, "name": "Project A", "code": "Project A"},
        )
        await client.post(
            "/api/projects",
            json={"program_id": DEFAULT_PROGRAM_ID, "name": "Project B", "code": "Project B"},
        )

        response = await client.get("/api/projects", params={"lightweight": "true"})
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 2
        for item in data:
            assert "id" in item
            assert "name" in item
            assert "created_at" not in item

    @pytest.mark.asyncio
    async def test_lightweight_sorted_by_name(self, client: AsyncClient) -> None:
        """Lightweight results are sorted alphabetically by name."""
        await client.post(
            "/api/projects", json={"program_id": DEFAULT_PROGRAM_ID, "name": "Zulu", "code": "Zulu"}
        )
        await client.post(
            "/api/projects",
            json={"program_id": DEFAULT_PROGRAM_ID, "name": "Alpha", "code": "Alpha"},
        )

        response = await client.get("/api/projects", params={"lightweight": "true"})
        data = response.json()
        assert data[0]["name"] == "Alpha"
        assert data[1]["name"] == "Zulu"


class TestOriginalBudgetProvisioning:
    """Test original_budget derives project.budget and an accrual line."""

    @pytest.mark.asyncio
    async def test_create_project_with_original_budget_derives_line(
        self, client: AsyncClient, db_session
    ) -> None:
        from datetime import date
        from decimal import Decimal

        from sqlalchemy import select

        from app.modules.accrual.models.accrual_line import AccrualLineDB
        from app.modules.accrual.models.accrual_period import AccrualPeriodDB

        db_session.add(
            AccrualPeriodDB(start_date=date(2026, 1, 1), status="open", fx_rates={"USD": "1.25"})
        )
        await db_session.flush()

        resp = await client.post(
            "/api/projects",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "Acme",
                "code": "ACME.1",
                "currency": "dollar",
                "original_budget": 1000,
                "start_date": "2026-01-01",
                "end_date": "2026-04-01",
            },
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert float(body["budget"]) == 800.0  # 1000 / 1.25, derived
        lines = (await db_session.execute(select(AccrualLineDB))).scalars().all()
        assert len(lines) == 1
        assert lines[0].value_eur == Decimal("800.00")

    @pytest.mark.asyncio
    async def test_delete_project_removes_its_derived_line(
        self, client: AsyncClient, db_session
    ) -> None:
        from sqlalchemy import select

        from app.modules.accrual.models.accrual_cell import AccrualCellDB
        from app.modules.accrual.models.accrual_line import AccrualLineDB

        resp = await client.post(
            "/api/projects",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "Gone",
                "code": "GONE.1",
                "currency": "euro",
                "original_budget": 3000,
                "start_date": "2026-01-01",
                "end_date": "2026-03-01",
            },
        )
        assert resp.status_code == 201, resp.text
        assert len((await db_session.execute(select(AccrualLineDB))).scalars().all()) == 1

        assert (await client.delete(f"/api/projects/{resp.json()['id']}")).status_code == 204

        db_session.expire_all()
        assert (await db_session.execute(select(AccrualLineDB))).first() is None
        assert (await db_session.execute(select(AccrualCellDB))).first() is None

    @pytest.mark.asyncio
    async def test_replace_without_rate_preserves_existing_budget(
        self, client: AsyncClient
    ) -> None:
        """Editing onto an underivable currency (no rate) must not null the budget.

        The form omits budget (it is derived). When no rate resolves, provisioning
        no-ops, so the prior budget must be preserved rather than wiped to null.
        """
        created = await client.post(
            "/api/projects",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "Keep",
                "code": "KEEP.1",
                "budget": 50000,
            },
        )
        assert created.status_code == 201, created.text
        project_id = created.json()["id"]

        # PUT replace omitting budget, with a currency that has no seeded rate.
        resp = await client.put(
            f"/api/projects/{project_id}",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "Keep",
                "code": "KEEP.1",
                "currency": "GBP",
                "original_budget": 1000,
                "start_date": "2026-01-01",
                "end_date": "2026-04-01",
            },
        )
        assert resp.status_code == 200, resp.text
        assert float(resp.json()["budget"]) == 50000.0  # preserved, not nulled


class TestBudgetPreview:
    """GET /api/projects/budget-preview derives the EUR budget for the form."""

    @pytest.mark.asyncio
    async def test_preview_derives_eur_for_currency_with_rate(
        self, client: AsyncClient, db_session
    ) -> None:
        from datetime import date

        from app.modules.accrual.models.accrual_period import AccrualPeriodDB

        db_session.add(
            AccrualPeriodDB(start_date=date(2026, 1, 1), status="open", fx_rates={"USD": "1.25"})
        )
        await db_session.flush()

        resp = await client.get(
            "/api/projects/budget-preview",
            params={"original_budget": 1000, "currency": "dollar", "start_date": "2026-01-01"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"budget_eur": 800.0}  # 1000 / 1.25

    @pytest.mark.asyncio
    async def test_preview_passthrough_for_eur(self, client: AsyncClient) -> None:
        resp = await client.get(
            "/api/projects/budget-preview",
            params={"original_budget": 5000, "currency": "euro", "start_date": "2026-01-01"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"budget_eur": 5000.0}

    @pytest.mark.asyncio
    async def test_preview_null_when_no_rate(self, client: AsyncClient, db_session) -> None:
        resp = await client.get(
            "/api/projects/budget-preview",
            params={"original_budget": 1000, "currency": "GBP", "start_date": "2026-01-01"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"budget_eur": None}


LIVE_PLAIN = {"status": "live", "has_scorecard": False, "has_dependabot_alerts": False}


class TestLiveIntegrationGate:
    """Live projects need a program, a PM when billable, and jira/github per feature."""

    @pytest.mark.asyncio
    async def test_proposal_without_program_allowed(self, client: AsyncClient) -> None:
        resp = await client.post("/api/projects", json={"name": "Orphan", "code": "ORP"})
        assert resp.status_code == 201
        assert resp.json()["program_id"] is None

    @pytest.mark.asyncio
    async def test_create_live_without_program_rejected(
        self, client: AsyncClient, pm_user: dict
    ) -> None:
        resp = await client.post(
            "/api/projects",
            json={
                **LIVE_PLAIN,
                "name": "Live orphan",
                "code": "LOR",
                "project_manager_id": pm_user["id"],
            },
        )
        assert resp.status_code == 400
        assert "Program" in resp.json()["detail"]

    @pytest.mark.asyncio
    async def test_create_live_billable_without_pm_rejected(self, client: AsyncClient) -> None:
        resp = await client.post(
            "/api/projects",
            json={**LIVE_PLAIN, "program_id": DEFAULT_PROGRAM_ID, "name": "No PM", "code": "NPM"},
        )
        assert resp.status_code == 400
        assert "Project manager" in resp.json()["detail"]

    @pytest.mark.asyncio
    async def test_create_live_internal_without_pm_allowed(self, client: AsyncClient) -> None:
        resp = await client.post(
            "/api/projects",
            json={
                **LIVE_PLAIN,
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "Internal",
                "code": "INT",
                "is_billable": False,
            },
        )
        assert resp.status_code == 201

    @pytest.mark.asyncio
    async def test_create_live_without_jira_rejected(self, client: AsyncClient) -> None:
        resp = await client.post(
            "/api/projects",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "Live no jira",
                "code": "LNJ",
                "status": "live",
                "github_repo": "org/repo",
            },
        )
        assert resp.status_code == 400
        assert "Jira project key" in resp.json()["detail"]

    @pytest.mark.asyncio
    async def test_create_live_without_github_rejected(self, client: AsyncClient) -> None:
        resp = await client.post(
            "/api/projects",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "Live no repo",
                "code": "LNR",
                "status": "live",
                "jira_project_key": "LNR",
            },
        )
        assert resp.status_code == 400
        assert "GitHub repository" in resp.json()["detail"]

    @pytest.mark.asyncio
    async def test_create_proposal_with_blank_fields_allowed(self, client: AsyncClient) -> None:
        resp = await client.post(
            "/api/projects",
            json={"program_id": DEFAULT_PROGRAM_ID, "name": "Prop", "code": "PROP"},
        )
        assert resp.status_code == 201
        assert resp.json()["status"] == "proposal"

    @pytest.mark.asyncio
    async def test_create_live_with_toggles_off_allowed(
        self, client: AsyncClient, pm_user: dict
    ) -> None:
        resp = await client.post(
            "/api/projects",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "project_manager_id": pm_user["id"],
                "name": "Live plain",
                "code": "LPL",
                "status": "live",
                "has_scorecard": False,
                "has_dependabot_alerts": False,
            },
        )
        assert resp.status_code == 201

    @pytest.mark.asyncio
    async def test_transition_to_live_without_fields_rejected(self, client: AsyncClient) -> None:
        created = await client.post(
            "/api/projects",
            json={"program_id": DEFAULT_PROGRAM_ID, "name": "Prop2", "code": "PROP2"},
        )
        pid = created.json()["id"]
        resp = await client.patch(f"/api/projects/{pid}", json={"status": "live"})
        assert resp.status_code == 400
        detail = resp.json()["detail"]
        assert "Jira project key" in detail and "GitHub repository" in detail

    @pytest.mark.asyncio
    async def test_transition_to_live_with_fields_in_same_patch_ok(
        self, client: AsyncClient, pm_user: dict
    ) -> None:
        created = await client.post(
            "/api/projects",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "project_manager_id": pm_user["id"],
                "name": "Prop3",
                "code": "PROP3",
            },
        )
        pid = created.json()["id"]
        resp = await client.patch(
            f"/api/projects/{pid}",
            json={"status": "live", "jira_project_key": "P3", "github_repo": "org/p3"},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "live"

    @pytest.mark.asyncio
    async def test_unrelated_patch_on_legacy_live_project_still_works(
        self, client: AsyncClient, db_session
    ) -> None:
        """Legacy live projects missing the fields accept patches that don't touch the gate."""
        await db_session.execute(
            text(
                "INSERT INTO projects (id, name, status, has_scorecard, currency, is_billable, "
                "is_absence, has_dependabot_alerts, has_budget_alerts) "
                "VALUES (gen_random_uuid(), 'Legacy', 'live', true, 'euro', true, false, "
                "false, false)"
            )
        )
        result = await db_session.execute(text("SELECT id FROM projects WHERE name = 'Legacy'"))
        pid = str(result.one().id)
        await db_session.commit()
        resp = await client.patch(f"/api/projects/{pid}", json={"program_id": None})
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_blanking_jira_on_live_scorecard_project_rejected(
        self, client: AsyncClient, pm_user: dict
    ) -> None:
        created = await client.post(
            "/api/projects",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "project_manager_id": pm_user["id"],
                "name": "Live full",
                "code": "LFU",
                "status": "live",
                "jira_project_key": "LFU",
                "github_repo": "org/lfu",
            },
        )
        pid = created.json()["id"]
        resp = await client.patch(f"/api/projects/{pid}", json={"jira_project_key": None})
        assert resp.status_code == 400


class TestProjectManagerFilter:
    """Test project_manager_id filter and /project-managers endpoint."""

    @pytest.mark.asyncio
    async def test_project_managers_endpoint_empty(self, client: AsyncClient) -> None:
        """Returns empty list when no projects have PMs."""
        response = await client.get("/api/projects/project-managers")
        assert response.status_code == 200
        assert response.json() == []

    @pytest.mark.asyncio
    async def test_project_managers_endpoint_returns_assigned(
        self,
        client: AsyncClient,
        pm_user: dict,
    ) -> None:
        """Returns only users assigned as PM on at least one project."""
        await client.post(
            "/api/projects",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "PM Project",
                "code": "PMP",
                "project_manager_id": pm_user["id"],
            },
        )
        await client.post(
            "/api/projects", json={"program_id": DEFAULT_PROGRAM_ID, "name": "No PM", "code": "NP"}
        )

        response = await client.get("/api/projects/project-managers")
        assert response.status_code == 200
        pms = response.json()
        assert len(pms) == 1
        assert pms[0]["id"] == pm_user["id"]
        assert pms[0]["name"] == pm_user["name"]

    @pytest.mark.asyncio
    async def test_filter_by_project_manager(
        self,
        client: AsyncClient,
        pm_user: dict,
    ) -> None:
        """project_manager_id filter returns only matching projects."""
        await client.post(
            "/api/projects",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "Managed",
                "code": "MAN",
                "project_manager_id": pm_user["id"],
            },
        )
        await client.post(
            "/api/projects",
            json={"program_id": DEFAULT_PROGRAM_ID, "name": "Unmanaged", "code": "UNM"},
        )

        response = await client.get(
            "/api/projects",
            params={"project_manager_id": pm_user["id"]},
        )
        data = response.json()
        assert data["total"] == 1
        assert data["items"][0]["name"] == "Managed"


class TestFinishedAtInvariant:
    """finished_at only survives while status is finished; otherwise the scorecard
    timeline stops at a stale close date (4Growth showed no months after May)."""

    @staticmethod
    async def _finished_project(client: AsyncClient) -> str:
        created = await client.post(
            "/api/projects",
            json={"program_id": DEFAULT_PROGRAM_ID, "name": "Closed", "code": "CLOSED"},
        )
        pid = created.json()["id"]
        resp = await client.patch(
            f"/api/projects/{pid}",
            json={"status": "finished", "finished_at": "2026-05-14"},
        )
        assert resp.json()["finished_at"] == "2026-05-14"
        return pid

    @pytest.mark.asyncio
    async def test_put_reopen_clears_finished_at(self, client: AsyncClient) -> None:
        pid = await self._finished_project(client)
        resp = await client.put(
            f"/api/projects/{pid}",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "Closed",
                "code": "CLOSED",
                "status": "proposal",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["finished_at"] is None

    @pytest.mark.asyncio
    async def test_patch_status_without_clear_flag_clears_finished_at(
        self, client: AsyncClient
    ) -> None:
        pid = await self._finished_project(client)
        resp = await client.patch(f"/api/projects/{pid}", json={"status": "proposal"})
        assert resp.status_code == 200
        assert resp.json()["finished_at"] is None

    @pytest.mark.asyncio
    async def test_put_keeps_finished_at_while_finished(self, client: AsyncClient) -> None:
        pid = await self._finished_project(client)
        resp = await client.put(
            f"/api/projects/{pid}",
            json={
                "program_id": DEFAULT_PROGRAM_ID,
                "name": "Closed renamed",
                "code": "CLOSED",
                "status": "finished",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["finished_at"] == "2026-05-14"
