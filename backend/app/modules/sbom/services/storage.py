"""Raw SBOM storage in the private `sbom/` prefix of the assets bucket.

The prefix is deliberately absent from CloudFront and the bucket read policy:
SBOMs reveal every package in production and are only served through the API.
"""

from app.config import get_settings
from app.core.services.s3 import get_s3_client


def sbom_storage_key(repository_id: int, document_id: object) -> str:
    return f"sbom/{repository_id}/{document_id}.cdx.json.gz"


def put_sbom(key: str, gz_bytes: bytes) -> None:
    get_s3_client().put_object(
        Bucket=get_settings().assets_bucket_name,
        Key=key,
        Body=gz_bytes,
        ContentType="application/gzip",
    )


def get_sbom(key: str) -> bytes:
    """Return the stored SBOM, still gzipped."""
    response = get_s3_client().get_object(Bucket=get_settings().assets_bucket_name, Key=key)
    return response["Body"].read()
