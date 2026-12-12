# Project Scorecard API Documentation

Base URL: `http://localhost:8000/api`

## Authentication

All endpoints require JWT authentication (except `/health` and OAuth callbacks).

### Google SSO

Users authenticate via Google Sign-In, restricted to `@vizzuality.com` domain (configurable).

#### Login with Google

```http
POST /auth/google
Content-Type: application/json

{
  "token": "<google_id_token>"
}
```

**Response:** `200 OK`
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "user": {
    "id": "uuid",
    "email": "user@vizzuality.com",
    "first_name": "John",
    "last_name": "Doe",
    "picture": "https://lh3.googleusercontent.com/...",
    "role": "user"
  }
}
```

**Errors:**
- `401 Unauthorized` - Invalid Google token
- `403 Forbidden` - Email domain not allowed

#### Get Current User

```http
GET /auth/me
Authorization: Bearer <jwt_token>
```

**Response:** `200 OK`
```json
{
  "id": "uuid",
  "email": "user@vizzuality.com",
  "first_name": "John",
  "last_name": "Doe",
  "picture": "https://lh3.googleusercontent.com/...",
  "role": "user",
  "last_login_at": "2024-01-15T10:00:00Z",
  "created_at": "2024-01-01T00:00:00Z"
}
```

#### Logout

```http
POST /auth/logout
Authorization: Bearer <jwt_token>
```

**Response:** `200 OK`
```json
{
  "message": "Successfully logged out"
}
```

### Development Mode

**Backend**: `DEBUG=true` → CORS allows localhost origins
**Frontend**: `VITE_BYPASS_AUTH=true` → Skip authentication entirely

Use `DEBUG=true` + `VITE_BYPASS_AUTH=false` to test Google OAuth locally.

**Headers:**
```http
Authorization: Bearer <jwt_token>
```

Generate test tokens:
```bash
cd backend
python scripts/generate_jwt_token.py --user-id "test-user" --roles "user,admin"
```

---

## User Management (Admin Only)

Requires `admin` role.

### List Users

```http
GET /admin/users
Authorization: Bearer <admin_jwt_token>
```

**Response:**
```json
[
  {
    "id": "uuid",
    "email": "user@vizzuality.com",
    "first_name": "John",
    "last_name": "Doe",
    "role": "user",
    "last_login_at": "2024-01-15T10:00:00Z",
    "created_at": "2024-01-01T00:00:00Z"
  }
]
```

### Update User Role

```http
PATCH /admin/users/{user_id}
Authorization: Bearer <admin_jwt_token>
Content-Type: application/json

{
  "role": "admin"
}
```

**Response:** `200 OK` with updated user object.

**Errors:**
- `400 Bad Request` - Cannot modify your own role
- `403 Forbidden` - Not an admin
- `404 Not Found` - User not found

### Delete User

```http
DELETE /admin/users/{user_id}
Authorization: Bearer <admin_jwt_token>
```

**Response:** `204 No Content`

**Errors:**
- `400 Bad Request` - Cannot delete yourself
- `403 Forbidden` - Not an admin
- `404 Not Found` - User not found

---

## Projects

### List Projects

```http
GET /scorecards
```

**Response:**
```json
[
  {
    "id": "uuid",
    "name": "Project Alpha",
    "jira_project_key": "ALPHA",
    "github_repo": "org/alpha",
    "start_date": "2024-01-01",
    "end_date": "2024-06-30",
    "slack_channel_id": "C1234567890",
    "status": "in_progress",
    "created_at": "2024-01-01T00:00:00Z",
    "updated_at": "2024-01-01T00:00:00Z"
  }
]
```

### Create Project

```http
POST /scorecards
Content-Type: application/json

{
  "name": "Project Alpha",
  "jira_project_key": "ALPHA",
  "github_repo": "org/alpha",
  "start_date": "2024-01-01",
  "end_date": "2024-06-30",
  "slack_channel_id": "C1234567890"
}
```

**Response:** `201 Created`
```json
{
  "id": "uuid",
  "name": "Project Alpha",
  "jira_project_key": "ALPHA",
  "github_repo": "org/alpha",
  "start_date": "2024-01-01",
  "end_date": "2024-06-30",
  "slack_channel_id": "C1234567890",
  "status": "in_progress",
  "created_at": "2024-01-01T00:00:00Z",
  "updated_at": "2024-01-01T00:00:00Z"
}
```

### Get Project

```http
GET /scorecards/{project_id}
```

### Update Project

```http
PATCH /scorecards/{project_id}
Content-Type: application/json

{
  "name": "Project Alpha Updated"
}
```

### Delete Project

```http
DELETE /scorecards/{project_id}
```

**Response:** `204 No Content`

---

## Metrics Capture

### Capture Period (Recommended)

Capture metrics from Jira and GitHub for a specific month. **Creates BOTH punctual and cumulative snapshots.**

```http
POST /scorecards/{project_id}/capture-period
Content-Type: application/json

{
  "year": 2024,       // Optional - defaults to current year
  "month": 6,         // Optional - defaults to current month
  "force": false      // Optional - overwrite existing if true
}
```

**When `year`/`month` are omitted**:
- Defaults to current month
- Uses `today` as end date (not last day of month)
- Cumulative: `project.start_date` → `today`
- Punctual: 1st of current month → `today`

**Typical request** (from UI "Collect Metrics" button for selected period):
```http
POST /scorecards/{project_id}/capture-period
Content-Type: application/json

