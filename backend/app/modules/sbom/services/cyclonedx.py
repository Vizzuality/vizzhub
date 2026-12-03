from collections import Counter
from dataclasses import dataclass
from typing import Any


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


def _licenses(raw: dict[str, Any]) -> list[str]:
    result: list[str] = []
    for entry in raw.get("licenses") or []:
        license_ = entry.get("license") or {}
        value = license_.get("id") or license_.get("name") or entry.get("expression")
        if value:
            result.append(value)
    return result


def _flatten(raw_components: list[dict[str, Any]]) -> list[ParsedComponent]:
    flat: list[ParsedComponent] = []
    for raw in raw_components:
        name = raw.get("name")
        if name:
            purl = raw.get("purl")
            flat.append(
                ParsedComponent(
                    name=name,
                    normalized_name=normalize_name(name),
                    version=raw.get("version"),
                    type=(purl and _purl_type(purl)) or raw.get("type") or "library",
                    purl=purl,
                    licenses=_licenses(raw),
                )
            )
        flat.extend(_flatten(raw.get("components") or []))
    return flat


def _generator(metadata: dict[str, Any]) -> str | None:
    tools = metadata.get("tools")
    tool: Any = None
    if isinstance(tools, dict):
        components = tools.get("components") or []
        tool = components[0] if components else None
    elif isinstance(tools, list) and tools:
        tool = tools[0]
    if not isinstance(tool, dict) or not tool.get("name"):
        return None
    return " ".join(p for p in (tool["name"], tool.get("version")) if p)


def parse_cyclonedx(data: dict) -> ParsedBom:
    spec_version = str(data.get("specVersion", ""))
    if data.get("bomFormat") != "CycloneDX" or not spec_version.startswith("1."):
        raise InvalidSbomError("Not a CycloneDX 1.x document")
    components = _flatten(data.get("components") or [])
    license_counts = Counter(lic for c in components for lic in c.licenses)
    return ParsedBom(
        spec_version=spec_version,
        generator=_generator(data.get("metadata") or {}),
        components=components,
        counts_by_type=dict(Counter(c.type for c in components)),
        licenses=[
            {"name": name, "count": count}
            for name, count in sorted(license_counts.items(), key=lambda i: (-i[1], i[0]))
        ],
    )
