"""Per-project GitHub token and its access log.

Revision ID: 116_project_github_tokens
Revises: 115_service_credentials
"""

from collections.abc import Sequence

from alembic import op

revision: str = "116_project_github_tokens"
down_revision: str | None = "115_service_credentials"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS project_github_tokens (
            project_id UUID PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
            token_encrypted TEXT NOT NULL,
            last4 VARCHAR(4) NOT NULL,
            expires_at DATE,
            created_by UUID REFERENCES users(id) ON DELETE SET NULL,
            updated_by UUID REFERENCES users(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS github_token_access_log (
            id BIGSERIAL PRIMARY KEY,
            project_id UUID REFERENCES projects(id) ON DELETE SET NULL,
            caller VARCHAR(64) NOT NULL,
            reason VARCHAR(500) NOT NULL,
            outcome VARCHAR(20) NOT NULL,
            source VARCHAR(20) NOT NULL DEFAULT 'project_token',
            ip VARCHAR(64),
            accessed_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_github_token_access_log_project_accessed
        ON github_token_access_log (project_id, accessed_at DESC)
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS github_token_access_log")
    op.execute("DROP TABLE IF EXISTS project_github_tokens")