{"year": 2024, "month": 6, "force": true}
```

**Response:** `201 Created`
```json
{
  "punctual": {
    "id": "uuid",
    "project_id": "uuid",
    "period_year": 2024,
    "period_month": 6,
    "snapshot_type": "punctual",
    "indicators": { ... },
    "scores": { ... }
  },
  "cumulative": {
    "id": "uuid",
    "project_id": "uuid",
    "period_year": 2024,
    "period_month": 6,
    "snapshot_type": "cumulative",
    "indicators": { ... },
    "scores": { ... }
  }
}
```

**Error:** `409 Conflict` if period already captured (use `force: true` to overwrite)

### Capture History (Batch - Async)

> **Note:** Use `POST /jobs/capture-history` instead. Batch capture now runs as a background job for better reliability and progress tracking. See [Background Jobs](#background-jobs) section.

### Collect Jira Metrics Only (Legacy)

> ⚠️ **Deprecated**: Use `POST /scorecards/{id}/capture-period` instead. It collects both Jira and GitHub and creates both snapshot types automatically.

```http
POST /collect/project/{project_id}/jira
```

### Collect GitHub Metrics Only (Legacy)

> ⚠️ **Deprecated**: Use `POST /scorecards/{id}/capture-period` instead.

```http
POST /collect/project/{project_id}/github
```

---

## Background Jobs

Long-running batch operations (historical capture) run asynchronously via ARQ + Redis.

### Create Batch Historical Capture Job

```http
POST /jobs/capture-history
Content-Type: application/json

{
  "project_id": "uuid",
  "from_year": 2024,
  "from_month": 1,
  "to_year": 2024,
  "to_month": 12,
  "force": true
}
```

**Response:** `201 Created`
```json
{
  "id": "uuid",
  "type": "capture_history",
  "name": "Historical Capture: Project Alpha",
  "description": "January 2024 - December 2024 (12 months)",
  "status": "pending",
  "progress": 0,
  "progress_message": null,
  "created_at": "2024-01-15T10:00:00Z"
}
```

### Get Job Status (Polling)

Poll this endpoint to track job progress.

```http
GET /jobs/{job_id}
```

**Response:**
```json
{
  "id": "uuid",
  "type": "capture_history",
  "name": "Historical Capture: Project Alpha",
  "description": "January 2024 - December 2024 (12 months)",
  "status": "running",
  "progress": 42,
  "progress_message": "Processing May 2024...",
  "logs": "[10:00:01] OK: January 2024\n[10:00:06] OK: February 2024...",
  "result": null,
  "error_message": null,
  "created_at": "2024-01-15T10:00:00Z",
  "started_at": "2024-01-15T10:00:01Z",
  "completed_at": null
}
```

**Job statuses:** `pending` → `running` → `completed` | `failed` | `cancelled`

### List Jobs

```http
GET /jobs?project_id=uuid&status=running&type=capture_history&limit=20
```

All parameters optional. Returns list of `JobSummaryResponse`.

### Cancel Pending Job

```http
POST /jobs/{job_id}/cancel
```

Only works for `pending` jobs. Returns `400` if job is already running.

### Retry Failed Job

```http
POST /jobs/{job_id}/retry
```

Creates a new job with the same parameters. Only works for `failed` jobs.

---

## Snapshot Types

All metrics endpoints support filtering by snapshot type:

| Type | Description | Date Range |
|------|-------------|------------|
| `cumulative` | Project-to-date (default) | `project.start_date` → `period_end` |
| `punctual` | Single month only | First day of month → Last day of month |

**Query parameter:** `?snapshot_type=cumulative` or `?snapshot_type=punctual`

---

## Metrics

### Create/Update Metrics

Uses upsert behavior: if metrics exist for the same `(project, year, month, snapshot_type)`, they are updated.

```http
POST /metrics/project/{project_id}
Content-Type: application/json

{
  "period_start": "2024-01-01",
  "period_end": "2024-01-31",
  "snapshot_type": "cumulative",  // optional, defaults to "cumulative"
  "evm_data": {
    "budget_total": 100000,
    "cost_to_date": 45000,
    "percent_completed": 0.5,
    "percent_planned": 0.5
  },
  "milestones": [
    {
      "name": "Phase 1",
      "planned_date": "2024-01-15",
      "actual_date": "2024-01-14",
      "criticality_weight": 1.0
    }
  ],
  "jira_defects": {
    "bugs_closed": 10,
    "tasks_completed": 100,
    "escaped_defects": 1,
    "mttr_hours": 4.5,
    "incidents_count": 2
  },
  "flow_metrics": {
    "lead_time_days": 2.5,
    "lead_time_sample_size": 150,
    "commitment_reliability": 0.9,
    "committed_issues": 330,
    "single_sprint_issues": 107,
    "multi_sprint_issues": 223,
    "total_stories": 50,
    "stories_with_reviewer": 48
  },
  "github_metrics": {
    "prs_without_review": 2,
    "total_merged_prs": 75,
    "pr_review_ratio": 0.97,
    "high_severity_vulns": 0,
    "high_severity_vulns_total": 0,
    "pr_size_median": 150,
    "review_turnaround_hours": 4.5,
    "deployment_frequency": 0.5,
    "release_count_90d": 3,
    "change_failure_rate": 0.1,
    "total_releases": 10,
    "failed_releases": 1
  },
  "test_maturity": {
    "e2e": 4,
    "unit": 5,
    "accessibility": 3,
    "security": 4,
    "frontend": 4
  },
  "architecture": {
    "docs_up_to_date": true,
    "iac_implemented": true,
    "adrs_maintained": true,
    "diagrams_updated": false
  },
  "pm_satisfaction": {
    "delivery_complaints": "no",
    "design_complaints": "no",
    "overall_estimation": 4
  },
  "client_survey": {
    "understanding": 5,
    "proactivity": 4,
    "communication": 5,
    "delivery_time": 4,
    "response_time": 5,
    "quality": 5,
    "expectations": 4,
    "recommend": 5
  },
  "strategic_impact": "high",
  "governance_exceptions": 0,
  "sev1_incident": false
}
```

### List Project Metrics

```http
GET /metrics/project/{project_id}
GET /metrics/project/{project_id}?snapshot_type=cumulative   # default
GET /metrics/project/{project_id}?snapshot_type=punctual     # single month only
```

---

## Scores

### Calculate Scores (Ad-hoc)

Calculate scores without storing metrics. Useful for simulations.

```http
POST /scores/calculate
Content-Type: application/json

