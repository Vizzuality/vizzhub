# CLAUDE.md

## ⚠ Public repository

This repository is **public on GitHub** since 2026-05-19 (MIT licensed). Every
commit, file, and issue is visible to anyone on the internet. Before adding any
content, consider:

- **No secrets, ever** — credentials, tokens, API keys, OAuth client secrets,
  internal connection strings. The pre-commit hook (`gitleaks`) catches the
  obvious shapes but is not infallible.
- **No customer-attributable detail** — real client/project names tied to
  internal commentary, financials, or unflattering context. Generic technical
  examples are fine.
- **No internal-only operational data** — exact infra identifiers (EC2 instance
  IDs, account IDs, internal hostnames), real employee names attached to
  blame/opinions, internal Slack message quotes.
- **Defaults that leak commercial intel** — historical defaults like the `175`
  rate in tracker constants/models are public-aware decisions; don't introduce
  new ones casually. Discuss before adding a new pricing/cost literal.

When in doubt, ask before committing. The cost of a public mistake is much
higher than the cost of a 30-second confirmation.

## Tech Radar

**MUST check before suggesting any library, framework, or pattern.** Run:
`gh api repos/Vizzuality/vizzuality-engineering-handbook/contents/decisions/tech-radar/<file>.md --jq '.content' | base64 -d`
Files: `development.md`, `devops.md`, `tools-and-libraries.md`, `data-science-gis.md`.
Only Adopt tier is auto-approved. Trial/Assess/Hold requires team discussion. If a technology is not in the radar, flag it to the user.

## Commands

Backend (managed with `uv`; venv at `backend/.venv`, prompt `vizzhub`):
- Install / sync: `cd backend && uv sync --all-groups`
- Tests: `cd backend && uv run pytest`
- Dev server: `cd backend && uv run python run_server.py`
- Worker: `cd backend && uv run arq app.worker.settings.WorkerSettings`

Frontend: `cd frontend && npm test` / `npm run dev`

### Python deps

`backend/pyproject.toml` + `backend/uv.lock` are the single source of truth. CI and the Dockerfiles all consume them directly via `uv sync --frozen`. There is no `requirements.txt`.

## Project Structure

### Backend (`backend/app/`)

```
app/
├── core/                  # Shared across all modules
│   ├── api/               # auth, projects, admin_users, jobs, oauth, currencies, rates, deps.py, internal (satellites)
│   ├── models/            # Project, User, Job, OAuthToken, IntegrationSetting, ExchangeRate
│   └── services/          # oauth_service, job_service, integration_token_service, exchange_rate_service
├── modules/
│   ├── scorecard/         # Scoring, metrics, collectors, calculators
│   │   ├── api/           # 8 sub-routers (scores, metrics, capture, config, etc.)
│   │   ├── models/        # Metrics, Scores, Config, GlobalMetrics, Indicators
│   │   ├── services/      # calculators/, collectors/, normalizers/, export, cache
│   │   ├── router.py      # Aggregates all scorecard sub-routers
│   │   └── public.py      # Cross-module interface
│   ├── notifications/     # Slack, alerts, templates, scheduled jobs
│   │   ├── api/           # notifications, slack_admin, silences, scheduled_jobs
│   │   ├── models/        # AlertDefinition, MessageTemplate, AlertSilence, AlertNotification, etc.
│   │   ├── services/      # slack_service, alert_service
│   │   ├── router.py      # Aggregates notification sub-routers
│   │   └── public.py      # Cross-module interface
│   ├── capacity/          # Capacity insights (cross-module analytical views)
│   │   ├── api/           # insights, fa_detail, user_detail, _validation
│   │   ├── router.py      # Aggregates capacity sub-routers
│   │   └── public.py      # Cross-module interface
│   ├── events/            # Conference & event tracking
│   │   ├── api/           # events, attendees, stats, options, import
│   │   ├── models/        # EventDB, EventAttendeeDB
│   │   ├── services/      # event_service, stats_service
│   │   ├── router.py
│   │   └── public.py
│   ├── iso/               # ISO compliance (snapshots, reviews, exports)
│   │   ├── api/           # snapshots, reviews, config, exports
│   │   ├── models/        # AccessSnapshot, AccessReview
│   │   ├── services/      # google_workspace, export
│   │   └── public.py
│   └── sbom/              # SBOM inventory of production images (CycloneDX)
│       ├── api/           # ingest (OIDC), webhook (deployment_status), read (search, coverage, downloads)
│       ├── models/        # SbomRepository, SbomDocument (+ project links), SbomComponent, SbomDeployEvent
│       ├── services/      # ingest, oidc, cyclonedx, spdx, query, coverage, deploy_check, storage (S3)
│       ├── policy/        # POL09 rules, catalog (DB-backed) + refresh sources, parsers, sources (SBOM, GitHub, repo files), reconcile
│       ├── scope.py       # sbom_project_scope(): the single live-project filter
│       ├── router.py
│       └── public.py
├── worker/                # ARQ background tasks
├── main.py                # Mounts core routers + module routers
├── config.py
└── database.py
```

