
"""Durable human-approval workflow for Sovereign Engine requests."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

from pydantic import ValidationError
from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError

with workflow.unsafe.imports_passed_through():
    from sovereign_bridge.contracts import (
        HumanApprovalSignal,
        SovereignRequest,
        SovereignResponse,
    )


@workflow.defn
class ControlledAgentWorkflow:
    """Forward requests and durably await human approval when required."""

    def __init__(self) -> None:
        self._approval_signal: dict[str, Any] | None = None
        self._status = "INITIALIZED"
        self._proposal_id: str | None = None
        self._proposal_hash: str | None = None
        self._result: dict[str, Any] | None = None

    @workflow.signal
    async def submit_approval(
        self,
        signal_payload: dict[str, Any],
    ) -> None:
        """Receive an operator approval or denial signal."""

        if self._approval_signal is None:
            self._approval_signal = signal_payload

    @workflow.query
    def get_status(self) -> dict[str, Any]:
        """Return workflow status without exposing approval credentials."""

        return {
            "status": self._status,
            "proposal_id": self._proposal_id,
            "proposal_hash": self._proposal_hash,
            "result": self._result,
        }

    async def _forward(
        self,
        request_payload: dict[str, Any],
    ) -> dict[str, Any]:
        try:
            return await workflow.execute_activity(
                "forward_to_sovereign",
                request_payload,
                start_to_close_timeout=timedelta(seconds=150),
                retry_policy=RetryPolicy(
                    initial_interval=timedelta(seconds=2),
                    backoff_coefficient=2.0,
                    maximum_interval=timedelta(seconds=30),
                    maximum_attempts=5,
                ),
            )
        except ActivityError:
            self._status = "FAILED"
            raise

    async def _reject(self, reason: str) -> dict[str, Any]:
        self._status = "REJECTED"

        result = SovereignResponse(
            status="REJECTED",
            rejection_reason=reason,
        ).model_dump(mode="json")

        self._result = result
        return result

    @workflow.run
    async def run(
        self,
        request_payload: dict[str, Any],
        approval_timeout_seconds: int,
    ) -> dict[str, Any]:
        """Execute a request with an optional human approval cycle."""

        self._status = "VALIDATING"

        if (
            isinstance(approval_timeout_seconds, bool)
            or not isinstance(approval_timeout_seconds, int)
            or approval_timeout_seconds <= 0
        ):
            raise ApplicationError(
                "Approval timeout must be a positive integer.",
                type="InvalidApprovalTimeout",
                non_retryable=True,
            )

        try:
            request = SovereignRequest.model_validate(request_payload)
        except ValidationError as exc:
            self._status = "FAILED"
            raise ApplicationError(
                "Invalid workflow request contract.",
                type="InvalidWorkflowRequest",
                non_retryable=True,
            ) from exc

        if request.approval_token is not None:
            self._status = "FAILED"
            raise ApplicationError(
                "Initial workflow requests cannot contain an approval token.",
                type="UnexpectedInitialApprovalToken",
                non_retryable=True,
            )

        self._status = "FORWARDING"

        first_response_payload = await self._forward(
            request.model_dump(mode="json")
        )

        try:
            first_response = SovereignResponse.model_validate(
                first_response_payload
            )
        except ValidationError as exc:
            self._status = "FAILED"
            raise ApplicationError(
                "Invalid response contract received from activity.",
                type="InvalidActivityResponse",
                non_retryable=True,
            ) from exc

        if first_response.status in {"COMPLETED", "REJECTED"}:
            self._status = first_response.status
            self._result = first_response.model_dump(mode="json")
            return self._result

        self._proposal_id = first_response.proposal_id
        self._proposal_hash = first_response.proposal_hash
        self._status = "PENDING_APPROVAL"

        try:
            await workflow.execute_activity(
                "notify_human",
                {
                    "workflow_id": workflow.info().workflow_id,
                    "proposal_id": self._proposal_id,
                    "proposal_hash": self._proposal_hash,
                    "summary": first_response.summary,
                },
                start_to_close_timeout=timedelta(seconds=20),
                retry_policy=RetryPolicy(maximum_attempts=1),
            )
        except ActivityError:
            workflow.logger.warning(
                "Approval notification failed; continuing durable wait."
            )

        self._status = "WAITING_FOR_APPROVAL"

        try:
            await workflow.wait_condition(
                lambda: self._approval_signal is not None,
                timeout=timedelta(seconds=approval_timeout_seconds),
            )
        except asyncio.TimeoutError:
            return await self._reject("Human approval timed out.")

        try:
            approval = HumanApprovalSignal.model_validate(
                self._approval_signal
            )
        except ValidationError:
            return await self._reject("Invalid approval signal.")

        if approval.proposal_hash != self._proposal_hash:
            return await self._reject(
                "Approval signal proposal hash did not match."
            )

        if not approval.approved:
            return await self._reject(
                approval.comment or "Human approval was denied."
            )

        self._status = "APPROVED"

        approved_request = request.model_copy(
            update={"approval_token": approval.approval_token}
        )

        self._status = "FORWARDING_APPROVED_REQUEST"

        second_response_payload = await self._forward(
            approved_request.model_dump(mode="json")
        )

        try:
            second_response = SovereignResponse.model_validate(
                second_response_payload
            )
        except ValidationError as exc:
            self._status = "FAILED"
            raise ApplicationError(
                "Invalid response contract received after approval.",
                type="InvalidApprovedActivityResponse",
                non_retryable=True,
            ) from exc

        if second_response.status == "PENDING_APPROVAL":
            return await self._reject(
                "Sovereign Engine requested an unsupported additional "
                "approval cycle."
            )

        self._status = second_response.status
        self._result = second_response.model_dump(mode="json")
        return self._result
