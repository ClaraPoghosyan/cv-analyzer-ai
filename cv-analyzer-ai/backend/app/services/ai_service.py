"""Shared Claude (Anthropic) client with structured-output support.

A single `AIService` instance (and therefore a single HTTP connection pool) is
created at application start-up and injected into every agent.
"""

import json
from typing import Any, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

from app.config import Settings
from app.exceptions import (
    AIConfigurationError,
    AIInvalidResponseError,
    AIRateLimitError,
    AIRefusalError,
    AIServiceError,
    AITimeoutError,
)
from app.utils.logger import get_logger

logger = get_logger(__name__)

T = TypeVar("T", bound=BaseModel)

# Server-side refusal fallback: if the primary model declines, the API re-runs
# the request on an appropriate fallback model within the same call.
FALLBACK_BETA_HEADER = "server-side-fallback-2026-07-01"


# Each nullable field multiplies the size of the grammar Claude compiles for the
# schema; with ~25 of them (CandidateProfile) the API rejects it as "too large".
# Nullable strings/numbers are therefore sent as plain types with a sentinel for
# "unknown", and the sentinel is turned back into `None` before validation.
NULL_SENTINELS: dict[str, Any] = {"string": "", "number": -1}


def build_output_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Convert a Pydantic model into a JSON schema accepted by Claude structured outputs.

    Every property is marked as required so the model always emits each field
    explicitly, which keeps extraction exhaustive. Nullable strings and numbers
    use a sentinel ("" / -1) instead of `null` - see `NULL_SENTINELS`.
    """
    schema = _base_schema(model)
    _collapse_nullable_scalars(schema)
    return schema


def parse_output(model: type[T], text: str) -> T:
    """Parse Claude's JSON reply, mapping the "unknown" sentinels back to `None`."""
    data = json.loads(text)
    schema = _base_schema(model)
    return model.model_validate(_restore_nulls(data, schema, schema.get("$defs", {})))


def _base_schema(model: type[BaseModel]) -> dict[str, Any]:
    schema = anthropic.transform_schema(model)
    _require_all_properties(schema)
    return schema


def _nullable_scalar_type(node: Any) -> str | None:
    """Return "string"/"number" for `anyOf: [{type: X}, {type: null}]`, else None."""
    if not isinstance(node, dict):
        return None
    any_of = node.get("anyOf")
    if not isinstance(any_of, list) or len(any_of) != 2 or {"type": "null"} not in any_of:
        return None
    other = next(option for option in any_of if option != {"type": "null"})
    if set(other) == {"type"} and other["type"] in NULL_SENTINELS:
        return other["type"]
    return None


def _collapse_nullable_scalars(node: Any) -> None:
    if isinstance(node, list):
        for item in node:
            _collapse_nullable_scalars(item)
        return
    if not isinstance(node, dict):
        return
    scalar_type = _nullable_scalar_type(node)
    if scalar_type is not None:
        del node["anyOf"]
        node["type"] = scalar_type
        hint = f"Use {json.dumps(NULL_SENTINELS[scalar_type])} if unknown."
        node["description"] = f"{node['description']}\n\n{hint}" if node.get("description") else hint
        return
    for child in node.values():
        _collapse_nullable_scalars(child)


def _restore_nulls(data: Any, schema: Any, defs: dict[str, Any]) -> Any:
    """Walk `data` alongside the uncollapsed schema and replace sentinels with `None`."""
    if not isinstance(schema, dict):
        return data
    ref = schema.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/$defs/"):
        return _restore_nulls(data, defs.get(ref.removeprefix("#/$defs/")), defs)
    scalar_type = _nullable_scalar_type(schema)
    if scalar_type is not None:
        return None if data == NULL_SENTINELS[scalar_type] else data
    if "anyOf" in schema:
        # e.g. a nullable object/enum: restore inside the non-null branch.
        if data is None:
            return None
        for option in schema["anyOf"]:
            if option != {"type": "null"}:
                return _restore_nulls(data, option, defs)
    if isinstance(data, dict) and isinstance(schema.get("properties"), dict):
        return {
            key: _restore_nulls(value, schema["properties"].get(key), defs) for key, value in data.items()
        }
    if isinstance(data, list) and "items" in schema:
        return [_restore_nulls(item, schema["items"], defs) for item in data]
    return data


