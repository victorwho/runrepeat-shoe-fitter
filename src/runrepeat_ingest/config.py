from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os


@dataclass(slots=True)
class Config:
    base_url: str = "https://runrepeat.com"
    locale: str = "en"
    max_concurrency: int = 2
    requests_per_second: float = 1.0
    request_timeout_seconds: float = 30.0
    max_retries: int = 3
    storage_path: Path = Path("data/storage/runrepeat.duckdb")
    output_path: Path = Path("data/exports")
    raw_pages_path: Path = Path("data/raw_pages")
    licensed_feed_path: Path | None = None
    user_agent: str = (
        "runrepeat-running-shoe-ingest/0.1 "
        "(public crawling only; contact=unset-contact@example.com)"
    )

    @classmethod
    def from_env(cls) -> "Config":
        storage_path = Path(
            os.getenv("RUNREPEAT_STORAGE_PATH", "data/storage/runrepeat.duckdb")
        )
        output_path = Path(os.getenv("RUNREPEAT_OUTPUT_PATH", "data/exports"))
        licensed_feed = os.getenv("RUNREPEAT_LICENSED_FEED_PATH")
        return cls(
            base_url=os.getenv("RUNREPEAT_BASE_URL", "https://runrepeat.com").rstrip("/"),
            locale=os.getenv("RUNREPEAT_LOCALE", "en"),
            max_concurrency=int(os.getenv("RUNREPEAT_MAX_CONCURRENCY", "2")),
            requests_per_second=float(
                os.getenv("RUNREPEAT_REQUESTS_PER_SECOND", "1.0")
            ),
            request_timeout_seconds=float(
                os.getenv("RUNREPEAT_REQUEST_TIMEOUT_SECONDS", "30")
            ),
            max_retries=int(os.getenv("RUNREPEAT_MAX_RETRIES", "3")),
            storage_path=storage_path,
            output_path=output_path,
            raw_pages_path=storage_path.parent.parent / "raw_pages",
            licensed_feed_path=Path(licensed_feed) if licensed_feed else None,
            user_agent=os.getenv(
                "RUNREPEAT_USER_AGENT",
                "runrepeat-running-shoe-ingest/0.1 "
                "(public crawling only; contact=unset-contact@example.com)",
            ),
        )

    def ensure_directories(self) -> None:
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        self.output_path.mkdir(parents=True, exist_ok=True)
        self.raw_pages_path.mkdir(parents=True, exist_ok=True)
