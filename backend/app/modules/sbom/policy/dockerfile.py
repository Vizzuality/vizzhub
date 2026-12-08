"""Dockerfile base-image resolution and runtime subjects of an image reference."""

import re
from dataclasses import dataclass

MAX_STAGE_HOPS = 10

_ARG_VALUE = re.compile(r'"(.*)"')
_ALPINE_TOKEN = re.compile(r"alpine(\d++(?:\.\d++)*+)")
_VERSION_TOKEN = re.compile(r"\d++(?:\.\d++)*+")
_ARG_REFERENCE = re.compile(r"\$\{(\w+)\}|\$(\w+)\b")

_DEBIAN_CODENAMES = {"buster": "10", "bullseye": "11", "bookworm": "12", "trixie": "13"}
_UBUNTU_CODENAMES = {"focal": "20.04", "jammy": "22.04", "noble": "24.04"}
_OFFICIAL_IMAGES = frozenset({"node", "python", "debian", "ubuntu", "alpine"})
_LIBRARY_PREFIXES = ("docker.io/library/", "index.docker.io/library/", "library/")


@dataclass(frozen=True)
class RuntimeHit:
    component: str
    version: str


def _substitute(base: str, args: dict[str, str]) -> str:
    """Replace known ARG references, whole names only; unknown ones stay as written."""

    def replace(match: re.Match[str]) -> str:
        return args.get(match.group(1) or match.group(2), match.group(0))

    # Repeat for ARG values that reference earlier ARGs; bounded against cycles.
    for _ in range(MAX_STAGE_HOPS):
        substituted = _ARG_REFERENCE.sub(replace, base)
        if substituted == base:
            break
        base = substituted
    return base


def _parse_stages(dockerfile: str) -> tuple[dict[str, str], dict[str, str], str | None]:
    stages: dict[str, str] = {}
    args: dict[str, str] = {}
    last: str | None = None
    seen_from = False
    for raw in dockerfile.splitlines():
        words = raw.split("#", 1)[0].split()
        if not words:
            continue
        keyword = words[0].lower()
        if keyword == "arg" and not seen_from and len(words) > 1 and "=" in words[1]:
            key, _, value = words[1].partition("=")
            quoted = _ARG_VALUE.fullmatch(value)
            args[key] = quoted.group(1) if quoted else value
        elif keyword == "from":
            seen_from = True
            i = 1
            while i < len(words) and words[i].startswith("--"):
                i += 1
            base = words[i] if i < len(words) else ""
            name = ""
            if i + 2 < len(words) and words[i + 1].lower() == "as":
                name = words[i + 2]
            last = name or f"#{len(stages)}"
            stages[last.lower()] = base
    return stages, args, last


def final_base_image(dockerfile: str, target: str | None = None) -> str | None:
    """Base image of the target (or last) stage, or None when there is nothing to scan."""
    stages, args, last = _parse_stages(dockerfile)
    if last is None:
        return None
    base = stages.get((target or last).lower())
    if not base:
        return None
    for _ in range(MAX_STAGE_HOPS):
        base = _substitute(base, args)
        referenced = stages.get(base.lower())
        if referenced is None:
            break
        base = referenced
    if "$" in base or base.lower() == "scratch" or base.lower() in stages:
        return None
    return base


def _strip_reference(image: str) -> tuple[str, str] | None:
    ref = image.split("@", 1)[0]
    for prefix in _LIBRARY_PREFIXES:
        if ref.startswith(prefix):
            ref = ref[len(prefix) :]
            break
    name, sep, tag = ref.partition(":")
    if not sep or name not in _OFFICIAL_IMAGES or not tag:
        return None
    return name, tag


def _distro_hit(token: str) -> RuntimeHit | None:
    if token in _DEBIAN_CODENAMES:
        return RuntimeHit("debian", _DEBIAN_CODENAMES[token])
    if token in _UBUNTU_CODENAMES:
        return RuntimeHit("ubuntu", _UBUNTU_CODENAMES[token])
    alpine = _ALPINE_TOKEN.fullmatch(token)
    if alpine:
        return RuntimeHit("alpine", alpine.group(1))
    return None


def image_subjects(image: str) -> list[RuntimeHit]:
    """Runtime and OS release lines an official-image reference pins; [] when unknown."""
    parsed = _strip_reference(image)
    if parsed is None:
        return []
    name, tag = parsed
    tokens = tag.split("-")
    hits: list[RuntimeHit] = []
    head = tokens[0]
    if _VERSION_TOKEN.fullmatch(head):
        hits.append(RuntimeHit(name, head))
    elif name in {"debian", "ubuntu"}:
        distro = _distro_hit(head)
        if distro and distro.component == name:
            hits.append(distro)
    if name in {"node", "python"}:
        for token in tokens[1:]:
            distro = _distro_hit(token)
            if distro:
                hits.append(distro)
    return hits
