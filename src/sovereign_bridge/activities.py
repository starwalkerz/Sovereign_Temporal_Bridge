
"""Temporal activities for communicating with Sovereign Engine."""

from __future__ import annotations

import logging
from typing import Any

import httpx
from pydantic import ValidationError
from temporalio import activity
from temporalio.exceptions import ApplicationError

from sovereign_bridge.config import BridgeConfig
from sovereign_bridge.contracts import (
    SovereignRequest,
    SovereignResponse,
)
from sovereign_bridge.exceptions import SovereignTransportError


logger = logging.getLogger(__name__)


class BridgeActivities:
    """HTTP activities used by Sovereign Temporal Bridge."""

    def __init__(self, config: BridgeConfig) -> None:
        self.config = config

    def _headers(self, request_id: str) -> dict[str, str]:
        """Build authenticated HTTP headers."""

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Idempotency-Key": request_id,
        }

        if self.config.sovereign_api_key:
            headers["Authorization"] = (
                f"Bearer {self.config.sovereign_api_key}"
            )

        return headers

    @staticmethod
    def _validate_response(
        payload: Any,
    ) -> dict[str, Any]:
        """Validate a response received from Sovereign Engine."""

        try:
            response = SovereignResponse.model_validate(payload)
        except ValidationError as exc:
            raise ApplicationError(
                "Sovereign Engine returned an invalid response contract.",
                type="InvalidSovereignResponse",
                non_retryable=True,
            ) from exc

        return response.model_dump(mode="json")

    @activity.defn
    async def forward_to_sovereign(
        self,
        request_payload: dict[str, Any],
    ) -> dict[str, Any]:
        """Forward a request to Sovereign Engine."""

        try:
            request = SovereignRequest.model_validate(request_payload)
        except ValidationError as exc:
            raise ApplicationError(
                "Invalid Sovereign Engine request contract.",
                type="InvalidSovereignRequest",
                non_retryable=True,
            ) from exc

        request_id = request.request_id

        idempotency_key = request_id

        if request.approval_token is not None:
            idempotency_key = f"{request_id}:approval"

        headers = self._headers(idempotency_key)

        try:
            async with httpx.AsyncClient(
                timeout=self.config.sovereign_timeout_seconds
            ) as client:
                response = await client.post(
                    self.config.sovereign_endpoint_url,
                    json=request.model_dump(mode="json"),
                    headers=headers,
                )

        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            raise SovereignTransportError(
                "Unable to communicate with Sovereign Engine."
            ) from exc

        except httpx.RequestError as exc:
            raise SovereignTransportError(
                "Sovereign Engine transport failure."
            ) from exc

        if response.status_code in {408, 425, 429}:
            raise SovereignTransportError(
                f"Sovereign Engine returned transient HTTP "
                f"status {response.status_code}."
            )

        if response.status_code >= 500:
            raise SovereignTransportError(
                f"Sovereign Engine returned HTTP "
                f"status {response.status_code}."
            )

        if response.status_code >= 400:
            raise ApplicationError(
                f"Sovereign Engine rejected the HTTP request "
                f"with status {response.status_code}.",
                type="SovereignHTTPRejection",
                non_retryable=True,
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise ApplicationError(
                "Sovereign Engine returned invalid JSON.",
                type="InvalidSovereignJSON",
                non_retryable=True,
            ) from exc

        result = self._validate_response(payload)

        logger.info(
            "Sovereign Engine request completed with status %s.",
            result["status"],
        )

        return result

    @activity.defn
    async def notify_human(
        self,
        notification: dict[str, Any],
    ) -> None:
        """Send an optional human-approval notification."""

        webhook_url = self.config.human_notify_webhook_url

        if not webhook_url:
            logger.info(
                "Human notification webhook is not configured. "
                "Approval remains available through the workflow signal."
            )
            return

        try:
            async with httpx.AsyncClient(
                timeout=self.config.sovereign_timeout_seconds
            ) as client:
                response = await client.post(
                    webhook_url,
                    json=notification,
                    headers={
                        "Content-Type": "application/json",
                    },
                )

        except httpx.RequestError as exc:
            raise SovereignTransportError(
                "Human notification delivery failed."
            ) from exc

        if response.status_code >= 400:
            raise SovereignTransportError(
                f"Human notification endpoint returned HTTP "
                f"status {response.status_code}."
            )

        logger.info(
            "Human approval notification delivered for workflow %s.",
            notification.get("workflow_id", "unknown"),
        )
