import re
from dataclasses import dataclass
from urllib.parse import unquote

from app.modules.sbom.services.cyclonedx import normalize_name

# Possessive quantifiers (3.11+) keep every pattern linear on adversarial input.
_QUERY = re.compile(r"\s*+([^<>=\s]++)\s*+(?:(<=|>=|==|<|>|=)\s*+(\S++))?\s*+")
_TOKENS = re.compile(r"\d+|[A-Za-z]+")
_NAME_AT_VERSION = re.compile(r"\s*+(@?+[^@<>=\s]++)@([^@<>=\s]++)\s*+")
_PURL = re.compile(r"\s*+pkg:([A-Za-z0-9.+-]++)/([^?#\s]++)(?:[?#]\S*+)?\s*+")
# Ecosystems whose component name carries the purl namespace (`@scope/pkg`, Go module paths).
_NAMESPACED_TYPES = {"npm", "golang"}


@dataclass
class PackageQuery:
    normalized_name: str
    op: str | None
    version: str | None


def _split_purl_version(value: str) -> tuple[str, str | None]:
    head, sep, tail = value.rpartition("@")
    if sep and head and tail:
        return head, tail
    return value, None


def _parse_purl(match: re.Match[str]) -> PackageQuery:
    purl_type, path_and_version = match.groups()
    path, version = _split_purl_version(path_and_version)
    segments = [unquote(s) for s in path.strip("/").split("/") if s]
    if not segments:
        raise ValueError("Invalid purl: missing name")
    if purl_type.lower() in _NAMESPACED_TYPES:
        name = "/".join(segments)
    else:
        name = segments[-1]
    version = unquote(version) if version else None
    return PackageQuery(normalize_name(name), "=" if version else None, version)


def parse_query(q: str) -> PackageQuery:
    """Parse `name`, `name <op> version`, `name@version` or a purl into a query.

    `name@version` and a purl with a version mean `=`. Purl qualifiers and
    subpath are ignored; a leading `@` (npm scope) belongs to the name.
    """
    purl = _PURL.fullmatch(q)
    if purl is not None:
        return _parse_purl(purl)
    at_version = _NAME_AT_VERSION.fullmatch(q)
    if at_version is not None:
        name, version = at_version.groups()
        return PackageQuery(normalize_name(name), "=", version)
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