{
  "metrics": { ... },  // Same as MetricsCreate
  "sev1_incident": false
}
```

**Response:**
```json
{
  "indicators": {
    "spi": 1.0,
    "on_time_milestones": 1.0,
    "cpi": 1.11,
    "budget_variance": 0,
    "defect_density": 10.0,
    "escaped_rate": 1.0,
    "mttr_hours": 4.5,
    "governance_compliance": 1.0,
    "lead_time_days": 2.5,
    "commitment_reliability": 0.9,
    "pr_review_ratio": 0.97,
    "prs_without_review": 2,
    "high_vulns": 0,
    "test_maturity": 0.82,
    "arch_checklist": 0.75,
    "story_review_ratio": 0.96,
    "okr_impact": 0.8,
    "pm_satisfaction": 0.88,
    "client_satisfaction": 0.92,
    "pr_size_median": 150,
    "review_turnaround_hours": 4.5,
    "deployment_frequency": 0.5,
    "change_failure_rate": 0.1,
    "post_contract_tasks": 0
  },
  "scores": {
    "score": 85,
    "dimensions": {
      "p_time": 100,
      "p_cost": 100,
      "p_quality": 78,
      "p_value": 80,
      "p_satisfaction": 90,
      "p_flow": 85,
      "p_engineering": 84,
      "p_risk": 50
    },
    "weights_applied": {
      "time": 0.12,
      "cost": 0.10,
      "quality": 0.18,
      "value": 0.10,
      "satisfaction": 0.12,
      "flow": 0.15,
      "engineering": 0.18,
      "risk": 0.05
    }
  }
}
```

### Get Project Scores

Calculate scores from the project's latest metrics.

```http
GET /scores/project/{project_id}
GET /scores/project/{project_id}?snapshot_type=cumulative   # default
GET /scores/project/{project_id}?snapshot_type=punctual     # single month
```

### Get Score History

```http
GET /scores/project/{project_id}/history?limit=10
GET /scores/project/{project_id}/history?limit=10&snapshot_type=cumulative
```

### Get Metrics History

```http
GET /metrics/project/{project_id}/history?limit=12
GET /metrics/project/{project_id}/history?limit=12&snapshot_type=cumulative
```

**Response:**
```json
[
  {
    "id": "uuid",
    "project_id": "uuid",
    "period_year": 2024,
    "period_month": 6,
    "snapshot_type": "cumulative",
    "weights_applied": { ... },
    "targets_applied": { ... },
    "created_at": "2024-06-30T12:00:00Z",
    "indicators": { ... },
    "scores": { ... }
  }
]
```

### Get Metrics by Period

```http
GET /metrics/project/{project_id}/{year}/{month}
GET /metrics/project/{project_id}/2024/6?snapshot_type=cumulative
```

---

## Configuration

### Get Scoring Configuration

```http
GET /config
```

**Response:**
```json
{
  "targets": {
    "defect_density": 3,
    "escaped_rate": 0.01,
    "mttr_hours": 24,
    "spi": 0.8,
    "cpi": 0.8,
    "lead_time_days": 5,
    "high_vuln_count": 0,
    "gov_exceptions": 2,
    "pr_no_review_ratio": 0.02,
    "story_review_ratio": 0.9,
    "commitment_reliability": 0.8,
    "test_maturity": 0.7,
    "architecture": 0.75,
    "pm_satisfaction": 0.85,
    "client_satisfaction": 0.8
  },
  "ideals": {
    "spi": 1.0,
    "cpi": 1.0
  },
  "global_weights": {
    "time": 0.12,
    "cost": 0.10,
    "quality": 0.18,
    "value": 0.10,
    "satisfaction": 0.12,
    "flow": 0.15,
    "engineering": 0.18,
    "risk": 0.05
  },
  "constants": {
    "sev1_cap": 60,
    "grace_days": 3
  },
  "weight_validation": {
    "Global Weights": true,
    "Time Weights": true,
    "Cost Weights": true,
    "Quality Weights": true,
    "Value Weights": true,
    "Satisfaction Weights": true,
    "Flow Weights": true,
    "Engineering Weights": true,
    "Risk Weights": true
  }
}
```

### Validate Configuration

```http
GET /config/validate
```

**Response:**
```json
{
  "valid": true,
  "groups": {
    "global": true,
    "time": true,
    "cost": true,
    "quality": true,
    "value": true,
    "satisfaction": true,
    "flow": true,
    "engineering": true,
    "risk": true
  }
}
```

---

## Health Check

```http
GET /health
```

**Response:**
```json
{
  "status": "healthy"
}
```

---

## Error Responses

### 404 Not Found

```json
{
  "detail": "Project not found: uuid"
}
```

### 422 Validation Error

```json
{
  "detail": [
    {
      "loc": ["body", "name"],
      "msg": "field required",
      "type": "value_error.missing"
    }
  ]
}
```

### 500 Internal Server Error

```json
{
  "detail": "Configuration error: ..."
}
```

---

## Slack Administration

### Get Slack Configuration

```http
GET /admin/slack/config
```

**Response:**
```json
{
  "id": 1,
  "bot_token_configured": true,
  "leadership_channel_id": "C1234567890",
  "created_at": "2024-01-01T00:00:00Z",
  "updated_at": "2024-01-01T00:00:00Z"
}
```

### Update Slack Configuration

```http
PUT /admin/slack/config
Content-Type: application/json

{
  "bot_token": "xoxb-your-bot-token",
  "leadership_channel_id": "C1234567890"
}
```

### Test Slack Connection

```http
POST /admin/slack/test
```

**Response:**
```json
{
  "ok": true,
  "team": "YourWorkspace",
  "bot_id": "B1234567890",
  "error": null
}
```

### List Slack Channels

```http
GET /admin/slack/channels
```

**Response:**
```json
[
  {
    "id": "C1234567890",
    "name": "general",
    "is_private": false
  }
]
```

---

## Alert Definitions

### List Alert Definitions

```http
GET /admin/alerts/
```

**Response:**
```json
[
  {
    "id": 1,
    "name": "budget_exceeded",
    "description": "Project budget has been fully consumed",
    "category": "business",
    "channel_type": "leadership",
    "schedule": "daily_check_monthly_report",
    "is_enabled": true,
    "config_json": {},
    "created_at": "2024-01-01T00:00:00Z",
    "updated_at": "2024-01-01T00:00:00Z"
  }
]
```

### Update Alert Definition

```http
PUT /admin/alerts/{alert_id}
Content-Type: application/json

