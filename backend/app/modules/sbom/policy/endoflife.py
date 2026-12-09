"""endoflife.date client: release cycles and their end-of-life dates."""

from datetime import date
from typing import Any

import httpx
import structlog

from app.modules.sbom.policy.catalog import CatalogSourceError
from app.modules.sbom.policy.rules import is_valid_line

logger = structlog.get_logger()

ENDOFLIFE_PRODUCTS = {
    "node": "nodejs",
    "python": "python",
    "debian": "debian",
    "ubuntu": "ubuntu",
    "alpine": "alpine-linux",
}
ENDOFLIFE_URL = "https://endoflife.date/api/{product}.json"
_COMPONENT_BY_PRODUCT = {product: component for component, product in ENDOFLIFE_PRODUCTS.items()}


def _parse_eol(value: Any) -> tuple[bool, date | None]:
    """Return (usable, eol). `false` means still supported; `true` carries no date."""
    if value is False:
        return True, None
    if isinstance(value, str):
        try:
            return True, date.fromisoformat(value)
        except ValueError:
            return False, None
    return False, None


async def fetch_cycles(client: httpx.AsyncClient, product: str) -> list[tuple[str, date | None]]:
    try:
        response = await client.get(ENDOFLIFE_URL.format(product=product), timeout=20)
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise CatalogSourceError(f"endoflife.date request failed for {product}") from exc
    if not isinstance(payload, list):
        raise CatalogSourceError(f"endoflife.date returned an unexpected shape for {product}")

    component = _COMPONENT_BY_PRODUCT.get(product, product)
    cycles: list[tuple[str, date | None]] = []
    seen: set[str] = set()
    for entry in payload:
        cycle = entry.get("cycle") if isinstance(entry, dict) else None
        usable, eol = _parse_eol(entry.get("eol")) if isinstance(entry, dict) else (False, None)
        if not isinstance(cycle, str) or not usable or not is_valid_line(component, cycle):
            logger.warning("sbom_catalog_cycle_skipped", product=product, cycle=str(cycle)[:40])
            continue
        if cycle in seen:
            logger.warning(
                "sbom_catalog_cycle_skipped", product=product, cycle=cycle, reason="duplicate"
            )
            continue
        seen.add(cycle)
        cycles.append((cycle, eol))
    return cycles
