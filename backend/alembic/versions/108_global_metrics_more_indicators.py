"""Average the remaining scorecard indicators in global_metrics.

The ISO KPI dashboard lists every scorecard indicator, but cost variance,
post-contract tasks, PR size, review turnaround and PRs without review were
never averaged, so their rows stayed empty.

Revision ID: 108_global_metrics_more_inds
Revises: 107_drop_client_is_active
"""

from collections.abc import Sequence

from alembic import op

revision: str = "108_global_metrics_more_inds"
down_revision: str | None = "107_drop_client_is_active"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FIELDS = (
    "cost_variance_pct",
    "post_contract_tasks",
    "pr_size_median",
    "review_turnaround_hours",
    "prs_without_review",
)


def upgrade() -> None:
    for field in FIELDS:
        op.execute(f"ALTER TABLE global_metrics ADD COLUMN IF NOT EXISTS {field} DOUBLE PRECISION")
        op.execute(f"ALTER TABLE global_metrics ADD COLUMN IF NOT EXISTS {field}_count INTEGER")


def downgrade() -> None:
    for field in FIELDS:
        op.execute(f"ALTER TABLE global_metrics DROP COLUMN IF EXISTS {field}_count")
        op.execute(f"ALTER TABLE global_metrics DROP COLUMN IF EXISTS {field}")
