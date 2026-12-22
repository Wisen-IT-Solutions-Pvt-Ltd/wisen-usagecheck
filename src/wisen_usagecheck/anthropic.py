"""Accounting rules for Anthropic Messages API usage.

``input_tokens`` excludes cache reads and cache creation, which are added to get total input.
See https://platform.claude.com/docs/en/build-with-claude/prompt-caching
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ._reader import UsageReader
from .reports import NormalizedUsage, UsageIssue

# Fields that only OpenAI sends. Reading such a record with Anthropic rules gives wrong totals.
FOREIGN_FIELDS = ("input_tokens_details",)

_READ = "cache_read_input_tokens"
_CREATION = "cache_creation_input_tokens"
_TOP_LEVEL = {
    "input_tokens",
    "output_tokens",
    _READ,
    _CREATION,
    "cache_creation",
    "output_tokens_details",
    # Documented fields that do not hold a top-level token count.
    "server_tool_use",
    "service_tier",
    "inference_geo",
    "speed",
    "iterations",
    "fallback_credit",
}
# Iteration types documented as excluded from the top-level counts.
_EXCLUDED_ITERATIONS = ("advisor_message", "compaction")


def check(usage: Mapping[Any, Any]) -> tuple[tuple[UsageIssue, ...], NormalizedUsage]:
    """Validate and normalize one Messages API usage object."""
    reader = UsageReader("anthropic", usage)
    regular = reader.count(usage, "input_tokens", required=True)
    output_tokens = reader.count(usage, "output_tokens", required=True)
    cache_read = reader.count(usage, _READ)
    cache_write = reader.cache_writes(
        usage,
        _CREATION,
        "cache_creation",
        ("ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens"),
    )
    reasoning = reader.reasoning("thinking_tokens", output_tokens)
    reader.note_unknown(usage, _TOP_LEVEL)

    for key, value in ((_READ, cache_read), (_CREATION, cache_write)):
        if value is None and usage.get(key) is None:
            state = "null" if key in usage else "absent"
            reader.warn(
                "MISSING_CACHE_BREAKDOWN",
                f"{key} is {state}, so total input cannot be calculated.",
                key,
                "Set it to 0 only if you know the request did not use caching.",
            )

    input_tokens = None
    if regular is not None and cache_read is not None and cache_write is not None:
        input_tokens = regular + cache_read + cache_write
    total = None
    if input_tokens is not None and output_tokens is not None:
        total = input_tokens + output_tokens

    iterations = usage.get("iterations")
    if isinstance(iterations, (list, tuple)):
        types = [item.get("type") for item in iterations if isinstance(item, Mapping)]
        found = [name for name in _EXCLUDED_ITERATIONS if name in types]
        if found:
            reader.warn(
                "EXCLUDED_ITERATION_USAGE",
                f"iterations has {' and '.join(found)} entries, whose tokens are not included "
                "in the top-level counts or in these totals.",
                "iterations",
                "Read usage.iterations for everything the request consumed.",
            )

    return reader.result(
        total_source="calculated",
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total,
        regular=regular,
        cache_read=cache_read,
        cache_write=cache_write,
        reasoning=reasoning,
    )
