"""POL09 cryptographic policy rules: prohibited libraries and support windows."""

import re
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class ProhibitedLibrary:
    ecosystem: str
    name: str
    replacement: str


PROHIBITED_LIBRARIES: tuple[ProhibitedLibrary, ...] = (
    ProhibitedLibrary("pypi", "pycrypto", "cryptography or pycryptodome"),
    ProhibitedLibrary("pypi", "python-jose", "pyjwt or joserfc"),
    ProhibitedLibrary("npm", "crypto-js", "Web Crypto API or node:crypto"),
    ProhibitedLibrary("npm", "bcrypt-nodejs", "bcrypt or bcryptjs"),
)

OPENSSL_PROHIBITED_MAJOR = 1

# Component -> release line -> end-of-support date. Dates come from each
# supplier's published schedule; refresh when a new line is released.
SUPPORT_WINDOWS: dict[str, dict[str, date]] = {
    # nodejs.org release schedule (end of maintenance).
    "node": {
        "16": date(2023, 9, 11),
        "18": date(2025, 4, 30),
        "20": date(2026, 4, 30),
        "22": date(2027, 4, 30),
        "24": date(2028, 4, 30),
    },
    # devguide.python.org/versions (end of security fixes).
    "python": {
        "3.8": date(2024, 10, 7),
        "3.9": date(2025, 10, 31),
        "3.10": date(2026, 10, 31),
        "3.11": date(2027, 10, 31),
        "3.12": date(2028, 10, 31),
        "3.13": date(2029, 10, 31),
        "3.14": date(2030, 10, 31),
    },
    # wiki.debian.org/LTS (end of LTS).
    "debian": {
        "10": date(2024, 6, 30),
        "11": date(2026, 8, 31),
        "12": date(2028, 6, 30),
        "13": date(2030, 6, 30),
    },
    # ubuntu.com/about/release-cycle (end of standard support, no ESM).
    "ubuntu": {
        "18.04": date(2023, 5, 31),
        "20.04": date(2025, 5, 31),
        "22.04": date(2027, 6, 1),
        "24.04": date(2029, 5, 31),
        "26.04": date(2031, 5, 29),
    },
    # alpinelinux.org/releases.
    "alpine": {
        "3.16": date(2024, 5, 23),
        "3.17": date(2024, 11, 22),
        "3.18": date(2025, 5, 9),
        "3.19": date(2025, 11, 1),
        "3.20": date(2026, 4, 1),
        "3.21": date(2026, 11, 1),
        "3.22": date(2027, 5, 1),
        "3.23": date(2027, 11, 1),
    },
}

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


def end_of_support(component: str, line: str) -> date | None:
    return SUPPORT_WINDOWS.get(component, {}).get(line)
