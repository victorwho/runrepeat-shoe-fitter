from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from .config import Config
from .visualizer_data import (
    DEFAULT_CATALOG_METRICS,
    DEFAULT_COMPARE_METRICS,
    DEFAULT_FACETS,
    compare_field_matrix,
    fit_comparison,
    compare_metrics_matrix,
    compare_shoes,
    compare_taxonomy_matrix,
    connect_readonly,
    database_exists,
    find_similar_fit_shoes,
    list_brands,
    list_numeric_metrics,
    list_shoe_options,
    list_taxonomy_options,
    metric_range,
    search_shoes,
    summary_stats,
)


@st.cache_resource
def get_connection(storage_path: str):
    config = Config.from_env()
    config.storage_path = Path(storage_path)
    return connect_readonly(config)


def main() -> None:
    st.set_page_config(page_title="RunRepeat Visualizer", layout="wide")
    config = Config.from_env()
    st.title("RunRepeat Running-Shoe Visualizer")
    st.caption("Search, filter, rank, and compare the ingested running-shoe dataset.")

    if not database_exists(config):
        st.error(
            f"Database not found at `{config.storage_path}`. Run a backfill first."
        )
        st.code("python -m runrepeat_ingest backfill-running-shoes")
        return

    con = get_connection(str(config.storage_path))
    stats = summary_stats(con)
    metric_one, metric_two, metric_three, metric_four = st.columns(4)
    metric_one.metric("Shoes", stats["shoes_count"])
    metric_two.metric("Brands", stats["brand_count"])
    metric_three.metric("Metric Rows", stats["metric_rows"])
    metric_four.metric("Taxonomy Rows", stats["taxonomy_rows"])

    brands = list_brands(con)
    shoe_options = list_shoe_options(con)
    taxonomy_options = list_taxonomy_options(con, DEFAULT_FACETS)
    numeric_metrics = list_numeric_metrics(con)

    st.sidebar.header("Search And Filter")
    search_query = st.sidebar.text_input("Search shoes", placeholder="Vomero, Pegasus, Salomon...")
    selected_brands = st.sidebar.multiselect("Brands", brands)
    min_score = st.sidebar.slider("Minimum audience score", 0.0, 100.0, 70.0, 1.0)

    price_cap_enabled = st.sidebar.toggle("Cap current price", value=False)
    max_price = None
    if price_cap_enabled:
        max_price = st.sidebar.slider("Maximum price", 0.0, 500.0, 200.0, 5.0)

    selected_taxonomy: dict[str, list[str]] = {}
    for facet in DEFAULT_FACETS:
        options = taxonomy_options.get(facet, [])
        selected = st.sidebar.multiselect(facet.replace("_", " ").title(), options)
        if selected:
            selected_taxonomy[facet] = selected

    st.sidebar.subheader("Metric Filter")
    metric_filter_key = st.sidebar.selectbox(
        "Numeric metric",
        [""] + numeric_metrics,
        format_func=lambda value: value.replace("_", " ").title() if value else "None",
    )
    metric_filter_min = None
    metric_filter_max = None
    if metric_filter_key:
        bounds = metric_range(con, metric_filter_key)
        if bounds:
            metric_filter_min, metric_filter_max = st.sidebar.slider(
                "Metric range",
                min_value=float(bounds[0]),
                max_value=float(bounds[1]),
                value=(float(bounds[0]), float(bounds[1])),
            )

    sort_options = {
        "Audience score": "audience_score",
        "Price": "price",
        "Best value": "best_value",
        "Model": "model",
    }
    for metric_key in numeric_metrics:
        sort_options[f"Metric: {metric_key.replace('_', ' ').title()}"] = f"metric:{metric_key}"
    sort_label = st.sidebar.selectbox("Rank by", list(sort_options.keys()))
    sort_direction = st.sidebar.radio("Direction", ["desc", "asc"], horizontal=True)

    st.sidebar.subheader("Catalog Metrics")
    show_all_metrics = st.sidebar.toggle("Show all metric columns", value=False)
    default_catalog_metrics = [
        metric for metric in DEFAULT_CATALOG_METRICS if metric in numeric_metrics
    ]
    selected_catalog_metrics = st.sidebar.multiselect(
        "Metric columns in catalog",
        options=numeric_metrics,
        default=numeric_metrics if show_all_metrics else default_catalog_metrics,
        format_func=lambda value: value.replace("_", " ").title(),
        disabled=show_all_metrics,
    )
    if show_all_metrics:
        selected_catalog_metrics = numeric_metrics

    shoes = search_shoes(
        con,
        query=search_query,
        brands=selected_brands,
        taxonomy_filters=selected_taxonomy,
        min_score=min_score,
        max_price=max_price,
        metric_filter_key=metric_filter_key or None,
        metric_filter_min=metric_filter_min,
        metric_filter_max=metric_filter_max,
        sort_by=sort_options[sort_label],
        sort_direction=sort_direction,
        selected_metric_columns=selected_catalog_metrics,
    )

    catalog_tab, compare_tab, fit_tab = st.tabs(
        ["Catalog", "Compare", "Fit comparison"]
    )

    with catalog_tab:
        st.subheader("Catalog")
        st.caption(f"{len(shoes)} shoes matched the current filters.")
        st.caption(
            f"{len(selected_catalog_metrics)} metric columns selected out of "
            f"{len(numeric_metrics)} available."
        )
        if shoes.empty:
            st.info("No shoes match the current search and filter state.")
        else:
            display = shoes.copy()
            display["url"] = display["url"].apply(
                lambda value: f"[Open review]({value})" if value else ""
            )
            st.dataframe(
                display,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "audience_score": st.column_config.NumberColumn(format="%.1f"),
                    "current_price": st.column_config.NumberColumn(format="$%.2f"),
                    "price_msrp": st.column_config.NumberColumn(format="$%.2f"),
                    "discount_pct": st.column_config.NumberColumn(format="%.1f%%"),
                    "value_score": st.column_config.NumberColumn(format="%.4f"),
                    "rank_metric_value": st.column_config.NumberColumn(format="%.2f"),
                    "url": st.column_config.LinkColumn("Review"),
                },
            )

    with compare_tab:
        st.subheader("Model Comparison")
        compare_choices = {
            f"{row.model} ({row.brand})": row.slug for row in shoes.itertuples(index=False)
        }
        selected_models = st.multiselect(
            "Pick up to 4 shoes to compare",
            options=list(compare_choices.keys()),
            max_selections=4,
        )
        if not selected_models:
            st.info("Select shoes from the filtered catalog to compare them side by side.")
        else:
            selected_slugs = [compare_choices[label] for label in selected_models]
            compare_metric_choices = st.multiselect(
                "Metrics to include",
                numeric_metrics,
                default=[metric for metric in DEFAULT_COMPARE_METRICS if metric in numeric_metrics],
                format_func=lambda value: value.replace("_", " ").title(),
            )
            overview, taxonomy, metrics = compare_shoes(
                con,
                selected_slugs,
                compare_metrics=compare_metric_choices,
            )
            st.markdown("**Overview**")
            st.dataframe(compare_field_matrix(overview), use_container_width=True)
            taxonomy_matrix = compare_taxonomy_matrix(taxonomy, overview)
            if not taxonomy_matrix.empty:
                st.markdown("**Taxonomy**")
                st.dataframe(taxonomy_matrix, use_container_width=True)
            metrics_matrix = compare_metrics_matrix(metrics, overview)
            if not metrics_matrix.empty:
                st.markdown("**Metrics**")
                st.dataframe(metrics_matrix, use_container_width=True)

    with fit_tab:
        st.subheader("Fit Comparison")
        label_to_slug = {
            f"{row.model} ({row.brand})": row.slug
            for row in shoe_options.itertuples(index=False)
        }
        reference_label = st.selectbox(
            "Reference shoe",
            options=list(label_to_slug.keys()),
            index=None,
            placeholder="Choose the reference shoe",
        )
        if reference_label:
            reference_slug = label_to_slug[reference_label]
            if st.button("Find similar fit shoes", key="find-similar-fit"):
                similar_fit = find_similar_fit_shoes(con, reference_slug)
                st.session_state["fit_recommendations_ref"] = reference_slug
                st.session_state["fit_recommendations"] = similar_fit.to_dict(
                    orient="records"
                )

            recommendation_records = st.session_state.get("fit_recommendations", [])
            recommendation_ref = st.session_state.get("fit_recommendations_ref")
            if recommendation_ref == reference_slug and recommendation_records:
                recommendations_df = pd.DataFrame(recommendation_records)
                recommendations = {
                    f"{item['model']} ({item['brand']})": item["slug"]
                    for item in recommendation_records
                }
                st.markdown("**Similar-fit shoes**")
                st.dataframe(
                    recommendations_df,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "audience_score": st.column_config.NumberColumn(format="%.1f"),
                        "similarity_score": st.column_config.NumberColumn(
                            help="Lower is closer in fit to the reference shoe.",
                            format="%.3f",
                        ),
                        "same_size": st.column_config.CheckboxColumn("Same size"),
                        "same_widths_available": st.column_config.CheckboxColumn(
                            "Same widths"
                        ),
                    },
                )
                comparison_label = st.selectbox(
                    "Comparison shoe",
                    options=list(recommendations.keys()),
                    index=None,
                    placeholder="Choose a shoe from the similar-fit list",
                    key="fit-comparison-select",
                )
            else:
                st.info(
                    "Choose a reference shoe and click `Find similar fit shoes` to build a recommended list."
                )
                comparison_label = None
        else:
            reference_slug = None
            comparison_label = None

        if not reference_label or not comparison_label or reference_slug is None:
            st.info("Select a reference shoe and a recommended comparison shoe.")
        else:
            recommendation_records = st.session_state.get("fit_recommendations", [])
            recommendations = {
                f"{item['model']} ({item['brand']})": item["slug"]
                for item in recommendation_records
            }
            comparison_slug = recommendations[comparison_label]
            fit_overview, fit_rows = fit_comparison(con, reference_slug, comparison_slug)
            if fit_overview.empty or fit_rows.empty:
                st.info("No fit data is available for this comparison.")
            else:
                overview_by_slug = {
                    row.slug: row for row in fit_overview.itertuples(index=False)
                }
                reference_meta = overview_by_slug[reference_slug]
                comparison_meta = overview_by_slug[comparison_slug]
                ref_col, cmp_col = st.columns(2)
                ref_col.markdown("**Reference**")
                ref_col.write(
                    f"{reference_meta.model} ({reference_meta.brand})"
                )
                ref_col.write(
                    f"Audience score: {reference_meta.audience_score:.1f} {reference_meta.audience_label}"
                )
                cmp_col.markdown("**Compared shoe**")
                cmp_col.write(
                    f"{comparison_meta.model} ({comparison_meta.brand})"
                )
                cmp_col.write(
                    f"Audience score: {comparison_meta.audience_score:.1f} {comparison_meta.audience_label}"
                )
                st.caption(
                    "Difference is calculated as comparison shoe minus reference shoe."
                )
                st.dataframe(
                    fit_rows,
                    use_container_width=True,
                    hide_index=True,
                )
