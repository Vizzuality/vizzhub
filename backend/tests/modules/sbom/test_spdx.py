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
