"""Remove the Cerebro read role from the hub database.

Cerebro reads the hub through /api/internal with a service credential, so the
direct database role of migration 104 is no longer wanted. Its access to this
database is revoked and the role is dropped.

Revision ID: 120_drop_cerebro_role
Revises: 119_sbom_candidate_channel
"""

from collections.abc import Sequence

from alembic import op

revision: str = "120_drop_cerebro_role"
down_revision: str | None = "119_sbom_candidate_channel"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLE = "cerebro"

_IF_ROLE = f"IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}') THEN"


def upgrade() -> None:
    op.execute(
        f"""
        DO $$
        BEGIN
            {_IF_ROLE}
                REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {ROLE};
                REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {ROLE};
                REVOKE ALL ON SCHEMA public FROM {ROLE};
                EXECUTE format(
                    'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public '
                    'REVOKE ALL ON TABLES FROM {ROLE}',
                    current_user
                );
                EXECUTE format(
                    'ALTER DEFAULT PRIVILEGES FOR ROLE %I REVOKE ALL ON TABLES FROM {ROLE}',
                    current_user
                );
            END IF;
        END $$
        """
    )
    # The role is cluster-wide: it may own objects in another database of the
    # instance, or belong to a user this one cannot administer. Then it stays,
    # without any access to the hub, and the notice says why.
    op.execute(
        f"""
        DO $$
        BEGIN
            {_IF_ROLE}
                BEGIN
                    DROP ROLE {ROLE};
                EXCEPTION
                    WHEN dependent_objects_still_exist OR insufficient_privilege THEN
                        RAISE NOTICE 'role {ROLE} not dropped: %', SQLERRM;
                END;
            END IF;
        END $$
        """
    )


def downgrade() -> None:
    # Not restored on purpose: recreating the role would reopen direct reads
    # of the hub database. Migration 104 holds the grants if they are needed.
    pass