### Frontend (`frontend/src/`)

```
src/
├── core/                  # Shared across all modules
│   ├── components/        # layout/, Admin/, NotificationsAdmin/, ErrorBoundary, ProtectedRoute
│   ├── contexts/          # AuthContext
│   ├── hooks/             # queryKeys, useProjects, useJobs, useAlertDefinitions, etc.
│   ├── pages/             # Admin, LoginPage, Landing, UserDetail
│   ├── services/          # client (axios), projects, jobs, notifications, integrations
│   └── types/             # project, jobs, alerts, auth, common
├── modules/
│   ├── scorecard/         # Score dashboard, metrics, global scores
│   │   ├── components/    # ProjectDetail/, ScoreCard/, Settings/, etc.
│   │   ├── hooks/         # useScores, useMetrics, useSnapshots, useConfig, etc.
│   │   ├── pages/         # Projects, ProjectDetail, GlobalDashboard
│   │   ├── services/      # scores, metrics, global, exports
│   │   └── types/         # scores, metrics, config, global
│   ├── tracker/           # Budget tracking, time reports, mood tracking
│   │   ├── components/    # BurnDashboard, TimeByAreaTable, DaysByPeopleChart, BudgetLinesEditor, MoodDialog, MoodTrend, ReportEditor
│   │   ├── hooks/         # useReportingPeriods, useReports, useProjectCosts, useBudgetLines, useInvoices, useMoods
│   │   ├── pages/         # ProjectTrackerDetail, ReportingPeriods, MyReport, PeriodDetail, AdminInvoices, Moods
│   │   ├── services/      # tracker (API client)
│   │   ├── types/         # tracker (all tracker types)
│   │   └── utils/         # constants (formatCurrency, shortMonth, MOOD_EMOJIS, MOOD_ITEMS, MOOD_BAR_COLORS, etc.)
│   ├── capacity/          # Capacity insights: overview → FA detail → user detail
│   │   ├── components/    # InsightsChart, FADetailChart, UserDetailChart, ChartPagination, GroupSeparators, MonthRangePicker
│   │   ├── hooks/         # useCapacityInsights, useCapacityFADetail, useCapacityUserDetail, useReportableUsers
│   │   ├── pages/         # Insights
│   │   ├── services/      # capacity (API client)
│   │   ├── types/         # capacity (PeriodInsight, PeriodUserInsight, PeriodProjectInsight, ChartDataPoint)
│   │   └── utils/         # constants (FA_COLORS, FA_ORDER, ITEM_PALETTE)
│   ├── events/            # Conference & event tracking dashboard
│   │   ├── components/    # EventCard, EventForm, AttendeesPicker, StarRating, StatsCharts
│   │   ├── hooks/         # useEvents, useEvent, useEventStats, useEventOptions
│   │   ├── pages/         # Events
│   │   ├── services/      # events (API client)
│   │   ├── types/         # events
│   │   └── utils/         # constants (THEME_COLORS, ROLE_COLORS)
│   ├── iso/               # ISO compliance UI
│   │   ├── components/    # ISOConfig
│   │   ├── hooks/         # useIso
│   │   ├── pages/         # ISO, ISOSnapshots, ISOSnapshotDetail
│   │   ├── services/      # iso
│   │   └── types/         # iso
│   └── sbom/              # SBOM inventory: package search, coverage, project SBOM tab
│       ├── components/    # SbomComponentsTable, SbomSummaryCard, SbomPrintDocument
│       ├── hooks/         # useSbom
│       ├── pages/         # SbomPage, SbomSearch, SbomCoverage, Compliance (Findings/Rules/Candidates/History), ProjectSbom
│       ├── services/      # sbom (API client)
│       └── types/         # sbom
├── shared/                # Reusable across everything
│   ├── components/        # ui/ (shadcn), theme-provider
│   ├── constants/         # timing, dates, palette
│   └── hooks/             # useUrlState
├── types/index.ts         # Re-export barrel (convenience for cross-module type imports)
├── utils/                 # dateUtils, formatters
├── App.tsx
└── main.tsx
```

