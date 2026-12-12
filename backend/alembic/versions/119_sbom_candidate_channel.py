"""Let the prohibited-library candidate alert post to a channel picked in the alert admin.

Revision ID: 119_sbom_candidate_channel
Revises: 118_sbom_policy_catalog
"""

from collections.abc import Sequence

from alembic import op

revision: str = "119_sbom_candidate_channel"
down_revision: str | None = "118_sbom_policy_catalog"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ALERT_NAME = "sbom_policy_candidate"
DESCRIPTION = (
    "Notifies a Slack channel (leadership by default) when the daily refresh finds "
    "a new prohibited-library candidate."
)
OLD_DESCRIPTION = (
    "Notifies leadership when the daily refresh finds a new prohibited-library candidate."
)


def upgrade() -> None:
    # The alert never DMs a user; the channel key makes the admin show a channel picker.
    # An empty channel keeps the leadership channel.
    op.execute(
        f"""
        UPDATE alert_definitions
        SET config_json = (COALESCE(config_json, '{{}}'::jsonb) - 'recipient_slack_user_id')
            || jsonb_build_object(
                'recipient_slack_channel_id',
                COALESCE(config_json->>'recipient_slack_channel_id', '')
            ),
            description = '{DESCRIPTION}'
        WHERE name = '{ALERT_NAME}'
        """
    )


def downgrade() -> None:
    op.execute(
        f"""
        UPDATE alert_definitions
        SET config_json = '{{"recipient_slack_user_id": ""}}'::jsonb,
            description = '{OLD_DESCRIPTION}'
        WHERE name = '{ALERT_NAME}'
        """
    )
