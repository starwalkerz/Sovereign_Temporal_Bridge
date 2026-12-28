
"""Environment-based configuration for the Sovereign Temporal Bridge."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from typing import Mapping


class ConfigurationError(ValueError):
    """Raised when bridge configuration is missing or invalid."""


def _read_bool(
    name: str,
    environ: Mapping[str, str],
    default: bool = False,
) -> bool:
    raw_value = environ.get(name)

    if raw_value is None:
        return default

    normalized = raw_value.strip().lower()

    if normalized in {"1", "true", "yes", "on"}:
        return True

    if normalized in {"0", "false", "no", "off"}:
        return False

    raise ConfigurationError(
        f"{name} must be one of: true, false, 1, 0, yes, no, on, off."
    )


def _read_positive_float(
    name: str,
    environ: Mapping[str, str],
    default: float,
) -> float:
    raw_value = environ.get(name)

    if raw_value is None:
        return default

    try:
        value = float(raw_value)
    except ValueError as exc:
        raise ConfigurationError(
            f"{name} must be a positive number."
        ) from exc

    if not math.isfinite(value) or value <= 0:
        raise ConfigurationError(
            f"{name} must be a finite positive number."
        )

    return value


@dataclass(frozen=True, slots=True)
class BridgeConfig:
    """Runtime configuration loaded from environment variables."""

    temporal_address: str
    temporal_namespace: str
    temporal_task_queue: str
    sovereign_endpoint_url: str
    sovereign_api_key: str | None
    sovereign_timeout_seconds: float
    human_notify_webhook_url: str | None
    approval_timeout_seconds: float
    temporal_api_key: str | None
    temporal_tls: bool

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
    ) -> BridgeConfig:
        """Load and validate configuration from the supplied environment."""

        source = os.environ if environ is None else environ

        temporal_address = source.get(
            "TEMPORAL_ADDRESS", "localhost:7233"
        ).strip()

        temporal_namespace = source.get(
            "TEMPORAL_NAMESPACE", "default"
        ).strip()

        temporal_task_queue = source.get(
            "TEMPORAL_TASK_QUEUE", "sovereign-bridge"
        ).strip()

        sovereign_endpoint_url = source.get(
            "SOVEREIGN_ENDPOINT_URL", ""
        ).strip()

        if not temporal_address:
            raise ConfigurationError("TEMPORAL_ADDRESS cannot be empty.")

        if not temporal_namespace:
            raise ConfigurationError("TEMPORAL_NAMESPACE cannot be empty.")

        if not temporal_task_queue:
            raise ConfigurationError("TEMPORAL_TASK_QUEUE cannot be empty.")

        if not sovereign_endpoint_url:
            raise ConfigurationError(
                "SOVEREIGN_ENDPOINT_URL must be configured."
            )

        if not (
            sovereign_endpoint_url.startswith("http://")
            or sovereign_endpoint_url.startswith("https://")
        ):
            raise ConfigurationError(
                "SOVEREIGN_ENDPOINT_URL must use HTTP or HTTPS."
            )

        sovereign_timeout_seconds = _read_positive_float(
            "SOVEREIGN_TIMEOUT_SECONDS",
            source,
            120.0,
        )

        approval_timeout_seconds = _read_positive_float(
            "APPROVAL_TIMEOUT_SECONDS",
            source,
            3600.0,
        )

        sovereign_api_key = source.get("SOVEREIGN_API_KEY")
        temporal_api_key = source.get("TEMPORAL_API_KEY")
        human_notify_webhook_url = source.get(
            "HUMAN_NOTIFY_WEBHOOK_URL"
        )

        sovereign_api_key = (
            sovereign_api_key.strip() if sovereign_api_key else None
        )
        temporal_api_key = (
            temporal_api_key.strip() if temporal_api_key else None
        )
        human_notify_webhook_url = (
            human_notify_webhook_url.strip()
            if human_notify_webhook_url
            else None
        )

        return cls(
            temporal_address=temporal_address,
            temporal_namespace=temporal_namespace,
            temporal_task_queue=temporal_task_queue,
            sovereign_endpoint_url=sovereign_endpoint_url,
            sovereign_api_key=sovereign_api_key or None,
            sovereign_timeout_seconds=sovereign_timeout_seconds,
            human_notify_webhook_url=human_notify_webhook_url or None,
            approval_timeout_seconds=approval_timeout_seconds,
            temporal_api_key=temporal_api_key or None,
            temporal_tls=_read_bool("TEMPORAL_TLS", source, False),
        )
