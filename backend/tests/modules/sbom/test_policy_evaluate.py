from datetime import date, timedelta

import pytest

from app.modules.sbom.policy.catalog import catalog_from_rows
from app.modules.sbom.policy.catalog_seed import seed_catalog_rows
from app.modules.sbom.policy.dockerfile import image_subjects
from app.modules.sbom.policy.evaluate import (
    Observation,
    Violation,
    deadline_for,
    effective_date,
    evaluate,
    merge_sources,
)
from app.modules.sbom.policy.rules import end_of_support

TODAY = date(2026, 12, 8)
CATALOG = catalog_from_rows(*seed_catalog_rows())


def test_prohibited_library_detected() -> None:
    v = evaluate(
        [Observation("package", "npm", "crypto-js", "4.2.0", "client", "repository")],
        TODAY,
        CATALOG,
    )
    assert [(x.rule, x.subject, x.upcoming) for x in v] == [
        ("prohibited_library", "crypto-js", False)
    ]


def test_prohibited_name_is_normalized() -> None:
    v = evaluate(
        [Observation("package", "pypi", "Python_Jose", "3.3.0", "api", "deployed")],
        TODAY,
        CATALOG,
    )
    assert [(x.subject, x.source) for x in v] == [("python-jose", "deployed")]


def test_same_name_other_ecosystem_ignored() -> None:
    obs = [Observation("package", "npm", "pycrypto", "1.0", "x", "repository")]
    assert evaluate(obs, TODAY, CATALOG) == []


def test_prohibited_worst_version_and_locations() -> None:
    obs = [
        Observation("package", "npm", "crypto-js", "4.2.0", "b", "repository"),
        Observation("package", "npm", "crypto-js", "3.1.9", "a", "deployed"),
    ]
    (v,) = evaluate(obs, TODAY, CATALOG)
    assert (v.detected_version, v.locations, v.source) == ("3.1.9", ["a", "b"], "deployed")


def test_openssl_distro_suffixed_versions() -> None:
    obs = [
        Observation("package", "deb", "openssl", "1.1.1n-0+deb11u5", "api", "deployed"),
        Observation("package", "deb", "openssl", "3.0.13-0ubuntu3.7", "alloy", "deployed"),
    ]
    v = evaluate(obs, TODAY, CATALOG)
    assert [(x.rule, x.subject, x.detected_version, x.locations) for x in v] == [
        ("openssl_1", "openssl", "1.1.1n-0+deb11u5", ["api"])
    ]


def test_openssl_library_packages_share_subject() -> None:
    obs = [
        Observation("package", "apk", "libssl1.1", "1.1.1w-r1", "a", "deployed"),
        Observation("package", "deb", "libcrypto1.1", "1.1.1n-0", "b", "deployed"),
    ]
    (v,) = evaluate(obs, TODAY, CATALOG)
    assert (v.subject, v.locations) == ("openssl", ["a", "b"])


def test_openssl_without_version_ignored() -> None:
    obs = [Observation("package", "deb", "openssl", None, "a", "deployed")]
    assert evaluate(obs, TODAY, CATALOG) == []


def test_unsupported_runtime_worst_version_two_locations() -> None:
    obs = [
        Observation("runtime", "node", "node", "20", "api/Dockerfile", "repository"),
        Observation("runtime", "node", "node", "18", "web/Dockerfile", "repository"),
    ]
    (v,) = evaluate(obs, TODAY, CATALOG)
    assert (v.rule, v.subject, v.detected_version, v.locations) == (
        "unsupported_runtime",
        "node",
        "18",
        ["api/Dockerfile", "web/Dockerfile"],
    )
    assert v.end_of_support == end_of_support(CATALOG.windows, "node", "18")
    assert v.upcoming is False


def test_base_system_rule_and_full_version_line() -> None:
    obs = [Observation("runtime", "alpine", "alpine", "3.19.1", "img", "repository")]
    (v,) = evaluate(obs, TODAY, CATALOG)
    assert (v.rule, v.subject, v.detected_version) == (
        "unsupported_base_system",
        "alpine",
        "3.19.1",
    )


