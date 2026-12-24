from io import BytesIO
import json

from app.api import storefront


def test_catalog_is_shared_and_cached(client, owner, admin, monkeypatch):
    entries = [
        {"sku": "prism-tower", "name": "Prism RGB Tower", "details": {"theme": "gaming"}},
        {"sku": "other", "name": "Other Light",
         "details": {"images": ["//foreign.invalid/unsafe.webp", "/media/light.webp"]}},
    ]
    requests = []

    class Store:
        def open(self, url, *, timeout):
            requests.append(url)
            return BytesIO(json.dumps(entries).encode())

    monkeypatch.setattr(storefront, "build_opener", lambda *_: Store())
    monkeypatch.setattr(storefront, "_cached_catalog", None)
    monkeypatch.setattr(storefront, "_next_refresh", 0)
    monkeypatch.setattr(storefront.settings, "storefront_base_url", "http://store.test:8080")
    url = "/api/v1/storefront/catalog"

    assert client.get(url).status_code in (401, 403)
    mobile = client.get(url, headers=owner[1])
    portal = client.get(url, headers=admin)
    assert mobile.status_code == portal.status_code == 200
    assert mobile.json() == portal.json()
    products = mobile.json()["products"]
    assert products[0]["theme"] == "gaming"
    assert products[0]["image_url"] == "http://store.test:8080/product-media/prism-tower-photo.webp"
    assert products[1]["image_url"] == "http://store.test:8080/media/light.webp"
    assert requests == ["http://store.test:8080/api/products"]
