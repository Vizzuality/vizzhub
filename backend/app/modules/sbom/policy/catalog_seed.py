"""Initial POL09 catalog rows (Annex A, 2026-12-08).

The migration that creates the catalog tables duplicates these literals; a test keeps both in step.
"""

from datetime import date
from typing import Any

SEED_REASON = "POL09 Annex A (2026-12-08)"

_LIBRARIES: tuple[tuple[str, str, str, str], ...] = (
    ("pypi", "pycrypto", "pycrypto", "cryptography or pycryptodome"),
    ("pypi", "python-jose", "python-jose", "pyjwt or joserfc"),
    ("npm", "crypto-js", "crypto-js", "Web Crypto API or node:crypto"),
    ("npm", "bcrypt-nodejs", "bcrypt-nodejs", "bcrypt or bcryptjs"),
)

_WINDOWS: tuple[tuple[str, str, date], ...] = (
    ("node", "16", date(2023, 9, 11)),
    ("node", "17", date(2022, 6, 1)),
    ("node", "18", date(2025, 4, 30)),
    ("node", "19", date(2023, 6, 1)),
    ("node", "20", date(2026, 4, 30)),
    ("node", "21", date(2024, 6, 1)),
    ("node", "22", date(2027, 4, 30)),
    ("node", "23", date(2025, 6, 1)),
    ("node", "24", date(2028, 4, 30)),
    ("node", "25", date(2026, 6, 1)),
    ("node", "26", date(2029, 4, 30)),
    ("python", "3.6", date(2021, 12, 23)),
    ("python", "3.7", date(2023, 6, 27)),
    ("python", "3.8", date(2024, 10, 7)),
    ("python", "3.9", date(2025, 10, 31)),
    ("python", "3.10", date(2026, 10, 31)),
    ("python", "3.11", date(2027, 10, 31)),
    ("python", "3.12", date(2028, 10, 31)),
    ("python", "3.13", date(2029, 10, 31)),
    ("python", "3.14", date(2030, 10, 31)),
    ("debian", "10", date(2024, 6, 30)),
    ("debian", "11", date(2026, 8, 31)),
    ("debian", "12", date(2028, 6, 30)),
    ("debian", "13", date(2030, 6, 30)),
    ("ubuntu", "18.04", date(2023, 5, 31)),
    ("ubuntu", "20.04", date(2025, 5, 31)),
    ("ubuntu", "22.04", date(2027, 6, 1)),
    ("ubuntu", "23.10", date(2024, 7, 11)),
    ("ubuntu", "24.04", date(2029, 5, 31)),
    ("ubuntu", "24.10", date(2025, 7, 10)),
    ("ubuntu", "25.04", date(2026, 1, 15)),
    ("ubuntu", "25.10", date(2026, 7, 9)),
    ("ubuntu", "26.04", date(2031, 5, 29)),
    ("alpine", "3.16", date(2024, 5, 23)),
    ("alpine", "3.17", date(2024, 11, 22)),
    ("alpine", "3.18", date(2025, 5, 9)),
    ("alpine", "3.19", date(2025, 11, 1)),
    ("alpine", "3.20", date(2026, 4, 1)),
    ("alpine", "3.21", date(2026, 11, 1)),
    ("alpine", "3.22", date(2027, 5, 1)),
    ("alpine", "3.23", date(2027, 11, 1)),
)


def seed_catalog_rows() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    libraries = [
        {
            "ecosystem": ecosystem,
            "name": name,
            "display_name": display_name,
            "replacement": replacement,
            "reason": SEED_REASON,
            "origin": "seed",
        }
        for ecosystem, name, display_name, replacement in _LIBRARIES
    ]
    windows = [
        {
            "component": component,
            "line": line,
            "end_of_support": end_of_support,
            "source": "seed",
        }
        for component, line, end_of_support in _WINDOWS
    ]
    return libraries, windows