## Modular Architecture Rules (MUST FOLLOW)

The Hub is a multi-module platform (scorecard, iso, tracker, capacity, sbom). See `docs/tracker_integration.md`.

1. **ALL code lives in `core/`, `modules/`, or `shared/`** — no files in legacy flat directories (`app/api/`, `app/models/`, `app/services/`, `src/components/`, `src/hooks/`, etc.).
2. **Core entities** (`Project`, `User`, `Job`) in `app/core/models/`. Frontend core types in `src/core/types/`.
3. **Cross-module imports through `public.py` ONLY** — never import another module's internals.
4. **Write isolation, read flexibility**: Each module writes only to its own tables. Cross-module reads via `public.py`. Analytical JOINs allowed in `app/core/services/`.
5. **Entity placement**: ALL modules need it → `core/`. One creates, others read → owner + `public.py`. Single module → private.
6. **Frontend modules self-contained**: own `components/`, `hooks/`, `pages/`, `services/`, `types/`. Shared UI → `src/shared/`. Cross-module shared → `src/core/`.
7. **Router aggregation**: Module `router.py` aggregates sub-routers. `main.py` only mounts core routers + module routers. Prefixes in `include_router`, never in router files.
8. **Permissions**: RBAC via `core/permissions/`. 3 roles (`user`, `manager`, `admin`), multiple per user (union of perms). Use `require_permission(Action.X)` for endpoint gating. `AdminUser` = alias for `require_permission("*")`. `CurrentUser` = any authenticated user. Permissions resolved at login, cached in JWT. Frontend: `usePermission()`, `<Can do={Action.X}>`, `<PermissionRoute require={...}>`. No project-scoped permissions yet. **UX rule: write-op UI (buttons, forms, dialogs, clickable cards opening edit views) MUST be gated in the frontend by `usePermission(Action.X)` or `<Can>` — never rely on backend 403 alone. Check every new feature has no dangling UI affordance for users without the matching permission.**
9. **URL = source of truth**: All view state in URL params. Use `useUrlState` hook, not bare `useState`. Tabs use nested routes.
10. **Frontend imports**: Use direct module paths (`@/core/services/jobs`, `@/modules/scorecard/types/scores`). The `@/types` barrel is acceptable for cross-module type imports. No barrel files for services.

## Observability

- Use `structlog` for all logging (`import structlog; logger = structlog.get_logger()`). Never use stdlib `logging`.
- Log events follow `{entity}_{action}` naming: `job_started`, `auth_login_failed`, `report_confirmed`.
- Log the WHY, not the WHAT: don't log "calling function X", log meaningful business events with context (`user_id`, `project_id`, etc.).
- New API endpoints get meaningful log events for key actions (create, update, delete, errors).
- New worker jobs log `job_started` / `job_completed` / `job_failed` with relevant context.
- Frontend errors are captured by Sentry automatically — no manual error logging needed.
- See `docs/observability.md` for architecture details.

## Constraints

