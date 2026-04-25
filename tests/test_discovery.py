from __future__ import annotations

from runrepeat_ingest.discovery import (
    merge_discovered_products,
    parse_brand_sitemap_running_urls,
    parse_catalog_products,
    parse_main_sitemap_brand_urls,
)

from conftest import load_fixture


def test_parse_main_sitemap_brand_urls(config) -> None:
    html = load_fixture("sitemap_main.html")
    urls = parse_main_sitemap_brand_urls(html, config)
    assert urls == [
        "https://runrepeat.com/sitemap/nike",
        "https://runrepeat.com/sitemap/asics",
        "https://runrepeat.com/sitemap/hoka",
    ]


def test_parse_brand_sitemap_running_urls(config) -> None:
    html = load_fixture("sitemap_brand_nike.html")
    urls = parse_brand_sitemap_running_urls(html, config)
    assert urls == [
        "https://runrepeat.com/nike-vomero-18",
        "https://runrepeat.com/nike-pegasus-41",
        "https://runrepeat.com/nike-vaporfly-4",
    ]


def test_parse_catalog_products_and_merge(config) -> None:
    html = load_fixture("catalog_running.html")
    products = parse_catalog_products(html, config)
    assert len(products) == 2
    assert products[0].slug == "nike-vomero-18"
    assert products[0].audience_score == 91.0
    assert products[0].price_msrp == 150.0
    assert products[0].price_current == 99.0
    assert products[0].merchant == "Sports Direct"
    merged = merge_discovered_products(products, [products[0]])
    assert len(merged) == 2
    assert merged["nike-vomero-18"].merchant == "Sports Direct"
