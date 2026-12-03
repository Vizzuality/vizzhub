import re
from dataclasses import dataclass

from app.modules.sbom.services.cyclonedx import normalize_name

_QUERY = re.compile(r"\s*([^<>=\s]+)\s*(?:(<=|>=|==|<|>|=)\s*(\S+))?\s*")
_TOKENS = re.compile(r"\d+|[A-Za-z]+")


@dataclass
class PackageQuery:
    normalized_name: str
    op: str | None
    version: str | None


def parse_query(q: str) -> PackageQuery:
    match = _QUERY.fullmatch(q) if q.strip() else None
    if match is None:
        raise ValueError(f"Invalid package query: {q!r}")
    name, op, version = match.groups()
    if op == "==":
        op = "="
    return PackageQuery(normalize_name(name), op, version)


def _key(v: str) -> tuple[int, list[tuple[int, int | str]]]:
    epoch, _, rest = v.rpartition(":") if ":" in v else ("0", "", v)
    tokens = _TOKENS.findall(rest)
    return (
        int(epoch) if epoch.isdigit() else 0,
        [(0, int(t)) if t.isdigit() else (1, t.lower()) for t in tokens],
    )


def compare_versions(a: str, b: str) -> int:
    """Compare two version strings, returning -1, 0 or 1.

    Handles dotted numerics and Debian-style epochs (`1:3.0.11-1`). A missing
    trailing token sorts lower. Known limitation: pre-release suffixes such as
    `-rc1` sort above the release, because alphabetic tokens rank above numbers.
    """
    key_a, key_b = _key(a), _key(b)
    return (key_a > key_b) - (key_a < key_b)


def matches(version: str | None, query: PackageQuery) -> bool:
    if query.op is None or query.version is None:
        return True
    if version is None:
        return False
    cmp = compare_versions(version, query.version)
    return {
        "<": cmp < 0,
        "<=": cmp <= 0,
        ">": cmp > 0,
        ">=": cmp >= 0,
        "=": cmp == 0,
    }[query.op]
