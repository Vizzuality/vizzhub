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


MAX_LINE_LENGTH = 20


def is_valid_line(component: str, line: str) -> bool:
    """True when `line` is exactly a release line of `component` (e.g. "3.12", not "3.12.1")."""
    return len(line) <= MAX_LINE_LENGTH and release_line(component, line) == line


def line_key(line: str) -> tuple[int, ...] | None:
    """Numeric sort key of a release line; None when the line is not dotted integers."""
    try:
        return tuple(int(part) for part in line.split("."))
    except ValueError:
        return None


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
    asked = line_key(line)
    dated = {key: v for k, v in lines.items() if v is not None and (key := line_key(k))}
    if asked is None or not dated:
        return None
    oldest = min(dated)
    return dated[oldest] if asked < oldest else None