{
  "is_enabled": false,
  "config_json": {"grace_days": 45}
}
```

### Get Alert Templates

```http
GET /admin/alerts/{alert_id}/templates
```

### Send Test Alert

```http
POST /admin/alerts/{alert_id}/test
Content-Type: application/json

{
  "project_id": "uuid"
}
```

---

## Message Templates

### Update Message Template

```http
PUT /admin/templates/{template_id}
Content-Type: application/json

{
  "message_template": ":warning: *{project_name}* budget alert: {budget_percent}%",
  "is_active": true
}
```

**Template placeholders:**
- `{project_name}` - Project name
- `{budget_percent}` - Budget percentage consumed
- `{budget_consumed}` - Consumed budget amount
- `{budget_total}` - Total budget
- `{days_overdue}` - Days past end date
- `{end_date}` - Project end date
- `{remaining_issues}` - Remaining backlog items
- `{weeks_remaining}` - Weeks until end date
- `{velocity}` - Issues per week velocity
- `{vuln_package}` - Vulnerable package name
- `{vuln_severity}` - Vulnerability severity
- `{vuln_cve}` - CVE identifier
- `{vuln_url}` - Direct link to GitHub Dependabot alert
- `{vuln_count}` - Total open vulnerabilities
- `{vuln_age_days}` - Days since first detected

---

## Alert Silences

### List Active Silences

```http
GET /silences?project_id=uuid&include_expired=false
```

**Response:**
```json
[
  {
    "id": 1,
    "project_id": "uuid",
    "project_name": "Project Alpha",
    "alert_definition_id": 1,
    "alert_name": "budget_exceeded",
    "silenced_until": "2024-02-01T00:00:00Z",
    "reason": "Expected budget overrun approved",
    "created_by": "user@example.com",
    "created_at": "2024-01-15T10:00:00Z"
  }
]
```

### Create Silence

```http
POST /silences
Content-Type: application/json

{
  "project_id": "uuid",
  "alert_definition_id": 1,
  "silenced_until": "2024-02-01T00:00:00Z",
  "reason": "Expected budget overrun approved"
}
```

**Note:** `alert_definition_id` is optional. If null, silences all alerts for the project.

### Delete Silence

```http
DELETE /silences/{silence_id}
```

---

## Notification Log

### List Notifications

```http
GET /notifications?project_id=uuid&alert_definition_id=1&status=sent&limit=50&offset=0
```

**Response:**
```json
{
  "items": [
    {
      "id": 1,
      "project_id": "uuid",
      "project_name": "Project Alpha",
      "alert_definition_id": 1,
      "alert_name": "budget_exceeded",
      "channel_id": "C1234567890",
      "message": ":warning: *Project Alpha* has exceeded budget (105%)",
      "status": "sent",
      "error_message": null,
      "metadata_json": {"budget_percent": 105.3},
      "sent_at": "2024-01-15T10:00:00Z"
    }
  ],
  "total": 1,
  "limit": 50,
  "offset": 0
}
```

### Get Notification Statistics

```http
GET /notifications/stats
```

**Response:**
```json
{
  "total_sent": 150,
  "total_failed": 5,
  "by_alert_type": {
    "budget_exceeded": 45,
    "timeline_at_risk": 30,
    "dependabot_high_critical": 75
  },
  "by_status": {
    "sent": 145,
    "failed": 5
  },
  "last_24_hours": 12,
  "last_7_days": 45,
  "avg_vulnerability_resolution_days": 5.2
}
```

---

## Scheduled Jobs

### List Scheduled Jobs

```http
GET /scheduled-jobs/
```

**Response:**
```json
[
  {
    "name": "check_dependabot_alerts",
    "description": "Check all projects for new Dependabot vulnerabilities",
    "schedule": "Daily at 08:00 UTC",
    "last_run": {
      "started_at": "2024-01-15T08:00:00Z",
      "completed_at": "2024-01-15T08:02:30Z",
      "status": "completed",
      "projects_checked": 15,
      "alerts_sent": 3,
      "error_message": null
    }
  },
  {
    "name": "check_business_alerts",
    "description": "Check all projects for budget/timeline/overdue issues",
    "schedule": "Daily at 09:00 UTC",
    "last_run": {
      "started_at": "2024-01-15T09:00:00Z",
      "completed_at": "2024-01-15T09:01:15Z",
      "status": "completed",
      "projects_checked": 15,
      "alerts_sent": 1,
      "error_message": null
    }
  }
]
```

### Trigger Scheduled Job

```http
POST /scheduled-jobs/{job_name}/trigger
```

**Response:** `202 Accepted`
```json
{
  "message": "Job triggered",
  "job_name": "check_dependabot_alerts"
}
```

---

## Dependabot Alert Tracking

The `check_dependabot_alerts` scheduled job automatically tracks and notifies about Dependabot vulnerabilities.

### Alert Strategy

| Situation | Action |
|-----------|--------|
| New alert (high/critical) not tracked | **Notify** + track in DB |
| Alert already tracked | No notification (already sent) |
| Critical unresolved > 2 days | Send reminder |
| High unresolved > 7 days | Send reminder |
| Alert disappears from GitHub | Mark as resolved in DB |

### Notification Flow

1. Job fetches current Dependabot alerts from GitHub API
2. Compares against `dependabot_alerts_tracked` table
3. New alerts (not in DB) → Send initial notification + track
4. Existing tracked alerts → Check if reminder is due based on severity
5. Alerts no longer in GitHub → Mark as resolved

### Reminder Schedule

- **Critical vulnerabilities**: Reminder every 2 days
- **High vulnerabilities**: Reminder every 7 days
- **Medium/Low**: No automatic reminders

### Message Templates

Initial notification uses template type `initial`:
```
:red_circle: New {vuln_severity} vulnerability in *{project_name}*
Package: {vuln_package}
CVE: {vuln_cve}
<{vuln_url}|View in GitHub>
```

Reminder notification uses template type `reminder`:
```
:alarm_clock: Reminder: *{project_name}* has unresolved {vuln_severity} vulnerability
Package: {vuln_package} (open for {vuln_age_days} days)
<{vuln_url}|View in GitHub>
```

### Template Variables (Dependabot)

| Variable | Description |
|----------|-------------|
| `{project_name}` | Project name |
| `{vuln_severity}` | Severity level (critical, high, medium, low) |
| `{vuln_package}` | Vulnerable package name |
| `{vuln_cve}` | CVE identifier |
| `{vuln_url}` | Direct link to GitHub Dependabot alert |
| `{vuln_age_days}` | Days since first detected (for reminders) |

---

## SBOM Inventory

Software bills of materials (CycloneDX) of the container images that live projects deploy to
production. Images are scanned by the reusable `Vizzuality/sbom` GitHub Action, which uploads
to the ingest endpoint. All paths are under `/sbom`.

### Ingest an SBOM

```http
POST /sbom/ingest
Authorization: Bearer <GitHub Actions OIDC token, audience "vizzhub">
Content-Encoding: gzip
Content-Type: application/json
X-Sbom-Image: <image name, without tag or digest>
X-Sbom-Digest: sha256:<64 hex>
X-Sbom-Component: <lowercase component, e.g. api>
X-Sbom-Expected-Components: <optional, comma-separated components the run meant to upload>