def _require_all_properties(node: Any) -> None:
    if isinstance(node, list):
        for item in node:
            _require_all_properties(item)
        return
    if not isinstance(node, dict):
        return
    properties = node.get("properties")
    if isinstance(properties, dict):
        node["required"] = list(properties.keys())
        for child in properties.values():
            _require_all_properties(child)
    for key in ("$defs",):
        if isinstance(node.get(key), dict):
            for child in node[key].values():
                _require_all_properties(child)
    for key in ("items", "anyOf", "allOf"):
        if key in node:
            _require_all_properties(node[key])


class AIService:
    def __init__(self, settings: Settings, client: anthropic.AsyncAnthropic | None = None) -> None:
        self._settings = settings
        self._client = client

    @property
    def model(self) -> str:
        return self._settings.anthropic_model

    def _get_client(self) -> anthropic.AsyncAnthropic:
        if self._client is None:
            if self._settings.anthropic_api_key is None:
                raise AIConfigurationError(
                    "The AI service is not configured. Set ANTHROPIC_API_KEY in the backend .env file."
                )
            self._client = anthropic.AsyncAnthropic(
                api_key=self._settings.anthropic_api_key.get_secret_value(),
                timeout=self._settings.anthropic_timeout_seconds,
                max_retries=self._settings.anthropic_max_retries,
            )
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()

    async def generate_structured(
        self,
        *,
        agent_name: str,
        system_prompt: str,
        user_content: str,
        output_model: type[T],
        max_tokens: int | None = None,
    ) -> T:
        """Send a prompt and parse the reply into `output_model`.

        Raises a subclass of `AIServiceError` for every failure mode so callers
        never have to deal with provider-specific exceptions.
        """
        client = self._get_client()
        request: dict[str, Any] = {
            "model": self._settings.anthropic_model,
            "max_tokens": max_tokens or self._settings.anthropic_max_tokens,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_content}],
            "thinking": {"type": "adaptive"},
            "output_config": {
                "effort": self._settings.anthropic_effort,
                "format": {"type": "json_schema", "schema": build_output_schema(output_model)},
            },
        }
        if self._settings.anthropic_enable_fallbacks:
            request["extra_headers"] = {"anthropic-beta": FALLBACK_BETA_HEADER}
            request["extra_body"] = {"fallbacks": "default"}

        try:
            response = await client.messages.create(**request)
        except anthropic.APITimeoutError as exc:
            logger.warning("ai_timeout", extra={"agent": agent_name})
            raise AITimeoutError() from exc
        except anthropic.AuthenticationError as exc:
            logger.error("ai_authentication_failed", extra={"agent": agent_name})
            raise AIConfigurationError("The AI service rejected the configured API key.") from exc
        except anthropic.PermissionDeniedError as exc:
            logger.error("ai_permission_denied", extra={"agent": agent_name})
            raise AIConfigurationError("The configured API key is not allowed to use this model.") from exc
        except anthropic.NotFoundError as exc:
            logger.error("ai_model_not_found", extra={"agent": agent_name, "model": self.model})
            raise AIConfigurationError(f"The configured model '{self.model}' is not available.") from exc
        except anthropic.RateLimitError as exc:
            logger.warning("ai_rate_limited", extra={"agent": agent_name})
            raise AIRateLimitError() from exc
        except anthropic.BadRequestError as exc:
            logger.error("ai_bad_request", extra={"agent": agent_name, "status_code": exc.status_code})
            raise AIServiceError("The AI service could not process this request.") from exc
        except anthropic.APIStatusError as exc:
            logger.error("ai_status_error", extra={"agent": agent_name, "status_code": exc.status_code})
            if exc.status_code in (504,):
                raise AITimeoutError() from exc
            raise AIServiceError() from exc
        except anthropic.APIConnectionError as exc:
            logger.error("ai_connection_error", extra={"agent": agent_name})
            raise AIServiceError("Could not connect to the AI service. Please try again.") from exc

        usage = response.usage
        logger.info(
            "ai_response_received",
            extra={
                "agent": agent_name,
                "model": response.model,
                "stop_reason": response.stop_reason,
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
            },
        )

        if response.stop_reason == "refusal":
            raise AIRefusalError()
        if response.stop_reason == "max_tokens":
            raise AIInvalidResponseError("The AI response was truncated. Please try again with a shorter input.")

        text = "".join(block.text for block in response.content if block.type == "text").strip()
        if not text:
            raise AIInvalidResponseError()
        try:
            return parse_output(output_model, text)
        except (ValidationError, json.JSONDecodeError) as exc:
            logger.error(
                "ai_response_validation_failed",
                extra={"agent": agent_name, "error_count": exc.error_count() if isinstance(exc, ValidationError) else 1},
            )
            raise AIInvalidResponseError() from exc
