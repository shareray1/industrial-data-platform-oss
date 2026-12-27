"""Command-line entry point for the phase 1 Edge Agent."""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from idp_config import load_config

from idp_edge_agent.agent import EdgeAgent


def build_parser() -> argparse.ArgumentParser:
    """Build the Edge Agent command-line parser."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, default=Path(".idp/runtime"))
    parser.add_argument("--cycles", type=int, default=3)
    return parser


def main() -> None:
    """Load validated configuration and run a bounded Mock loop."""
    arguments = build_parser().parse_args()
    config = load_config(arguments.config)
    agent = EdgeAgent(config, data_dir=arguments.data_dir)
    try:
        asyncio.run(agent.run_cycles(arguments.cycles))
    finally:
        agent.close()


if __name__ == "__main__":
    main()
