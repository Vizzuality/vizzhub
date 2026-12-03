import json
from pathlib import Path

import pytest

from app.modules.sbom.services.cyclonedx import (
    InvalidSbomError,
    normalize_name,
    parse_cyclonedx,
)

FIXTURE = Path(__file__).parent / "fixtures" / "syft_small.cdx.json"


def _bom() -> dict:
    return json.loads(FIXTURE.read_text())


def _by_name(parsed):
    return {c.name: c for c in parsed.components}


def test_normalize_name() -> None:
    assert normalize_name("Flask_Login.Ext") == "flask-login-ext"


def test_parse_flattens_nested() -> None:
    parsed = parse_cyclonedx(_bom())
    names = {c.name for c in parsed.components}
    assert {"express", "body-parser", "qs"} <= names
    assert len(parsed.components) == 11


def test_parse_type_from_purl() -> None:
    comps = _by_name(parse_cyclonedx(_bom()))
    assert comps["openssl"].type == "deb"
    assert comps["requests"].type == "pypi"
    assert comps["zlib"].type == "library"
    assert comps["demo-app"].type == "application"
    assert comps["Flask_Login"].normalized_name == "flask-login"
    assert comps["demo-app"].version is None
    assert comps["openssl"].purl == "pkg:deb/debian/openssl@3.0.11-1"


def test_parse_license_variants() -> None:
    comps = _by_name(parse_cyclonedx(_bom()))
    assert comps["requests"].licenses == ["Apache-2.0"]
    assert comps["libc6"].licenses == ["LGPL-2.1-or-later"]
    assert comps["zlib"].licenses == ["Zlib"]
    assert comps["express"].licenses == []


def test_parse_generator_1_4_and_1_5() -> None:
    assert parse_cyclonedx(_bom()).generator == "syft 1.4.1"
    old = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.4",
        "metadata": {"tools": [{"vendor": "x", "name": "trivy", "version": "0.50.0"}]},
        "components": [],
    }
    assert parse_cyclonedx(old).generator == "trivy 0.50.0"
    assert parse_cyclonedx({"bomFormat": "CycloneDX", "specVersion": "1.5"}).generator is None


@pytest.mark.parametrize(
    "data",
    [
        {"bomFormat": "SPDX", "specVersion": "1.5"},
        {"bomFormat": "CycloneDX", "specVersion": "2.0"},
        {},
    ],
)
def test_parse_rejects_non_cyclonedx(data: dict) -> None:
    with pytest.raises(InvalidSbomError):
        parse_cyclonedx(data)


def test_counts_and_license_summary() -> None:
    parsed = parse_cyclonedx(_bom())
    assert parsed.spec_version == "1.5"
    assert parsed.counts_by_type == {
        "pypi": 3,
        "deb": 2,
        "npm": 4,
        "application": 1,
        "library": 1,
    }
    assert parsed.licenses == [
        {"name": "MIT", "count": 4},
        {"name": "Apache-2.0", "count": 2},
        {"name": "BSD-3-Clause", "count": 1},
        {"name": "LGPL-2.1-or-later", "count": 1},
        {"name": "Zlib", "count": 1},
    ]


def _doc(**extra) -> dict:
    return {"bomFormat": "CycloneDX", "specVersion": "1.5", **extra}


@pytest.mark.parametrize(
    "data",
    [
        _doc(components={"name": "x"}),
        _doc(components="x"),
        _doc(components=["not-a-dict"]),
        _doc(components=[{"name": "a", "components": ["nope"]}]),
        _doc(components=[{"name": "a", "components": {"name": "b"}}]),
        _doc(components=[{"name": "a", "licenses": ["MIT"]}]),
        _doc(components=[{"name": "a", "licenses": {"license": {"id": "MIT"}}}]),
        _doc(components=[{"name": "a", "licenses": [{"license": "MIT"}]}]),
        _doc(components=[{"name": "a", "licenses": [{"expression": 7}]}]),
        _doc(components=[{"name": 5}]),
        _doc(components=[{"name": "a", "version": 1}]),
        _doc(components=[{"name": "a", "purl": ["pkg:npm/a"]}]),
        _doc(components=[{"name": "a", "type": {}}]),
        _doc(metadata="x"),
        {"bomFormat": "CycloneDX", "specVersion": "1.5555555555"},
    ],
)
def test_parse_rejects_malformed_structure(data: dict) -> None:
    with pytest.raises(InvalidSbomError):
        parse_cyclonedx(data)


def test_parse_rejects_non_dict_document() -> None:
    with pytest.raises(InvalidSbomError):
        parse_cyclonedx(["CycloneDX"])  # type: ignore[arg-type]


def test_parse_rejects_pathologically_deep_nesting() -> None:
    root: dict = {"name": "root"}
    node = root
    for i in range(5000):
        child: dict = {"name": f"n{i}"}
        node["components"] = [child]
        node = child
    with pytest.raises(InvalidSbomError):
        parse_cyclonedx(_doc(components=[root]))


@pytest.mark.parametrize(
    "tools",
    [{"components": {"name": "x"}}, {"components": "syft"}, [{"name": 3}], "syft", [["a"]]],
)
def test_odd_generator_shapes_are_ignored(tools: object) -> None:
    assert parse_cyclonedx(_doc(metadata={"tools": tools})).generator is None
