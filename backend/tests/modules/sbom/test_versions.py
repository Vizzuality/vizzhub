import contextlib
import time

import pytest

from app.modules.sbom.services.versions import (
    PackageQuery,
    compare_versions,
    matches,
    parse_query,
)


def test_parse_query_variants() -> None:
    assert parse_query("OpenSSL < 3.0.15") == PackageQuery("openssl", "<", "3.0.15")
    assert parse_query("openssl<3.0.15") == PackageQuery("openssl", "<", "3.0.15")
    assert parse_query("openssl") == PackageQuery("openssl", None, None)
    assert parse_query("requests==2.31.0") == PackageQuery("requests", "=", "2.31.0")
    assert parse_query("Flask_Login >= 1.0") == PackageQuery("flask-login", ">=", "1.0")
    assert parse_query("a<=1") == PackageQuery("a", "<=", "1")
    assert parse_query("a>1") == PackageQuery("a", ">", "1")
    assert parse_query("a=1") == PackageQuery("a", "=", "1")


def test_parse_query_empty_name() -> None:
    import pytest

    with pytest.raises(ValueError):
        parse_query("")
    with pytest.raises(ValueError):
        parse_query("< 1.0")


def test_compare_numeric() -> None:
    assert compare_versions("3.0.9", "3.0.15") == -1
    assert compare_versions("3.0.15", "3.0.9") == 1
    assert compare_versions("3.0.15", "3.0.15") == 0
    assert compare_versions("3.0", "3.0.1") == -1


def test_compare_deb_epoch() -> None:
    assert compare_versions("1:3.0.11-1", "3.0.15") == 1


def test_matches() -> None:
    assert matches("3.0.9", parse_query("openssl < 3.0.15")) is True
    assert matches("3.0.15", parse_query("openssl < 3.0.15")) is False
    assert matches("3.0.15", parse_query("openssl <= 3.0.15")) is True
    assert matches("3.0.15", parse_query("openssl = 3.0.15")) is True
    assert matches("3.0.16", parse_query("openssl > 3.0.15")) is True
    assert matches("3.0.15", parse_query("openssl >= 3.0.15")) is True
    assert matches("1.0", parse_query("openssl")) is True


def test_matches_none_version() -> None:
    assert matches(None, parse_query("openssl")) is True
    assert matches(None, parse_query("openssl < 3.0.15")) is False


def test_parse_query_name_at_version() -> None:
    assert parse_query("lodash@4.17.21") == PackageQuery("lodash", "=", "4.17.21")
    assert parse_query(" Flask_Login@1.0 ") == PackageQuery("flask-login", "=", "1.0")
    assert parse_query("@angular/core@17.0.1") == PackageQuery("@angular/core", "=", "17.0.1")
    assert parse_query("@angular/core") == PackageQuery("@angular/core", None, None)


def test_parse_query_purl() -> None:
    assert parse_query("pkg:npm/lodash@4.17.21") == PackageQuery("lodash", "=", "4.17.21")
    assert parse_query("pkg:pypi/Flask_Login") == PackageQuery("flask-login", None, None)
    assert parse_query("pkg:npm/%40angular/core@17.0.1") == PackageQuery(
        "@angular/core", "=", "17.0.1"
    )
    assert parse_query("pkg:deb/debian/openssl@3.0.11-1~deb12u2?arch=amd64&distro=12") == (
        PackageQuery("openssl", "=", "3.0.11-1~deb12u2")
    )
    assert parse_query("pkg:maven/org.apache.logging.log4j/log4j-core@2.14.1#sub/path") == (
        PackageQuery("log4j-core", "=", "2.14.1")
    )
    assert parse_query("pkg:golang/github.com/foo/bar@v1.2.3") == PackageQuery(
        "github-com/foo/bar", "=", "v1.2.3"
    )


def test_name_at_version_matches_exactly() -> None:
    assert matches("4.17.21", parse_query("lodash@4.17.21")) is True
    assert matches("4.17.20", parse_query("pkg:npm/lodash@4.17.21")) is False


@pytest.mark.parametrize(
    "query",
    [
        "a" * 5000 + "!",
        "pkg:" + "a" * 5000 + "!",
        "a" * 5000 + "@",
        " " * 5000 + "a" + " " * 5000 + "<",
    ],
)
def test_parse_query_is_linear_on_pathological_input(query: str) -> None:
    start = time.monotonic()
    with contextlib.suppress(ValueError):
        parse_query(query)
    assert time.monotonic() - start < 0.5
