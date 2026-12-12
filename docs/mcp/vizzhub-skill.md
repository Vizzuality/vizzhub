---
name: vizzhub-data-model
description: Use this skill whenever querying VizzHub data through MCP tools — it describes the data model, module relationships, cross-module query patterns, and conventions needed to plan efficient tool calls. Trigger whenever the user asks about Vizzuality's projects, portfolio programs, team capacity, revenue accrual, ISO compliance, scorecards, playbook articles, billing rates, conferences and events, or any operational data. Also trigger when a VizzHub MCP tool returns data and you need to interpret it or decide what to query next. Without this skill, you will waste tool calls discovering the schema by trial and error.
---

# VizzHub Data Model Guide

VizzHub is Vizzuality's internal operations platform. It has 10 modules, each with its own MCP tools. This guide tells you how they fit together so you can plan queries efficiently.

## Modules Overview

| Module | What it holds | Key identifier |
|--------|--------------|----------------|
| **Users** | Team directory, functional areas, rate bands | `user_id` (UUID) |
| **Tracker** | Projects, budgets, invoices, time allocation, progress | `project_id` (UUID) |
| **Scorecard** | Project quality scores across 8 dimensions | `project_id` (UUID) |
| **Capacity** | Monthly allocation of users to projects | `user_id` + `period` (YYYY-MM) |
| **Portfolio** | Program catalogue: narrative profiles, taxonomy tags, project iterations | `program_id` (UUID) |
| **ISO** | Compliance registries (JSONB rows) and policy documents | `slug` (string) |
| **Playbook** | Internal knowledge base articles | `slug` (string) |
| **Events** | Conferences and events, who attends (role, cost) and total cost | `event_id` (UUID) |
| **SBOM** | Software bill of materials per live project: packages and versions shipped in production | `project_id` (UUID) |
| **Accrual** (admin only) | Revenue recognition: lines (contracts/budget lines) linked to projects, EUR per month | `line_id` (UUID) |

## How Modules Connect

```
Users ──────────┐
  user_id       │
  functional_area (FE, BE, Design, PM, Sci, Coms)
  rate_band (A-D, determines hourly cost)
                │
Capacity ◄──────┘ user_id + period ──► project allocations (%)
                │
Tracker ◄───────┘ project_id ──► budget, invoices, time, progress
                │
Scorecard ◄─────┘ project_id ──► 8 dimension scores (0-100)

ISO ──── standalone (registries + documents, linked by slug)
Playbook ── standalone (articles, linked by slug)
Events ──── attendees are user_ids (same UUID as Users)
SBOM ───── project_id (same UUID as Tracker and Scorecard)
```

**The key join:** `user_id` is the same UUID across Users, Capacity, and Tracker. A `project_id` is the same UUID across Tracker and Scorecard.

**Portfolio join:** a program groups project iterations — `projects.program_id` points to a program, so every project listed inside a portfolio program is the same `project_id` used by Tracker and Scorecard. Use Portfolio to find the program, then drill into its projects with the Tracker/Scorecard tools.

## Module Details

### Users (4 tools)

| Tool | Use for | Key params |
|------|---------|------------|
| `users_get_team` | List team members | `active_only` (bool, default true), `functional_area` (full name) |
| `users_get_detail(user_id)` | Full profile for one person | `user_id` (UUID) |
| `users_get_functional_areas` | List all FAs with IDs | — |
| `users_get_rates` | List rate bands with hourly values | — |

**Returns:** `users_get_team` → name, email, functional_area, rate_code, dedication (FTE 0-1), roles, slack_display_name, requires_project_reporting. `users_get_detail` adds first_name, last_name, rate_value, last_login_at.

**Conventions:**
- Functional areas have full names in Users (`Frontend Developer`) but short codes in Capacity (`FE`)
- Mapping: FE = Frontend Developer, BE = Backend Developer, Design = Designer, PM = Project Manager, Sci = Scientist, Coms = Communications
- `users_get_team(functional_area="Frontend Developer")` filters by full name — not the short code
- `dedication` is a decimal FTE value (e.g., 1.00 = full-time, 0.50 = half-time)

### Tracker (9 tools)

