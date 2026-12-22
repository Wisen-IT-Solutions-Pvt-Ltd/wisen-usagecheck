"""Provider dispatch and normalization."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from . import anthropic, openai
from ._reader import field_name
from .reports import NormalizedUsage, UsageIssue

_PROVIDERS = {
    "openai": (openai.check, openai.FOREIGN_FIELDS),
    "anthropic": (anthropic.check, anthropic.FOREIGN_FIELDS),
}
SUPPORTED = " or ".join(_PROVIDERS)


def analyze(
    usage: Mapping[Any, Any] | None, provider: str
) -> tuple[tuple[UsageIssue, ...], NormalizedUsage]:
    """Return the issues and normalized counts for one usage object."""
    if not isinstance(provider, str):
        raise TypeError(f"provider must be a string, not {type(provider).__name__}")
    if usage is not None and not isinstance(usage, Mapping):
        raise TypeError(
            f"usage must be a dictionary, not {type(usage).__name__}; "
            "for SDK objects, pass usage.model_dump()"
        )
    provider = field_name(provider)
    if provider not in _PROVIDERS:
        issue = UsageIssue(
            "UNSUPPORTED_PROVIDER",
            "error",
            "The provider is not supported.",
            "provider",
            SUPPORTED,
            provider,
            "Pass the lowercase provider name.",
        )
        return (issue,), NormalizedUsage(provider)
    if not usage:
        state = "null" if usage is None else "empty"
        issue = UsageIssue(
            "MISSING_USAGE",
            "warning",
            f"The usage object is {state}.",
            "usage",
            "usage object",
            state,
            "Treat the usage as unknown, not as zero.",
        )
        return (issue,), NormalizedUsage(provider)

    check, foreign_fields = _PROVIDERS[provider]
    foreign = next((key for key in foreign_fields if key in usage), None)
    if foreign is not None:
        message = f"{foreign} belongs to a different provider's usage format."
        advice = "Check the provider argument."
    elif "input_tokens" in usage or "output_tokens" in usage:
        return check(usage)
    else:
        message = "The object has neither input_tokens nor output_tokens."
        advice = (
            "Pass the usage object itself, from the Responses API or the Messages API. "
            "Chat Completions usage is not supported."
        )
    issue = UsageIssue(
        "UNSUPPORTED_USAGE_SHAPE", "error", message, foreign or "usage", recommendation=advice
    )
    return (issue,), NormalizedUsage(provider)


def normalize_usage(usage: Mapping[Any, Any] | None, provider: str) -> NormalizedUsage:
    """Convert provider usage to fields with the same meaning for every provider.

    Problems are reflected in ``completeness``. Use ``validate_usage()`` to see what they are.
    """
    return analyze(usage, provider)[1]
