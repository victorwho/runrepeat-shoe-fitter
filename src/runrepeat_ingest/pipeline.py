from __future__ import annotations

from pathlib import Path

import orjson

from .client import RunRepeatClient
from .config import Config
from .discovery import (
    is_allowed_public_url,
    merge_discovered_products,
    parse_brand_sitemap_running_urls,
    parse_catalog_products,
    parse_main_sitemap_brand_urls,
)
from .licensed_feed import import_licensed_feed
from .models import DiscoveredProduct, OfferRecord
from .parsing import parse_product_page
from .storage import Storage
from .utils import content_hash


async def discover_running_shoes(
    config: Config,
    storage: Storage,
    *,
    catalog_pages: int | None = None,
) -> dict[str, DiscoveredProduct]:
    discovered_from_catalog: list[DiscoveredProduct] = []
    discovered_from_sitemaps: list[DiscoveredProduct] = []
    async with RunRepeatClient(config) as client:
        page = 1
        while True:
            if catalog_pages is not None and page > catalog_pages:
                break
            suffix = "" if page == 1 else f"?page={page}"
            result = await client.get(f"{config.base_url}/catalog/running-shoes{suffix}")
            products = parse_catalog_products(result.text, config)
            if not products:
                break
            discovered_from_catalog.extend(products)
            page += 1

        sitemap = await client.get(f"{config.base_url}/sitemap")
        brand_urls = parse_main_sitemap_brand_urls(sitemap.text, config)
        for result in await client.fetch_many(brand_urls):
            urls = parse_brand_sitemap_running_urls(result.text, config)
            discovered_from_sitemaps.extend(
                [
                    DiscoveredProduct(
                        slug=url.rstrip("/").split("/")[-1],
                        url=url,
                        source="brand_sitemap",
                    )
                    for url in urls
                ]
            )
    merged = merge_discovered_products(discovered_from_catalog, discovered_from_sitemaps)
    for product in merged.values():
        storage.upsert_crawl_state(
            url=product.url,
            slug=product.slug,
            content_hash=None,
            parsed_ok=False,
            http_status=200,
        )
    return merged


async def backfill_running_shoes(
    config: Config,
    storage: Storage,
    *,
    catalog_pages: int | None = None,
    limit: int | None = None,
) -> dict[str, object]:
    imported_feed: dict[str, int] | None = None
    if config.licensed_feed_path and config.licensed_feed_path.exists():
        imported_feed = import_licensed_feed(storage.con, config.licensed_feed_path)

    discovered = await discover_running_shoes(config, storage, catalog_pages=catalog_pages)
    products = list(discovered.values())
    if limit is not None:
        products = products[:limit]

    parsed_count = 0
    failures: list[str] = []
    async with RunRepeatClient(config) as client:
        results = await client.fetch_many(
            [
                product.url
                for product in products
                if is_allowed_public_url(product.url, config)
            ]
        )
        for product, result in zip(products, results, strict=True):
            html_hash = content_hash(result.text)
            storage.persist_raw_page(
                url=product.url,
                fetched_at=result.fetched_at,
                status_code=result.status_code,
                content_hash=html_hash,
                html=result.text,
            )
            try:
                offer = None
                if any([product.merchant, product.price_current, product.offer_url]):
                    offer = OfferRecord(
                        slug=product.slug,
                        merchant=product.merchant,
                        price_current=product.price_current,
                        discount_pct=product.discount_pct,
                        offer_url=product.offer_url,
                    )
                record = parse_product_page(
                    result.text,
                    product.url,
                    config,
                    discovered_offer=offer,
                    discovered_msrp=product.price_msrp,
                    discovered_score=product.audience_score,
                    discovered_label=product.audience_label,
                )
                storage.upsert_shoe_record(record)
                storage.upsert_crawl_state(
                    url=product.url,
                    slug=product.slug,
                    content_hash=record.content_hash,
                    parsed_ok=True,
                    http_status=result.status_code,
                )
                parsed_count += 1
            except Exception:  # noqa: BLE001
                failures.append(product.url)
                storage.upsert_crawl_state(
                    url=product.url,
                    slug=product.slug,
                    content_hash=html_hash,
                    parsed_ok=False,
                    http_status=result.status_code,
                )

    return {
        "discovered": len(discovered),
        "attempted": len(products),
        "parsed": parsed_count,
        "failed": len(failures),
        "failures": failures,
        "licensed_feed_import": imported_feed or {},
    }


async def sync_running_shoes(config: Config, storage: Storage, mode: str = "daily") -> dict[str, object]:
    if mode == "daily":
        discovered = await discover_running_shoes(config, storage, catalog_pages=3)
        products = list(discovered.values())
    elif mode == "weekly":
        urls = storage.urls_due_for_refresh(30)
        products = [
            DiscoveredProduct(slug=url.split("/")[-1], url=url, source="weekly_refresh")
            for url in urls
        ]
    elif mode == "monthly":
        discovered = await discover_running_shoes(config, storage, catalog_pages=None)
        products = list(discovered.values())
    else:
        raise ValueError(f"Unsupported sync mode: {mode}")

    changed = 0
    failures: list[str] = []
    async with RunRepeatClient(config) as client:
        results = await client.fetch_many(
            [
                product.url
                for product in products
                if is_allowed_public_url(product.url, config)
            ]
        )
        for product, result in zip(products, results, strict=True):
            new_hash = content_hash(result.text)
            if storage.current_hash(product.url) == new_hash and mode != "monthly":
                storage.upsert_crawl_state(
                    url=product.url,
                    slug=product.slug,
                    content_hash=new_hash,
                    parsed_ok=True,
                    http_status=result.status_code,
                )
                continue
            storage.persist_raw_page(
                url=product.url,
                fetched_at=result.fetched_at,
                status_code=result.status_code,
                content_hash=new_hash,
                html=result.text,
            )
            try:
                offer = None
                if any([product.merchant, product.price_current, product.offer_url]):
                    offer = OfferRecord(
                        slug=product.slug,
                        merchant=product.merchant,
                        price_current=product.price_current,
                        discount_pct=product.discount_pct,
                        offer_url=product.offer_url,
                    )
                record = parse_product_page(
                    result.text,
                    product.url,
                    config,
                    discovered_offer=offer,
                    discovered_msrp=product.price_msrp,
                    discovered_score=product.audience_score,
                    discovered_label=product.audience_label,
                )
                storage.upsert_shoe_record(record)
                storage.upsert_crawl_state(
                    url=product.url,
                    slug=product.slug,
                    content_hash=record.content_hash,
                    parsed_ok=True,
                    http_status=result.status_code,
                )
                changed += 1
            except Exception:  # noqa: BLE001
                failures.append(product.url)
                storage.upsert_crawl_state(
                    url=product.url,
                    slug=product.slug,
                    content_hash=new_hash,
                    parsed_ok=False,
                    http_status=result.status_code,
                )
    return {
        "mode": mode,
        "attempted": len(products),
        "changed_or_new": changed,
        "failed": len(failures),
        "failures": failures,
    }


def export_running_shoes(config: Config, storage: Storage, fmt: str) -> dict[str, object]:
    files = storage.export(config.output_path, fmt)
    return {"format": fmt, "files": [str(path) for path in files]}


def validate_running_shoes(storage: Storage) -> dict[str, object]:
    return storage.validate()


def dump_result(result: dict[str, object]) -> None:
    print(orjson.dumps(result, option=orjson.OPT_INDENT_2).decode("utf-8"))
