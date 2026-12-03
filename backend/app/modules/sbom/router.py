"""SBOM module router — aggregates all SBOM sub-routers."""

from fastapi import APIRouter

from app.modules.sbom import models as _models  # noqa: F401  (register tables)
from app.modules.sbom.api import ingest, platform, read, webhook

router = APIRouter()
router.include_router(ingest.router)
router.include_router(webhook.router)
router.include_router(read.router)
router.include_router(platform.router)
