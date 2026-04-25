# RunRepeat Running-Shoe Ingestion

Public-data ingestion pipeline for RunRepeat running-shoe reviews.

## Commands

- `discover-running-shoes`
- `backfill-running-shoes`
- `sync-running-shoes`
- `export-running-shoes --format parquet|csv|json`
- `validate-running-shoes`
- `visualize-running-shoes`

Configuration is read from environment variables when present:

- `RUNREPEAT_BASE_URL`
- `RUNREPEAT_LOCALE`
- `RUNREPEAT_MAX_CONCURRENCY`
- `RUNREPEAT_REQUESTS_PER_SECOND`
- `RUNREPEAT_STORAGE_PATH`
- `RUNREPEAT_OUTPUT_PATH`
- `RUNREPEAT_USER_AGENT`
- `RUNREPEAT_LICENSED_FEED_PATH`

Replace the default placeholder contact address in the user agent before production use.

## Visualizer

Launch the local visualizer after you have ingested data:

```bash
visualize-running-shoes
```

Or:

```bash
python -m streamlit run app.py
```

The visualizer reads the DuckDB database at `RUNREPEAT_STORAGE_PATH` or `data/storage/runrepeat.duckdb`.
