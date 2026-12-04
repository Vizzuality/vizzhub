"""Manage machine credentials for service callers.

Usage:
    uv run python -m scripts.service_credentials create NAME --scope SCOPE [--scope SCOPE ...]
    uv run python -m scripts.service_credentials list
    uv run python -m scripts.service_credentials revoke NAME
    uv run python -m scripts.service_credentials rotate NAME

The secret is printed only by create and rotate, and cannot be recovered later.
"""

import argparse
import asyncio
import sys
from collections.abc import Awaitable, Callable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models.service_credential import ServiceCredentialDB
from app.core.services import service_credential_service as svc
from app.database import async_session_maker, engine

SHOWN_ONCE = "This secret is shown once. Store it now; it cannot be retrieved later."


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Manage service credentials")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create", help="Create a credential")
    create.add_argument("name")
    create.add_argument("--scope", action="append", default=[], dest="scopes")
    sub.add_parser("list", help="List credentials")
    sub.add_parser("revoke", help="Revoke a credential").add_argument("name")
    sub.add_parser("rotate", help="Issue a new secret").add_argument("name")
    return parser


def _fail(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 1


async def _create(db: AsyncSession, args: argparse.Namespace) -> int:
    try:
        record, secret = await svc.create_credential(db, args.name, args.scopes)
    except ValueError as exc:
        return _fail(str(exc))
    await db.commit()
    print(f"Created '{record.name}' with scopes: {', '.join(record.scopes) or '(none)'}")
    print(secret)
    print(SHOWN_ONCE)
    return 0


async def _list(db: AsyncSession, _args: argparse.Namespace) -> int:
    stmt = select(ServiceCredentialDB).order_by(ServiceCredentialDB.name)
    for row in (await db.execute(stmt)).scalars().all():
        state = "revoked" if row.revoked_at else "active"
        last_used = row.last_used_at.isoformat() if row.last_used_at else "never"
        print(f"{row.name}\t{state}\t{row.prefix}\t{','.join(row.scopes)}\tlast_used={last_used}")
    return 0


async def _revoke(db: AsyncSession, args: argparse.Namespace) -> int:
    if not await svc.revoke(db, args.name):
        return _fail(f"no active credential named '{args.name}'")
    await db.commit()
    print(f"Revoked '{args.name}'")
    return 0


async def _rotate(db: AsyncSession, args: argparse.Namespace) -> int:
    try:
        secret = await svc.rotate(db, args.name)
    except ValueError as exc:
        return _fail(str(exc))
    await db.commit()
    print(f"Rotated '{args.name}'")
    print(secret)
    print(SHOWN_ONCE)
    return 0


COMMANDS: dict[str, Callable[[AsyncSession, argparse.Namespace], Awaitable[int]]] = {
    "create": _create,
    "list": _list,
    "revoke": _revoke,
    "rotate": _rotate,
}


async def _run(args: argparse.Namespace) -> int:
    async with async_session_maker() as db:
        return await COMMANDS[args.command](db, args)


async def main() -> int:
    args = _build_parser().parse_args()
    try:
        return await _run(args)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
