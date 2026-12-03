"""CycloneDX to SPDX 2.3 JSON conversion."""

import re
from datetime import UTC, datetime
from typing import Any

from app.modules.sbom.services.cyclonedx import parse_cyclonedx

NO_ASSERTION = "NOASSERTION"

# Conservative: anything this rejects becomes a LicenseRef, which validators always accept.
_SPDX_ID = re.compile(r"[A-Za-z0-9.+-]+")
_OPERATORS = {"AND", "OR", "WITH"}
_EXPRESSION_TOKENS = re.compile(r"\(|\)|[^\s()]+")
_SLUG_UNSAFE = re.compile(r"[^A-Za-z0-9.-]+")


def _is_spdx_expression(value: str) -> bool:
    """True for a single SPDX id or ids joined by AND/OR/WITH, with balanced parentheses."""
    depth = 0
    expect_id = True
    for token in _EXPRESSION_TOKENS.findall(value):
        if token == "(":
            if not expect_id:
                return False
            depth += 1
        elif token == ")":
            if expect_id or depth == 0:
                return False
            depth -= 1
        elif token in _OPERATORS:
            if expect_id:
                return False
            expect_id = True
        elif _SPDX_ID.fullmatch(token):
            if not expect_id:
                return False
            expect_id = False
        else:
            return False
    return depth == 0 and not expect_id


class _LicenseRefs:
    """Maps free-text license names to stable LicenseRef ids within one document."""

    def __init__(self) -> None:
        self._ids: dict[str, str] = {}

    def resolve(self, value: str) -> str:
        if _is_spdx_expression(value):
            return value
        if value not in self._ids:
            slug = _SLUG_UNSAFE.sub("-", value).strip("-.") or "unknown"
            license_id = f"LicenseRef-{slug}"
            taken = set(self._ids.values())
            suffix = 2
            while license_id in taken:
                license_id = f"LicenseRef-{slug}-{suffix}"
                suffix += 1
            self._ids[value] = license_id
        return self._ids[value]

    def extracted_infos(self) -> list[dict[str, str]]:
        return [
            {"licenseId": license_id, "extractedText": name, "name": name}
            for name, license_id in self._ids.items()
        ]


def _declared(licenses: list[str], refs: _LicenseRefs) -> str:
    resolved = [refs.resolve(name) for name in licenses]
    if not resolved:
        return NO_ASSERTION
    if len(resolved) == 1:
        return resolved[0]
    return " AND ".join(f"({r})" if " " in r else r for r in resolved)


def cyclonedx_to_spdx(bom: dict[str, Any], *, document_name: str, namespace: str) -> dict[str, Any]:
    parsed = parse_cyclonedx(bom)
    creators = ["Tool: vizzhub"]
    if parsed.generator:
        creators.append(f"Tool: {parsed.generator}")

    refs = _LicenseRefs()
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
            "licenseDeclared": _declared(component.licenses, refs),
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

    document: dict[str, Any] = {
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
    extracted = refs.extracted_infos()
    if extracted:
        document["hasExtractedLicensingInfos"] = extracted
    return document
