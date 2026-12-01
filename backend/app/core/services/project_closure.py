"""Project closure document: ISO 9001 §8.6 evidence that a finished project was released.

The document is generated on demand from the project and its invoices, already
signed by the CEO on the closure date. It only exists for projects closed on or
after the day the audit asked for it.
"""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.exceptions import ProjectNotFoundError
from app.core.models.client import ClientDB
from app.core.models.project import ProjectDB, ProjectStatus
from app.core.models.user import UserDB
from app.core.sql_helpers import user_display_name_expr
from app.modules.tracker.models.invoice import InvoiceDB

CLOSURE_DOCUMENTS_FROM = date(2026, 5, 7)
SIGNER_NAME = "David González de la Cámara"
SIGNER_ROLE = "Chief Executive Officer (CEO)"


class ClosureDocumentUnavailableError(Exception):
    """The project is not finished, or was closed before closure documents existed."""


@dataclass(frozen=True, slots=True)
class ClosureInvoice:
    code: str | None
    milestone: str
    date: date
    amount: float


@dataclass(frozen=True, slots=True)
class ClosureDocument:
    project_name: str
    project_code: str | None
    client_name: str | None
    project_manager_name: str | None
    start_date: date | None
    end_date: date | None
    closure_date: date
    currency: str
    invoices: list[ClosureInvoice]
    final_invoice_date: date | None
    signed_by: str = SIGNER_NAME
    signer_role: str = SIGNER_ROLE


async def build_closure_document(db: AsyncSession, project_id: UUID) -> ClosureDocument:
    pm = aliased(UserDB)
    row = (
        await db.execute(
            select(ProjectDB, ClientDB.name, user_display_name_expr(pm))
            .outerjoin(ClientDB, ClientDB.id == ProjectDB.client_id)
            .outerjoin(pm, pm.id == ProjectDB.project_manager_id)
            .where(ProjectDB.id == project_id)
        )
    ).one_or_none()
    if row is None:
        raise ProjectNotFoundError(str(project_id))
    project, client_name, pm_name = row

    closure_date = project.finished_at or project.end_date
    if (
        project.status != ProjectStatus.FINISHED
        or closure_date is None
        or closure_date < CLOSURE_DOCUMENTS_FROM
    ):
        raise ClosureDocumentUnavailableError(str(project_id))

    invoices = [
        ClosureInvoice(
            code=inv.code or None,
            milestone=inv.milestone,
            date=inv.invoiced_on or inv.due_date,
            amount=float(inv.amount),
        )
        for inv in (
            await db.execute(
                select(InvoiceDB)
                .where(InvoiceDB.project_id == project_id)
                .order_by(InvoiceDB.due_date)
            )
        ).scalars()
    ]
    return ClosureDocument(
        project_name=project.name,
        project_code=project.code.strip() if project.code else None,
        client_name=client_name,
        project_manager_name=pm_name if project.project_manager_id else None,
        start_date=project.start_date,
        end_date=project.end_date,
        closure_date=closure_date,
        currency=project.currency,
        invoices=invoices,
        final_invoice_date=max((i.date for i in invoices), default=None),
    )