- **SBOM policy check (POL09)**: `check_sbom_policy` job daily 06:30 UTC. The catalog (prohibited libraries, support windows) is data in `sbom_policy_*` tables, not code; the check always uses the last stored catalog. `refresh_sbom_policy_catalog` (06:00 UTC) pulls support windows from endoflife.date and prohibited-library candidates from deps.dev + npm + PyPI; its failure never blocks the check; stale support data shows a warning in Compliance → Rules (`/sbom/compliance`, `/sbom/policy` redirects). Candidates are approved/dismissed by any admin; manual windows are never overwritten by the refresh. One finding per (project, rule, subject); overdue/excepted derived at read time via `policy/status.py` `effective_status`. Failed GitHub check resolves nothing. Never touches Dependabot job.
- **Targets vs Ideals**: Target = minimum acceptable (color coding). Ideal = perfect score (100 pts). SPI 0.85 → green (above target) but 85 points (not 100). Only SPI/CPI have explicit ideals.
- **Snapshot types**: Capture creates BOTH cumulative and punctual. Manual fields synced between types; collector fields are NOT. EVM fields (cost_to_date, percent_completed, percent_planned) are derived from tracker data, not manual — see `TRACKER_EVM_FIELDS` in `MetricsDB`.
- **Missing indicators are excluded, not penalized**: when an indicator value is `None` (data not collected, tool disabled, no source repo, etc.) the calculator drops it from the weighted average and redistributes weights among the available components. It does NOT contribute 0 (penalty) and does NOT contribute 0.5 (neutral). See `_weighted_average` in `app/modules/scorecard/services/calculators/base.py`.
- **No trailing slashes**: Routes use `""` not `"/"`. `redirect_slashes=False` in main.py.
- **DBSession manages transactions**: Do NOT use `async with db.begin()` inside endpoints — nested transaction error. Only use manual `db.begin()` outside request context.
- **Alembic + asyncpg enums**: Migrations with PostgreSQL enums MUST use raw SQL (`op.execute()`). One statement per call — asyncpg rejects multiple. Use `DO $$ BEGIN CREATE TYPE ... EXCEPTION WHEN duplicate_object THEN NULL; END $$` for enums, `CREATE TABLE IF NOT EXISTS` for tables. Model Enum columns must always have `create_type=False`. `metadata.create_all()` only runs in debug mode.
- **Weights must sum to 1.0** per group in `config_parameters`.
- **React Query keys**: Always use `queryKeys` from `core/hooks/queryKeys.ts`. Never string literals.
- **Invoice effective status**: Derived at query time, not stored. Uses SQL CASE with postponement subquery. `postponed` = has active postponement (postponed_to > today). `pending_to_issue` = scheduled past due OR postponement expired. Transitions blocked for postponed invoices. Postpone max date: `max(base_date, today) + 30 days`. Admin sort by due_date pushes paid invoices last.
- **Report estimated flag**: `estimated=true` excludes report from burn calculations. UI has Confirm/Reopen button to toggle. Confirmed reports show green badge, estimated show yellow.
- **Reporting period uniqueness**: Date normalized to first of month via Pydantic validator. Unique constraint on `date` column. 409 response on duplicate creation.
- **Functional area is a user attribute**: FA comes from `users.functional_area_id`, NOT `report_parts.functional_area_id`. The latter is unused Vizztracker-migration legacy (always NULL in VizzHub) — kept dormant pending a future per-project-role need, do not build on it. Tracker per-FA aggregations (`aggregation_service.py`) and the capacity module both derive FA from the report author via the user. Joining FA off the part drops every row (INNER JOIN on a NULL column) → "Time per Functional Area" shows 0 spent everywhere.
- **Scorecard cost dimension**: `budget_variance` returns `None` when `cost_to_date <= 0` — projects with budget but no actual cost data show "-" instead of 100.
- **Exchange rates**: ECB rates stored in `exchange_rates` table, fetched daily at 14:30 UTC. EUR-based (rate = units per 1 EUR). Conversion: `amount / rate`. EUR passthrough (rate = 1.0). Currencies endpoint: `GET /api/currencies`.
- **Events enums in code**: Event type, theme, region, attendee role are StrEnum (backend) / `as const` (frontend) — not PostgreSQL enum types. Lists defined in `events/constants.py` and `events/types/events.ts`.
- **Events cost is per-event**: Not per-attendee. `event_attendees` only stores `event_id`, `user_id`, `role`.
- **Events year/quarter derived**: Not stored — computed from `start_date` in queries.
- **Landing page**: `/` renders `Landing.tsx` inside `AppLayout` (with sidebar). Logo links to `/`. Uses `--lnd-green` CSS var: `deepTeal` in light mode, `neonGrass` in dark. Top 5 scores widget uses `useActiveProjectSummaries` + `useProjectScoresMap`.
- **Status display pattern**: Always use colored dot + plain text (`<span className="inline-block w-2 h-2 rounded-full shrink-0 bg-{color}" />` + text in `text-foreground`). Never use colored badges or background-tinted pills for status indicators.
- **Admin impersonation**: Token swap via `admin_token` httpOnly cookie. `stop-impersonate` uses `CurrentUser` (not `AdminUser`) because the session is the impersonated user. Use `delete_auth_cookie(response, key)` from `core/auth.py` for cookie deletion — never hand-unpack `get_cookie_settings()`.
- **User display helpers**: Use `getFullName(first, last, fallback?)` and `getInitials(first, last)` from `src/utils/formatters.ts` — don't inline `[first, last].filter(Boolean).join(' ')`.
- **User active scope**: `GET /admin/users` filters inactive by default (`include_inactive=true` to see all). Inactive users cannot log in (403) or be impersonated (400). Deactivation requires confirmation dialog.
- **Slack integration on users**: `slack_user_id` and `slack_display_name` on `UserDB`. Auto-linked on signup via `users.lookupByEmail`. Bulk sync via `POST /admin/users/sync-slack-all`. Display name extraction: `SlackService.extract_display_name(slack_user)`. Bot token requires `users:read.email` scope.
- **Rates API**: `GET /api/rates` lists rate bands (A-D). Endpoint in `core/api/rates.py`.
- **Capacity insights**: Analytical cross-module JOINs in `core/services/capacity_insights.py`. Three drill-down levels: overview (`GET /api/capacity/insights`, FA-level averages) → FA detail (`GET /api/capacity/insights/detail?fa=FE`, per-user breakdown) → user detail (`GET /api/capacity/insights/user-detail?user_id=X`, per-project breakdown). Reportable users list: `GET /api/capacity/insights/user-detail/users`. 6 target FAs: FE, BE, Design, PM, Sci, Coms (`TARGET_FA_MAPPING`). Excludes users with `requires_project_reporting=false`, inactive users, and on-leave users (total report = 0). Name formatting: first/last > `name` field > email prefix fallback. Charts paginated to max 6 months with `<>` navigation. Shared `ITEM_PALETTE` (15 colors) and `ChartDataPoint` type across all chart components. User detail selector uses searchable Combobox (Command/Popover pattern).
- **Mood tracking**: `reports.mood` (int 1-5, nullable) linked to user. `reports.feedback_text` (text, nullable) for non-anonymous text. `anonymous_feedback` table has ONLY `id`, `month`, `year`, `text` — NO FK, NO timestamps, NO user reference (anonymity enforced by schema, audited by whitelist test). Mood dialog appears post-Confirm (write-once per confirm cycle). Anonymous checkbox off by default. Admin page at `/admin/tracker/moods` with Monthly (distribution + feedback with delete) and Trend (12-month averages) tabs. Endpoints: `POST /api/tracker/anonymous-feedback` (any user), `GET /api/tracker/moods` (admin), `GET /api/tracker/moods/trend` (admin), `DELETE /api/tracker/moods/anonymous/{id}` (admin), `DELETE /api/tracker/moods/report/{id}/mood` (admin).
- **Project creation invariants**: proposals only need name + code. Live gate (`_require_live_integrations` in `projects_v2.py`): a live project needs a `program_id`, a `project_manager_id` when billable, `jira_project_key` with `has_scorecard`, `github_repo` with `has_dependabot_alerts` (FE additionally requires a Slack channel). Gate fires on POST/PUT always, on PATCH only when the payload touches status or the integration fields — program/PM stay out of `LIVE_GATE_FIELDS` so portfolio unassign keeps working. New-project form defaults to `proposal`.
- **Clients**: Copper is the client catalogue; VizzHub keeps only clients with projects. Clients have no active/inactive state: merging deletes the sources (their Copper link moves to the target first), and `DELETE /api/clients/unused` removes clients without projects. The Copper opportunity import recreates a client on demand, linked by `copper_company_id`.
- **Project manager**: `project_manager_id` FK to `users.id` (SET NULL on delete). `project_manager_name` resolved via SQL join in list/detail responses. Use `_user_full_name_expr()` helper in `projects_v2.py` for the SQL name expression.
- **Satellite access (`/api/internal/*`)**: machine callers (Cerebro) authenticate with service credentials (`vzh_svc_` prefix, SHA-256 hashed, scoped; `service_credential_service.py`, CLI `scripts/service_credentials.py`) via `require_service_scope(...)` in `internal_deps.py`. The path is served only by the internal ALB; the public ALB returns 404 and `internal.py` re-checks `raw_path` to close percent-encoded variants. Audit IP = rightmost `X-Forwarded-For` hop. Never log bearer values or GitHub response bodies.
- **Project GitHub tokens**: resolved by `github_token_resolver.py` — Cerebro GitHub App installation token narrowed to the project's repo first, per-project token second (Fernet-encrypted, write-only from the back office, `projects:manage_secrets`), else 404 (502 if the App errors and no fallback). Every delivery writes `github_token_access_log`; tokens travel as `SecretStr`/masked reprs and Sentry runs with `include_local_variables=False`. A `github_repo` change logs `project_github_repo_changed`.
- **MCP service identities**: tokens with `service=True` see only read-only tools whose prefix is in `SERVICE_TOOL_PREFIXES` (`mcp_server/auth/service_access.py`; denylist wins, fail closed without identity), no EVM money in scorecard tools, no ISO registry rows. A new read-only tool under an allowed prefix is exposed to services automatically: check it returns no money or personal data, or add it to the denylist.
- **Registry type descriptions**: Always fill `description` with a semantic, LLM-friendly text: (1) what it stores in plain language, (2) key fields/concepts tracked, (3) ISO clause reference. Never leave empty — required for MCP/LLM discoverability of generic JSONB registries.

