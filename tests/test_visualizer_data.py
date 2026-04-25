from __future__ import annotations

import pytest

from runrepeat_ingest.parsing import parse_product_page
from runrepeat_ingest.storage import Storage
from runrepeat_ingest.visualizer_data import (
    compare_field_matrix,
    compare_metrics_matrix,
    compare_shoes,
    compare_taxonomy_matrix,
    find_similar_fit_shoes,
    fit_comparison,
    list_brands,
    list_numeric_metrics,
    list_shoe_options,
    list_taxonomy_options,
    search_shoes,
    summary_stats,
)

from conftest import load_fixture


def test_visualizer_queries_support_search_filter_rank_and_compare(config) -> None:
    storage = Storage(config)
    try:
        road = parse_product_page(
            load_fixture("product_road.html"),
            "https://runrepeat.com/nike-vomero-18",
            config,
            discovered_msrp=150.0,
            discovered_score=91.0,
            discovered_label="Superb",
        )
        trail = parse_product_page(
            load_fixture("product_trail.html"),
            "https://runrepeat.com/salomon-genesis",
            config,
            discovered_msrp=170.0,
            discovered_score=93.0,
            discovered_label="Superb",
        )
        storage.upsert_shoe_record(road)
        storage.upsert_shoe_record(trail)
        con = storage.con

        assert list_brands(con) == ["Nike", "Salomon"]
        shoe_options = list_shoe_options(con)
        assert len(shoe_options) == 2
        taxonomy = list_taxonomy_options(con)
        assert "Road" in taxonomy["terrain"]
        assert "Trail" in taxonomy["terrain"]

        metrics = list_numeric_metrics(con)
        assert "heel_stack" in metrics
        assert "forefoot_traction" in metrics

        ranked = search_shoes(
            con,
            query="nike",
            sort_by="audience_score",
            sort_direction="desc",
        )
        assert len(ranked) == 1
        assert ranked.iloc[0]["slug"] == "nike-vomero-18"

        filtered = search_shoes(
            con,
            taxonomy_filters={"terrain": ["Trail"]},
            sort_by="metric:forefoot_traction",
            sort_direction="desc",
        )
        assert len(filtered) == 1
        assert filtered.iloc[0]["slug"] == "salomon-genesis"

        with_metric_columns = search_shoes(
            con,
            selected_metric_columns=[
                "energy_return_heel",
                "normalized_energy_return",
                "weight",
            ],
        )
        assert "energy_return_heel" in with_metric_columns.columns
        assert "normalized_energy_return" in with_metric_columns.columns
        assert "weight" in with_metric_columns.columns
        nike_row = with_metric_columns.loc[
            with_metric_columns["slug"] == "nike-vomero-18"
        ].iloc[0]
        assert nike_row["energy_return_heel"] == 56.9
        assert nike_row["weight"] == 10.5
        assert nike_row["normalized_energy_return"] == pytest.approx(
            56.9 / 10.5,
            rel=1e-6,
        )

        similar_fit = find_similar_fit_shoes(con, "salomon-genesis")
        assert not similar_fit.empty
        similar_row = similar_fit.iloc[0]
        assert similar_row["slug"] == "nike-vomero-18"
        assert similar_row["shared_metrics"] >= 3
        assert isinstance(similar_row["closest_deltas"], str)
        assert similar_row["closest_deltas"]
        assert "Drop" not in similar_row["closest_deltas"]

        fit_overview, fit_rows = fit_comparison(
            con,
            "salomon-genesis",
            "nike-vomero-18",
        )
        assert len(fit_overview) == 2
        assert not fit_rows.empty
        drop_row = fit_rows.loc[fit_rows["metric"] == "Drop"].iloc[0]
        assert drop_row["reference_value"] == "8.0 mm"
        assert drop_row["comparison_value"] == "13.9 mm"
        assert drop_row["difference"] == "+5.9 mm"
        weight_row = fit_rows.loc[fit_rows["metric"] == "Weight"].iloc[0]
        assert weight_row["reference_value"] == "10.8 oz"
        assert weight_row["comparison_value"] == "10.5 oz"
        assert weight_row["difference"] == "-0.3 oz"
        energy_row = fit_rows.loc[fit_rows["metric"] == "Energy return"].iloc[0]
        assert energy_row["reference_value"] == "54.0%"
        assert energy_row["comparison_value"] == "56.9%"
        assert energy_row["difference"] == "+2.9 %"
        normalized_row = fit_rows.loc[
            fit_rows["metric"] == "Normalized energy return"
        ].iloc[0]
        assert normalized_row["reference_value"] == "5.0000"
        assert normalized_row["comparison_value"] == "5.4190"
        assert normalized_row["difference"] == "+0.4 %/oz"
        toebox_row = fit_rows.loc[fit_rows["metric"] == "Toebox width"].iloc[0]
        assert toebox_row["reference_value"] == "75.2 mm"
        assert toebox_row["comparison_value"] == "69.6 mm"
        assert toebox_row["difference"] == "-5.6 mm"
        assert "Tight toes" in toebox_row["interpretation"]
        size_row = fit_rows.loc[fit_rows["metric"] == "Stated size"].iloc[0]
        assert size_row["difference"] == "Same"
        assert size_row["interpretation"] == "Same stated size."

        overview, taxonomy_rows, metric_rows = compare_shoes(
            con,
            ["nike-vomero-18", "salomon-genesis"],
        )
        assert len(overview) == 2
        assert not taxonomy_rows.empty
        assert not metric_rows.empty
        assert not compare_field_matrix(overview).empty
        assert not compare_taxonomy_matrix(taxonomy_rows, overview).empty
        assert not compare_metrics_matrix(metric_rows, overview).empty

        stats = summary_stats(con)
        assert stats["shoes_count"] == 2
    finally:
        storage.close()
