
"""Temporal worker entry point for Sovereign Temporal Bridge."""

from __future__ import annotations

import asyncio
import logging

from temporalio.client import Client
from temporalio.worker import Worker

from sovereign_bridge.activities import BridgeActivities
from sovereign_bridge.config import BridgeConfig
from sovereign_bridge.workflows import ControlledAgentWorkflow


logger = logging.getLogger(__name__)


async def run_worker() -> None:
    """Connect to Temporal and run the Sovereign Bridge worker."""

    config = BridgeConfig.from_env()

    logger.info(
        "Connecting to Temporal server at %s",
        config.temporal_address,
    )

    client = await Client.connect(
        config.temporal_address,
        namespace=config.temporal_namespace,
        api_key=config.temporal_api_key,
        tls=True if config.temporal_tls else None,
    )

    activities = BridgeActivities(config)

    worker = Worker(
        client,
        task_queue=config.temporal_task_queue,
        workflows=[
            ControlledAgentWorkflow,
        ],
        activities=[
            activities.forward_to_sovereign,
            activities.notify_human,
        ],
    )

    logger.info(
        "Starting Sovereign Temporal Bridge worker on task queue %s",
        config.temporal_task_queue,
    )

    await worker.run()


def main() -> None:
    """Run the worker process."""

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    try:
        asyncio.run(run_worker())
    except KeyboardInterrupt:
        logger.info("Sovereign Temporal Bridge worker stopped.")
    except Exception:
        logger.exception(
            "Sovereign Temporal Bridge worker terminated unexpectedly."
        )
        raise


if __name__ == "__main__":
    main()
