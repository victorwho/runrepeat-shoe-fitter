from __future__ import annotations

from collections.abc import Iterable
import re
from urllib.parse import urljoin, urlparse

from selectolax.parser import HTMLParser

from .config import Config
from .models import DiscoveredProduct
from .utils import clean_text, parse_float, parse_percent, slugify


BRAND_SITEMAP_EXCLUSIONS = {
    "guides",
    "size-charts",
    "running-shoes",
    "sneakers",
    "training-shoes",
    "basketball-shoes",
    "hiking-footwear",
    "hiking-boots",
    "hiking-shoes",
    "hiking-sandals",
    "tennis-shoes",
    "track-spikes-and-xc",
    "walking-shoes",
    "track-spikes",
    "cross-country-shoes",
}

CATEGORY_BREAK_RE = re.compile(
    r"(sneakers|training shoes|basketball shoes|hiking shoes|hiking boots|"
    r"hiking sandals|tennis shoes|walking shoes|track spikes|cross country shoes)$",
    re.IGNORECASE,
)


def is_allowed_public_url(url: str, config: Config) -> bool:
    parsed = urlparse(url)
    if parsed.netloc and parsed.netloc != urlparse(config.base_url).netloc:
        return False
    if parsed.query:
        return False
    path = parsed.path.rstrip("/")
    if path.startswith("/search") or path.startswith("/redirect"):
        return False
    if path.startswith("/es/") or path.startswith("/uk/"):
        return False
    return True


def parse_main_sitemap_brand_urls(html: str, config: Config) -> list[str]:
    tree = HTMLParser(html)
    brand_urls: list[str] = []
    for anchor in tree.css("a[href^='/sitemap/']"):
        href = anchor.attributes.get("href", "")
        slug = href.removeprefix("/sitemap/").strip("/")
        if not slug or slug in BRAND_SITEMAP_EXCLUSIONS:
            continue
        absolute = urljoin(config.base_url, href)
        if absolute not in brand_urls:
            brand_urls.append(absolute)
    return brand_urls


def parse_brand_sitemap_running_urls(html: str, config: Config) -> list[str]:
    tree = HTMLParser(html)
    urls: list[str] = []
    in_running_section = False
    for anchor in tree.css("a"):
        href = anchor.attributes.get("href")
        text = clean_text(anchor.text()) or ""
        if not href or not href.startswith("/"):
            continue
        lower_text = text.lower()
        if lower_text.endswith("running shoes") and href.startswith("/catalog/"):
            in_running_section = True
            continue
        if in_running_section and CATEGORY_BREAK_RE.search(lower_text):
            break
        if not in_running_section:
            continue
        if href.startswith("/catalog/") or href.startswith("/sitemap/"):
            continue
        absolute = urljoin(config.base_url, href)
        if is_allowed_public_url(absolute, config) and absolute not in urls:
            urls.append(absolute)
    return urls


def parse_catalog_products(html: str, config: Config) -> list[DiscoveredProduct]:
    tree = HTMLParser(html)
    products: list[DiscoveredProduct] = []
    for node in tree.css("li.product_list"):
        title_anchor = node.css_first(".product-name a")
        if title_anchor is None:
            continue
        href = title_anchor.attributes.get("href", "")
        if not href.startswith("/"):
            continue
        slug = slugify(href.strip("/").split("/")[-1])
        url = urljoin(config.base_url, href)
        title = clean_text(title_anchor.text())
        score_node = node.css_first(".corescore-big__score")
        label_node = node.css_first(".corescore-big__text")
        prices = [
            clean_text(text.text())
            for text in node.css(".product-prices span")
            if clean_text(text.text())
        ]
        price_values = [parse_float(text) for text in prices if parse_float(text) is not None]
        msrp = price_values[0] if price_values else None
        current = price_values[1] if len(price_values) > 1 else None
        discount_node = node.css_first(".discount")
        buy_now = node.css_first("a.buy_now_button")
        merchant = None
        offer_url = None
        if buy_now is not None:
            merchant_text = clean_text(buy_now.text()) or ""
            merchant = merchant_text.replace("See on ", "").strip()
            offer_url = buy_now.attributes.get("href")
        products.append(
            DiscoveredProduct(
                slug=slug,
                url=url,
                title=title,
                audience_score=parse_float(score_node.text() if score_node else None),
                audience_label=(
                    clean_text(label_node.text()) if label_node else None
                ),
                price_msrp=msrp,
                price_current=current,
                discount_pct=parse_percent(discount_node.text() if discount_node else None),
                merchant=merchant,
                offer_url=offer_url,
                source="catalog",
            )
        )
    return products


def merge_discovered_products(*groups: Iterable[DiscoveredProduct]) -> dict[str, DiscoveredProduct]:
    merged: dict[str, DiscoveredProduct] = {}
    for group in groups:
        for product in group:
            existing = merged.get(product.slug)
            if existing is None:
                merged[product.slug] = product
                continue
            if existing.title is None:
                existing.title = product.title
            if existing.audience_score is None:
                existing.audience_score = product.audience_score
            if existing.audience_label is None:
                existing.audience_label = product.audience_label
            if existing.price_msrp is None:
                existing.price_msrp = product.price_msrp
            if existing.price_current is None:
                existing.price_current = product.price_current
            if existing.discount_pct is None:
                existing.discount_pct = product.discount_pct
            if existing.merchant is None:
                existing.merchant = product.merchant
            if existing.offer_url is None:
                existing.offer_url = product.offer_url
    return merged