## Database & Migrations

- When adding new database fields, always verify the migration is auto-applied and test the endpoint before marking complete. Check alembic revision ID length fits varchar(32).

## UI Development

- When asked to add/modify a UI field, confirm the EXACT location (which page/form/component) before implementing. Ask if ambiguous.

## Code Quality / CI

- CI runs Python 3.13. PEP 695 syntax (`type X = ...`, `class Foo[T]`, `def foo[T]()`) is supported; SonarCloud's `python:S6792` / `S6796` rules actively recommend it. Always verify CI compatibility before pushing.
- CI auto-skips `**/*.md` and `docs/**` changes via `paths-ignore`. For other commits that obviously can't break CI (memory notes, comments-only edits, infra-only `.tf` changes that don't touch tests/code), append `[skip ci]` to the commit message to avoid wasting a 7-min CI run. Never use `[skip ci]` on code, dependency, Dockerfile, schema, migration, or CI-config commits.

## Backend Development

- For scheduled jobs/background tasks, always register them in the appropriate registry (e.g., `SCHEDULED_JOBS` dict) — not just implement the logic.

## Audit Boy-Scout

Open audit backlog lives in `docs/audits/audit_findings.md` under
`## Pending — by criticality`. Before editing a file beyond a one-line tweak,
check whether it has open warnings:

