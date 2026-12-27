"""Export the authoritative Edge configuration JSON Schema."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from idp_config.models import EdgeRuntimeConfig


def write_schema(destination: Path) -> None:
    """Write the current Pydantic schema in deterministic JSON form."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(
        EdgeRuntimeConfig.model_json_schema(),
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    )
    destination.write_text(f"{payload}\n", encoding="utf-8")


def main() -> None:
    """CLI entry point for schema export."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    arguments = parser.parse_args()
    write_schema(arguments.destination)


if __name__ == "__main__":
    main()
