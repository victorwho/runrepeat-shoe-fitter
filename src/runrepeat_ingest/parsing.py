from __future__ import annotations

from datetime import datetime
import json
import re
from urllib.parse import urljoin

from selectolax.parser import HTMLParser

from .config import Config
from .models import MetricRecord, OfferRecord, ShoeRecord, TaxonomyRecord
from .utils import clean_text, content_hash, extract_value_and_unit, parse_date_text, parse_float, slugify


DATE_LINE_RE = re.compile(
    r"On\s+on\s+(?P<published>[A-Za-z]{3,9}\s+\d{1,2},\s+\d{4})\s*-\s*updated\s*(?P<updated>[A-Za-z]{3,9}\s+\d{1,2},\s+\d{4})",
    re.IGNORECASE,
)


def parse_json_ld_product(html: str) -> dict[str, object]:
    tree = HTMLParser(html)
    for script in tree.css("script[type='application/ld+json']"):
        text = clean_text(script.text())
        if not text:
            continue
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and data.get("@type") == "Product":
            return data
    return {}


def parse_nuxt_payload(html: str) -> dict[str, object]:
    match = re.search(
        r"window\.__NUXT__\.config=\{public:\{environment:\"[^\"]+\",baseURL:\"(?P<base>https://[^\"]+)\",apiUrlBrowser:\"(?P<api>https://[^\"]+)\"",
        html,
    )
    if not match:
        return {}
    return {
        "base_url": match.group("base"),
        "api_url_browser": match.group("api"),
    }


def parse_date_line(tree: HTMLParser) -> tuple[datetime | None, datetime | None]:
    haystack = tree.text(separator=" ")
    match = DATE_LINE_RE.search(haystack)
    if not match:
        return None, None
    return (
        parse_date_text(match.group("published")),
        parse_date_text(match.group("updated")),
    )


def parse_awards(tree: HTMLParser) -> tuple[str | None, str | None]:
    ranking_parts: list[str] = []
    popularity_text: str | None = None
    for item in tree.css("#audience_verdict .awards-list__item"):
        text = clean_text(item.text(separator=" "))
        if not text:
            continue
        if "most popular" in text.lower():
            popularity_text = text
        else:
            ranking_parts.append(text)
    return (" | ".join(ranking_parts) if ranking_parts else None, popularity_text)


def parse_verdict_lists(tree: HTMLParser) -> tuple[list[str], list[str], str | None]:
    pros = [clean_text(node.text()) for node in tree.css("#the_good li")]
    cons = [clean_text(node.text()) for node in tree.css("#the_bad li")]
    verdict_node = tree.css_first(".product-intro-verdict + p")
    return (
        [value for value in pros if value],
        [value for value in cons if value],
        clean_text(verdict_node.text(separator=" ") if verdict_node else None),
    )


def parse_lab_table(tree: HTMLParser, slug: str) -> tuple[list[MetricRecord], list[TaxonomyRecord]]:
    table = tree.css_first("#lab-tests + table")
    if table is None:
        return [], []
    metrics: list[MetricRecord] = []
    taxonomy: list[TaxonomyRecord] = []
    current_group: str | None = None
    for row in table.css("tbody tr"):
        header = row.css_first("th")
        if header is None:
            continue
        if header.attributes.get("colspan") == "3":
            current_group = clean_text(header.text(separator=" "))
            continue
        cells = row.css("td")
        if not cells:
            continue
        metric_name = clean_text(header.text(separator=" "))
        raw_value = clean_text(cells[0].text(separator=" "))
        raw_avg = clean_text(cells[1].text(separator=" ")) if len(cells) > 1 else None
        if not metric_name or not raw_value:
            continue
        metric_key = slugify(
            metric_name.replace("(new method)", "").replace("(old method)", "")
        ).replace("-", "_")
        position = None
        lower_name = metric_name.lower()
        if "heel" in lower_name:
            position = "heel"
        elif "forefoot" in lower_name:
            position = "forefoot"
        value_numeric, value_text, unit = extract_value_and_unit(raw_value)
        avg_numeric, _, _ = extract_value_and_unit(raw_avg)
        if value_numeric is None and value_text is not None:
            taxonomy.append(
                TaxonomyRecord(
                    slug=slug,
                    attribute_key=metric_key,
                    attribute_value=value_text,
                )
            )
            continue
        metrics.append(
            MetricRecord(
                slug=slug,
                metric_key=metric_key,
                metric_group=current_group,
                position=position,
                value_numeric=value_numeric,
                value_text=value_text,
                unit=unit,
                comparison_avg=avg_numeric,
                comparison_sample_size=None,
            )
        )
    return metrics, taxonomy


def parse_specs_table(tree: HTMLParser, slug: str) -> list[TaxonomyRecord]:
    specs_heading = tree.css_first("#specs")
    if specs_heading is None:
        return []
    table = specs_heading.next
    while table is not None and table.tag != "div":
        table = table.next
    if table is None:
        return []
    records: list[TaxonomyRecord] = []
    for row in table.css("tr"):
        key_node = row.css_first("th")
        value_node = row.css_first("td")
        if key_node is None or value_node is None:
            continue
        key = clean_text(key_node.text(separator=" "))
        value = clean_text(value_node.text(separator=" "))
        if not key or not value:
            continue
        records.append(
            TaxonomyRecord(
                slug=slug,
                attribute_key=slugify(key.rstrip(":")).replace("-", "_"),
                attribute_value=value,
            )
        )
    return records


