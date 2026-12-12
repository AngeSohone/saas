from __future__ import annotations

from gnango_web.settings import ServiceSettings


class CatalogSettings(ServiceSettings):
    service_name: str = "catalog"
    product_cache_ttl_seconds: int = 300
    # product photos (dev: a local volume served at /media; production: S3-compatible storage)
    media_dir: str = "media"
    media_public_url: str = "http://localhost:5173/media"
