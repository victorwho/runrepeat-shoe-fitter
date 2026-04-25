from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(slots=True)
class FetchResult:
    url: str
    final_url: str
    status_code: int
    text: str
    fetched_at: datetime


@dataclass(slots=True)
class DiscoveredProduct:
    slug: str
    url: str
    title: str | None = None
    audience_score: float | None = None
    audience_label: str | None = None
    price_msrp: float | None = None
    price_current: float | None = None
    discount_pct: float | None = None
    merchant: str | None = None
    offer_url: str | None = None
    source: str = "catalog"


@dataclass(slots=True)
class MetricRecord:
    slug: str
    metric_key: str
    metric_group: str | None
    position: str | None
    value_numeric: float | None
    value_text: str | None
    unit: str | None
    comparison_avg: float | None
    comparison_sample_size: int | None


@dataclass(slots=True)
class TaxonomyRecord:
    slug: str
    attribute_key: str
    attribute_value: str


@dataclass(slots=True)
class OfferRecord:
    slug: str
    merchant: str | None
    price_current: float | None
    discount_pct: float | None
    offer_url: str | None
    captured_at: datetime = field(default_factory=utcnow)


@dataclass(slots=True)
class ShoeRecord:
    slug: str
    url: str
    brand: str | None
    model: str | None
    category: str
    published_at: datetime | None
    updated_at: datetime | None
    audience_score: float | None
    audience_label: str | None
    ranking_text: str | None
    popularity_text: str | None
    price_msrp: float | None
    verdict_short: str | None
    pros: list[str]
    cons: list[str]
    source_kind: str = "public_crawl"
    content_hash: str | None = None
    captured_at: datetime = field(default_factory=utcnow)
    metrics: list[MetricRecord] = field(default_factory=list)
    taxonomy: list[TaxonomyRecord] = field(default_factory=list)
    offers: list[OfferRecord] = field(default_factory=list)

    def as_row(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "url": self.url,
            "brand": self.brand,
            "model": self.model,
            "category": self.category,
            "published_at": self.published_at,
            "updated_at": self.updated_at,
            "audience_score": self.audience_score,
            "audience_label": self.audience_label,
            "ranking_text": self.ranking_text,
            "popularity_text": self.popularity_text,
            "price_msrp": self.price_msrp,
            "verdict_short": self.verdict_short,
            "pros": self.pros,
            "cons": self.cons,
            "captured_at": self.captured_at,
            "source_kind": self.source_kind,
            "content_hash": self.content_hash,
        }
