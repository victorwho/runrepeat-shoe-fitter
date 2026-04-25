from __future__ import annotations

from pathlib import Path

import duckdb


SUPPORTED_TABLES = ("shoes", "shoe_metrics", "shoe_taxonomy", "shoe_offers")


def import_licensed_feed(con: duckdb.DuckDBPyConnection, feed_path: Path) -> dict[str, int]:
    imported: dict[str, int] = {}
    if not feed_path.exists():
        raise FileNotFoundError(f"Licensed feed path does not exist: {feed_path}")
    for table_name in SUPPORTED_TABLES:
        row_count = 0
        json_file = feed_path / f"{table_name}.json"
        csv_file = feed_path / f"{table_name}.csv"
        if json_file.exists():
            con.execute(
                f"INSERT OR REPLACE INTO {table_name} SELECT * FROM read_json_auto(?)",
                [str(json_file)],
            )
            row_count = con.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
        elif csv_file.exists():
            con.execute(
                f"INSERT OR REPLACE INTO {table_name} SELECT * FROM read_csv_auto(?)",
                [str(csv_file)],
            )
            row_count = con.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
        if row_count:
            imported[table_name] = row_count
    return imported
