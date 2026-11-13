"""Run all idempotent seed operations: python -m app.seed"""

from __future__ import annotations

import json
import logging

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.seed import run_seed


def main() -> None:
    configure_logging(get_settings())
    logging.getLogger(__name__).info("seed_started")
    stats = run_seed()
    logging.getLogger(__name__).info("seed_completed", extra={"extra_fields": stats.as_dict()})
    print(json.dumps(stats.as_dict(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
