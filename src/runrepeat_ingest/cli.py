from __future__ import annotations

import argparse
import asyncio
import sys

from .config import Config
from .pipeline import (
    backfill_running_shoes,
    discover_running_shoes,
    dump_result,
    export_running_shoes,
    sync_running_shoes,
    validate_running_shoes,
)
from .storage import Storage


KNOWN_COMMANDS = {
    "discover-running-shoes",
    "backfill-running-shoes",
    "sync-running-shoes",
    "export-running-shoes",
    "validate-running-shoes",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="runrepeat-ingest")
    subparsers = parser.add_subparsers(dest="command", required=False)

    discover = subparsers.add_parser("discover-running-shoes")
    discover.add_argument("--catalog-pages", type=int, default=None)

    backfill = subparsers.add_parser("backfill-running-shoes")
    backfill.add_argument("--catalog-pages", type=int, default=None)
    backfill.add_argument("--limit", type=int, default=None)

    sync = subparsers.add_parser("sync-running-shoes")
    sync.add_argument("--mode", choices=["daily", "weekly", "monthly"], default="daily")

    export = subparsers.add_parser("export-running-shoes")
    export.add_argument("--format", choices=["parquet", "csv", "json"], required=True)

    subparsers.add_parser("validate-running-shoes")
    return parser


def infer_command_from_argv(argv: list[str]) -> list[str]:
    if len(argv) <= 1:
        executable = argv[0].replace("\\", "/").split("/")[-1]
        if executable in KNOWN_COMMANDS:
            return [argv[0], executable]
        return argv
    if argv[1] in KNOWN_COMMANDS:
        return argv
    executable = argv[0].replace("\\", "/").split("/")[-1]
    if executable in KNOWN_COMMANDS:
        return [argv[0], executable, *argv[1:]]
    return argv


def main() -> None:
    argv = infer_command_from_argv(sys.argv)
    parser = build_parser()
    args = parser.parse_args(argv[1:])
    config = Config.from_env()
    storage = Storage(config)
    try:
        if args.command == "discover-running-shoes":
            result = asyncio.run(
                discover_running_shoes(
                    config,
                    storage,
                    catalog_pages=args.catalog_pages,
                )
            )
            dump_result(
                {
                    "discovered": len(result),
                    "sample_urls": [product.url for product in list(result.values())[:10]],
                }
            )
        elif args.command == "backfill-running-shoes":
            dump_result(
                asyncio.run(
                    backfill_running_shoes(
                        config,
                        storage,
                        catalog_pages=args.catalog_pages,
                        limit=args.limit,
                    )
                )
            )
        elif args.command == "sync-running-shoes":
            dump_result(asyncio.run(sync_running_shoes(config, storage, mode=args.mode)))
        elif args.command == "export-running-shoes":
            dump_result(export_running_shoes(config, storage, args.format))
        elif args.command == "validate-running-shoes":
            dump_result(validate_running_shoes(storage))
        else:
            parser.print_help()
            raise SystemExit(1)
    finally:
        storage.close()


if __name__ == "__main__":
    main()
