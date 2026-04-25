from __future__ import annotations

from runrepeat_ingest.parsing import parse_product_page
from runrepeat_ingest.storage import Storage

from conftest import load_fixture


def test_storage_upsert_export_and_validate(config, tmp_path) -> None:
    storage = Storage(config)
    try:
        record = parse_product_page(
            load_fixture("product_road.html"),
            "https://runrepeat.com/nike-vomero-18",
            config,
            discovered_msrp=150.0,
            discovered_score=91.0,
            discovered_label="Superb",
        )
        storage.upsert_crawl_state(
            url=record.url,
            slug=record.slug,
            content_hash=record.content_hash,
            parsed_ok=True,
            http_status=200,
        )
        storage.upsert_shoe_record(record)
        report = storage.validate()
        assert report["parsed_shoes"] == 1
        assert report["parse_success_rate"] == 1.0
        exported = storage.export(tmp_path / "exports", "json")
        assert exported
        assert exported[0].exists()
    finally:
        storage.close()
