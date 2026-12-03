import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

_SPEC_VERSION = re.compile(r"1\.\d{1,3}")
MAX_NESTING_DEPTH = 64


class InvalidSbomError(ValueError):
    pass


@dataclass(frozen=True)
class ParsedComponent:
    name: str
    normalized_name: str
    version: str | None
    type: str
    purl: str | None
    licenses: list[str]


@dataclass(frozen=True)
class ParsedBom:
    spec_version: str
    generator: str | None
    components: list[ParsedComponent]
    counts_by_type: dict[str, int]
    licenses: list[dict]


def normalize_name(name: str) -> str:
    return name.lower().replace("_", "-").replace(".", "-")


def _purl_type(purl: str) -> str | None:
    if not purl.startswith("pkg:"):
        return None
    return purl[4:].split("/", 1)[0] or None


def _list_of_dicts(value: Any, field: str) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        raise InvalidSbomError(f"`{field}` must be a list of objects")
    return value


def _optional_str(raw: dict[str, Any], key: str) -> str | None:
    value = raw.get(key)
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise InvalidSbomError(f"`{key}` must be a string")
    return value


def _licenses(raw: dict[str, Any]) -> list[str]:
    result: list[str] = []
    for entry in _list_of_dicts(raw.get("licenses"), "licenses"):
        license_ = entry.get("license") or {}
        if not isinstance(license_, dict):
            raise InvalidSbomError("`license` must be an object")
        value = (
            _optional_str(license_, "id")
            or _optional_str(license_, "name")
            or _optional_str(entry, "expression")
        )
        if value:
            result.append(value)
    return result


def _component(raw: dict[str, Any], name: str) -> ParsedComponent:
    purl = _optional_str(raw, "purl")
    return ParsedComponent(
        name=name,
        normalized_name=normalize_name(name),
        version=_optional_str(raw, "version"),
        type=(purl and _purl_type(purl)) or _optional_str(raw, "type") or "library",
        purl=purl,
        licenses=_licenses(raw),
    )


def _flatten(raw_components: list[dict[str, Any]]) -> list[ParsedComponent]:
    # Iterative pre-order walk: a hostile document must not exhaust the stack.
    flat: list[ParsedComponent] = []
    stack: list[tuple[dict[str, Any], int]] = [(raw, 1) for raw in reversed(raw_components)]
    while stack:
        raw, depth = stack.pop()
        if depth > MAX_NESTING_DEPTH:
            raise InvalidSbomError("Components are nested too deeply")
        name = _optional_str(raw, "name")
        if name:
            flat.append(_component(raw, name))
        children = _list_of_dicts(raw.get("components"), "components")
        stack.extend((child, depth + 1) for child in reversed(children))
    return flat


def _generator(metadata: dict[str, Any]) -> str | None:
    # Generator is informational only: tolerate odd shapes instead of rejecting.
    tools = metadata.get("tools")
    if isinstance(tools, dict):
        tools = tools.get("components")
    tool = tools[0] if isinstance(tools, list) and tools else None
    if not isinstance(tool, dict):
        return None
    name, version = tool.get("name"), tool.get("version")
    if not isinstance(name, str) or not name:
        return None
    return f"{name} {version}" if isinstance(version, str) and version else name


def parse_cyclonedx(data: dict) -> ParsedBom:
    """Parse a CycloneDX 1.x JSON document; any malformed input raises InvalidSbomError."""
    if not isinstance(data, dict):
        raise InvalidSbomError("Not a CycloneDX 1.x document")
    spec_version = str(data.get("specVersion", ""))
    if data.get("bomFormat") != "CycloneDX" or not _SPEC_VERSION.fullmatch(spec_version):
        raise InvalidSbomError("Not a CycloneDX 1.x document")
    metadata = data.get("metadata") or {}
    if not isinstance(metadata, dict):
        raise InvalidSbomError("`metadata` must be an object")
    components = _flatten(_list_of_dicts(data.get("components"), "components"))
    license_counts = Counter(lic for c in components for lic in c.licenses)
    return ParsedBom(
        spec_version=spec_version,
        generator=_generator(metadata),
        components=components,
        counts_by_type=dict(Counter(c.type for c in components)),
        licenses=[
            {"name": name, "count": count}
            for name, count in sorted(license_counts.items(), key=lambda i: (-i[1], i[0]))
        ],
    )
