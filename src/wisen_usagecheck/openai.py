"""Accounting rules for OpenAI Responses API usage.

Cache reads, cache writes and reasoning are subcategories of ``input_tokens`` and
``output_tokens``. See https://developers.openai.com/api/docs/guides/prompt-caching
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ._reader import UsageReader
from .reports import NormalizedUsage, UsageIssue

# Fields that only Anthropic sends. Reading such a record with OpenAI rules gives wrong totals.
FOREIGN_FIELDS = ("cache_creation_input_tokens", "cache_read_input_tokens", "cache_creation")

_TOP_LEVEL = {
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "input_tokens_details",
    "output_tokens_details",
}
_INPUT_DETAILS = {"cached_tokens", "cache_write_tokens", "cache_write_tokens_details"}


def check(usage: Mapping[Any, Any]) -> tuple[tuple[UsageIssue, ...], NormalizedUsage]:
    """Validate and normalize one Responses API usage object."""
    reader = UsageReader("openai", usage)
    input_tokens = reader.count(usage, "input_tokens", required=True)
    output_tokens = reader.count(usage, "output_tokens", required=True)
    reported = reader.count(usage, "total_tokens", required=True)

    prefix = "input_tokens_details."
    details = reader.detail(usage, "input_tokens_details")
    cached = reader.count(details, "cached_tokens", prefix)
    written = reader.cache_writes(
        details,
        "cache_write_tokens",
        "cache_write_tokens_details",
        ("ttl_30m_tokens", "ttl_12h_tokens"),
        prefix,
    )
    reader.note_unknown(details, _INPUT_DETAILS, prefix)
    reasoning = reader.reasoning("reasoning_tokens", output_tokens)
    reader.note_unknown(usage, _TOP_LEVEL)

    total_missing = usage.get("total_tokens") is None
    calculated = None
    if input_tokens is not None and output_tokens is not None:
        calculated = input_tokens + output_tokens
    total = calculated if total_missing else reported
    if reported is not None and calculated is not None and reported != calculated:
        reader.error(
            "TOKEN_TOTAL_MISMATCH",
            f"The reported total {reported} does not equal "
            f"input_tokens + output_tokens = {calculated}.",
            "total_tokens",
            calculated,
            reported,
            "Do not add cached or reasoning tokens; both are already included.",
        )
        total = None

    regular = None
    if input_tokens is not None:
        # Ordinary input is documented as input - cached - written, so it cannot be negative.
        subcategories = (cached or 0) + (written or 0)
        if subcategories > input_tokens:
            reader.error(
                "CACHED_TOKENS_EXCEED_INPUT",
                "Cache reads and writes are greater than input_tokens, which contains them.",
                "input_tokens_details",
                f"at most {input_tokens}",
                subcategories,
                "Check that all counts come from the same response.",
            )
        elif cached is not None and written is not None:
            regular = input_tokens - subcategories

    return reader.result(
        total_source="calculated" if total_missing else "reported",
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total,
        regular=regular,
        cache_read=cached,
        cache_write=written,
        reasoning=reasoning,
    )
