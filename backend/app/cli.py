"""Operational commands: ``python -m app.cli <command>``."""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from app.core.db import dispose_engine, get_sessionmaker
from app.services.verification import oig


async def _import_leie(file: str | None, text: str | None, url: str | None, sample: bool) -> None:
    async with get_sessionmaker()() as session:
        if sample:
            count = await oig.import_sample(session)
        elif file:
            count = await oig.import_csv(session, text or "", file)
        else:
            count = await oig.import_from_url(session, url or "")
        print(f"Imported {count} OIG exclusion rows")
    await dispose_engine()


def main() -> None:
    parser = argparse.ArgumentParser(prog="credvoice")
    sub = parser.add_subparsers(dest="command", required=True)
    leie = sub.add_parser("import-leie", help="Import the OIG exclusion list")
    group = leie.add_mutually_exclusive_group()
    group.add_argument("--file")
    group.add_argument("--url")
    group.add_argument("--sample", action="store_true")
    sub.add_parser("seed-demo", help="Create a demo organization with sample data")
    args = parser.parse_args()
    if args.command == "seed-demo":
        from app import seed

        print(asyncio.run(seed.run()))
        return
    if args.command == "import-leie":
        from app.core.config import get_settings

        url = args.url or (None if args.file or args.sample else get_settings().oig_leie_csv_url)
        text = Path(args.file).read_text() if args.file else None
        asyncio.run(_import_leie(args.file, text, url, args.sample))


if __name__ == "__main__":
    main()