| Tool | Use for | Key params |
|------|---------|------------|
| `tracker_get_projects` | List all projects with cost summary | `status` (proposal/live/finished), `is_billable` (bool) |
| `tracker_get_project_detail(project_id)` | Full project info + budget lines by FA | `project_id` (UUID) |
| `tracker_get_project_time(project_id)` | Time allocation by user or FA | `project_id`, `group_by` (user/functional_area) |
| `tracker_get_project_invoices(project_id)` | Invoice schedule and payment status | `project_id` (UUID) |
| `tracker_get_project_progress(project_id)` | Completion % over time | `project_id` (UUID) |
| `tracker_get_periods` | Reporting periods with status | `status` (unstarted/active/finished) |
| `tracker_get_user_jira_issues(user_id, start_date, end_date)` | Jira issues assigned to a user | `user_id` (UUID), `start_date`/`end_date` (YYYY-MM-DD) |
| `tracker_get_moods(month, year)` | Team mood for one month (admin-only) | `month` (1-12), `year` |
| `tracker_get_moods_trend` | Per-person mood trend over N months (admin-only) | `months` (default 12, max 60), `user_id` (optional UUID) |

**Returns:** `tracker_get_projects` → id, name, code, status, is_billable, currency, budget, start_date, end_date, project_manager, client_name, program_id, program_name, tags, staff_cost, non_staff_cost, total_cost, burn_percentage, income. `tracker_get_project_detail` adds budget_lines (per FA), cost_summary with per-period breakdown, contract_rate, summary. `tracker_get_project_invoices` → id, code, amount, due_date, invoiced_on, milestone, observations, status (effective), stored_status, postpone_count, postponed_to. `tracker_get_user_jira_issues` → user email, issue_count, issues (key, summary, status, project_key, project_name, issue_type), site_url.

**Conventions:**
- Absence projects are automatically excluded from `tracker_get_projects`
- `tags` groups taxonomy term names by taxonomy slug (`service`, `topics`, `client-type`, `geography`, `impact-area`), inherited from the program plus any set on the project. Always read a term together with its taxonomy: the same name can exist in two (e.g. "Communication" is both a service and a topic). A project usually carries several terms per taxonomy, so summing budgets per term double-counts
- Use `client_name` and `tags` from this one call for portfolio breakdowns (budget by client, client type, service or topic) instead of calling `portfolio_get_program` per program
- Invoice `status` is the effective status (accounts for postponements): `scheduled`, `pending_to_issue`, `postponed`, `paid`
- `burn_percentage` is null when budget is zero
- `tracker_get_project_time(project_id, group_by="functional_area")` groups by role instead of person
- Cost values are in the project's currency (check the `currency` field)
- Mood is self-reported 1 (lowest) to 5 (highest) on report confirmation; named `responses` are person-attributable, `anonymous_feedback` is unattributable by design. "Who has the lowest mood historically" = first entry of `tracker_get_moods_trend`'s `user_summary` (sorted lowest average first)

### Scorecard (4 tools)

| Tool | Use for | Key params |
|------|---------|------------|
| `scorecard_get_project_scores` | All projects with latest scores | `status` (proposal/live/finished) |
| `scorecard_get_project_scorecard(project_id)` | Full scorecard for one project | `project_id`, `year`, `month` |
| `scorecard_get_project_history(project_id)` | Score trend over time | `project_id`, `limit` (default 12, max 48) |
| `scorecard_get_global_metrics` | Org-wide averages by month | `limit` (default 12, max 48) |

**The 8 dimensions** (all scored 0-100):
1. **time** — schedule performance (SPI)
2. **cost** — cost performance (CPI)
3. **quality** — defect rates, code quality
4. **value** — delivered value vs planned
5. **satisfaction** — client satisfaction
6. **flow** — delivery flow efficiency
7. **engineering** — DORA metrics (deploy frequency, lead time, MTTR, change failure)
8. **risk** — risk exposure

**Returns:** `scorecard_get_project_scores` → project name, overall score, 8 dimension scores. `scorecard_get_project_scorecard` → dimensions, normalized indicators (0-1 scale), DORA classifications, EVM data (budget, cost_to_date, percent_completed, percent_planned), milestones. `scorecard_get_project_history` → per-period scores and indicators (newest first). `scorecard_get_global_metrics` → monthly averages with contributing project count.

