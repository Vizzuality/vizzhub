from datetime import date

from app.modules.sbom.policy.rules import (
    PROHIBITED_LIBRARIES,
    SUPPORT_WINDOWS,
    end_of_support,
    release_line,
)


def test_prohibited_libraries_match_pol09_annex_a() -> None:
    assert {(p.ecosystem, p.name) for p in PROHIBITED_LIBRARIES} == {
        ("pypi", "pycrypto"),
        ("pypi", "python-jose"),
        ("npm", "crypto-js"),
        ("npm", "bcrypt-nodejs"),
    }
    assert {p.name: p.replacement for p in PROHIBITED_LIBRARIES} == {
        "pycrypto": "cryptography or pycryptodome",
        "python-jose": "pyjwt or joserfc",
        "crypto-js": "Web Crypto API or node:crypto",
        "bcrypt-nodejs": "bcrypt or bcryptjs",
    }


def test_release_line() -> None:
    assert release_line("node", "20.11.1") == "20"
    assert release_line("python", "3.12.4") == "3.12"
    assert release_line("debian", "13.8") == "13"
    assert release_line("ubuntu", "24.04") == "24.04"
    assert release_line("alpine", "3.19.1") == "3.19"
    assert release_line("node", "lts") is None


def test_oldest_supported_lines_dec_2026() -> None:
    d = date(2026, 12, 8)
    assert end_of_support("node", "20") < d < end_of_support("node", "22")
    assert end_of_support("python", "3.10") < d < end_of_support("python", "3.11")
    assert end_of_support("debian", "11") < d < end_of_support("debian", "12")
    assert end_of_support("ubuntu", "20.04") < d < end_of_support("ubuntu", "22.04")
    assert end_of_support("alpine", "3.21") < d < end_of_support("alpine", "3.22")


def test_unknown_lookups_return_none() -> None:
    assert end_of_support("node", "99") is None
    assert end_of_support("rust", "1") is None
    assert release_line("rust", "1.0") is None


def test_support_table_not_stale() -> None:
    # Intentional: fails when a component has no supported line left, forcing upkeep.
    today = date.today()
    for component, lines in SUPPORT_WINDOWS.items():
        assert any(eol > today for eol in lines.values()), f"{component} has no supported line left"
