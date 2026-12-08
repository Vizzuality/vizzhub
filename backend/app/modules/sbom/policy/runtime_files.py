"""Runtime version pins read from .nvmrc, package.json, .python-version and friends."""

import json
import re
import tomllib

_VERSION = re.compile(r"\d++(?:\.\d++){0,2}+")
_RUNTIME_TXT = re.compile(r"\s*+python-(\d++(?:\.\d++){0,2}+)\s*+")


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _exact_pin(content: str) -> str | None:
    lines = content.strip().splitlines()
    if not lines:
        return None
    value = lines[0].strip().lstrip("v=")
    return value if _VERSION.fullmatch(value) else ""


def _lowest_allowed(spec: str) -> str | None:
    lowest: str | None = None
    for alternative in spec.split("||"):
        for clause in re.split(r"[,\s]+", alternative.strip()):
            if not clause or clause.startswith(("<", "!=")):
                continue
            match = _VERSION.search(clause)
            if match is None:
                continue
            candidate = match.group(0)
            if lowest is None or _version_key(candidate) < _version_key(lowest):
                lowest = candidate
            break
    return lowest


def node_version_from(nvmrc: str | None, package_json: str | None) -> str | None:
    if nvmrc and nvmrc.strip():
        return _exact_pin(nvmrc) or None
    if not package_json:
        return None
    try:
        data = json.loads(package_json)
    except ValueError:
        return None
    engines = data.get("engines") if isinstance(data, dict) else None
    spec = engines.get("node") if isinstance(engines, dict) else None
    return _lowest_allowed(spec) if isinstance(spec, str) else None


def _requires_python(pyproject: str) -> str | None:
    try:
        data = tomllib.loads(pyproject)
    except tomllib.TOMLDecodeError:
        return None
    project = data.get("project")
    spec = project.get("requires-python") if isinstance(project, dict) else None
    return _lowest_allowed(spec) if isinstance(spec, str) else None


def python_version_from(
    python_version: str | None, pyproject: str | None, runtime_txt: str | None
) -> str | None:
    if python_version and python_version.strip():
        return _exact_pin(python_version) or None
    if pyproject:
        found = _requires_python(pyproject)
        if found:
            return found
    if runtime_txt:
        match = _RUNTIME_TXT.fullmatch(runtime_txt.strip())
        if match:
            return match.group(1)
    return None
