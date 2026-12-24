"""Read the public storefront catalog without sharing device or customer data."""

import json
import re
from threading import Lock
from time import monotonic
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_current_user
from app.core.config import settings

router = APIRouter(prefix="/storefront", tags=["storefront"])
MAX_CATALOG_BYTES = 2 * 1024 * 1024
CACHE_SECONDS = 60
_CACHE_LOCK = Lock()
_cached_catalog = None
_next_refresh = 0.0
_SKU = re.compile(r"[a-z0-9-]{1,64}")
_FIXED_PHOTOS = {
    "custom-plaque": "custom-plaque-front",
    **{sku: f"{sku}-photo" for sku in (
        "pip-bunny", "dozy-bear", "pip-blossom", "prism-tower",
        "pulse-bars", "fold-vase", "color-quest", "pattern-stack",
    )},
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def public_image(origin, path):
    if not isinstance(path, str) or not path or "\\" in path:
        return None
    try:
        parts = urlsplit(path)
    except ValueError:
        return None
    if path.startswith("/") and not path.startswith("//"):
        return urljoin(origin, path)
    if parts.scheme == "https" and parts.hostname and not parts.username and not parts.password:
        return path
    return None


def normalize_catalog(origin, products):
    if not isinstance(products, list):
        raise ValueError("Unexpected storefront catalog response")
    result = {}
    for product in products:
        if not isinstance(product, dict):
            continue
        sku = product.get("sku")
        name = product.get("name")
        if (not isinstance(sku, str) or not _SKU.fullmatch(sku) or
                not isinstance(name, str) or not name.strip()):
            continue
        details = product.get("details")
        details = details if isinstance(details, dict) else {}
        images = details.get("images")
        photo = next(
            (url for path in images if (url := public_image(origin, path))),
            None,
        ) if isinstance(images, list) else None
        if not photo and sku in _FIXED_PHOTOS:
            photo = urljoin(origin, f"/product-media/{_FIXED_PHOTOS[sku]}.webp")
        result[sku] = {
            "sku": sku,
            "name": name[:120],
            "category": str(product.get("category") or "")[:80],
            "theme": str(details.get("theme") or "")[:32],
            "image_url": photo,
        }
    return list(result.values())


@router.get("/catalog", dependencies=[Depends(get_current_user)])
def storefront_catalog():
    global _cached_catalog, _next_refresh
    with _CACHE_LOCK:
        if monotonic() >= _next_refresh:
            origin = settings.storefront_base_url.rstrip("/") + "/"
            try:
                with build_opener(NoRedirect()).open(
                    urljoin(origin, "api/products"), timeout=4
                ) as response:
                    body = response.read(MAX_CATALOG_BYTES + 1)
                if len(body) > MAX_CATALOG_BYTES:
                    raise ValueError("Storefront catalog is too large")
                _cached_catalog = normalize_catalog(origin, json.loads(body))
                _next_refresh = monotonic() + CACHE_SECONDS
            except (OSError, ValueError):
                _next_refresh = monotonic() + 10
        if _cached_catalog is None:
            raise HTTPException(503, "The storefront catalog is unavailable")
        return {"products": _cached_catalog}
