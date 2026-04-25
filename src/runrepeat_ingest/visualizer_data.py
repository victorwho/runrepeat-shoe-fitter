from __future__ import annotations

from pathlib import Path
from typing import Literal

import duckdb
import pandas as pd

from .config import Config

DEFAULT_FACETS = ["terrain", "arch_support", "pace", "season"]
DEFAULT_COMPARE_METRICS = [
    "shock_absorption_heel",
    "energy_return_heel",
    "normalized_energy_return",
    "heel_stack",
    "forefoot_stack",
    "drop",
    "weight",
    "forefoot_traction",
]

DEFAULT_CATALOG_METRICS = [
    "normalized_energy_return",
    "energy_return_heel",
    "weight",
    "heel_stack",
    "drop",
]

FIT_METRIC_SPECS = [
    {
        "key": "width_fit",
        "label": "Overall fit width",
        "threshold": 1.0,
        "positive": "Roomier overall fit",
        "negative": "Snugger overall fit",
    },
    {
        "key": "toebox_width",
        "label": "Toebox width",
        "threshold": 1.0,
        "positive": "More toe splay room",
        "negative": "Tight toes",
    },
    {
        "key": "toebox_height",
        "label": "Toebox height",
        "threshold": 0.8,
        "positive": "More vertical toe room",
        "negative": "Lower toe volume",
    },
    {
        "key": "midsole_width_forefoot",
        "label": "Forefoot platform width",
        "threshold": 1.0,
        "positive": "Wider forefoot platform",
        "negative": "Narrower forefoot platform",
    },
    {
        "key": "midsole_width_heel",
        "label": "Heel platform width",
        "threshold": 1.0,
        "positive": "Wider heel platform",
        "negative": "Narrower heel platform",
    },
    {
        "key": "tongue_padding",
        "label": "Tongue padding",
        "threshold": 0.5,
        "positive": "More tongue cushioning",
        "negative": "Less tongue cushioning",
    },
    {
        "key": "drop",
        "label": "Drop",
        "threshold": 1.0,
        "positive": "Higher drop",
        "negative": "Lower drop",
    },
    {
        "key": "weight",
        "label": "Weight",
        "threshold": 0.5,
        "positive": "Heavier shoe",
        "negative": "Lighter shoe",
    },
    {
        "key": "energy_return_heel",
        "label": "Energy return",
        "threshold": 2.0,
        "positive": "More energy return",
        "negative": "Less energy return",
    },
    {
        "key": "normalized_energy_return",
        "label": "Normalized energy return",
        "threshold": 0.3,
        "positive": "Better energy return per unit of weight",
        "negative": "Lower energy return per unit of weight",
    },
]

FIT_SIMILARITY_METRIC_KEYS = [
    "width_fit",
    "toebox_width",
    "toebox_height",
    "midsole_width_forefoot",
    "midsole_width_heel",
    "tongue_padding",
]

FIT_TAXONOMY_KEYS = [
    ("size", "Stated size"),
    ("widths_available", "Widths available"),
]


def database_exists(config: Config) -> bool:
    return config.storage_path.exists()


def connect_readonly(config: Config) -> duckdb.DuckDBPyConnection:
    return duckdb.connect(str(config.storage_path), read_only=True)


def latest_offer_cte() -> str:
    return """
    WITH latest_offer AS (
      SELECT slug, merchant, price_current, discount_pct, offer_url, captured_at
      FROM (
        SELECT *,
          ROW_NUMBER() OVER (
            PARTITION BY slug
            ORDER BY captured_at DESC NULLS LAST
          ) AS rn
        FROM shoe_offers
      )
      WHERE rn = 1
    )
    """


def list_brands(con: duckdb.DuckDBPyConnection) -> list[str]:
    rows = con.execute(
        "SELECT DISTINCT brand FROM shoes WHERE brand IS NOT NULL ORDER BY brand"
    ).fetchall()
    return [row[0] for row in rows]


