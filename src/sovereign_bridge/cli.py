
"""Command-line interface for Sovereign Temporal Bridge."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from pathlib import Path
from typing import Any

from sovereign_bridge.client import BridgeClient


def load_request(path: str) -> dict[str, Any]:
    """Load a workflow request from a JSON file."""

    try:
        with Path(path).open("r", encoding="utf-8") as file:
            payload = json.load(file)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Unable to load request file: {exc}") from exc

    if not isinstance(payload, dict):
        raise ValueError("Workflow request must be a JSON object.")

    return payload


async def start_workflow(
    request_payload: dict[str, Any],
    workflow_id: str,
) -> dict[str, str]:
    """Connect to Temporal and start a controlled-agent workflow."""

    bridge = await BridgeClient.connect()

    try:
        handle = await bridge.start_workflow(
            request_payload,
            workflow_id,
        )

        return {
            "workflow_id": handle.id,
            "run_id": handle.result_run_id,
        }
    finally:
        await bridge.client.service_client.close()


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser."""

    parser = argparse.ArgumentParser(
        prog="sovereign-bridge",
        description=(
            "Command-line interface for Sovereign Temporal Bridge."
        ),
    )

    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
    )

    start_parser = subparsers.add_parser(
        "start",
        help="Start a controlled-agent workflow.",
    )

    start_parser.add_argument(
        "--request",
        required=True,
        help="Path to a JSON workflow request file.",
    )

    start_parser.add_argument(
        "--workflow-id",
        default=None,
        help="Optional workflow ID. Generated automatically if omitted.",
    )

    return parser


def main() -> None:
    """Execute the command-line interface."""

    parser = build_parser()
    args = parser.parse_args()

    try:
        if args.command == "start":
            request_payload = load_request(args.request)

            workflow_id = args.workflow_id or (
                f"sovereign-{uuid.uuid4()}"
            )

            result = asyncio.run(
                start_workflow(
                    request_payload,
                    workflow_id,
                )
            )

            print(
                json.dumps(
                    {
                        "status": "STARTED",
                        **result,
                    },
                    indent=2,
                )
            )

    except (ValueError, OSError) as exc:
        print(
            json.dumps(
                {
                    "status": "ERROR",
                    "error": str(exc),
                }
            ),
            file=sys.stderr,
        )
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