<gzipped CycloneDX JSON>
```

No user session: the only credential is the workflow's OIDC token. Repository, owner, commit,
ref, environment and run come from the verified token, never from headers. The owner must be in
`SBOM_ALLOWED_OWNER_IDS`, the environment must be `production`, `staging` or `<kind>-<suffix>` (case-insensitive, stored lowercase; suffix `[a-z0-9][a-z0-9-]*`), and the
repository must belong to a live project. Rate limited to 30 requests/minute.

**Response:** `201 Created` (`200 OK` for a duplicate upload of the same deploy)
```json
{ "document_id": "uuid", "duplicate": false, "project_ids": ["uuid"] }
```

Errors: `400` invalid headers/gzip/JSON/CycloneDX, `401` missing or invalid token, `403` owner not
allowed or unsupported environment (reason `unsupported_environment`), `404` repository has no live project, `409` repository name
pinned to another repository id, `413` size or component count over the limit, `503` GitHub signing
keys unavailable.

### GitHub Webhook

```http
POST /sbom/github-webhook
X-Hub-Signature-256: sha256=<hmac of the body with SBOM_GITHUB_WEBHOOK_SECRET>
X-GitHub-Event: deployment_status
```

Org-level webhook (created by OpenTofu). Records successful production and staging deploys of allowed owners
(other environments are ignored; names from GitHub Actions deploys match case-insensitively, other integrations such as Vercel, Railway or Heroku only on the exact lowercase name) so the `check_sbom_coverage` job (every 15 minutes) can flag deploys
without an SBOM. Missing-SBOM Slack alerts are sent for production deploys only. Returns `202`
with `{"result": "recorded" | "ignored"}`, or `200` `{"result": "pong"}` for `ping`. Errors: `400`
invalid JSON, `401` bad signature, `413` body too large, `503` secret not configured.

The coverage check is per component: a deploy is `ok` when every component listed in
`X-Sbom-Expected-Components` by its uploads has an image or source SBOM for that commit and
environment. A partial upload stays `missing` and the event records the components that failed
(`missing_components`, also in the Slack alert); a later re-run that uploads them flips it to `ok`.
Uploads without the header (older action versions) only count themselves.
Collector-mode deploys wait 3 hours (action deploys 30 minutes) before they count as `missing`; they expect the components recorded on the deploy event or, failing that, the project's configured collector components, and a document of any fidelity covers a component. The generated
platform-services document does not count: a deploy that uploaded only that document stays `missing`.

### Read endpoints

All require `sbom:view` (roles `user` and `manager`); downloads require `sbom:export` and platform service writes require `sbom:manage` (both `manager`).

| Method | Path | Description |
|--------|------|-------------|
| GET | `/sbom/search?q=<package>[&include_history=false&include_staging=false&limit=200]` | Projects whose SBOMs contain a package. `q`: `openssl`, `openssl < 3.0.15`, `lodash@4.17.21` (exact), a purl `pkg:npm/lodash@4.17.21` (qualifiers ignored) or a prefix `log4j*`. `limit` 1-1000; response has `items`, `total`, `truncated`. Production environments only unless `include_staging=true` (independent of `include_history`); hits carry `environment_kind`. `400` on an invalid query. |
| GET | `/sbom/coverage` | One row per live project with a GitHub repo: last deploy, last SBOM, `status` (`ok`, `missing`, `never`) for production, plus `staging_status`, `staging_last_deploy_at` and `staging_last_sbom_at` (null when the project has no staging deploys or SBOMs), and `fidelity` (`exact`, `rebuilt` or `approximated`): the least exact fidelity among the project's current production documents, `null` when it has none. Platform-services documents are not counted as SBOMs. `open_findings`: crypto-policy (POL09) findings that are open or overdue and not covered by an active exception. `policy_checked`: `true` when the project's last policy check ran without failing (`false` before the first run or after a failed check, so `open_findings: 0` is not a clean result). `policy_scope`: `deployed` when the project has current production SBOMs (the check read them and the repository), `repository` when the check could only read the GitHub repository, `null` when not checked. |
| GET | `/sbom/projects/{project_id}` | Current SBOM documents of a project, one per component and environment, production first, then staging (`environment_kind`). Each document carries `fidelity`: `exact` (action uploads), `rebuilt` (collector rebuilt the same Dockerfile at the deploy commit) or `approximated` (final-stage base image plus the component's lockfiles, without a build). |
| GET | `/sbom/projects/{project_id}/history[?limit=50]` | Previous documents, newest first (`limit` 1-200), same fields including `fidelity`. |
| GET | `/sbom/documents/{document_id}/components` | Paginated components. Filters: `search`, `type`, `license`, `page`, `page_size`. `404` if the document does not exist. |
| GET | `/sbom/documents/{document_id}/download[?format=cyclonedx\|spdx]` | One document as JSON (CycloneDX as received, or converted to SPDX 2.3). `404` / `502` (stored file unavailable). |
| GET | `/sbom/projects/{project_id}/download[?format=cyclonedx\|spdx]` | ZIP of the project's current production documents (staging excluded; download a staging document individually). `404` / `502`. |
| GET | `/sbom/projects/{project_id}/platform` | Manually declared platform services (managed databases, queues) of a project: `id`, `name`, `version`, `provider`, `notes`. `404` unknown project. |
| POST | `/sbom/projects/{project_id}/platform` | `sbom:manage`. Body `name` (required), `version`, `provider`, `notes`. `201`; `404` unknown project; `409` if the same name and provider already exist for the project. |
| PATCH | `/sbom/platform/{service_id}` | `sbom:manage`. Partial update. `404` / `409`. |
| DELETE | `/sbom/platform/{service_id}` | `sbom:manage`. `204`; `404`. |
| GET | `/sbom/projects/{project_id}/environments` | GitHub deployment environment names seen for the project's `github_repo` (matched case-insensitively), most recently seen first: `id`, `name`, `target` (`production`, `staging`, `ignored` or null = unmapped), `mode` (`action` or `collector`), `deploy_count`, `first_seen_at`, `last_seen_at`. Empty when the project has no repo; `404` unknown project. |
| PATCH | `/sbom/environments/{environment_id}` | `sbom:manage`. Body `{"target": "production" \| "staging" \| "ignored" \| null, "mode": "action" \| "collector"}`. Applies to future deployments only; stored events and documents are not rewritten. `400` invalid value; `404`. |
| GET | `/sbom/projects/{project_id}/collector-components` | What the central collector scans per component: `id`, `name`, `context`, `dockerfile`, `target`, `source` (`rebuild` builds the Dockerfile; `lockfiles` skips the build and scans the context's lockfiles, for frontends deployed without an image). `404` unknown project. |
| POST | `/sbom/projects/{project_id}/collector-components` | `sbom:manage`. Body `name` (`[a-z0-9][a-z0-9-]{0,63}`), `context` (default `.`), `dockerfile` (default `Dockerfile`), `target` (optional build stage), `source` (`rebuild` default, or `lockfiles`). Paths must be relative, without `..` segments, at most 255 characters. `201`; `400` invalid input; `404`; `409` duplicate name for the project. |
| PATCH | `/sbom/collector-components/{component_id}` | `sbom:manage`. Body as POST: `name` is required; omitted `context`, `dockerfile`, `target` and `source` are kept. `400` / `404` / `409`. |
| DELETE | `/sbom/collector-components/{component_id}` | `sbom:manage`. `204`; `404`. |
| GET | `/sbom/collector/jobs[?limit=10]` | Work list for the central collector, authenticated by a GitHub Actions OIDC bearer token (no session). Accepted only when the token's `repository_id` and `job_workflow_ref` equal `SBOM_COLLECTOR_REPOSITORY_ID` and `SBOM_COLLECTOR_WORKFLOW_REF`; both unset disables it. Returns collector-mode deploys from the last 2 days still `pending` or `missing`, oldest first (`limit` 1-50), as `event_id`, `repository`, `repository_id`, `commit_sha`, `environment` and `components` (`name`, `context`, `dockerfile`, `target`, `source`): only components without an SBOM and with fewer than 3 failed attempts. Components without a declared recipe default to `context` `.`, `dockerfile` `Dockerfile` and `source` `rebuild`. The collector repository's owner must also be in `SBOM_ALLOWED_OWNER_IDS`. `400` invalid limit; `401` missing/invalid token; `403` `not_collector`; `429`; `503`. |
| POST | `/sbom/collector/uploads` | An SBOM of a collector-rebuilt image, authenticated like `/sbom/collector/jobs`. Same gzip CycloneDX body and `X-Sbom-Image` / `X-Sbom-Digest` / `X-Sbom-Component` headers as `/sbom/ingest`, plus `X-Sbom-Deploy-Event` (the job's `event_id`) and `X-Sbom-Fidelity` (`rebuilt` or `approximated`). Repository, commit and environment come from the deploy event (never from the token), the document's `ref` is `deploy:<environment name>` and its expected components are the event's list (or the project's declared components). `201` (`200` on a duplicate) with `document_id`, `duplicate`, `project_ids`; `400` `invalid_event` / `invalid_fidelity` / `unexpected_component` / invalid body; `401`; `403` `not_collector` or `not_collector_event` (action-mode deploy); `404` `unknown_event` or repository without a live project; `409`; `413`; `429` (30/minute); `503`. |
| POST | `/sbom/collector/failures` | The collector reports a failed build. Body `{"event_id": uuid, "component": "api", "error": "..."}`. Increments the component's attempt counter (it leaves `/sbom/collector/jobs` after 3) and stores the last 2000 characters of `error` on the deploy event. `204`; `400` invalid body; `401`; `403` `not_collector` or `not_collector_event`; `404` unknown event; `429` (30/minute). |

Platform services are also returned by `/sbom/search` (same scope rules as image hits): hits have `source: "platform"` (image hits have `source: "image"`), `component: "platform"` and `version_known`. A service with no version matches every version constraint and has `version_known: false`.

### Crypto policy (POL09)

The daily `check_sbom_policy` job stores one finding per project, rule and subject. Findings come from the current production SBOMs, the GitHub dependency-graph SBOM and the repository files of every live project with a `github_repo`; a failed GitHub check resolves nothing and is recorded as `ok=false`. Rules:
`prohibited_library`, `openssl_1`, `unsupported_runtime`, `unsupported_base_system`. A finding's
`status` is its effective status, derived at read time: `upcoming` (end of support within 90
days), `open`, `overdue` (open and past `deadline_at`), `excepted` (an approved exception has not
expired yet; when it expires the finding is `open` or `overdue` again against its original
deadline) or `resolved`. Reads require `sbom:view`; requesting an exception requires
`sbom:manage`; approving or rejecting is admin only.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/sbom/policy/findings[?status=&rule=&source=&project_id=]` | Findings of live projects: `id`, `project_id`, `project_name`, `rule`, `subject`, `detected_version`, `locations`, `source` (`deployed` or `repository`), `status`, `first_detected_at`, `deadline_at`, `days_left` (whole UTC days to the deadline, negative when overdue, `null` when resolved) and `exception_id` (the active exception, if any). Resolved findings only with `status=resolved`. Overdue first, then by `deadline_at`. `400` invalid `status`. |
| GET | `/sbom/policy/status` | `last_run_at` (latest check of any live project, `null` before the first run) and `failed`: live projects whose last check failed, each `project_id`, `project_name`, `last_run_at`, `ok`, `error`, `undetermined` (`[{subject, looked_at}]`). `not_checked`: live projects the check has never covered, each `project_id`, `project_name`, `reason` (`no_repository`: no GitHub repository linked yet; `not_run`: linked but not checked yet). |
| GET | `/sbom/projects/{project_id}/policy` | `{findings, exceptions, status}`: every finding of the project (resolved last), its exceptions newest first and its last run status (`null` if never checked). `404` unknown project. |
| GET | `/sbom/policy/exceptions[?active=true\|false]` | Exceptions newest first: `id`, `project_id`, `project_name`, `rule`, `subject`, `reason`, `compensating_measures`, `requested_by_id`, `requested_by_name`, `requested_at`, `status` (`pending`, `approved`, `rejected`), `decided_by_id`, `decided_by_name`, `decided_at`, `decision_note`, `expires_at`, `active` (approved and not expired). `active=true` keeps active ones, `active=false` the rest. |
| POST | `/sbom/projects/{project_id}/policy/exceptions` | `sbom:manage`. Body `rule`, `subject`, `reason` and `compensating_measures` (both at least 10 characters). `201` with the exception (`pending`); `400` invalid body; `404` no unresolved finding with that rule and subject; `409` a pending or active exception already exists. |
| POST | `/sbom/policy/exceptions/{exception_id}/approve` | Admin. Body `{"note": str \| null, "expires_at": datetime}`; `expires_at` is required, in the future and at most 183 days ahead. `200` with the exception; `400`; `404`; `409` not pending. |
| POST | `/sbom/policy/exceptions/{exception_id}/reject` | Admin. Body `{"note": str \| null}`. `200`; `404`; `409` not pending. |
| GET | `/sbom/policy/catalog` | The POL09 catalog: `prohibited` (`id`, `ecosystem`, `name` as spelled, `replacement`, `reason`, `origin` `seed`/`candidate`/`manual`, `added_at`, `added_by_name`), `windows` (`component`, `line`, `end_of_support` or `null` while supported, `source` `seed`/`endoflife.date`/`manual`, `in_use`: an unresolved runtime or base-system finding of a live project cites the line), `window_components` (one per tracked component, alphabetical: `component`, `refreshed_at` of its latest endoflife.date refresh or `null`, `stale` when never refreshed or older than 7 days), `windows_refreshed_at` (the oldest component refresh, `null` if any component was never refreshed) and `windows_stale` (any component stale). Windows are ordered by component, then numerically by line. |
| GET | `/sbom/policy/candidates[?status=pending\|approved\|dismissed\|all]` | Prohibited-library candidates, default `pending`: `id`, `ecosystem`, `name`, `signals`, `evidence`, `projects`, `status`, `first_seen_at`, `decided_at`, `decided_by_name`, `note`. `400` invalid `status`. |
| GET | `/sbom/policy/catalog/history[?limit=50&offset=0&kind=&origin=&q=]` | Catalog change log newest first, paginated: `{items, total}`; each item `at`, `actor_name` (`null` = the system), `origin` (`people` or `refresh`, the automatic daily refresh), `action`, `subject`, `detail`. `limit` 1–200 (default 50). `kind`: `libraries` (library_added/removed), `candidates` (candidate_dismissed) or `windows` (window_added/changed/manual). `origin`: `people` or `refresh`. `q`: case-insensitive substring of `subject` (max 100 characters). `400` invalid filter. |
| POST | `/sbom/policy/candidates/{id}/approve` | Admin. Body `{"replacement": str, "note": str \| null}`. Adds the library (name stored normalized, origin `candidate`) unless an active one with the same normalized name exists; returns `{already_prohibited}`. `404`; `409` not pending. |
| POST | `/sbom/policy/candidates/{id}/dismiss` | Admin. Body `{"note": str}` (required). `200`; `404`; `409` not pending. |
| POST | `/sbom/policy/catalog/prohibited` | Admin. Body `{"ecosystem": "npm" \| "pypi", "name", "replacement", "reason"}`. `201` with `{id}`; `409` already prohibited (compared on the normalized name). |
| DELETE | `/sbom/policy/catalog/prohibited/{id}` | Admin. Body `{"reason": str}`. Soft delete (`204`); `404` unknown or already removed. |
| PUT | `/sbom/policy/catalog/windows/{component}/{line}` | Admin. Body `{"end_of_support": date \| null, "reason": str}`. Upserts a `manual` window that the daily refresh never overwrites. `400` component not tracked (`node`, `python`, `debian`, `ubuntu`, `alpine`) or `line` not exactly a release line of the component (`24`, `3.12`, `13`, `24.04`, `3.23`; at most 20 characters). |