def test_upcoming_within_90_days() -> None:
    eol = end_of_support(CATALOG.windows, "node", "22")
    assert eol is not None
    obs = [Observation("runtime", "node", "node", "22", "Dockerfile", "repository")]
    (v,) = evaluate(obs, eol - timedelta(days=30), CATALOG)
    assert v.upcoming is True
    assert evaluate(obs, eol - timedelta(days=91), CATALOG) == []
    (v,) = evaluate(obs, eol, CATALOG)
    assert v.upcoming is True
    (v,) = evaluate(obs, eol + timedelta(days=1), CATALOG)
    assert v.upcoming is False


def test_unknown_line_ignored() -> None:
    obs = [Observation("runtime", "node", "node", "99", "Dockerfile", "repository")]
    assert evaluate(obs, TODAY, CATALOG) == []


def test_merge_sources_deployed_runtime_wins_packages_union() -> None:
    dep = [
        Observation("runtime", "debian", "debian", "13", "api", "deployed"),
        Observation("package", "pypi", "pyjwt", "2.15.1", "api", "deployed"),
    ]
    repo = [
        Observation("runtime", "debian", "debian", "11", "Dockerfile", "repository"),
        Observation("runtime", "node", "node", "20", "web/Dockerfile", "repository"),
        Observation("package", "npm", "crypto-js", "4.2.0", "package-lock.json", "repository"),
    ]
    merged = merge_sources(dep, repo)
    assert {(o.name, o.source) for o in merged} == {
        ("debian", "deployed"),
        ("pyjwt", "deployed"),
        ("node", "repository"),
        ("crypto-js", "repository"),
    }


def test_deadlines() -> None:
    assert deadline_for("prohibited_library", TODAY) == TODAY + timedelta(days=30)
    assert deadline_for("openssl_1", TODAY) == TODAY + timedelta(days=30)
    assert deadline_for("unsupported_runtime", TODAY) == TODAY + timedelta(days=90)
    assert deadline_for("unsupported_base_system", TODAY) == TODAY + timedelta(days=90)


def test_effective_date() -> None:
    eol = date(2027, 1, 1)
    runtime = Violation("unsupported_runtime", "node", "22", ["x"], "repository", eol, True)
    assert effective_date(runtime, TODAY) == eol
    assert effective_date(runtime, date(2027, 2, 1)) == date(2027, 2, 1)
    lib = Violation("prohibited_library", "crypto-js", "1", ["x"], "repository", None, False)
    assert effective_date(lib, TODAY) == TODAY


@pytest.mark.parametrize(
    ("component", "version", "rule"),
    [
        ("node", "14.21.3", "unsupported_runtime"),
        ("python", "3.5.10", "unsupported_runtime"),
        ("python", "3.7", "unsupported_runtime"),
        ("debian", "9", "unsupported_base_system"),
        ("ubuntu", "16.04", "unsupported_base_system"),
        ("alpine", "3.12.12", "unsupported_base_system"),
    ],
)
def test_line_older_than_the_table_is_expired(component: str, version: str, rule: str) -> None:
    obs = [Observation("runtime", component, component, version, "Dockerfile", "repository")]
    (v,) = evaluate(obs, TODAY, CATALOG)
    assert (v.rule, v.subject, v.upcoming) == (rule, component, False)
    assert v.end_of_support is not None and v.end_of_support < TODAY
    assert effective_date(v, TODAY) == TODAY


def test_python_37_image_is_a_violation() -> None:
    hits = image_subjects("python:3.7-slim")
    obs = [
        Observation("runtime", h.component, h.component, h.version, "D", "repository") for h in hits
    ]
    assert [(v.rule, v.subject) for v in evaluate(obs, TODAY, CATALOG)] == [
        ("unsupported_runtime", "python")
    ]


@pytest.mark.parametrize("ecosystem", ["npm", "pypi"])
def test_language_packages_named_openssl_are_not_openssl_1(ecosystem: str) -> None:
    obs = [Observation("package", ecosystem, "openssl", "1.0.4", "a", "repository")]
    assert evaluate(obs, TODAY, CATALOG) == []


def test_generic_openssl_1_is_detected() -> None:
    obs = [Observation("package", "generic", "openssl", "1.1.1w", "a", "deployed")]
    assert [v.rule for v in evaluate(obs, TODAY, CATALOG)] == ["openssl_1"]
