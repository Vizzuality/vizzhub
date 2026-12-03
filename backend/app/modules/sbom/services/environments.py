import re
from typing import Literal

from sqlalchemy import ColumnElement, or_

EnvironmentKind = Literal["production", "staging"]

# Component name of the generated platform-services document (no application packages).
PLATFORM_COMPONENT = "platform"

ENVIRONMENT_KINDS: tuple[EnvironmentKind, ...] = ("production", "staging")
FIDELITIES = ("exact", "rebuilt", "approximated")
MAPPING_TARGETS = ("production", "staging", "ignored")
COLLECTION_MODES = ("action", "collector")
_SUFFIXED = {kind: re.compile(rf"{kind}-[a-z0-9][a-z0-9-]*") for kind in ENVIRONMENT_KINDS}


def normalize_environment(name: str) -> str:
    """GitHub environment names are case-insensitive: `Production` is `production`."""
    return name.strip().lower()


def classify_environment(name: str | None) -> EnvironmentKind | None:
    """Match of `<kind>` or `<kind>-<suffix>` on a normalized name; None for anything else."""
    if name is None:
        return None
    for kind in ENVIRONMENT_KINDS:
        if name == kind or _SUFFIXED[kind].fullmatch(name):
            return kind
    return None


def is_production_environment(name: str | None) -> bool:
    return classify_environment(name) == "production"


def environment_kind_clause(
    column: ColumnElement[str], kind: EnvironmentKind
) -> ColumnElement[bool]:
    """SQL twin of `classify_environment`; the suffix shape is enforced at ingest."""
    return or_(column == kind, column.like(f"{kind}-%"))
