"""POL09 cryptographic policy rules: release lines and support-window lookup."""

import re
from datetime import date

OPENSSL_PROHIBITED_MAJOR = 1

_LINE_PATTERNS: dict[str, re.Pattern[str]] = {
    "node": re.compile(r"^v?(\d+)(?:\.|$)"),
    "python": re.compile(r"^(\d+\.\d+)(?:\.|$)"),
    "debian": re.compile(r"^(\d+)(?:\.|$)"),
    "ubuntu": re.compile(r"^(\d{2}\.\d{2})(?:\.|$)"),
    "alpine": re.compile(r"^(\d+\.\d+)(?:\.|$)"),
}


def release_line(component: str, version: str) -> str | None:
    pattern = _LINE_PATTERNS.get(component)
    if pattern is None:
        return None
    match = pattern.match(version.strip())
    return match.group(1) if match else None


def _line_key(line: str) -> tuple[int, ...]:
    return tuple(int(part) for part in line.split("."))


def end_of_support(
    windows: dict[str, dict[str, date | None]], component: str, line: str
) -> date | None:
    """End of support of a release line; None for unknown components, for lines still
    supported (stored without a date) and for lines newer than the catalog.

    A line older than every dated line is long past its supplier's end of support, so it
    takes the oldest dated line's date: already expired, never silently compliant.
    """
    lines = windows.get(component, {})
    if line in lines:
        return lines[line]
    dated = {k: v for k, v in lines.items() if v is not None}
    if not dated:
        return None
    oldest = min(dated, key=_line_key)
    return dated[oldest] if _line_key(line) < _line_key(oldest) else None
