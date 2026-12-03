import re

_PRODUCTION_SUFFIXED = re.compile(r"production-[a-z0-9][a-z0-9-]*")


def is_production_environment(name: str | None) -> bool:
    """Case-sensitive match of `production` or `production-<suffix>`."""
    if name is None:
        return False
    return name == "production" or _PRODUCTION_SUFFIXED.fullmatch(name) is not None
