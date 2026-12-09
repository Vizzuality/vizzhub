"""SBOM module router — aggregates all SBOM sub-routers."""

from fastapi import APIRouter

from app.modules.sbom import models as _models  # noqa: F401  (register tables)
from app.modules.sbom.api import (
    collector,
    collector_config,
    ingest,
    platform,
    policy,
    policy_catalog,
    read,
    webhook,
)

router = APIRouter()
router.include_router(ingest.router)
router.include_router(webhook.router)
router.include_router(read.router)
router.include_router(platform.router)
router.include_router(collector_config.router)
router.include_router(collector.router)
router.include_router(policy.router)
router.include_router(policy_catalog.router)
