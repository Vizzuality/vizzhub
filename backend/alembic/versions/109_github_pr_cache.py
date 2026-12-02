"""Cache per-PR GitHub size and review data.

Merged PRs do not change, but every capture re-fetched the size and reviews of
every PR since the project started, exhausting the shared GitHub API quota.

Revision ID: 109_github_pr_cache
Revises: 108_global_metrics_more_inds
"""

from collections.abc import Sequence

from alembic import op

revision: str = "109_github_pr_cache"
down_revision: str | None = "108_global_metrics_more_inds"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS github_pr_cache (
            repo VARCHAR(255) NOT NULL,
            number INTEGER NOT NULL,
            size INTEGER,
            reviewed BOOLEAN NOT NULL,
            first_review_hours DOUBLE PRECISION,
            merged_at TIMESTAMPTZ NOT NULL,
            fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (repo, number)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS github_pr_cache")
