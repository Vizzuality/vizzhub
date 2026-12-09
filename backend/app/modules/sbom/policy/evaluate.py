"""Evaluate SBOM and runtime observations against the POL09 annexes. Pure functions."""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from app.modules.sbom.policy.catalog import Catalog
from app.modules.sbom.policy.rules import (
    OPENSSL_PROHIBITED_MAJOR,
    end_of_support,
    release_line,
)
from app.modules.sbom.services.cyclonedx import normalize_name
from app.modules.sbom.services.versions import compare_versions

UPCOMING_WINDOW_DAYS = 90
SHORT_DEADLINE_DAYS = 30
LONG_DEADLINE_DAYS = 90

RULE_PROHIBITED = "prohibited_library"
RULE_OPENSSL = "openssl_1"
RULE_RUNTIME = "unsupported_runtime"
RULE_BASE_SYSTEM = "unsupported_base_system"

OPENSSL_PACKAGES = frozenset({"openssl", "libssl1.1", "libssl1.0.0", "libssl1.0.2", "libcrypto1.1"})
BASE_SYSTEMS = frozenset({"debian", "ubuntu", "alpine"})
# System packaging only: npm or PyPI packages that happen to be called "openssl" are not
# the OpenSSL library.
OPENSSL_ECOSYSTEMS = frozenset({"deb", "apk", "generic"})

_UPSTREAM_MAJOR = re.compile(r"^(?:\d+:)?(\d+)(?=[.\-+~]|$)")


@dataclass(frozen=True)
class Observation:
    kind: Literal["package", "runtime"]
    ecosystem_or_component: str
    name: str
    version: str | None
    location: str
    source: Literal["deployed", "repository"]


@dataclass(frozen=True)
class Violation:
    rule: str
    subject: str
    detected_version: str | None
    locations: list[str]
    source: str
    end_of_support: date | None
    upcoming: bool


@dataclass(frozen=True)
class _Hit:
    rule: str
    subject: str
    observation: Observation
    end_of_support: date | None = None


def _is_openssl_1(observation: Observation) -> bool:
    if (
        observation.ecosystem_or_component not in OPENSSL_ECOSYSTEMS
        or observation.name.lower() not in OPENSSL_PACKAGES
        or not observation.version
    ):
        return False
    match = _UPSTREAM_MAJOR.match(observation.version.strip())
    return match is not None and int(match.group(1)) == OPENSSL_PROHIBITED_MAJOR


def _package_hits(observation: Observation, catalog: Catalog) -> list[_Hit]:
    hits: list[_Hit] = []
    library = catalog.prohibited.get(
        (observation.ecosystem_or_component, normalize_name(observation.name))
    )
    if library is not None:
        hits.append(_Hit(RULE_PROHIBITED, library, observation))
    if _is_openssl_1(observation):
        hits.append(_Hit(RULE_OPENSSL, "openssl", observation))
    return hits


def _runtime_hit(observation: Observation, today: date, catalog: Catalog) -> _Hit | None:
    component = observation.ecosystem_or_component
    if not observation.version:
        return None
    line = release_line(component, observation.version)
    eol = end_of_support(catalog.windows, component, line) if line else None
    if eol is None or eol > today + timedelta(days=UPCOMING_WINDOW_DAYS):
        return None
    rule = RULE_BASE_SYSTEM if component in BASE_SYSTEMS else RULE_RUNTIME
    return _Hit(rule, component, observation, eol)


def _worst(hits: list[_Hit]) -> _Hit:
    worst = hits[0]
    for hit in hits[1:]:
        if worst.end_of_support is not None and hit.end_of_support is not None:
            if hit.end_of_support < worst.end_of_support:
                worst = hit
        elif (
            hit.observation.version
            and worst.observation.version
            and compare_versions(hit.observation.version, worst.observation.version) < 0
        ):
            worst = hit
    return worst


def evaluate(observations: list[Observation], today: date, catalog: Catalog) -> list[Violation]:
    grouped: dict[tuple[str, str], list[_Hit]] = {}
    for observation in observations:
        hits = (
            _package_hits(observation, catalog)
            if observation.kind == "package"
            else [h]
            if (h := _runtime_hit(observation, today, catalog))
            else []
        )
        for hit in hits:
            grouped.setdefault((hit.rule, hit.subject), []).append(hit)

    violations: list[Violation] = []
    for (rule, subject), hits in sorted(grouped.items()):
        worst = _worst(hits)
        eol = worst.end_of_support
        violations.append(
            Violation(
                rule=rule,
                subject=subject,
                detected_version=worst.observation.version,
                locations=sorted({h.observation.location for h in hits}),
                source=(
                    "deployed"
                    if any(h.observation.source == "deployed" for h in hits)
                    else "repository"
                ),
                end_of_support=eol,
                upcoming=eol is not None and eol >= today,
            )
        )
    return violations


def merge_sources(deployed: list[Observation], repository: list[Observation]) -> list[Observation]:
    deployed_runtimes = {o.ecosystem_or_component for o in deployed if o.kind == "runtime"}
    kept = [
        o
        for o in repository
        if o.kind == "package" or o.ecosystem_or_component not in deployed_runtimes
    ]
    return [*deployed, *kept]


def deadline_for(rule: str, effective_at: date) -> date:
    short = rule in {RULE_PROHIBITED, RULE_OPENSSL}
    return effective_at + timedelta(days=SHORT_DEADLINE_DAYS if short else LONG_DEADLINE_DAYS)


def effective_date(violation: Violation, detected_on: date) -> date:
    if violation.rule in {RULE_RUNTIME, RULE_BASE_SYSTEM} and violation.end_of_support:
        return max(detected_on, violation.end_of_support)
    return detected_on
