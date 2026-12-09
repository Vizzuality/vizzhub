from datetime import date

from app.modules.sbom.policy.catalog import catalog_from_rows
from app.modules.sbom.policy.catalog_seed import seed_catalog_rows
from app.modules.sbom.policy.rules import end_of_support as _end_of_support
from app.modules.sbom.policy.rules import is_valid_line, release_line

SUPPORT_WINDOWS = catalog_from_rows(*seed_catalog_rows()).windows


def end_of_support(component: str, line: str) -> date | None:
    return _end_of_support(SUPPORT_WINDOWS, component, line)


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


def test_lines_older_than_the_table_take_the_oldest_listed_eol() -> None:
    assert end_of_support("node", "14") == SUPPORT_WINDOWS["node"]["16"]
    assert end_of_support("python", "3.5") == SUPPORT_WINDOWS["python"]["3.6"]
    assert end_of_support("python", "2.7") == SUPPORT_WINDOWS["python"]["3.6"]
    assert end_of_support("debian", "9") == SUPPORT_WINDOWS["debian"]["10"]
    assert end_of_support("ubuntu", "16.04") == SUPPORT_WINDOWS["ubuntu"]["18.04"]
    assert end_of_support("alpine", "3.12") == SUPPORT_WINDOWS["alpine"]["3.16"]
    # Compared numerically, not as strings: "3.9" sorts after "3.16" as text.
    assert end_of_support("alpine", "3.9") == SUPPORT_WINDOWS["alpine"]["3.16"]
    assert end_of_support("node", "100") is None


def test_supplier_dates_for_odd_and_old_lines() -> None:
    node = SUPPORT_WINDOWS["node"]
    assert node["19"] == date(2023, 6, 1)
    assert node["21"] == date(2024, 6, 1)
    assert node["23"] == date(2025, 6, 1)
    assert node["25"] == date(2026, 6, 1)
    assert node["26"] == date(2029, 4, 30)
    assert SUPPORT_WINDOWS["python"]["3.6"] == date(2021, 12, 23)
    assert SUPPORT_WINDOWS["python"]["3.7"] == date(2023, 6, 27)


def test_ubuntu_interim_lines_are_listed() -> None:
    for line in ("23.10", "24.10", "25.04", "25.10"):
        assert end_of_support("ubuntu", line) is not None, line


def test_is_valid_line_requires_the_whole_line_format() -> None:
    assert is_valid_line("node", "24")
    assert is_valid_line("python", "3.10")
    assert is_valid_line("ubuntu", "24.04")
    assert is_valid_line("alpine", "3.23")
    assert is_valid_line("debian", "13")
    assert not is_valid_line("node", "v24")
    assert not is_valid_line("node", "24.1")
    assert not is_valid_line("python", "3.10.1")
    assert not is_valid_line("python", "next")
    assert not is_valid_line("ubuntu", "24")
    assert not is_valid_line("rust", "1.80")


def test_unparseable_stored_lines_are_ignored() -> None:
    windows = {"python": {"3.9": date(2025, 10, 31), "next": date(2020, 1, 1)}}
    assert _end_of_support(windows, "python", "3.8") == date(2025, 10, 31)
    assert _end_of_support(windows, "python", "3.12") is None
    assert _end_of_support(windows, "python", "next") == date(2020, 1, 1)
    assert _end_of_support(windows, "python", "beta") is None
    assert _end_of_support({"python": {"next": date(2020, 1, 1)}}, "python", "3.8") is None


def test_seed_lines_match_the_component_format() -> None:
    for component, lines in SUPPORT_WINDOWS.items():
        for line in lines:
            assert is_valid_line(component, line), (component, line)