def list_taxonomy_options(
    con: duckdb.DuckDBPyConnection,
    keys: list[str] | None = None,
) -> dict[str, list[str]]:
    if not keys:
        keys = DEFAULT_FACETS
    placeholders = ",".join(["?"] * len(keys))
    rows = con.execute(
        f"""
        SELECT attribute_key, attribute_value
        FROM shoe_taxonomy
        WHERE attribute_key IN ({placeholders})
        GROUP BY 1, 2
        ORDER BY 1, 2
        """,
        keys,
    ).fetchall()
    grouped: dict[str, list[str]] = {key: [] for key in keys}
    for key, value in rows:
        grouped.setdefault(key, []).append(value)
    return grouped


def list_numeric_metrics(con: duckdb.DuckDBPyConnection) -> list[str]:
    rows = con.execute(
        """
        SELECT metric_key
        FROM shoe_metrics
        WHERE value_numeric IS NOT NULL
        GROUP BY metric_key
        ORDER BY metric_key
        """
    ).fetchall()
    return [row[0] for row in rows]


def list_shoe_options(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    return con.execute(
        """
        SELECT slug, model, brand
        FROM shoes
        WHERE model IS NOT NULL
        ORDER BY brand, model
        """
    ).fetchdf()


def summary_stats(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    row = con.execute(
        """
        SELECT
          COUNT(*) AS shoes_count,
          COUNT(DISTINCT brand) AS brand_count,
          (SELECT COUNT(*) FROM shoe_metrics) AS metric_rows,
          (SELECT COUNT(*) FROM shoe_taxonomy) AS taxonomy_rows
        FROM shoes
        """
    ).fetchone()
    return {
        "shoes_count": row[0],
        "brand_count": row[1],
        "metric_rows": row[2],
        "taxonomy_rows": row[3],
    }


def _facet_subquery(attribute_key: str) -> str:
    return (
        "SELECT any_value(attribute_value) "
        "FROM shoe_taxonomy t "
        "WHERE t.slug = s.slug AND t.attribute_key = "
        f"'{attribute_key}'"
    )


def _metric_numeric_subquery(metric_key: str) -> str:
    return (
        "SELECT any_value(value_numeric) "
        "FROM shoe_metrics m "
        "WHERE m.slug = s.slug AND m.metric_key = "
        f"'{metric_key}'"
    )


def search_shoes(
    con: duckdb.DuckDBPyConnection,
    *,
    query: str = "",
    brands: list[str] | None = None,
    taxonomy_filters: dict[str, list[str]] | None = None,
    min_score: float | None = None,
    max_price: float | None = None,
    metric_filter_key: str | None = None,
    metric_filter_min: float | None = None,
    metric_filter_max: float | None = None,
    sort_by: str = "audience_score",
    sort_direction: Literal["asc", "desc"] = "desc",
    selected_metric_columns: list[str] | None = None,
    limit: int = 250,
) -> pd.DataFrame:
    taxonomy_filters = taxonomy_filters or {}
    selected_metric_columns = selected_metric_columns or []
    params: list[object] = []
    where_clauses = ["1=1"]
    rank_join = ""
    metric_select = "NULL::DOUBLE AS rank_metric_value"
    dynamic_metric_select = ""

    if query:
        where_clauses.append(
            "(lower(s.model) LIKE ? OR lower(s.brand) LIKE ? OR lower(s.slug) LIKE ?)"
        )
        like = f"%{query.lower()}%"
        params.extend([like, like, like])

    if brands:
        placeholders = ",".join(["?"] * len(brands))
        where_clauses.append(f"s.brand IN ({placeholders})")
        params.extend(brands)

    if min_score is not None:
        where_clauses.append("COALESCE(s.audience_score, 0) >= ?")
        params.append(min_score)

    if max_price is not None:
        where_clauses.append("COALESCE(lo.price_current, s.price_msrp) <= ?")
        params.append(max_price)

    for index, (key, values) in enumerate(taxonomy_filters.items()):
        if not values:
            continue
        placeholders = ",".join(["?"] * len(values))
        alias = f"tf_{index}"
        where_clauses.append(
            f"""
            EXISTS (
              SELECT 1
              FROM shoe_taxonomy {alias}
              WHERE {alias}.slug = s.slug
                AND {alias}.attribute_key = ?
                AND {alias}.attribute_value IN ({placeholders})
            )
            """
        )
        params.append(key)
        params.extend(values)

    if metric_filter_key and metric_filter_min is not None and metric_filter_max is not None:
        where_clauses.append(
            """
            EXISTS (
              SELECT 1
              FROM shoe_metrics mf
              WHERE mf.slug = s.slug
                AND mf.metric_key = ?
                AND mf.value_numeric BETWEEN ? AND ?
            )
            """
        )
        params.extend([metric_filter_key, metric_filter_min, metric_filter_max])

    if sort_by.startswith("metric:"):
        metric_key = sort_by.split(":", 1)[1]
        rank_join = """
        LEFT JOIN (
          SELECT slug, any_value(value_numeric) AS rank_metric_value
          FROM shoe_metrics
          WHERE metric_key = ?
          GROUP BY slug
        ) rank_metric ON rank_metric.slug = s.slug
        """
        metric_select = "rank_metric.rank_metric_value AS rank_metric_value"
        params.insert(0, metric_key)
        order_sql = f"rank_metric_value {sort_direction.upper()} NULLS LAST"
    elif sort_by == "price":
        order_sql = f"current_price {sort_direction.upper()} NULLS LAST"
    elif sort_by == "best_value":
        order_sql = "value_score DESC NULLS LAST"
    elif sort_by == "model":
        order_sql = f"s.model {sort_direction.upper()} NULLS LAST"
    else:
        order_sql = f"s.{sort_by} {sort_direction.upper()} NULLS LAST"

    metric_selects: list[str] = []
    for metric_key in selected_metric_columns:
        metric_selects.append(
            f"({_metric_numeric_subquery(metric_key)}) AS {metric_key}"
        )
    if metric_selects:
        dynamic_metric_select = ",\n          " + ",\n          ".join(metric_selects)

    sql = (
        latest_offer_cte()
        + f"""
        SELECT
          s.slug,
          s.model,
          s.brand,
          s.url,
          s.audience_score,
          s.audience_label,
          COALESCE(lo.price_current, s.price_msrp) AS current_price,
          s.price_msrp,
          lo.merchant,
          lo.discount_pct,
          s.ranking_text,
          s.popularity_text,
          ({_facet_subquery("terrain")}) AS terrain,
          ({_facet_subquery("arch_support")}) AS arch_support,
          ({_facet_subquery("pace")}) AS pace,
          ({_facet_subquery("season")}) AS season,
          CASE
            WHEN COALESCE(lo.price_current, s.price_msrp) IS NULL
              OR COALESCE(lo.price_current, s.price_msrp) = 0
              OR s.audience_score IS NULL
            THEN NULL
            ELSE ROUND(s.audience_score / COALESCE(lo.price_current, s.price_msrp), 4)
          END AS value_score,
          {metric_select}{dynamic_metric_select}
        FROM shoes s
        LEFT JOIN latest_offer lo ON lo.slug = s.slug
        {rank_join}
        WHERE {' AND '.join(where_clauses)}
        ORDER BY {order_sql}, s.model ASC
        LIMIT {limit}
        """
    )
    return con.execute(sql, params).fetchdf()


def metric_range(
    con: duckdb.DuckDBPyConnection,
    metric_key: str,
) -> tuple[float, float] | None:
    row = con.execute(
        """
        SELECT MIN(value_numeric), MAX(value_numeric)
        FROM shoe_metrics
        WHERE metric_key = ? AND value_numeric IS NOT NULL
        """,
        [metric_key],
    ).fetchone()
    if row is None or row[0] is None or row[1] is None:
        return None
    return float(row[0]), float(row[1])


def compare_shoes(
    con: duckdb.DuckDBPyConnection,
    slugs: list[str],
    compare_metrics: list[str] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    if not slugs:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
    compare_metrics = compare_metrics or DEFAULT_COMPARE_METRICS
    slug_placeholders = ",".join(["?"] * len(slugs))
    overview = con.execute(
        latest_offer_cte()
        + f"""
        SELECT
          s.slug,
          s.model,
          s.brand,
          s.audience_score,
          s.audience_label,
          COALESCE(lo.price_current, s.price_msrp) AS current_price,
          s.price_msrp,
          lo.merchant,
          s.ranking_text,
          s.popularity_text,
          s.verdict_short
        FROM shoes s
        LEFT JOIN latest_offer lo ON lo.slug = s.slug
        WHERE s.slug IN ({slug_placeholders})
        ORDER BY s.model
        """,
        slugs,
    ).fetchdf()
    taxonomy = con.execute(
        f"""
        SELECT slug, attribute_key, attribute_value
        FROM shoe_taxonomy
        WHERE slug IN ({slug_placeholders})
        ORDER BY attribute_key, slug
        """,
        slugs,
    ).fetchdf()
    metric_params = list(slugs)
    metric_clause = ""
    if compare_metrics:
        metric_placeholders = ",".join(["?"] * len(compare_metrics))
        metric_clause = f" AND metric_key IN ({metric_placeholders})"
        metric_params.extend(compare_metrics)
    metrics = con.execute(
        f"""
        SELECT slug, metric_key, metric_group, position, value_numeric, value_text, unit
        FROM shoe_metrics
        WHERE slug IN ({slug_placeholders})
        {metric_clause}
        ORDER BY metric_group, metric_key, slug
        """,
        metric_params,
    ).fetchdf()
    return overview, taxonomy, metrics


def compare_field_matrix(overview: pd.DataFrame) -> pd.DataFrame:
    if overview.empty:
        return overview
    fields = [
        "brand",
        "audience_score",
        "audience_label",
        "current_price",
        "price_msrp",
        "merchant",
        "ranking_text",
        "popularity_text",
        "verdict_short",
    ]
    return overview.set_index("model")[fields].transpose()


def compare_taxonomy_matrix(taxonomy: pd.DataFrame, overview: pd.DataFrame) -> pd.DataFrame:
    if taxonomy.empty or overview.empty:
        return pd.DataFrame()
    slug_to_model = overview.set_index("slug")["model"].to_dict()
    table = taxonomy.copy()
    table["model"] = table["slug"].map(slug_to_model)
    pivot = table.pivot_table(
        index="attribute_key",
        columns="model",
        values="attribute_value",
        aggfunc="first",
    )
    return pivot.sort_index()


def compare_metrics_matrix(metrics: pd.DataFrame, overview: pd.DataFrame) -> pd.DataFrame:
    if metrics.empty or overview.empty:
        return pd.DataFrame()
    slug_to_model = overview.set_index("slug")["model"].to_dict()
    table = metrics.copy()
    table["model"] = table["slug"].map(slug_to_model)
    table["metric_label"] = table["metric_key"]
    pivot = table.pivot_table(
        index="metric_label",
        columns="model",
        values="value_text",
        aggfunc="first",
    )
    return pivot.sort_index()


def fit_comparison(
    con: duckdb.DuckDBPyConnection,
    reference_slug: str,
    comparison_slug: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    shoe_rows = con.execute(
        """
        SELECT slug, model, brand, audience_score, audience_label
        FROM shoes
        WHERE slug IN (?, ?)
        ORDER BY model
        """,
        [reference_slug, comparison_slug],
    ).fetchdf()
    metric_keys = [spec["key"] for spec in FIT_METRIC_SPECS]
    metric_placeholders = ",".join(["?"] * len(metric_keys))
    metric_rows = con.execute(
        f"""
        SELECT slug, metric_key, value_numeric, value_text, unit
        FROM shoe_metrics
        WHERE slug IN (?, ?)
          AND metric_key IN ({metric_placeholders})
        """,
        [reference_slug, comparison_slug, *metric_keys],
    ).fetchdf()
    taxonomy_rows = con.execute(
        """
        SELECT slug, attribute_key, attribute_value
        FROM shoe_taxonomy
        WHERE slug IN (?, ?)
          AND attribute_key IN ('size', 'widths_available')
        """,
        [reference_slug, comparison_slug],
    ).fetchdf()

    metric_lookup: dict[tuple[str, str], dict[str, object]] = {}
    for row in metric_rows.to_dict(orient="records"):
        metric_lookup[(row["slug"], row["metric_key"])] = row
    taxonomy_lookup: dict[tuple[str, str], str] = {}
    for row in taxonomy_rows.to_dict(orient="records"):
        taxonomy_lookup[(row["slug"], row["attribute_key"])] = row["attribute_value"]

    fit_rows: list[dict[str, object]] = []
    for spec in FIT_METRIC_SPECS:
        reference = metric_lookup.get((reference_slug, spec["key"]))
        comparison = metric_lookup.get((comparison_slug, spec["key"]))
        fit_rows.append(
            _build_numeric_fit_row(
                spec=spec,
                reference=reference,
                comparison=comparison,
            )
        )
    for taxonomy_key, label in FIT_TAXONOMY_KEYS:
        fit_rows.append(
            _build_taxonomy_fit_row(
                label=label,
                taxonomy_key=taxonomy_key,
                reference_value=taxonomy_lookup.get((reference_slug, taxonomy_key)),
                comparison_value=taxonomy_lookup.get((comparison_slug, taxonomy_key)),
            )
        )
    return shoe_rows, pd.DataFrame(fit_rows)


def find_similar_fit_shoes(
    con: duckdb.DuckDBPyConnection,
    reference_slug: str,
    *,
    limit: int = 15,
    min_shared_metrics: int = 3,
) -> pd.DataFrame:
    metric_keys = FIT_SIMILARITY_METRIC_KEYS
    metric_placeholders = ",".join(["?"] * len(metric_keys))
    metric_rows = con.execute(
        f"""
        SELECT slug, metric_key, value_numeric
        FROM shoe_metrics
        WHERE metric_key IN ({metric_placeholders})
          AND value_numeric IS NOT NULL
        """,
        metric_keys,
    ).fetchdf()
    if metric_rows.empty:
        return pd.DataFrame()

    metric_pivot = metric_rows.pivot_table(
        index="slug",
        columns="metric_key",
        values="value_numeric",
        aggfunc="first",
    )
    if reference_slug not in metric_pivot.index:
        return pd.DataFrame()

    taxonomy_rows = con.execute(
        """
        SELECT slug, attribute_key, attribute_value
        FROM shoe_taxonomy
        WHERE attribute_key IN ('size', 'widths_available')
        """
    ).fetchdf()
    taxonomy_pivot = pd.DataFrame()
    if not taxonomy_rows.empty:
        taxonomy_pivot = taxonomy_rows.pivot_table(
            index="slug",
            columns="attribute_key",
            values="attribute_value",
            aggfunc="first",
        )

    shoe_rows = con.execute(
        """
        SELECT slug, model, brand, audience_score, audience_label
        FROM shoes
        """
    ).fetchdf()
    shoe_lookup = shoe_rows.set_index("slug")
    reference = metric_pivot.loc[reference_slug]
    results: list[dict[str, object]] = []

    for slug, row in metric_pivot.iterrows():
        if slug == reference_slug or slug not in shoe_lookup.index:
            continue
        shared_specs: list[dict[str, object]] = []
        for spec in FIT_METRIC_SPECS:
            if spec["key"] not in FIT_SIMILARITY_METRIC_KEYS:
                continue
            ref_value = reference.get(spec["key"])
            cmp_value = row.get(spec["key"])
            if pd.isna(ref_value) or pd.isna(cmp_value):
                continue
            delta = float(cmp_value) - float(ref_value)
            normalized_delta = abs(delta) / float(spec["threshold"])
            shared_specs.append(
                {
                    "label": spec["label"],
                    "delta": delta,
                    "normalized_delta": normalized_delta,
                }
            )
        if len(shared_specs) < min_shared_metrics:
            continue
        similarity_score = sum(item["normalized_delta"] for item in shared_specs) / len(
            shared_specs
        )
        closest = sorted(shared_specs, key=lambda item: item["normalized_delta"])[:3]
        summary = "; ".join(
            [
                f"{item['label']}: {item['delta']:+.1f} mm"
                if "width" in item["label"].lower() or "height" in item["label"].lower()
                or "padding" in item["label"].lower()
                else f"{item['label']}: {item['delta']:+.1f}"
                for item in closest
            ]
        )
        same_size = False
        same_widths = False
        if not taxonomy_pivot.empty and reference_slug in taxonomy_pivot.index and slug in taxonomy_pivot.index:
            same_size = (
                taxonomy_pivot.loc[reference_slug].get("size")
                == taxonomy_pivot.loc[slug].get("size")
            )
            same_widths = (
                taxonomy_pivot.loc[reference_slug].get("widths_available")
                == taxonomy_pivot.loc[slug].get("widths_available")
            )

        shoe = shoe_lookup.loc[slug]
        results.append(
            {
                "slug": slug,
                "model": shoe["model"],
                "brand": shoe["brand"],
                "audience_score": shoe["audience_score"],
                "audience_label": shoe["audience_label"],
                "similarity_score": round(similarity_score, 3),
                "shared_metrics": len(shared_specs),
                "same_size": same_size,
                "same_widths_available": same_widths,
                "closest_deltas": summary,
            }
        )

    if not results:
        return pd.DataFrame()
    result_df = pd.DataFrame(results).sort_values(
        by=["similarity_score", "shared_metrics", "model"],
        ascending=[True, False, True],
    )
    return result_df.head(limit).reset_index(drop=True)


def _build_numeric_fit_row(
    *,
    spec: dict[str, object],
    reference: dict[str, object] | None,
    comparison: dict[str, object] | None,
) -> dict[str, object]:
    reference_text = reference["value_text"] if reference else None
    comparison_text = comparison["value_text"] if comparison else None
    reference_numeric = reference["value_numeric"] if reference else None
    comparison_numeric = comparison["value_numeric"] if comparison else None
    unit = reference["unit"] if reference and reference["unit"] else (
        comparison["unit"] if comparison else None
    )
    if reference_numeric is None or comparison_numeric is None:
        return {
            "metric": spec["label"],
            "reference_value": reference_text,
            "comparison_value": comparison_text,
            "difference": None,
            "interpretation": "Missing fit data for one of the shoes.",
        }
    delta = float(comparison_numeric) - float(reference_numeric)
    threshold = float(spec["threshold"])
    if abs(delta) < threshold:
        interpretation = f"Very similar ({delta:+.1f} {unit or ''})".strip()
    elif delta > 0:
        interpretation = f"{spec['positive']} ({delta:+.1f} {unit or ''} vs reference)"
    else:
        interpretation = f"{spec['negative']} ({delta:+.1f} {unit or ''} vs reference)"
    return {
        "metric": spec["label"],
        "reference_value": reference_text,
        "comparison_value": comparison_text,
        "difference": f"{delta:+.1f} {unit or ''}".strip(),
        "interpretation": interpretation,
    }


def _build_taxonomy_fit_row(
    *,
    label: str,
    taxonomy_key: str,
    reference_value: str | None,
    comparison_value: str | None,
) -> dict[str, object]:
    if reference_value is None or comparison_value is None:
        interpretation = "Missing fit taxonomy data for one of the shoes."
        difference = None
    elif reference_value == comparison_value:
        if taxonomy_key == "size":
            interpretation = "Same stated size."
        else:
            interpretation = "Same width options."
        difference = "Same"
    else:
        if taxonomy_key == "size":
            interpretation = (
                f"Different stated size: {comparison_value} vs {reference_value}."
            )
        else:
            interpretation = (
                f"Different width options: {comparison_value} vs {reference_value}."
            )
        difference = "Different"
    return {
        "metric": label,
        "reference_value": reference_value,
        "comparison_value": comparison_value,
        "difference": difference,
        "interpretation": interpretation,
    }