**Conventions:**
- `scorecard_get_project_scorecard` defaults to latest period; pass `year` + `month` for historical
- Projects without metrics have null scores
- Use `scorecard_get_global_metrics` as a benchmark to compare individual projects against the org average
- A score of null/None means no data available (not zero)

### Capacity (5 read tools + 2 write tools)

**Time rule — the most important capacity convention.** The PAST comes ONLY from confirmed tracker reports; the FUTURE comes ONLY from the capacity planner. No tool crosses that line:

- `capacity_get_reported_*` cover closed reporting periods only. A month whose period is not closed yet has no confirmed data. A range past the last closed month is truncated, with a `note` pointing to the planner.
- `capacity_get_planned` covers the current week onward. A past start is moved to the current week; a fully past range returns a `note` pointing to the reported tools.
- Availability, upcoming staffing, "who is free" or "who is overloaded" → planner. "What did X work on", utilization, billable share → reports.

| Tool | Side | Use for | Key params |
|------|------|---------|------------|
| `capacity_get_reported_overview` | past | Billable share by FA and month | `start_month`, `end_month` (YYYY-MM) |
| `capacity_get_reported_by_fa(fa)` | past | Per-person breakdown of one FA | `fa` (short code), `start_month`, `end_month` |
| `capacity_get_reported_by_user(user_id)` | past | Per-project breakdown of one person | `user_id` (UUID), `start_month`, `end_month` |
| `capacity_get_reported_average` | past | Allocation averaged over closed periods | `view` (users/projects), `start_month`, `end_month` |
| `capacity_get_planned` | future | Weekly planned allocation | `start`, `end` (YYYY-MM or YYYY-MM-DD), `user_id`, `project_id`, `fa` |

**Returns:** every capacity tool returns `data_source`. Reported tools add `last_closed_month` and `periods` (overview: per-FA `billable_pct`, `absence_pct`, `user_count`; by FA: per-person `billable_pct`, `absence_pct`, `billable_project_count`; by user: project percentages and `absence_pct`); `capacity_get_reported_average` returns `periods_used` plus segments by user or project. `capacity_get_planned` returns `range` (`first_week`, `last_week`), `assignments` (one per person-project: `kind` billable/absence/other, `weeks` = {Monday date: percentage}, `comments`) and `overallocated_weeks` (person-weeks above 100%).

Write tools (queued for human approval, like ISO/Playbook/Portfolio; gated `capacity:manage`; future-only, a week before the current one is rejected both when queuing and when executing): `capacity_plan_set_allocation(user_id, project_id, percentage, start, end, comment?)` sets the same weekly % on every week of the range (0 clears those weeks; other projects untouched), `capacity_plan_clear_assignment(user_id, project_id, from_week?)` deletes the person's planned weeks on that project from `from_week` (default current week) onward.

**Conventions:**
- FA short codes: `FE`, `BE`, `Design`, `PM`, `Sci`, `Coms`
- Reported tools: months as `YYYY-MM`, default the last 6 closed months (average: last 3 closed periods)
- Planner: weeks keyed by their Monday; default the next 13 weeks; percentages 0-200 (100 = full week, above 100 = overallocated)
- `billable_pct` and `absence_pct` are on a 0-100 scale (e.g., 75.5 means 75.5% of time)
- Users with `requires_project_reporting=false` or inactive users are excluded; the planner also excludes finished projects

### Accrual (4 read tools + 6 write tools, admin only)

