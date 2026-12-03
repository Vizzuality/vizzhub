"""Tests for the CycloneDX to SPDX converter."""

import json
from pathlib import Path

from app.modules.sbom.services.cyclonedx import parse_cyclonedx
from app.modules.sbom.services.spdx import cyclonedx_to_spdx

FIXTURE = Path(__file__).parent / "fixtures" / "syft_small.cdx.json"


def test_spdx_packages_and_relationships() -> None:
    bom = json.loads(FIXTURE.read_text())
    spdx = cyclonedx_to_spdx(bom, document_name="api-production-abc1234", namespace="https://x/1")

    assert spdx["spdxVersion"] == "SPDX-2.3"
    assert spdx["dataLicense"] == "CC0-1.0"
    assert spdx["SPDXID"] == "SPDXRef-DOCUMENT"
    assert spdx["name"] == "api-production-abc1234"
    assert spdx["documentNamespace"] == "https://x/1"
    assert spdx["creationInfo"]["creators"] == ["Tool: vizzhub", "Tool: syft 1.4.1"]

    packages = spdx["packages"]
    # nested components are flattened, so the fixture's 9 top-level entries become 11 packages
    assert len(packages) == len(parse_cyclonedx(bom).components) == 11
    assert [p["SPDXID"] for p in packages][:2] == ["SPDXRef-Package-1", "SPDXRef-Package-2"]
    login = packages[0]
    assert login["name"] == "Flask_Login"
    assert login["versionInfo"] == "0.6.3"
    assert login["downloadLocation"] == "NOASSERTION"
    assert login["licenseConcluded"] == "NOASSERTION"
    assert login["licenseDeclared"] == "MIT"
    assert login["externalRefs"] == [
        {
            "referenceCategory": "PACKAGE-MANAGER",
            "referenceType": "purl",
            "referenceLocator": "pkg:pypi/flask-login@0.6.3",
        }
    ]
    no_license = next(p for p in packages if p["name"] == "demo-app")
    assert no_license["licenseDeclared"] == "NOASSERTION"
    assert "versionInfo" not in no_license

    assert len(spdx["relationships"]) == len(packages)
    assert all(
        r["spdxElementId"] == "SPDXRef-DOCUMENT" and r["relationshipType"] == "DESCRIBES"
        for r in spdx["relationships"]
    )
    assert {r["relatedSpdxElement"] for r in spdx["relationships"]} == {
        p["SPDXID"] for p in packages
    }


def _bom(*licenses: list[dict]) -> dict:
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "components": [
            {"name": f"pkg-{i}", "version": "1.0", "licenses": entries}
            for i, entries in enumerate(licenses)
        ],
    }


def _convert(bom: dict) -> dict:
    return cyclonedx_to_spdx(bom, document_name="doc", namespace="https://x/1")


def test_spdx_keeps_valid_ids_and_expressions() -> None:
    spdx = _convert(
        _bom(
            [{"license": {"id": "Apache-2.0"}}],
            [{"expression": "MIT OR Apache-2.0"}],
            [{"expression": "(GPL-2.0-only WITH Classpath-exception-2.0)"}],
            [{"license": {"id": "MIT"}}, {"expression": "BSD-3-Clause OR MIT"}],
            [{"license": {"id": "GPL-2.0+"}}],
        )
    )
    assert [p["licenseDeclared"] for p in spdx["packages"]] == [
        "Apache-2.0",
        "MIT OR Apache-2.0",
        "(GPL-2.0-only WITH Classpath-exception-2.0)",
        "MIT AND (BSD-3-Clause OR MIT)",
        "GPL-2.0+",
    ]
    assert "hasExtractedLicensingInfos" not in spdx


def test_spdx_maps_free_text_names_to_license_refs() -> None:
    spdx = _convert(
        _bom(
            [{"license": {"name": "GPL v2"}}],
            [{"license": {"name": "Custom License"}}, {"license": {"id": "MIT"}}],
            [{"license": {"name": "GPL v2"}}],
            [{"license": {"name": "GPL/v2"}}],
            [{"expression": "MIT OR"}],
        )
    )
    assert [p["licenseDeclared"] for p in spdx["packages"]] == [
        "LicenseRef-GPL-v2",
        "LicenseRef-Custom-License AND MIT",
        "LicenseRef-GPL-v2",
        "LicenseRef-GPL-v2-2",
        "LicenseRef-MIT-OR",
    ]
    assert spdx["hasExtractedLicensingInfos"] == [
        {"licenseId": "LicenseRef-GPL-v2", "extractedText": "GPL v2", "name": "GPL v2"},
        {
            "licenseId": "LicenseRef-Custom-License",
            "extractedText": "Custom License",
            "name": "Custom License",
        },
        {"licenseId": "LicenseRef-GPL-v2-2", "extractedText": "GPL/v2", "name": "GPL/v2"},
        {"licenseId": "LicenseRef-MIT-OR", "extractedText": "MIT OR", "name": "MIT OR"},
    ]
