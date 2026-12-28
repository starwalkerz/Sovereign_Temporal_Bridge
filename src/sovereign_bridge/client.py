
"""Temporal client interface for starting Sovereign workflows."""

from __future__ import annotations

from typing import Any

from temporalio.client import Client

from sovereign_bridge.config import BridgeConfig
from sovereign_bridge.workflows import ControlledAgentWorkflow


class BridgeClient:
    """Start controlled-agent workflows through Temporal."""

    def __init__(
        self,
        client: Client,
        config: BridgeConfig,
    ) -> None:
        self.client = client
        self.config = config

    @classmethod
    async def connect(
        cls,
        config: BridgeConfig | None = None,
    ) -> BridgeClient:
        """Connect to Temporal using bridge configuration."""

        if config is None:
            config = BridgeConfig.from_env()

        client = await Client.connect(
            config.temporal_address,
            namespace=config.temporal_namespace,
            api_key=config.temporal_api_key,
            tls=True if config.temporal_tls else None,
        )

        return cls(client, config)

    async def start_workflow(
        self,
        request_payload: dict[str, Any],
        workflow_id: str,
    ) -> Any:
        """Start a controlled-agent workflow with explicit timeout."""

        return await self.client.start_workflow(
            ControlledAgentWorkflow.run,
            request_payload,
            self.config.approval_timeout_seconds,
            id=workflow_id,
            task_queue=self.config.temporal_task_queue,
        )
