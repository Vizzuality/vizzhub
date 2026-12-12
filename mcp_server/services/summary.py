"""Human-readable summary generation for command queue entries.

Called at enqueue time to produce descriptions like
"Create page **Data Retention Policy** in Policies" instead of raw IDs.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.program import ProgramDB
from app.core.models.project import ProjectDB
from app.core.models.user import UserDB
from app.core.services.content_version_service import ContentVersionService
from app.core.sql_helpers import user_display_name_expr
from app.modules.accrual.public import AccrualCellDB, AccrualLineDB, get_current_period
from app.modules.iso_docs.models.node import IsoDocNodeDB
from app.modules.iso_docs.models.page_version import IsoDocVersionDB
from app.modules.playbook.models.node import PlaybookNodeDB
from app.modules.playbook.models.page_version import PlaybookPageVersionDB
from app.modules.sbom.public import SbomPolicyCandidateDB, SbomPolicyProhibitedLibraryDB
from mcp_server.handlers._shared import get_node_title

_iso_versions = ContentVersionService(
    model_class=IsoDocVersionDB,
    entity_fk_field="node_id",
)

_playbook_versions = ContentVersionService(
    model_class=PlaybookPageVersionDB,
    entity_fk_field="node_id",
)

# A summary line starting with this is surfaced as a warning in the write tool's reply.
WARNING_PREFIX = "⚠ "

Generator = Callable[
    [AsyncSession, str | None, dict],
    Awaitable[str],
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _field_list(fields: list[str], max_shown: int = 3) -> str:
    if len(fields) <= max_shown:
        return ", ".join(fields)
    shown = ", ".join(fields[:max_shown])
    return f"{shown} +{len(fields) - max_shown} more"


def _key_value_preview(data: dict, max_shown: int = 3) -> str:
    items = list(data.items())[:max_shown]
    parts = [f"{k}={v}" for k, v in items]
    preview = ", ".join(parts)
    if len(data) > max_shown:
        preview += f" +{len(data) - max_shown} more"
    return preview


# ---------------------------------------------------------------------------
# ISO Docs generators
# ---------------------------------------------------------------------------

async def _iso_create_page(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    title = payload.get("title", "untitled")
    parent_title = "root"
    if target:
        parent_title = await get_node_title(session, IsoDocNodeDB, target)
    return f"Create page **{title}** in {parent_title}"


async def _iso_update_page_content(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    node_title = target or "unknown"
    current_version = 0
    if target:
        result = await session.execute(
            select(IsoDocNodeDB).where(IsoDocNodeDB.slug == target)
        )
        node = result.scalar_one_or_none()
        if node:
            node_title = node.title
            latest = await _iso_versions.get_latest(session, node.id)
            if latest:
                current_version = latest.version
    next_version = current_version + 1
    return f"Update content of **{node_title}** (v{current_version} \u2192 v{next_version})"


async def _iso_patch_page_content(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    node_title = target or "unknown"
    current_version = 0
    if target:
        result = await session.execute(
            select(IsoDocNodeDB).where(IsoDocNodeDB.slug == target)
        )
        node = result.scalar_one_or_none()
        if node:
            node_title = node.title
            latest = await _iso_versions.get_latest(session, node.id)
            if latest:
                current_version = latest.version
    next_version = current_version + 1
    ops = payload.get("operations", [])
    descriptions: list[str] = []
    for op in ops:
        desc = op.get("description")
        if not desc:
            search = op.get("search", "")
            desc = f"replace '{search[:30]}...'" if len(search) > 30 else f"replace '{search}'"
        descriptions.append(desc)
    ops_summary = _field_list(descriptions)
    return (
        f"Patch **{node_title}** (v{current_version} → v{next_version}): "
        f"{ops_summary}"
    )


async def _iso_update_metadata(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    node_title = target or "unknown"
    if target:
        node_title = await get_node_title(session, IsoDocNodeDB, target)
    allowed_fields = {
        "code", "standard", "clauses", "classification", "status",
        "document_date", "original_filename", "guidance", "changelog",
    }
    fields = [k for k in payload if k in allowed_fields]
    if not fields:
        return f"Update metadata of **{node_title}**"
    return f"Update metadata of **{node_title}**: {_field_list(fields)}"


async def _iso_update_node(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    node_title = target or "unknown"
    if target:
        node_title = await get_node_title(session, IsoDocNodeDB, target)

    parts: list[str] = []
    if "title" in payload:
        parts.append(f"Rename **{node_title}** \u2192 **{payload['title']}**")
    if "parent_slug" in payload:
        parent_slug = payload["parent_slug"]
        parent_name = await get_node_title(session, IsoDocNodeDB, parent_slug)
        move_target = payload.get("title", node_title)
        parts.append(f"Move **{move_target}** to {parent_name}")

    if not parts:
        return f"Update **{node_title}**"
    return "; ".join(parts)


async def _iso_delete_node(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    node_title = target or "unknown"
    if target:
        node_title = await get_node_title(session, IsoDocNodeDB, target)
    return f"Delete **{node_title}**"


async def _iso_create_registry_row(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    registry_name = target or "unknown"
    if target:
        registry_name = await get_node_title(session, IsoDocNodeDB, target)
    data = payload.get("data", {})
    if data:
        return f"Create row in **{registry_name}**: {_key_value_preview(data)}"
    return f"Create row in **{registry_name}**"


async def _iso_update_registry_row(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    registry_name = target or "unknown"
    if target:
        registry_name = await get_node_title(session, IsoDocNodeDB, target)
    data = payload.get("data", {})
    if data:
        fields = list(data.keys())
        return f"Update row in **{registry_name}**: {_field_list(fields)}"
    return f"Update row in **{registry_name}**"


async def _iso_delete_registry_row(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    registry_name = target or "unknown"
    if target:
        registry_name = await get_node_title(session, IsoDocNodeDB, target)
    return f"Delete row from **{registry_name}**"


# ---------------------------------------------------------------------------
# Playbook generators
# ---------------------------------------------------------------------------

async def _playbook_create_article(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    title = payload.get("title", "untitled")
    parent_title = "root"
    if target:
        parent_title = await get_node_title(session, PlaybookNodeDB, target)
    return f"Create article **{title}** in {parent_title}"


async def _playbook_update_article_content(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    node_title = target or "unknown"
    current_version = 0
    if target:
        result = await session.execute(
            select(PlaybookNodeDB).where(PlaybookNodeDB.slug == target)
        )
        node = result.scalar_one_or_none()
        if node:
            node_title = node.title
            latest = await _playbook_versions.get_latest(session, node.id)
            if latest:
                current_version = latest.version
    next_version = current_version + 1
    return f"Update content of **{node_title}** (v{current_version} \u2192 v{next_version})"


async def _playbook_update_node(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    node_title = target or "unknown"
    if target:
        node_title = await get_node_title(session, PlaybookNodeDB, target)

    parts: list[str] = []
    if "title" in payload:
        parts.append(f"Rename **{node_title}** \u2192 **{payload['title']}**")
    if "parent_slug" in payload:
        parent_slug = payload["parent_slug"]
        parent_name = await get_node_title(session, PlaybookNodeDB, parent_slug)
        move_target = payload.get("title", node_title)
        parts.append(f"Move **{move_target}** to {parent_name}")

    if not parts:
        return f"Update **{node_title}**"
    return "; ".join(parts)


async def _playbook_delete_node(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    node_title = target or "unknown"
    if target:
        node_title = await get_node_title(session, PlaybookNodeDB, target)
    return f"Delete **{node_title}**"


# ---------------------------------------------------------------------------
# Portfolio generators
# ---------------------------------------------------------------------------

async def _portfolio_program_name(session: AsyncSession, target: str | None) -> str:
    if not target:
        return "unknown"
    try:
        program_id = UUID(target)
    except ValueError:
        return target
    result = await session.execute(select(ProgramDB).where(ProgramDB.id == program_id))
    program = result.scalar_one_or_none()
    return program.name if program else target


async def _portfolio_create_program(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    name = payload.get("name", "untitled")
    duplicate = (
        await session.execute(
            select(ProgramDB).where(func.lower(ProgramDB.name) == str(name).lower())
        )
    ).scalar_one_or_none()
    if duplicate:
        return f"Create program **{name}** (WARNING: name already exists — will fail)"
    return f"Create program **{name}**"


async def _portfolio_rename_program(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    old_name = await _portfolio_program_name(session, target)
    return f"Rename program **{old_name}** → **{payload.get('name', 'untitled')}**"


async def _portfolio_update_profile(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    program_name = await _portfolio_program_name(session, target)
    parts = [
        f"clear {field}" if isinstance(value, str) and not value.strip() else field
        for field, value in payload.items()
    ]
    return f"Update profile of **{program_name}** ({', '.join(sorted(parts))})"


async def _portfolio_set_tags(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    program_name = await _portfolio_program_name(session, target)
    taxonomy = payload.get("taxonomy", "unknown")
    names = payload.get("term_names") or []
    terms = ", ".join(names) if names else "none (clear)"
    summary = f"Set {taxonomy} tags of **{program_name}** → {terms}"
    if payload.get("primary"):
        summary += f" (primary: {payload['primary']})"
    return summary


# ---------------------------------------------------------------------------
# Capacity planner generators
# ---------------------------------------------------------------------------

async def _capacity_names(session: AsyncSession, payload: dict) -> tuple[str, str]:
    """Resolve person and project display names; fall back to the raw ids."""
    user_ref = str(payload.get("user_id", "unknown"))
    project_ref = str(payload.get("project_id", "unknown"))
    try:
        user_name = await session.scalar(
            select(user_display_name_expr(UserDB)).where(UserDB.id == UUID(user_ref))
        )
    except ValueError:
        user_name = None
    try:
        project_name = await session.scalar(
            select(ProjectDB.name).where(ProjectDB.id == UUID(project_ref))
        )
    except ValueError:
        project_name = None
    return (
        user_name or f"{user_ref} (WARNING: user not found)",
        project_name or f"{project_ref} (WARNING: project not found)",
    )


async def _capacity_set_allocation(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    user_name, project_name = await _capacity_names(session, payload)
    weeks = payload.get("weeks") or []
    span = f"{len(weeks)} weeks, {weeks[0]} to {weeks[-1]}" if weeks else "no weeks"
    pct = payload.get("percentage")
    if not pct:
        return f"Clear planner weeks of **{user_name}** on **{project_name}** ({span})"
    summary = f"Plan **{user_name}** at **{pct}%** on **{project_name}** ({span})"
    if payload.get("comment"):
        summary += f" with comment: {payload['comment']}"
    return summary


async def _capacity_clear_assignment(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    user_name, project_name = await _capacity_names(session, payload)
    return (
        f"Remove all planned weeks of **{user_name}** on **{project_name}** "
        f"from {payload.get('from_week', 'the current week')} onward"
    )


# ---------------------------------------------------------------------------
# Accrual generators
# ---------------------------------------------------------------------------

def _eur(value: object) -> str:
    try:
        return f"€{Decimal(str(value)):,.2f}"
    except (InvalidOperation, ValueError):
        return str(value)


async def _accrual_line(session: AsyncSession, target: str | None) -> AccrualLineDB | None:
    try:
        return await session.get(AccrualLineDB, UUID(str(target)))
    except ValueError:
        return None


def _accrual_label(line: AccrualLineDB | None, target: str | None) -> str:
    if line is None:
        return f"{target} (WARNING: line not found)"
    code = f" ({line.excel_code})" if line.excel_code else ""
    return f"**{line.name}**{code}"


def _ym_index(year: int, month: int) -> int:
    return year * 12 + month - 1


def _ym_label(index: int) -> str:
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def _month_of(value: date | None) -> str:
    return f"{value.year:04d}-{value.month:02d}" if value else "undated"


def _window_indexes(start: date | None, end: date | None) -> set[int]:
    if start is None or end is None:
        return set()
    return set(range(_ym_index(start.year, start.month), _ym_index(end.year, end.month) + 1))


async def _elapsed_open_months(session: AsyncSession) -> set[int]:
    """Months of the open period that have already elapsed: shown as recognized in the
    dashboard, not frozen, so a write still changes them."""
    period = await get_current_period(session)
    if period is None:
        return set()
    today = date.today()
    first = _ym_index(period.start_date.year, period.start_date.month)
    return set(range(first, _ym_index(today.year, today.month)))


def _months_warning(months: set[int]) -> str | None:
    if not months:
        return None
    labels = [_ym_label(m) for m in sorted(months)]
    shown = ", ".join(labels[:12]) + (f" +{len(labels) - 12} more" if len(labels) > 12 else "")
    return (
        f"{WARNING_PREFIX}Changes months already elapsed in the open period (shown as "
        f"recognized, not frozen): {shown}"
    )


async def _with_elapsed_warning(session: AsyncSession, summary: str, months: set[int]) -> str:
    warning = _months_warning(months & await _elapsed_open_months(session))
    return f"{summary}\n{warning}" if warning else summary


async def _accrual_move_line(session: AsyncSession, target: str | None, payload: dict) -> str:
    line = await _accrual_line(session, target)
    old = (
        f"{_month_of(line.window_start)} → {_month_of(line.window_end)}" if line else "unknown"
    )
    new = (
        f"{_month_of(date.fromisoformat(payload['window_start']))} → "
        f"{_month_of(date.fromisoformat(payload['window_end']))}"
    )
    summary = (
        f"Move accrual line {_accrual_label(line, target)} from {old} to {new}: cells outside "
        f"the new "
        f"window are deleted and {_eur(line.value_eur) if line else 'its value'} is "
        "redistributed over it"
    )
    new_months = _window_indexes(
        date.fromisoformat(payload["window_start"]), date.fromisoformat(payload["window_end"])
    )
    old_months = _window_indexes(line.window_start, line.window_end) if line else set()
    return await _with_elapsed_warning(session, summary, new_months | old_months)


async def _accrual_set_cells(session: AsyncSession, target: str | None, payload: dict) -> str:
    line = await _accrual_line(session, target)
    cells = payload.get("cells") or {}
    current: dict[str, Decimal] = {}
    frozen: set[str] = set()
    if line is not None:
        rows = await session.execute(
            select(
                AccrualCellDB.year,
                AccrualCellDB.month,
                AccrualCellDB.amount,
                AccrualCellDB.is_frozen,
            ).where(AccrualCellDB.line_id == line.id)
        )
        for y, m, amount, is_frozen in rows.all():
            current[f"{y:04d}-{m:02d}"] = amount
            if is_frozen:
                frozen.add(f"{y:04d}-{m:02d}")
    frozen &= set(cells)
    changes = [
        f"{month} {_eur(current.get(month, 0))} → {_eur(amount)}"
        for month, amount in cells.items()
    ]
    shown = "; ".join(changes[:6]) + (f"; +{len(changes) - 6} more" if len(changes) > 6 else "")
    old_total = sum((current.get(m, Decimal("0")) for m in cells), Decimal("0"))
    new_total = sum((Decimal(str(a)) for a in cells.values()), Decimal("0"))
    summary = (
        f"Set {len(cells)} month(s) on accrual line {_accrual_label(line, target)}: {shown} "
        f"(those months {_eur(old_total)} → {_eur(new_total)})"
    )
    if frozen:
        summary += (
            f"\n{WARNING_PREFIX}Frozen month(s) {', '.join(sorted(frozen))}: closed period, "
            "the command will fail and write nothing"
        )
    months = {_ym_index(*(int(p) for p in month.split("-"))) for month in cells}
    return await _with_elapsed_warning(session, summary, months)


async def _accrual_redistribute_line(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    line = await _accrual_line(session, target)
    scope = "overwriting manual overrides" if payload.get("force") else "keeping manual overrides"
    value = _eur(line.value_eur) if line else "its value"
    summary = (
        f"Redistribute {value} of accrual line {_accrual_label(line, target)} evenly over "
        f"the open months of its window ({scope}; frozen months untouched)"
    )
    months = _window_indexes(line.window_start, line.window_end) if line else set()
    return await _with_elapsed_warning(session, summary, months)


async def _accrual_update_line(session: AsyncSession, target: str | None, payload: dict) -> str:
    line = await _accrual_line(session, target)
    changes = []
    for key in ("name", "value_eur", "value_orig", "rate"):
        if key not in payload:
            continue
        before = getattr(line, key, None) if line else None
        after = payload[key]
        if key == "rate" and after is None:
            changes.append(f"clear rate override (was {before})")
        else:
            changes.append(f"{key} {before} → {after}")
    note = " (value_eur recomputed and open months redistributed)" if "rate" in payload else ""
    summary = f"Update accrual line {_accrual_label(line, target)}: {', '.join(changes)}{note}"
    if "rate" not in payload or line is None:
        return summary
    return await _with_elapsed_warning(
        session, summary, _window_indexes(line.window_start, line.window_end)
    )


async def _accrual_project_link(
    session: AsyncSession, target: str | None, payload: dict, verb: str,
) -> str:
    line = await _accrual_line(session, target)
    try:
        project = await session.get(ProjectDB, UUID(str(payload.get("project_id"))))
    except ValueError:
        project = None
    project_label = (
        f"**{project.code or project.name}** ({project.name})"
        if project
        else f"{payload.get('project_id')} (WARNING: project not found)"
    )
    preposition = "to" if verb == "Link" else "from"
    line_label = _accrual_label(line, target)
    return f"{verb} project {project_label} {preposition} accrual line {line_label}"


async def _accrual_link_project(session: AsyncSession, target: str | None, payload: dict) -> str:
    return await _accrual_project_link(session, target, payload, "Link")


async def _accrual_unlink_project(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    return await _accrual_project_link(session, target, payload, "Unlink")


# ---------------------------------------------------------------------------
# Dispatch table
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# SBOM policy catalog
# ---------------------------------------------------------------------------


async def _sbom_candidate_label(session: AsyncSession, target: str | None) -> str:
    try:
        candidate = await session.get(SbomPolicyCandidateDB, UUID(target or ""))
    except ValueError:
        candidate = None
    if candidate is None:
        return f"unknown candidate {target}"
    projects = len(candidate.projects or [])
    used = f", used by {projects} project(s)" if projects else ""
    return f"{candidate.ecosystem}:{candidate.display_name} ({candidate.status}{used})"


async def _sbom_approve_candidate(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    label = await _sbom_candidate_label(session, target)
    summary = (
        f"Prohibit **{label}** in every project → replacement: "
        f"{payload.get('replacement', '?')}"
    )
    if payload.get("note"):
        summary += f"\nReason: {payload['note']}"
    return summary


async def _sbom_dismiss_candidate(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    label = await _sbom_candidate_label(session, target)
    return f"Dismiss candidate **{label}**\nNote: {payload.get('note', '')}"


async def _sbom_add_prohibited(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    return (
        f"Prohibit **{payload.get('ecosystem', '?')}:{payload.get('name', '?')}** in every "
        f"project → replacement: {payload.get('replacement', '?')}\n"
        f"Reason: {payload.get('reason', '')}"
    )


async def _sbom_remove_prohibited(
    session: AsyncSession, target: str | None, payload: dict,
) -> str:
    try:
        library = await session.get(SbomPolicyProhibitedLibraryDB, UUID(target or ""))
    except ValueError:
        library = None
    label = (
        f"{library.ecosystem}:{library.display_name}"
        if library is not None
        else f"unknown library {target}"
    )
    return f"Remove **{label}** from the prohibited libraries\nReason: {payload.get('reason', '')}"


_GENERATORS: dict[tuple[str, str], Generator] = {
    ("iso_docs", "create_page"): _iso_create_page,
    ("iso_docs", "update_page_content"): _iso_update_page_content,
    ("iso_docs", "patch_page_content"): _iso_patch_page_content,
    ("iso_docs", "update_metadata"): _iso_update_metadata,
    ("iso_docs", "update_node"): _iso_update_node,
    ("iso_docs", "delete_node"): _iso_delete_node,
    ("iso_docs", "create_registry_row"): _iso_create_registry_row,
    ("iso_docs", "update_registry_row"): _iso_update_registry_row,
    ("iso_docs", "delete_registry_row"): _iso_delete_registry_row,
    ("playbook", "create_article"): _playbook_create_article,
    ("playbook", "update_article_content"): _playbook_update_article_content,
    ("playbook", "update_node"): _playbook_update_node,
    ("playbook", "delete_node"): _playbook_delete_node,
    ("portfolio", "create_program"): _portfolio_create_program,
    ("portfolio", "rename_program"): _portfolio_rename_program,
    ("portfolio", "update_profile"): _portfolio_update_profile,
    ("portfolio", "set_tags"): _portfolio_set_tags,
    ("sbom", "approve_candidate"): _sbom_approve_candidate,
    ("sbom", "dismiss_candidate"): _sbom_dismiss_candidate,
    ("sbom", "add_prohibited"): _sbom_add_prohibited,
    ("sbom", "remove_prohibited"): _sbom_remove_prohibited,
    ("capacity", "set_allocation"): _capacity_set_allocation,
    ("capacity", "clear_assignment"): _capacity_clear_assignment,
    ("accrual", "move_line"): _accrual_move_line,
    ("accrual", "set_cells"): _accrual_set_cells,
    ("accrual", "redistribute_line"): _accrual_redistribute_line,
    ("accrual", "update_line"): _accrual_update_line,
    ("accrual", "link_project"): _accrual_link_project,
    ("accrual", "unlink_project"): _accrual_unlink_project,
}


async def generate_summary(
    session: AsyncSession,
    module: str,
    action: str,
    target: str | None,
    payload: dict,
) -> str:
    """Generate a human-readable summary for a command queue entry."""
    generator = _GENERATORS.get((module, action))
    if generator is None:
        return f"{action} on {target or module}"
    return await generator(session, target, payload)
