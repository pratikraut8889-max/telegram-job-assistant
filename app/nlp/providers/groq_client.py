from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from threading import RLock
from typing import Any, Callable

from groq import Groq

from app.config import settings

logger = logging.getLogger(__name__)


@dataclass
class QuotaSnapshot:
    """Most recent rate-limit information returned by Groq for one key/model."""

    limit_requests: int | None = None
    remaining_requests: int | None = None
    limit_tokens: int | None = None
    remaining_tokens: int | None = None
    reset_requests: str | None = None
    reset_tokens: str | None = None
    cooldown_until: float = 0.0


class GroqClientPool:
    """Select a configured Groq key/model using the latest observed quota headers.

    Groq does not provide a reliable pre-request balance check for every key.
    The pool therefore learns from response headers, skips combinations that
    returned 429, and fails over to other configured combinations.
    """

    def __init__(
        self,
        api_keys: list[str] | tuple[str, ...] | None = None,
        models: list[str] | tuple[str, ...] | None = None,
        client_factory: Callable[..., Any] | None = None,
    ) -> None:
        self._api_keys = list(api_keys) if api_keys is not None else None
        self._models = list(models) if models is not None else None
        self._client_factory = client_factory
        self._clients: dict[str, Any] = {}
        self._quota: dict[tuple[str, str], QuotaSnapshot] = {}
        self._disabled_keys: set[str] = set()
        self._disabled_models: set[str] = set()
        self._disabled_pairs: set[tuple[str, str]] = set()
        self._next_key_index = 0
        self._lock = RLock()

    @staticmethod
    def _header_int(headers: Any, name: str) -> int | None:
        try:
            value = headers.get(name)
            return int(value) if value is not None else None
        except (TypeError, ValueError, AttributeError):
            return None

    @staticmethod
    def _header_text(headers: Any, name: str) -> str | None:
        try:
            value = headers.get(name)
            return str(value) if value is not None else None
        except AttributeError:
            return None

    @staticmethod
    def _duration_seconds(value: str | None) -> float | None:
        if not value:
            return None
        try:
            return max(0.0, float(value))
        except ValueError:
            pass

        lowered = value.strip().lower()
        matches = re.findall(r"(\d+(?:\.\d+)?)(ms|h|m|s)", lowered)
        if not matches:
            return None
        total = 0.0
        multipliers = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0}
        for amount, unit in matches:
            total += float(amount) * multipliers[unit]
        return total

    def _keys(self) -> list[str]:
        return self._api_keys if self._api_keys is not None else settings.groq_api_key_list

    def _models_for_request(self) -> list[str]:
        return self._models if self._models is not None else settings.groq_model_list

    def _get_client(self, api_key: str) -> Any:
        with self._lock:
            if api_key not in self._clients:
                factory = self._client_factory or Groq
                self._clients[api_key] = factory(
                    api_key=api_key,
                    max_retries=0,
                    timeout=settings.request_timeout_seconds,
                )
            return self._clients[api_key]

    @staticmethod
    def _response_headers(value: Any) -> Any:
        response = getattr(value, "response", None)
        return getattr(response, "headers", None)

    def _update_quota(
        self,
        api_key: str,
        model: str,
        headers: Any,
        *,
        rate_limited: bool = False,
    ) -> None:
        if headers is None:
            headers = {}

        now = time.monotonic()
        snapshot = self._quota.setdefault((api_key, model), QuotaSnapshot())
        snapshot.limit_requests = self._header_int(headers, "x-ratelimit-limit-requests") or snapshot.limit_requests
        snapshot.remaining_requests = self._header_int(headers, "x-ratelimit-remaining-requests")
        snapshot.limit_tokens = self._header_int(headers, "x-ratelimit-limit-tokens") or snapshot.limit_tokens
        snapshot.remaining_tokens = self._header_int(headers, "x-ratelimit-remaining-tokens")
        snapshot.reset_requests = self._header_text(headers, "x-ratelimit-reset-requests") or snapshot.reset_requests
        snapshot.reset_tokens = self._header_text(headers, "x-ratelimit-reset-tokens") or snapshot.reset_tokens

        if rate_limited or snapshot.remaining_requests == 0 or snapshot.remaining_tokens == 0:
            retry_after = self._duration_seconds(
                self._header_text(headers, "retry-after")
            )
            reset_values = [
                self._duration_seconds(snapshot.reset_requests),
                self._duration_seconds(snapshot.reset_tokens),
            ]
            reset_values = [value for value in reset_values if value is not None]
            delay = retry_after if retry_after is not None else (
                max(reset_values) if reset_values else settings.groq_rate_limit_cooldown_seconds
            )
            snapshot.cooldown_until = now + max(delay, 1.0)
        else:
            snapshot.cooldown_until = 0.0

    def _quota_score(self, api_key: str, model: str) -> float | None:
        snapshot = self._quota.get((api_key, model))
        if snapshot is None:
            return None
        ratios: list[float] = []
        if snapshot.limit_requests and snapshot.remaining_requests is not None:
            ratios.append(snapshot.remaining_requests / snapshot.limit_requests)
        if snapshot.limit_tokens and snapshot.remaining_tokens is not None:
            ratios.append(snapshot.remaining_tokens / snapshot.limit_tokens)
        return min(ratios) if ratios else None

    def _candidate_pairs(self, keys: list[str], models: list[str]) -> list[tuple[str, str, int]]:
        now = time.monotonic()
        if not keys or not models:
            return []

        rotated_indexes = [
            (self._next_key_index + offset) % len(keys)
            for offset in range(len(keys))
        ]
        candidates: list[tuple[str, str, int, float | None]] = []
        order = 0
        with self._lock:
            for model in models:
                if model in self._disabled_models:
                    continue
                for key_index in rotated_indexes:
                    api_key = keys[key_index]
                    pair = (api_key, model)
                    if api_key in self._disabled_keys or pair in self._disabled_pairs:
                        order += 1
                        continue
                    snapshot = self._quota.get(pair)
                    if snapshot and snapshot.cooldown_until > now:
                        order += 1
                        continue
                    candidates.append((api_key, model, key_index, self._quota_score(api_key, model)))
                    order += 1

        # Prefer combinations with observed headroom. Never probe every key just
        # to discover quota: that would consume the very quota being checked.
        candidates.sort(
            key=lambda item: (
                item[3] is None,
                -(item[3] or 0.0),
                item[2],
                models.index(item[1]),
            )
        )
        return [(api_key, model, key_index) for api_key, model, key_index, _ in candidates]

    @staticmethod
    def _status_code(error: Exception) -> int | None:
        value = getattr(error, "status_code", None)
        if value is None:
            value = getattr(error, "status", None)
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    def _cool_down_pair(self, api_key: str, model: str, seconds: float = 15.0) -> None:
        snapshot = self._quota.setdefault((api_key, model), QuotaSnapshot())
        snapshot.cooldown_until = time.monotonic() + seconds

    def create_chat_completion(self, **kwargs: Any) -> Any:
        """Create one completion, failing over across available key/model pairs."""
        keys = self._keys()
        models = self._models_for_request()
        if not keys:
            raise RuntimeError(
                "No Groq API key is configured. Set GROQ_API_KEY to one key "
                "or a comma-separated list of keys."
            )
        if not models:
            raise RuntimeError("No Groq model is configured. Set GROQ_MODEL or GROQ_MODELS.")

        last_error: Exception | None = None
        attempts: list[str] = []
        candidates = self._candidate_pairs(keys, models)

        if not candidates:
            active_cooldowns = [
                snapshot.cooldown_until - time.monotonic()
                for snapshot in self._quota.values()
                if snapshot.cooldown_until > time.monotonic()
            ]
            if active_cooldowns:
                wait = max(1, int(min(active_cooldowns)))
                raise RuntimeError(
                    f"All configured Groq key/model choices are cooling down. "
                    f"Try again in about {wait} seconds."
                )
            raise RuntimeError(
                "No usable Groq key/model combination remains. Check the keys "
                "and model names in your local .env file."
            )

        for api_key, model, key_index in candidates:
            pair = (api_key, model)
            with self._lock:
                snapshot = self._quota.get(pair)
                if (
                    api_key in self._disabled_keys
                    or model in self._disabled_models
                    or pair in self._disabled_pairs
                    or (snapshot is not None and snapshot.cooldown_until > time.monotonic())
                ):
                    continue
            try:
                client = self._get_client(api_key)
                raw_response = client.chat.completions.with_raw_response.create(
                    **{**kwargs, "model": model}
                )
                self._update_quota(api_key, model, getattr(raw_response, "headers", None))
                completion = raw_response.parse()
                self._next_key_index = (key_index + 1) % len(keys)
                snapshot = self._quota.get((api_key, model))
                if snapshot:
                    logger.info(
                        "Groq completion succeeded: model=%s key_slot=%s remaining_requests=%s remaining_tokens=%s",
                        model,
                        key_index + 1,
                        snapshot.remaining_requests,
                        snapshot.remaining_tokens,
                    )
                else:
                    logger.info("Groq completion succeeded: model=%s key_slot=%s", model, key_index + 1)
                return completion
            except Exception as exc:
                last_error = exc
                status = self._status_code(exc)
                headers = self._response_headers(exc)
                attempts.append(f"model={model}, key_slot={key_index + 1}, status={status or 'network/error'}")

                if status == 429:
                    self._update_quota(api_key, model, headers, rate_limited=True)
                    logger.warning(
                        "Groq rate limit reached: model=%s key_slot=%s; trying another configured choice",
                        model,
                        key_index + 1,
                    )
                    continue

                if status == 401:
                    self._disabled_keys.add(api_key)
                    logger.warning("Groq rejected key_slot=%s; skipping this key for this run", key_index + 1)
                    continue

                if status == 403:
                    self._disabled_pairs.add((api_key, model))
                    logger.warning(
                        "Groq denied this key/model combination: model=%s key_slot=%s",
                        model,
                        key_index + 1,
                    )
                    continue

                message = str(exc).lower()
                if status == 404 or (
                    status == 400
                    and "model" in message
                    and any(term in message for term in ("not found", "decommissioned", "does not exist", "unsupported"))
                ):
                    self._disabled_models.add(model)
                    logger.warning("Groq model is unavailable: %s; trying fallback model", model)
                    continue

                if (status is not None and status >= 500) or (
                    status is None and "connection" in exc.__class__.__name__.lower()
                ):
                    self._cool_down_pair(api_key, model)
                    logger.warning(
                        "Temporary Groq API/network error for model=%s key_slot=%s; trying another choice",
                        model,
                        key_index + 1,
                    )
                    continue

                # Bad requests, invalid request parameters, and schema errors
                # should be surfaced instead of being hidden by key rotation.
                raise

        detail = "; ".join(attempts)
        message = (
            "Every configured Groq key/model choice failed or is unavailable. "
            "Check Groq limits, key permissions, and the configured model list."
        )
        if detail:
            message = f"{message} Attempts: {detail}"
        raise RuntimeError(message) from last_error


groq_client_pool = GroqClientPool()
