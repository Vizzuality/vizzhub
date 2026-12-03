"""Role-to-permission mapping. Roles are defined in code; assignment is runtime."""

from app.core.permissions.actions import Action

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "user": {
        Action.SCORECARD_VIEW,
        Action.SCORECARD_EDIT_METRICS,
        Action.TRACKER_VIEW,
        Action.TRACKER_MANAGE_OWN_REPORTS,
        Action.PROJECTS_VIEW,
        Action.EVENTS_VIEW,
        Action.DEVSTACK_VIEW,
        Action.CAPACITY_VIEW,
        Action.CAPACITY_MANAGE,
        Action.ACCRUAL_VIEW,
        Action.PORTFOLIO_VIEW,
        Action.SBOM_VIEW,
    },
    "manager": {
        Action.PROJECTS_VIEW,
        Action.PROJECTS_EDIT,
        Action.TRACKER_VIEW,
        Action.TRACKER_MANAGE,
        Action.TRACKER_MANAGE_ALL_REPORTS,
        Action.TRACKER_MANAGE_OWN_REPORTS,
        Action.EVENTS_VIEW,
        Action.CAPACITY_VIEW,
        Action.CAPACITY_MANAGE,
        Action.ACCRUAL_VIEW,
        Action.ACCRUAL_MANAGE,
        Action.PORTFOLIO_VIEW,
        Action.SBOM_VIEW,
        Action.SBOM_EXPORT,
        Action.SBOM_MANAGE,
    },
    "playbook_editor": {
        Action.PLAYBOOK_EDIT,
    },
    "iso_docs_editor": {
        Action.ISO_DOCS_EDIT,
    },
    "events_manager": {
        Action.EVENTS_VIEW,
        Action.EVENTS_MANAGE,
    },
    "devstack_manager": {
        Action.DEVSTACK_VIEW,
        Action.DEVSTACK_MANAGE,
    },
    "portfolio_manager": {
        Action.PORTFOLIO_VIEW,
        Action.PORTFOLIO_MANAGE,
        Action.PROJECTS_VIEW,
        Action.PROJECTS_MANAGE,
    },
    "admin": {
        Action.ALL,
    },
}
