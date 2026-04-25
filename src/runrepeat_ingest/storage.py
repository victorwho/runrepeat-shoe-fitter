from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import duckdb
import orjson

from .config import Config
from .models import OfferRecord, ShoeRecord


class Storage:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.config.ensure_directories()
        self.con = duckdb.connect(str(self.config.storage_path))
        self._init_schema()

    def close(self) -> None:
        self.con.close()

    def _init_schema(self) -> None:
        self.con.execute(
            """
            CREATE TABLE IF NOT EXISTS shoes (
              slug VARCHAR PRIMARY KEY,
              url VARCHAR,
              brand VARCHAR,
              model VARCHAR,
              category VARCHAR,
              published_at TIMESTAMP,
              updated_at TIMESTAMP,
              audience_score DOUBLE,
              audience_label VARCHAR,
              ranking_text VARCHAR,
              popularity_text VARCHAR,
              price_msrp DOUBLE,
              verdict_short VARCHAR,
              pros JSON,
              cons JSON,
              captured_at TIMESTAMP,
              source_kind VARCHAR,
              content_hash VARCHAR
            );
            """
        )
        self.con.execute(
            """
            CREATE TABLE IF NOT EXISTS shoe_metrics (
              slug VARCHAR,
              metric_key VARCHAR,
              metric_group VARCHAR,
              position VARCHAR,
              value_numeric DOUBLE,
              value_text VARCHAR,
              unit VARCHAR,
              comparison_avg DOUBLE,
              comparison_sample_size INTEGER
            );
            """
        )
        self.con.execute(
            """
            CREATE TABLE IF NOT EXISTS shoe_taxonomy (
              slug VARCHAR,
              attribute_key VARCHAR,
              attribute_value VARCHAR
            );
            """
        )
        self.con.execute(
            """
            CREATE TABLE IF NOT EXISTS shoe_offers (
              slug VARCHAR,
              merchant VARCHAR,
              price_current DOUBLE,
              discount_pct DOUBLE,
              offer_url VARCHAR,
              captured_at TIMESTAMP
            );
            """
        )
        self.con.execute(
            """
            CREATE TABLE IF NOT EXISTS raw_pages (
              url VARCHAR,
              fetched_at TIMESTAMP,
              status_code INTEGER,
              content_hash VARCHAR,
              html_path VARCHAR
            );
            """
        )
        self.con.execute(
            """
            CREATE TABLE IF NOT EXISTS crawl_state (
              url VARCHAR PRIMARY KEY,
              slug VARCHAR,
              last_seen_at TIMESTAMP,
              last_hash VARCHAR,
              last_parsed_ok BOOLEAN,
              last_http_status INTEGER
            );
            """
        )

    def persist_raw_page(
        self,
        *,
        url: str,
        fetched_at: datetime,
        status_code: int,
        content_hash: str,
        html: str,
    ) -> Path:
        stamp = fetched_at.strftime("%Y%m%dT%H%M%SZ")
        target = self.config.raw_pages_path / f"{stamp}_{content_hash[:12]}.html"
        target.write_text(html, encoding="utf-8")
        self.con.execute(
            """
            INSERT INTO raw_pages (url, fetched_at, status_code, content_hash, html_path)
            VALUES (?, ?, ?, ?, ?)
            """,
            [url, fetched_at, status_code, content_hash, str(target)],
        )
        return target

    def upsert_crawl_state(
        self,
        *,
        url: str,
        slug: str,
        content_hash: str | None,
        parsed_ok: bool,
        http_status: int,
    ) -> None:
        self.con.execute(
            """
            INSERT OR REPLACE INTO crawl_state
              (url, slug, last_seen_at, last_hash, last_parsed_ok, last_http_status)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                url,
                slug,
                datetime.now(timezone.utc),
                content_hash,
                parsed_ok,
                http_status,
            ],
        )

    def upsert_shoe_record(self, record: ShoeRecord) -> None:
        row = record.as_row()
        self.con.execute(
            """
            INSERT OR REPLACE INTO shoes
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                row["slug"],
                row["url"],
                row["brand"],
                row["model"],
                row["category"],
                row["published_at"],
                row["updated_at"],
                row["audience_score"],
                row["audience_label"],
                row["ranking_text"],
                row["popularity_text"],
                row["price_msrp"],
                row["verdict_short"],
                orjson.dumps(row["pros"]).decode("utf-8"),
                orjson.dumps(row["cons"]).decode("utf-8"),
                row["captured_at"],
                row["source_kind"],
                row["content_hash"],
            ],
        )
        self.con.execute("DELETE FROM shoe_metrics WHERE slug = ?", [record.slug])
        self.con.execute("DELETE FROM shoe_taxonomy WHERE slug = ?", [record.slug])
        self.con.execute("DELETE FROM shoe_offers WHERE slug = ?", [record.slug])
        if record.metrics:
            self.con.executemany(
                """
                INSERT INTO shoe_metrics
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    [
                        metric.slug,
                        metric.metric_key,
                        metric.metric_group,
                        metric.position,
                        metric.value_numeric,
                        metric.value_text,
                        metric.unit,
                        metric.comparison_avg,
                        metric.comparison_sample_size,
                    ]
                    for metric in record.metrics
                ],
            )
        if record.taxonomy:
            self.con.executemany(
                """
                INSERT INTO shoe_taxonomy
                VALUES (?, ?, ?)
                """,
                [
                    [tax.slug, tax.attribute_key, tax.attribute_value]
                    for tax in record.taxonomy
                ],
            )
        if record.offers:
            self.con.executemany(
                """
                INSERT INTO shoe_offers
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    [
                        offer.slug,
                        offer.merchant,
                        offer.price_current,
                        offer.discount_pct,
                        offer.offer_url,
                        offer.captured_at,
                    ]
                    for offer in record.offers
                ],
            )

    def current_hash(self, url: str) -> str | None:
        row = self.con.execute(
            "SELECT last_hash FROM crawl_state WHERE url = ?", [url]
        ).fetchone()
        return row[0] if row else None

    def urls_due_for_refresh(self, older_than_days: int) -> list[str]:
        return [
            row[0]
            for row in self.con.execute(
                """
                SELECT url
                FROM crawl_state
                WHERE last_seen_at < NOW() - (? * INTERVAL '1 day')
                """,
                [older_than_days],
            ).fetchall()
        ]

    def export(self, output_dir: Path, fmt: str) -> list[Path]:
        output_dir.mkdir(parents=True, exist_ok=True)
        tables = (
            "shoes",
            "shoe_metrics",
            "shoe_taxonomy",
            "shoe_offers",
            "raw_pages",
            "crawl_state",
        )
        exported: list[Path] = []
        for table in tables:
            if fmt in {"parquet", "csv"}:
                target = output_dir / f"{table}.{fmt}"
                self.con.execute(
                    f"COPY (SELECT * FROM {table}) TO ? (FORMAT {fmt.upper()})",
                    [str(target)],
                )
            elif fmt == "json":
                target = output_dir / f"{table}.json"
                rows = self.con.execute(f"SELECT * FROM {table}").fetchall()
                columns = [
                    column[0] for column in self.con.execute(f"DESCRIBE {table}").fetchall()
                ]
                payload = [dict(zip(columns, row, strict=True)) for row in rows]
                target.write_bytes(orjson.dumps(payload, option=orjson.OPT_INDENT_2))
            else:
                raise ValueError(f"Unsupported export format: {fmt}")
            exported.append(target)
        return exported

    def validate(self) -> dict[str, object]:
        discovered = self.con.execute("SELECT COUNT(*) FROM crawl_state").fetchone()[0]
        parsed = self.con.execute("SELECT COUNT(*) FROM shoes").fetchone()[0]
        metrics = self.con.execute("SELECT COUNT(*) FROM shoe_metrics").fetchone()[0]
        taxonomy = self.con.execute("SELECT COUNT(*) FROM shoe_taxonomy").fetchone()[0]
        offers = self.con.execute("SELECT COUNT(*) FROM shoe_offers").fetchone()[0]
        row = self.con.execute(
            """
            SELECT
              AVG(CASE WHEN brand IS NOT NULL THEN 1 ELSE 0 END),
              AVG(CASE WHEN model IS NOT NULL THEN 1 ELSE 0 END),
              AVG(CASE WHEN audience_score IS NOT NULL THEN 1 ELSE 0 END),
              AVG(CASE WHEN audience_label IS NOT NULL THEN 1 ELSE 0 END),
              AVG(CASE WHEN verdict_short IS NOT NULL THEN 1 ELSE 0 END),
              AVG(CASE WHEN json_array_length(pros) > 0 THEN 1 ELSE 0 END),
              AVG(CASE WHEN json_array_length(cons) > 0 THEN 1 ELSE 0 END)
            FROM shoes
            """
        ).fetchone()
        coverage = {
            "brand": row[0] if row else 0.0,
            "model": row[1] if row else 0.0,
            "audience_score": row[2] if row else 0.0,
            "audience_label": row[3] if row else 0.0,
            "verdict_short": row[4] if row else 0.0,
            "pros": row[5] if row else 0.0,
            "cons": row[6] if row else 0.0,
        }
        return {
            "discovered_urls": discovered,
            "parsed_shoes": parsed,
            "parse_success_rate": (parsed / discovered) if discovered else 0.0,
            "metrics_rows": metrics,
            "taxonomy_rows": taxonomy,
            "offer_rows": offers,
            "core_field_coverage": coverage,
        }

    def import_offer(self, offer: OfferRecord) -> None:
        self.con.execute(
            """
            INSERT INTO shoe_offers VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                offer.slug,
                offer.merchant,
                offer.price_current,
                offer.discount_pct,
                offer.offer_url,
                offer.captured_at,
            ],
        )