def parse_price_from_records(
    metrics: list[MetricRecord],
    taxonomy: list[TaxonomyRecord],
) -> float | None:
    for record in taxonomy:
        if record.attribute_key == "price":
            return parse_float(record.attribute_value)
    for record in metrics:
        if record.metric_key == "price":
            return record.value_numeric
    return None


def derive_metrics(slug: str, metrics: list[MetricRecord]) -> list[MetricRecord]:
    derived: list[MetricRecord] = []
    metric_map = {metric.metric_key: metric for metric in metrics}
    energy_return = metric_map.get("energy_return_heel")
    weight = metric_map.get("weight")
    if (
        energy_return is not None
        and weight is not None
        and energy_return.value_numeric is not None
        and weight.value_numeric not in (None, 0)
    ):
        comparison_avg = None
        if (
            energy_return.comparison_avg is not None
            and weight.comparison_avg not in (None, 0)
        ):
            comparison_avg = energy_return.comparison_avg / weight.comparison_avg
        normalized_value = energy_return.value_numeric / weight.value_numeric
        derived.append(
            MetricRecord(
                slug=slug,
                metric_key="normalized_energy_return",
                metric_group="Derived",
                position="overall",
                value_numeric=normalized_value,
                value_text=f"{normalized_value:.4f}",
                unit="%/oz",
                comparison_avg=comparison_avg,
                comparison_sample_size=None,
            )
        )
    return derived


def parse_product_page(
    html: str,
    url: str,
    config: Config,
    *,
    discovered_offer: OfferRecord | None = None,
    discovered_msrp: float | None = None,
    discovered_score: float | None = None,
    discovered_label: str | None = None,
) -> ShoeRecord:
    tree = HTMLParser(html)
    json_ld = parse_json_ld_product(html)
    _nuxt = parse_nuxt_payload(html)
    slug = slugify(urlparse_slug(url))
    published_at, updated_at = parse_date_line(tree)
    ranking_text, popularity_text = parse_awards(tree)
    pros, cons, verdict_short = parse_verdict_lists(tree)
    metrics, lab_taxonomy = parse_lab_table(tree, slug)
    metrics.extend(derive_metrics(slug, metrics))
    spec_taxonomy = parse_specs_table(tree, slug)
    taxonomy = dedupe_taxonomy([*lab_taxonomy, *spec_taxonomy])

    title_node = tree.css_first("h1")
    title = clean_text(title_node.text(separator=" ") if title_node else None)
    model = clean_text(
        (json_ld.get("name") if isinstance(json_ld, dict) else None)
        or (title[:-7] if title and title.lower().endswith(" review") else title)
    )
    brand = None
    if isinstance(json_ld.get("brand"), dict):
        brand = clean_text(json_ld["brand"].get("name"))
    review = json_ld.get("review") if isinstance(json_ld, dict) else None
    audience_score = None
    if isinstance(review, dict) and isinstance(review.get("reviewRating"), dict):
        audience_score = parse_float(str(review["reviewRating"].get("ratingValue")))
        if verdict_short is None:
            verdict_short = clean_text(review.get("reviewBody"))
    score_label_node = tree.css_first("#audience_verdict .corescore-big__text")
    audience_label = clean_text(score_label_node.text(separator=" ") if score_label_node else None)
    if audience_label:
        audience_label = audience_label.rstrip("!")
    positive = extract_notes(json_ld.get("positiveNotes") if isinstance(json_ld, dict) else None)
    negative = extract_notes(json_ld.get("negativeNotes") if isinstance(json_ld, dict) else None)
    if not pros:
        pros = positive
    if not cons:
        cons = negative
    offers = [discovered_offer] if discovered_offer is not None else []
    return ShoeRecord(
        slug=slug,
        url=urljoin(config.base_url, f"/{slug}"),
        brand=brand,
        model=model,
        category="running",
        published_at=published_at
        or parse_date_text(
            review.get("datePublished") if isinstance(review, dict) else None
        ),
        updated_at=updated_at,
        audience_score=audience_score if audience_score is not None else discovered_score,
        audience_label=audience_label or discovered_label,
        ranking_text=ranking_text,
        popularity_text=popularity_text,
        price_msrp=parse_price_from_records(metrics, taxonomy) or discovered_msrp,
        verdict_short=verdict_short,
        pros=pros,
        cons=cons,
        content_hash=content_hash(html),
        metrics=metrics,
        taxonomy=taxonomy,
        offers=offers,
    )


def extract_notes(data: object) -> list[str]:
    if not isinstance(data, dict):
        return []
    items = data.get("itemListElement")
    if not isinstance(items, list):
        return []
    notes: list[str] = []
    for item in items:
        if isinstance(item, dict):
            note = clean_text(item.get("name"))
            if note:
                notes.append(note)
    return notes


def dedupe_taxonomy(records: list[TaxonomyRecord]) -> list[TaxonomyRecord]:
    seen: set[tuple[str, str]] = set()
    deduped: list[TaxonomyRecord] = []
    for record in records:
        key = (record.attribute_key, record.attribute_value)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(record)
    return deduped


def urlparse_slug(url: str) -> str:
    path = url.split("://", 1)[-1].split("/", 1)[-1]
    return path.split("?", 1)[0].strip("/")