Notifications: entering an exception is recorded but not announced; its expiry is announced like
any other change (overdue findings also to the leadership channel).

---

## ISO Docs: Asset Inventory

Device inventory widget over two managed registries (`asset-inventory-equipments`, `asset-inventory-movements`). Those registries are written only through these endpoints: the generic registry row, import, copy-year, attachment and registry-type writes, moving or deleting their nodes (or any ancestor of them) and creating a second node for either type or for the widget all answer `409` with `This registry is managed from the Asset Inventory - Devices page`. Reads and exports keep working.

Base path `/api/iso-docs/asset-inventory`. Reads need ISO docs edit permission or read access to the widget node; writes need `iso_docs:edit`.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/devices` | Every device with `holder`, `status` (`Active`, `Stored`, `Retired`, `Sold`, `Returned`), dates, owner and documents: `delivery_file` / `return_file` (`{id, filename, url}`) for uploads, `delivery_doc` / `return_doc` for links typed before uploads existed. Rows that fail validation are skipped and logged. `403` / `404` widget or registry not found. |
| GET | `/devices/{row_id}/history` | Movements of the device (matched by serial), oldest first: `date`, `from_user`, `to_user`, `status` (`Assigned`, `Transferred`, `Stored`, `Retired`, `Sold`, `Returned`), `file` (the uploaded document) and `document` (a link typed before uploads existed). `403` / `404`. |
| GET | `/people` | `iso_docs:edit`. Sorted display names of active users (first + last name, else name, else email): the values `holder` and `to_user` accept. |
| POST | `/devices` | Body `equipment_name`, `serial_number`, `asset_owner`, `date` (required), `description`, `model`, `holder`. Creates the device (`Active` with a holder, else `Stored`) and its first movement; the response's `movement_id` is that movement, for the document upload. Serials are trimmed and upper-cased. `201`; `400` unknown or inactive holder; `409` serial already registered. |
| POST | `/devices/{row_id}/transfer` | Body `destination` (`person`, `storage`, `retired`, `sold`, `returned`), `to_user` (only and required for `person`), `date`. Updates the device and appends a movement atomically; `movement_id` in the response is the new movement. A new holder or an end of life clears the device's previous delivery or return document (the movement keeps it). `400` unknown user; `404`; `409` device already gone, same holder, already stored, or date before the latest movement. |
| POST | `/movements/{movement_id}/document` | Multipart `file`, same types and 200 MB limit as registry attachments. Stores the movement's document, replacing any earlier file or typed link. On the device's latest `Assigned`/`Transferred` movement it also becomes the device's delivery document, on a `Retired`/`Sold`/`Returned` one its return document. Files are served like every other registry attachment. `400` type or size; `404` movement not found. |
| PATCH | `/devices/{row_id}` | Partial update of `equipment_name`, `description`, `model`, `asset_owner`, `serial_number` (other fields rejected with `400`). A serial change is carried over to the device's movements. `404`; `409` serial already registered. |

---

## Internal API (service credentials)

Read-only endpoints for machine callers (the Cerebro agent platform) under `/api/internal`.
They do not accept user sessions: every request needs a service credential.

Base URL: `https://internal.hub.vizzuality.com`. It is served by an internal load balancer
reachable only from Cerebro's network (its security group in the VPC); the public
`https://hub.vizzuality.com/api/internal/*` always answers 404.

