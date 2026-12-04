"""Accrual command handler — executes approved accrual writes.

Each command runs in a SAVEPOINT: a failure (e.g. a frozen cell) leaves nothing
half-written, and the command is marked failed with the reason.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.project import ProjectDB
from app.modules.accrual.public import (
    AccrualLineDB,
    CellError,
    apply_line_update,
    bulk_set_cells_by_line,
    link_project,
    redistribute_for_line,
    unlink_project,
)

logger = structlog.get_logger()


async def _line(session: AsyncSession, target: str | None) -> AccrualLineDB:
    try:
        line_id = UUID(str(target))
    except ValueError as exc:
        raise ValueError(f"Invalid line id: {target!r}") from exc
    line = await session.get(AccrualLineDB, line_id)
    if line is None:
        raise ValueError(f"Accrual line {line_id} not found")
    return line


async def _project(session: AsyncSession, payload: dict) -> ProjectDB:
    project = await session.get(ProjectDB, UUID(payload["project_id"]))
    if project is None:
        raise ValueError(f"Project {payload['project_id']} not found")
    return project


async def _move_line(line: AccrualLineDB, payload: dict, session: AsyncSession) -> dict:
    fields = {
        "window_start": date.fromisoformat(payload["window_start"]),
        "window_end": date.fromisoformat(payload["window_end"]),
    }
    await apply_line_update(session, line_id=line.id, fields=fields)
    return {"window_start": payload["window_start"], "window_end": payload["window_end"]}


async def _set_cells(line: AccrualLineDB, payload: dict, session: AsyncSession) -> dict:
    updates = []
    for month, amount in payload["cells"].items():
        year, mon = (int(part) for part in month.split("-"))
        updates.append({"line_id": line.id, "year": year, "month": mon, "amount": Decimal(amount)})
    await bulk_set_cells_by_line(session, updates=updates)
    return {"months_set": len(updates)}


async def _redistribute_line(line: AccrualLineDB, payload: dict, session: AsyncSession) -> dict:
    written = await redistribute_for_line(session, line_id=line.id, force=bool(payload["force"]))
    return {"cells_written": written}


async def _update_line(line: AccrualLineDB, payload: dict, session: AsyncSession) -> dict:
    fields = {
        key: (Decimal(payload[key]) if key != "name" else payload[key])
        for key in ("name", "value_eur", "value_orig")
        if key in payload
    }
    rate_kwargs = {}
    if "rate" in payload:
        rate_kwargs["rate"] = Decimal(payload["rate"]) if payload["rate"] is not None else None
    updated = await apply_line_update(session, line_id=line.id, fields=fields, **rate_kwargs)
    return {"value_eur": str(updated.value_eur), "updated_fields": sorted(payload)}


async def _link_project(line: AccrualLineDB, payload: dict, session: AsyncSession) -> dict:
    project = await _project(session, payload)
    await link_project(session, line_id=line.id, project_id=project.id)
    return {"project_id": str(project.id)}


async def _unlink_project(line: AccrualLineDB, payload: dict, session: AsyncSession) -> dict:
    project = await _project(session, payload)
    if not await unlink_project(session, line_id=line.id, project_id=project.id):
        raise ValueError(f"Project '{project.name}' is not linked to this line")
    return {"project_id": str(project.id)}


_ACTIONS = {
    "move_line": _move_line,
    "set_cells": _set_cells,
    "redistribute_line": _redistribute_line,
    "update_line": _update_line,
    "link_project": _link_project,
    "unlink_project": _unlink_project,
}


async def execute(
    action: str,
    target: str | None,
    payload: dict,
    user_id: UUID,
    session: AsyncSession,
) -> dict:
    """Dispatch an accrual write action against the line in ``target``."""
    handler = _ACTIONS.get(action)
    if handler is None:
        raise ValueError(f"Unknown accrual action: '{action}'")
    line = await _line(session, target)
    try:
        async with session.begin_nested():
            result = await handler(line, payload, session)
    except CellError as exc:
        raise ValueError(str(exc)) from exc
    logger.info(
        "mcp_accrual_line_changed",
        action=action,
        actor_id=str(user_id),
        line_id=str(line.id),
    )
    return {"line_id": str(line.id), "action": action, **result}
