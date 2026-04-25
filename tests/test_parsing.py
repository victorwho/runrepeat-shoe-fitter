from __future__ import annotations

import pytest

from runrepeat_ingest.models import OfferRecord
from runrepeat_ingest.parsing import parse_product_page

from conftest import load_fixture


@pytest.mark.parametrize(
    ("fixture_name", "slug", "brand", "model"),
    [
        ("product_road.html", "nike-vomero-18", "Nike", "Nike Vomero 18"),
        ("product_trail.html", "salomon-genesis", "Salomon", "Salomon Genesis"),
        ("product_carbon.html", "nike-vaporfly-4", "Nike", "Nike Vaporfly 4"),
        ("product_budget.html", "nike-revolution-8", "Nike", "Nike Revolution 8"),
        ("product_waterproof.html", "nike-pegasus-41-gtx", "Nike", "Nike Pegasus 41 GTX"),
    ],
)
def test_parse_product_page_structured_core(config, fixture_name, slug, brand, model) -> None:
    html = load_fixture(fixture_name)
    offer = OfferRecord(
        slug=slug,
        merchant="Sports Direct",
        price_current=99.0,
        discount_pct=34.0,
        offer_url="https://merchant.example/product",
    )
    record = parse_product_page(
        html,
        f"https://runrepeat.com/{slug}",
        config,
        discovered_offer=offer,
        discovered_msrp=150.0,
        discovered_score=91.0,
        discovered_label="Superb",
    )
    assert record.slug == slug
    assert record.brand == brand
    assert record.model == model
    assert record.category == "running"
    assert record.audience_score is not None
    assert record.audience_label is not None
    assert record.verdict_short
    assert len(record.pros) >= 2
    assert len(record.cons) >= 2
    assert len(record.metrics) >= 12
    assert len(record.taxonomy) >= 6
    extracted_fields = sum(
        1
        for value in [
            record.slug,
            record.url,
            record.brand,
            record.model,
            record.category,
            record.published_at,
            record.updated_at,
            record.audience_score,
            record.audience_label,
            record.ranking_text,
            record.popularity_text,
            record.price_msrp,
            record.verdict_short,
            record.pros,
            record.cons,
        ]
        if value not in (None, [], "")
    ) + len(record.metrics) + len(record.taxonomy)
    assert extracted_fields >= 25


def test_parse_product_page_normalizes_metrics_and_taxonomy(config) -> None:
    html = load_fixture("product_road.html")
    record = parse_product_page(
        html,
        "https://runrepeat.com/nike-vomero-18",
        config,
        discovered_msrp=150.0,
        discovered_score=91.0,
        discovered_label="Superb",
    )
    metrics = {metric.metric_key: metric for metric in record.metrics}
    taxonomy = {item.attribute_key: item.attribute_value for item in record.taxonomy}
    assert metrics["shock_absorption_heel"].position == "heel"
    assert metrics["forefoot_stack"].position == "forefoot"
    assert metrics["drop"].unit == "mm"
    assert metrics["midsole_softness_in_cold"].unit == "%"
    assert metrics["normalized_energy_return"].unit == "%/oz"
    assert metrics["normalized_energy_return"].position == "overall"
    assert metrics["normalized_energy_return"].value_numeric == pytest.approx(
        56.9 / 10.5,
        rel=1e-6,
    )
    assert taxonomy["size"] == "True to size"
    assert taxonomy["terrain"] == "Road"
    assert taxonomy["arch_support"] == "Neutral"
