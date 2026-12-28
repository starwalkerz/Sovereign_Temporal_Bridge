
"""Strict data contracts exchanged by the bridge and Sovereign Engine."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictContract(BaseModel):
    """Base model that rejects unknown fields and implicit type coercion."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )


class SovereignRequest(StrictContract):
    """A request forwarded to the external Sovereign Engine."""

    request_id: str = Field(min_length=1)
    input_text: str = Field(min_length=1)
    skill_domain: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    approval_token: dict[str, Any] | None = None


class SovereignResponse(StrictContract):
    """A response returned by the external Sovereign Engine."""

    status: Literal[
        "COMPLETED",
        "REJECTED",
        "PENDING_APPROVAL",
    ]
    proposal_id: str | None = None
    proposal_hash: str | None = None
    summary: str | None = None
    output: dict[str, Any] | None = None
    rejection_reason: str | None = None

    @model_validator(mode="after")
    def validate_pending_approval(self) -> SovereignResponse:
        if self.status == "PENDING_APPROVAL":
            if not self.proposal_id:
                raise ValueError(
                    "PENDING_APPROVAL requires a non-empty proposal_id."
                )

            if not self.proposal_hash:
                raise ValueError(
                    "PENDING_APPROVAL requires a non-empty proposal_hash."
                )

        return self


class HumanApprovalSignal(StrictContract):
    """An operator's approval or denial signal.

    The approval token is opaque to the bridge. It is forwarded unchanged
    to Sovereign Engine for authoritative validation.
    """

    approved: bool
    proposal_hash: str = Field(min_length=1)
    operator_id: str = Field(min_length=1)
    comment: str | None = None
    approval_token: dict[str, Any] | None = None

    @model_validator(mode="after")
    def validate_approved_signal(self) -> HumanApprovalSignal:
        if self.approved and not self.approval_token:
            raise ValueError(
                "An approved signal requires a non-empty approval_token."
            )

        return self
