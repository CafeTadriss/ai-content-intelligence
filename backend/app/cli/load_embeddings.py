"""Vector store CLI: ``python -m app.cli.load_embeddings [path]``."""

from __future__ import annotations

import argparse
import json
import logging

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.services.vector_loader import load_file


def main() -> None:
    parser = argparse.ArgumentParser(description="Load published content into the pgvector store")
    parser.add_argument("path", nargs="?", default=None, help="JSON file (defaults to VECTOR_LOADER_FILE)")
    parser.add_argument("--category", default="ai", help="Category slug used when an entry has none")
    parser.add_argument("--dry-run", action="store_true", help="Validate rows without writing")
    args = parser.parse_args()

    configure_logging(get_settings())
    path = args.path or get_settings().vector_loader_file
    with SessionLocal() as db:
        stats = load_file(db, path, category_slug=args.category, dry_run=args.dry_run)
    print(json.dumps(stats.as_dict(), indent=2, ensure_ascii=False))
    logging.getLogger(__name__).info("vector_loader_completed", extra={"extra_fields": stats.as_dict()})


if __name__ == "__main__":
    main()