```http
Authorization: Bearer <service credential>
```

| Scope | Routes |
|-------|--------|
| `internal:projects:read` | `GET /projects`, `GET /projects/{id}`, `GET /projects/{id}/sbom` |
| `internal:github_token:read` | `GET /projects/{id}/github-token?reason=...` |

- `GET /api/internal/projects?slack_channel_id=`: live projects with a GitHub repo, ordered by name. Each item has the shape of `GET /api/internal/projects/{id}`. The optional `slack_channel_id` (1-50 characters) keeps only the projects of that Slack channel. A value out of bounds returns `400`. With no match, the answer is an empty list.
- `GET /api/internal/projects/{id}`: summary plus `jira_project_key`, `slack_channel_id`, `project_manager` (`name`, `slack_user_id`) and `github_token` (`configured`, `expires_at`). No budgets, costs, rates or emails. `github_token.configured` reflects only the per-project token; the Cerebro GitHub App path is resolved at request time by the token endpoint.
- `GET /api/internal/projects/{id}/sbom?component=&page=1&page_size=100`: current SBOM documents with one page of components (`page_size` 1-500) and platform services. Same data as the MCP `sbom_get_project` tool, without the `url`.
- `GET /api/internal/projects/{id}/github-token?reason=...`: returns `{token, expires_at, source}` with `Cache-Control: no-store`. `reason` (1-500 characters) is mandatory and recorded, together with the caller, client IP and token source, in the access log. Rate limit 30/minute; the other routes 60/minute.
  - Resolution order: (1) when the Cerebro GitHub App is installed on the project's `github_repo`, a fresh installation token narrowed to that one repo (Contents, Pull requests and Actions write; Metadata and Dependabot alerts read), `source: "app"`, `expires_at` an ISO datetime about 1 h ahead; (2) else the per-project token, `source: "project_token"`, `expires_at` its stored date or `null`; (3) else 404 `token_not_configured`.
  - A GitHub error while minting falls back to the per-project token; without one the answer is 502 `github_unavailable` (audited as `failed`).

| Status | `detail` | Meaning |
|--------|----------|---------|
| 400 | `invalid_reason` / validation error | Missing or oversized `reason`, bad query parameter |
| 401 | `invalid_service_credential` | Missing, unknown or revoked credential |
| 403 | `missing_scope` | Credential lacks the route's scope |
| 404 | `project_not_found` / `token_not_configured` | Unknown project, or no token stored |
| 410 | `token_expired` | Stored per-project token is past its expiry date (audited, token not returned) |
| 502 | `github_unavailable` | GitHub failed while minting the App token and no per-project token exists (audited) |
| 429 | | Rate limit exceeded |

## Rate Limiting

Rate limiting is active on all endpoints using slowapi:
- Most endpoints: 100 requests/minute
- Config update: 10 requests/minute
- Collectors: 10 requests/minute

**Response when rate limited:**
```json
{
  "detail": "Rate limit exceeded"
}
```
Status code: `429 Too Many Requests`

---

## Versioning

The API is currently at version 1.0.0. Future versions may include breaking changes under new path prefixes (e.g., `/api/v2`).
