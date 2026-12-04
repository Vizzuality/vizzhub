"""Permission action constants for RBAC."""


class Action:
    """Permission string constants. Format: 'module:action'."""

    SCORECARD_VIEW = "scorecard:view"
    SCORECARD_EDIT_METRICS = "scorecard:edit_metrics"
    SCORECARD_CAPTURE = "scorecard:capture"
    SCORECARD_MANAGE = "scorecard:manage"

    TRACKER_VIEW = "tracker:view"
    TRACKER_MANAGE_OWN_REPORTS = "tracker:manage_own_reports"
    TRACKER_MANAGE_ALL_REPORTS = "tracker:manage_all_reports"
    TRACKER_MANAGE = "tracker:manage"

    ISO_VIEW = "iso:view"
    ISO_MANAGE = "iso:manage"

    PROJECTS_VIEW = "projects:view"
    PROJECTS_EDIT = "projects:edit"
    PROJECTS_MANAGE = "projects:manage"  # edit + create
    PROJECTS_MANAGE_SECRETS = "projects:manage_secrets"  # no role; admin via "*"

    PLAYBOOK_EDIT = "playbook:edit"

    ISO_DOCS_EDIT = "iso_docs:edit"

    EVENTS_VIEW = "events:view"
    EVENTS_MANAGE = "events:manage"

    PORTFOLIO_VIEW = "portfolio:view"
    PORTFOLIO_MANAGE = "portfolio:manage"

    DEVSTACK_VIEW = "devstack:view"
    DEVSTACK_MANAGE = "devstack:manage"

    SBOM_VIEW = "sbom:view"
    SBOM_EXPORT = "sbom:export"
    SBOM_MANAGE = "sbom:manage"

    CAPACITY_VIEW = "capacity:view"
    CAPACITY_MANAGE = "capacity:manage"

    ACCRUAL_VIEW = "accrual:view"
    ACCRUAL_MANAGE = "accrual:manage"
    ACCRUAL_PERIOD_MANAGE = "accrual:period_manage"

    ADMIN_JOBS = "admin:jobs"
    ADMIN_INTEGRATIONS = "admin:integrations"

    ALL = "*"