Revenue recognition. A **line** is the recognition unit (an Excel contract line, a project's team budget, or a manual line), linked to 0..N tracker projects, with one EUR cell per month. Every tool requires the admin role (`*`); service identities never see them.

**Dates — do not confuse them.** A line's `recognition_window` is when its revenue is recognised. It can differ from the project's tracker start/end dates by design (an Excel line's window is the CEO's forecast). Only `team_budget` lines derive their window from the project, so only they can be `derived_window_out_of_sync`. Never report a window/tracker-date difference on an excel or manual line as an error.

**Months, not days.** Every accrual date in tool output is a month (`YYYY-MM`): cells are monthly, so a window "2026-06 → 2026-07" means June and July. Windows are compared with the project month by month.

**Periods.** Accrual periods are yearly and closed by hand. Months before `open_period_start` belong to closed periods: their cells are frozen and no MCP write changes them. Elapsed months of the open period show as `recognized` in the summary but are NOT frozen: a write tool that changes them returns a `warnings` entry, which you must explain to the user before asking for approval.

| Tool | Use for | Key params |
|------|---------|------------|
| `accrual_get_grid` | Lines with monthly EUR amounts, like the web grid | `year_from`, `year_to` (≤5 years), `search`, `issues_only`, `project_id` |
| `accrual_get_line(line_id)` | One line: every cell (all years), `recognition_window` next to each project's `tracker_start_month`/`tracker_end_month` | `line_id` |
| `accrual_find_inconsistencies` | Review list grouped by kind | `year` |
| `accrual_get_summary(year)` | Dashboard KPIs and recognised vs forecast by month | `year` |

`health` compares Σ of ALL the line's cells with `value_eur` (`warning` >5%, `critical` >20%). On excel lines a gap usually means "not fully scheduled", not an error. Inconsistency kinds: `scheduling_gap`, `derived_window_out_of_sync`, `unlinked_line`, `undated_line`, `cells_outside_window` (counted in totals but invisible in the grid), `data_quality_note`.

Write tools (queued for human approval; target = line): `accrual_move_line(line_id, window_start, window_end)` moves the window (YYYY-MM) and the money with it (out-of-window cells deleted, value spread over the new window; fails if a frozen cell would be orphaned), `accrual_set_cells(line_id, amounts_eur)` sets months atomically as manual overrides (move money between months by setting both), `accrual_redistribute_line(line_id, force?)` spreads the value evenly over open months, `accrual_update_line(line_id, name?, value_eur?, value_orig?, rate?, clear_rate?)` (a rate change recomputes value_eur; a value_eur change alone does not move cells), `accrual_link_project` / `accrual_unlink_project`.

### ISO (5 tools)

| Tool | Use for | Key params |
|------|---------|------------|
| `iso_get_registries` | List all registry types with column schemas | — |
| `iso_get_registry_rows(slug)` | Rows for a specific registry | `slug`, `year` (for yearly registries) |
| `iso_get_documents` | List ISO documents with metadata | `category`, `search` (title substring) |
| `iso_get_document(slug)` | Full content of one document | `slug` |
| `iso_search_documents(query)` | Full-text search across document content | `query` |

**Returns:** `iso_get_registries` → slug, type_slug, name, description, is_yearly, columns (schema). `iso_get_registry_rows` → registry metadata + rows with JSONB data and computed fields. `iso_get_documents` → slug, title, category, doc_version, summary. `iso_get_document` → full markdown content. `iso_search_documents` → snippet, section heading, ts_rank score.

**Conventions:**
- Registries use `slug` as identifier (e.g., `security-incident-register`, `risk-register`). `slug` is the IsoDocNode slug — the canonical id that round-trips through every registry tool (read and write) and matches the URL `/iso/docs?page=<slug>`. `type_slug` is the registry type (schema) slug; the two can diverge when the title contains non-URL-safe characters (e.g. `Audit Plan & Results` → node `audit-plan-results`, type `audit-plan-&-results`). Always pass `slug` to the write tools (`iso_create_registry_row`, `iso_update_registry_row`, `iso_delete_registry_row`)
- `iso_search_documents` uses PostgreSQL full-text search (tsvector). `rank` is ts_rank — use only for ordering, not as a relevance percentage
- `iso_get_documents(search=...)` does title substring match only. For content search, use `iso_search_documents`
- Document categories: `policy`, `procedure`, `plan`, `record`, `manual`
- There are ~34 registry types and ~40 documents

**Yearly vs non-yearly registries:** call `iso_get_registries` for the current list — each entry includes `is_yearly: bool`. For yearly registries, pass `year` to `iso_get_registry_rows` (defaults to current cycle year if omitted). Do not rely on hardcoded enumerations; the set of registries changes over time as the management system evolves.

### Portfolio (5 read tools + 4 write tools)

| Tool | Use for | Key params |
|------|---------|------------|
| `portfolio_search_programs(query)` | Full-text search across program names and narrative | `query`, `limit` (default 10, max 50) |
| `portfolio_get_program(program_id)` | Full detail of one program: narrative profile, tags, clients, project iterations | `program_id` |
| `portfolio_list_programs(...)` | Browse/filter the catalogue with pagination | `stage`, `tags`, `client`, `page`, `limit` (default 20, max 50) |
| `portfolio_get_taxonomies()` | Discover taxonomies, term names, and stage values (feeds the filters and set_tags) | — |
| `portfolio_get_clients()` | Discover client names (feeds the `client` filter) | — |

Write tools (queued for human approval, like ISO/Playbook; gated `portfolio:manage`): `portfolio_create_program(name)`, `portfolio_rename_program(program_id, name)`, `portfolio_update_profile(program_id, …)` (PATCH; empty string clears a field), `portfolio_set_tags(program_id, taxonomy, term_names, primary?)` (replaces the terms of ONE taxonomy; names resolved case-insensitively).

**Data model:** a *program* is the long-lived unit of work (e.g. "Mangrove Atlas"); each funded phase is a *project iteration* (`projects.program_id` FK — same `project_id` as Tracker/Scorecard). A program has at most one *profile* (narrative fields: objective, short_description, impact_story, web_copy, website_url, main_partner, stage, on_website) and any number of taxonomy *tags* (M:N via entity terms; each tag belongs to a taxonomy such as service or geography, optionally marked primary). Clients are derived from the program's projects.

**Returns:**
- `portfolio_search_programs`: JSON array of `{program_id, name, stage, snippet, url}` ordered by relevance (name matches first). `snippet` contains PostgreSQL `ts_headline` fragments with `<b>` highlights.
- `portfolio_get_program`: `{program_id, name, profile, terms, clients, projects, url}` — the complete record.
- `portfolio_list_programs`: `{programs, total, pages, page}` with compact rows (`program_id, name, stage, short_description, tags, clients, projects_count, years, url`). Ordered by name.

**Conventions:**
- Requires `portfolio:view` permission (all standard roles have it)
- Search covers program name (ILIKE) plus profile narrative fields; min query length 2 chars; websearch syntax supported (e.g. `"quoted phrase"`)
- List filters resolve names server-side: `tags` are term names (case-insensitive; same-taxonomy terms OR, across taxonomies AND; unresolved names come back in `unmatched_tags`), `client` is a name substring that must match exactly one client (otherwise `candidates` are returned)
- `stage` is a free-form profile field (e.g. `live`, `proposal`) — exact match
- Workflow: `portfolio_search_programs` or `portfolio_list_programs` to find → `portfolio_get_program` for the narrative → Tracker/Scorecard tools with the iteration `project_id`s
- Program URL: `https://hub.vizzuality.com/portfolio/programs/{program_id}`

### Events (2 tools)

| Tool | Use for | Key params |
|------|---------|------------|
| `events_list` | Events with attendees and costs | `year`, `quarter`, `attending`, `theme`, `event_type`, `region`, `search`, `limit` (default 100, max 200) |
| `events_get_stats` | Dashboard aggregates | `year`, `attending` |

**Returns:** `events_list` → `{events, total, returned}`; each event has event_id, name, event_type, theme_primary/secondary, region_focus, location_city/country, start/end date, attending, rating (1-5), other_costs, total_cost, attendees (user_id, name, functional_area, role, cost), url. `events_get_stats` → total_events, total_attendees (distinct people), total_cost and `{label, count}` lists by_quarter, by_theme, by_type, by_region, by_country, by_role, by_fa.

**Conventions:**
- Requires `events:view` permission
- `attending`: `yes`, `no`, `maybe` (also matches undecided events) or `attended` (yes and the event has already ended). Use `attended` for "events we went to", `yes` for "events we go or will go to"
- Costs are in EUR. `total_cost` = event-level `other_costs` + each attendee's cost (null attendee cost counts as 0)
- Year and quarter come from the start date
- `by_role` and `by_fa` count attendances (one per person per event); `total_attendees` counts distinct people
- Event URL: `https://hub.vizzuality.com/events/{event_id}`

### SBOM (7 read tools + 4 write tools)

| Tool | Use for | Key params |
|------|---------|------------|
| `sbom_search` | Which projects ship a package (optionally in a version range) | `package`, `include_history`, `include_staging` |
| `sbom_get_project` | A project's current SBOMs with package lists | `project_id`, `component`, `page`, `page_size` (default 100, max 200) |
| `sbom_get_history` | A project's SBOM history, newest first | `project_id`, `limit` (default 20, max 200) |
| `sbom_list_candidates` | Prohibited-library candidates from the daily scan | `status` (pending default, approved, dismissed, all) |
| `sbom_get_rules` | Prohibited libraries and runtime/OS support windows | `query`, `ecosystem`, `include_older` |
| `sbom_list_findings` | Live projects breaking a policy rule, with deadlines | `status`, `rule`, `project_id`, `limit` |
| `sbom_get_rules_history` | Change log of the rules | `kind`, `origin` (people/refresh), `query`, `page`, `page_size` |

**Returns:** `sbom_search` → `{items, total, truncated}`; each item has project_id, project_name, component, environment, environment_kind, package, version, type, purl, commit_sha, image, digest, received_at, is_current, source (`image` or `platform`), version_known, url. `sbom_get_project` → `{project_id, url, documents, platform_services}`; each document (one deployed component) has environment, environment_kind, image, digest, commit_sha, ref, generator, received_at, component_count, counts_by_type, licenses, is_current and `components` = `{items, total, page, page_size}` (name, version, type, purl, licenses); `platform_services` = manually declared services (id, name, version, provider, notes) that no SBOM covers. `sbom_get_history` → same documents without `components`.

**Conventions:**
- Requires `sbom:view` permission
- `sbom_search` covers the current production SBOMs of live projects only (staging only with `include_staging=true`). Finished projects (their delivery SBOM) appear only with `include_history=true` (which also covers superseded SBOMs) or via `sbom_get_project`
- `sbom_search` syntax: `openssl`, `openssl < 3.0.15`, `lodash@4.17.21` (exact), a purl `pkg:npm/lodash@4.17.21`, or a prefix `log4j*`
- `package` syntax matches the UI: `openssl`, `openssl < 3.0.15`, `lodash >= 4.17.0`, or a prefix `log4j*` (at least 2 characters before the `*`). A malformed query returns `{error}` with the reason
- Platform hits (`source: "platform"`, managed databases and queues) are declared by hand, not scanned. When `version_known` is false the version is unknown and the hit is returned for ANY version constraint: for "who is affected by X < v" list these separately and tell the user to check them manually
- If `truncated` is true the hit list is incomplete (`total` is the real count); narrow the query before drawing conclusions
- Unknown or invalid `project_id` returns empty `documents` and `platform_services` lists, not an error
- Project SBOM URL: `https://hub.vizzuality.com/projects/{project_id}/sbom`
- Policy POL09 flows candidates → rules → findings. Candidates become rules only when approved; findings are live projects breaking a rule (`source` `deployed` = production SBOM, `repository` = GitHub repo only). `sbom_get_rules` hides support lines that ended over a year ago and no project runs (`older_lines_hidden`); pass `include_older=true` for them
- Approve a candidate only if all four hold: unacceptable in any project and any use; a real risk (security deprecation, broken algorithms, unpatched vulnerabilities, or abandoned and critical); a clear replacement; projects can act on it (not only transitive). Otherwise dismiss with a short note
- Write tools (queued for human approval; admin only): `sbom_approve_candidate(candidate_id, replacement, note?)`, `sbom_dismiss_candidate(candidate_id, note)`, `sbom_add_prohibited(ecosystem, name, replacement, reason)`, `sbom_remove_prohibited(library_id, reason)`
- Policy reads carry no people's names; history items say `origin` (people or the automatic refresh) instead

### Playbook (3 tools)

| Tool | Use for | Key params |
|------|---------|------------|
| `playbook_get_tree` | Navigation tree of all articles | — |
| `playbook_get_article(slug)` | Full content of one article | `slug` |
| `playbook_search_articles(query)` | Search articles by title and content | `query` |

**Returns:** `playbook_get_tree` → hierarchical structure with id, title, slug, type (page/group), children. `playbook_get_article` → title, content (markdown), version, is_public, last_updated. `playbook_search_articles` → title, slug, is_public, summary (first 200 chars).

**Conventions:**
- `playbook_search_articles` uses substring matching (ILIKE), not full-text search — partial words work
- Articles are versioned; `playbook_get_article` always returns the latest version
- Tree structure has groups containing pages — use the tree to understand the knowledge base structure

## Cross-Module Query Patterns

### "Which projects have the highest cost and worst delivery?"

1. `tracker_get_projects(status="live")` → get project list with costs
2. `scorecard_get_project_scores(status="live")` → get scores
3. Cross-reference by `project_id`: sort by cost descending, filter by low time or cost dimension scores

### "How is the frontend team allocated this quarter?"

1. Months already closed: `capacity_get_reported_by_fa(fa="FE", start_month, end_month)` → per-person breakdown from confirmed reports
2. Months still ahead: `capacity_get_planned(fa="FE", start, end)` → planned weekly allocation
3. For deep dive on a specific person: `capacity_get_reported_by_user(user_id, …)` for the past, `capacity_get_planned(user_id=…)` for the future
4. Cross-reference with `users_get_detail(user_id)` for rate and dedication info

### "What's the budget situation for project X?"

1. `tracker_get_project_detail(project_id)` → budget lines by FA, monthly costs, burn %
2. `tracker_get_project_invoices(project_id)` → payment schedule and status
3. `scorecard_get_project_scorecard(project_id)` → EVM data (CPI, SPI) for earned value context

### "Who worked on projects with security incidents?"

1. `iso_get_registry_rows(slug="security-incident-register", year=2026)` → incidents
2. Match affected project names to `tracker_get_projects` → get project_ids
3. `tracker_get_project_time(project_id, group_by="user")` → who worked on each project

### "What does our policy say about X?"

1. `iso_search_documents(query="X")` → find relevant docs with ranked snippets
2. `iso_get_document(slug)` → read full content of the most relevant match

### "Which projects run package X?"

1. `sbom_search(package="openssl < 3.0.15")` → affected projects with the exact version, component and environment
2. If `truncated` is true, narrow the query; the list is incomplete
3. Enrich by `project_id`: `tracker_get_project_detail` for the owner and status, `scorecard_get_project_scores` for health
4. Use `sbom_get_history` (and `include_history=true`) to see when a version entered or left a project

### "Show me the org health dashboard"

1. `scorecard_get_global_metrics(limit=6)` → org-wide score trends
2. `capacity_get_reported_overview(start_month, end_month)` → utilization by FA (closed months)
3. `tracker_get_projects(status="live")` → active project count and burn rates

### "What did this person work on last month?"

1. `users_get_team(active_only=true)` → find the user_id
2. `tracker_get_user_jira_issues(user_id, start_date, end_date)` → Jira issues in the period
3. `capacity_get_reported_by_user(user_id, start_month, end_month)` → confirmed project allocation %
4. Cross-reference: Jira shows the tasks, the reports show the confirmed time split

### "Who's available for a new project?"

1. `users_get_team(active_only=true)` → full team with dedication levels
2. `capacity_get_planned(start, end)` → planned weekly allocation for the coming weeks; people with low weekly totals are available (filter with `fa="FE"`)
3. Check `overallocated_weeks` before proposing someone already above 100%

### "Why doesn't the accrual of project X add up?"

1. `accrual_find_inconsistencies(year)` → candidate lines by kind; or `accrual_get_grid(..., project_id=X)`
2. `accrual_get_line(line_id)` → every cell, frozen months, the window next to the tracker dates
3. `tracker_get_project_detail(project_id)` / `tracker_get_project_invoices(project_id)` → budget, dates and invoicing to cross-check
4. Propose the fix (`accrual_move_line`, `accrual_set_cells`...), show the queued summary and wait for the user's approval

### "Compare project X to the org average"

1. `scorecard_get_project_scorecard(project_id)` → individual project scores
2. `scorecard_get_global_metrics(limit=1)` → latest org-wide average
3. Compare each dimension: project score vs org average

## App URLs

When presenting results, include direct links to the app so the user can navigate there. The base URL is `https://hub.vizzuality.com`.

| Context | URL pattern | Built from |
|---------|------------|------------|
| Project list | `/projects` | — |
| Project edit | `/projects/{project_id}/edit` | `project_id` from Tracker |
| Scorecard list | `/scorecard` | — |
| Project scorecard | `/scorecard/{project_id}` | `project_id` from Scorecard |
| Tracker project | `/tracker/projects/{project_id}` | `project_id` from Tracker |
| Invoice detail | `/tracker/invoices/{invoice_id}` | `id` from `tracker_get_project_invoices` |
| Capacity insights | `/capacity/insights` | — |
| Capacity insights by FA | `/capacity/insights?fa={FA_CODE}` | FA short code (`FE`, `BE`, etc.) |
| Capacity allocation | `/capacity/allocation` | — |
| Capacity planner | `/capacity/planner` | — |
| ISO documents | `/iso/docs` | — |
| ISO document detail | `/iso/docs?page={slug}` | `slug` from `iso_get_documents` |
| ISO registries | (within ISO docs) | — |
| Playbook | `/playbook` | — |
| Playbook article | `/playbook?page={slug}` | `slug` from `playbook_get_article` |
| Portfolio index | `/portfolio` | — |
| Portfolio program | `/portfolio/programs/{program_id}` | `program_id` from Portfolio |
| Portfolio dashboard | `/admin/portfolio/dashboard` | — |
| Portfolio clients | `/admin/portfolio/clients` | — |
| Event detail | `/events/{event_id}` | `event_id` from `events_list` |
| Project SBOM | `/projects/{project_id}/sbom` | `url` from `sbom_*` results |
| Admin users | `/admin/users` | — |
| Admin user detail | `/admin/users/{user_id}` | `user_id` from Users |
| Accrual grid | `/admin/accrual?search={code}&year_from=YYYY&year_to=YYYY` | line `code` from Accrual |
| Global scores | `/admin/global-scores` | — |
| Reporting periods | `/admin/tracker/periods` | — |
| Admin invoices | `/admin/tracker/invoices` | — |

**Conventions:**
- Always use the full URL (e.g., `https://hub.vizzuality.com/scorecard/{project_id}`)
- `project_id` and `user_id` are UUIDs returned by MCP tools — plug them directly into the URL
- ISO docs and Playbook use `?page={slug}` query param, not path segments
- Include links inline in tables or after key findings (e.g., "ICIMOD has low delivery scores — [view scorecard](https://hub.vizzuality.com/scorecard/abc-123)")

## Tips

- **Start broad, then drill down.** Use list tools first (`tracker_get_projects`, `scorecard_get_project_scores`, `capacity_get_reported_overview`, `users_get_team`) to find what you need, then detail tools for specific items.
- **Don't call `users_get_functional_areas` just to map FA names.** The mapping is fixed: FE = Frontend Developer, BE = Backend Developer, Design = Designer, PM = Project Manager, Sci = Scientist, Coms = Communications.
- **Capacity and Tracker complement each other.** Capacity shows allocation (planned %), Tracker shows actual time and cost. Compare them to find over/under-utilization.
- **Scorecard + Tracker = project health.** Scorecard gives quality metrics, Tracker gives financial metrics. Together they answer "is this project healthy?"
- **ISO registries are schema-driven.** Each registry type defines its own columns. The column schema is included in the `iso_get_registry_rows` response — read it before interpreting row data.
- **Null scores mean no data, not zero.** A project with null in a scorecard dimension has no metrics for that dimension — don't treat it as 0.
- **Cost values are currency-specific.** Always check the `currency` field from tracker data before comparing costs across projects.
- **Combine Users + Capacity for team planning.** Users gives you the team structure (who, what FA, what rate), Capacity gives you what they're actually working on.