```bash
grep -n '<file path>' docs/audits/audit_findings.md
```

If the file has open warnings under that section:
- **Small fix** (rename, hardcoded constant, missing log field, DRY nit,
  type-annotation gap): bundle into the same commit as the original change.
- **Refactor-shaped** (>400 LOC split, cross-module helper extraction, schema
  change): surface to the user — "this file has N warnings, want me to bundle?"
  — never expand scope unilaterally.
- **Skip if irrelevant**: warnings are "boy-scout when next touched", not
  "block this PR". A 1-line bugfix doesn't need to drag 5 unrelated warnings.

**Severity priority**: Major (open Major items must be addressed before merging
a touching PR — flag and ask). Minor / Nit are opportunistic.

**Bookkeeping**: when a warning is fixed, edit `audit_findings.md` in the same
commit — strike through the title and append `**[fixed <hash>]**`:

```markdown
- ~~**Hardcoded EUR label in invoice card**~~ **[fixed abc1234]** — replaced
  with `formatCurrency(invoice.currency)`.
```

Don't move closed entries to `## Fixed` and don't delete them — inline strike-
through keeps the context discoverable on future greps.

## Reference Docs

- `docs/tracker_integration.md` — Multi-module architecture spec
- `docs/OAUTH_SETUP.md` — Jira OAuth setup
- `docs/API.md` — Full API documentation
- `docs/mcp.md` — MCP server: tools, OAuth auth, transport, deployment, architecture vision
- `docs/mcp/vizzhub-skill.md` — MCP data model guide (full reference, served as `vizzhub://data-model` resource + Claude Code skill)
