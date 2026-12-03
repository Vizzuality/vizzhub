"""Public interface for the SBOM module.

Other modules should import from here, never from SBOM internals.
"""

from app.modules.sbom.scope import sbom_project_scope

__all__ = ["sbom_project_scope"]
