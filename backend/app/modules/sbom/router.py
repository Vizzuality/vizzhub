"""SBOM module router — aggregates all SBOM sub-routers."""

from fastapi import APIRouter

from app.modules.sbom import models as _models  # noqa: F401  (register tables)

router = APIRouter()
