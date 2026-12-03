"""CycloneDX to SPDX 2.3 JSON conversion."""

from datetime import UTC, datetime
from typing import Any

from app.modules.sbom.services.cyclonedx import parse_cyclonedx

NO_ASSERTION = "NOASSERTION"


def cyclonedx_to_spdx(bom: dict[str, Any], *, document_name: str, namespace: str) -> dict[str, Any]:
    parsed = parse_cyclonedx(bom)
    creators = ["Tool: vizzhub"]
    if parsed.generator:
        creators.append(f"Tool: {parsed.generator}")

    packages: list[dict[str, Any]] = []
    relationships: list[dict[str, str]] = []
    for index, component in enumerate(parsed.components, start=1):
        spdx_id = f"SPDXRef-Package-{index}"
        package: dict[str, Any] = {
            "SPDXID": spdx_id,
            "name": component.name,
            "downloadLocation": NO_ASSERTION,
            "filesAnalyzed": False,
            "licenseConcluded": NO_ASSERTION,
            "licenseDeclared": " AND ".join(component.licenses) or NO_ASSERTION,
            "copyrightText": NO_ASSERTION,
        }
        if component.version:
            package["versionInfo"] = component.version
        if component.purl:
            package["externalRefs"] = [
                {
                    "referenceCategory": "PACKAGE-MANAGER",
                    "referenceType": "purl",
                    "referenceLocator": component.purl,
                }
            ]
        packages.append(package)
        relationships.append(
            {
                "spdxElementId": "SPDXRef-DOCUMENT",
                "relationshipType": "DESCRIBES",
                "relatedSpdxElement": spdx_id,
            }
        )

    return {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": document_name,
        "documentNamespace": namespace,
        "creationInfo": {
            "created": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "creators": creators,
        },
        "packages": packages,
        "relationships": relationships,
    }
